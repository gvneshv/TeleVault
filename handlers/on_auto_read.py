"""
Auto-read: for the channels and groups the owner chose in Settings -> Auto-read, tell Telegram those chats are read up to the newest message.

This is the same thing that happens when the owner opens a chat and its unread messages are marked as read; TeleVault just does it for them, for the chats they picked.
It is THE ONE HANDLER THAT ACTS on the real Telegram account
(every other handler only listens; ending a device session in Settings is a click the owner makes in that moment), so it is built to do as little as possible:

  - Only chats the owner chose, only after they accepted what the feature does (db/auto_read.py: no recorded acceptance means no chat qualifies).
  - Never a private chat (a read there sends the other person a receipt), checked again here even though the API and the database refuse such a choice.
  - Incoming messages only: a message the owner sent is not "unread" for them.
  - Two triggers, one pacing: a NEW message in a chosen chat, and a periodic SWEEP (sweep_loop)
    that asks Telegram once per SWEEP_INTERVAL_SECONDS which chosen chats still have unread messages.
    The sweep matters because a chat that is chosen while it already holds unread messages, or whose update was missed,
    would otherwise stay unread until somebody posts again (quiet channels: hours or days).
    Both feed the same coalescing below.
  - COALESCED, never one call per message (Telegram's flood limits, and a busy channel would otherwise be hammered):
    the first new message waits FIRST_READ_DELAY_SECONDS (a burst becomes one read),
    after that a chat is acknowledged at most once per MIN_SECONDS_BETWEEN_READS, always up to the NEWEST message seen.
    Messages that arrived before the feature was switched on (or while the archiver was off) are covered by the first read after them:
    a read up to message N covers everything older.
  - @mentions and reaction notifications are NOT cleared
    (Telethon's send_read_acknowledge defaults to clear_mentions=False and clear_reactions=False, verified in the installed version):
    a message that mentions the owner keeps its badge, so something addressed to them is not silently marked as handled.

It works for chats on the ingest blocklist too, which is the main use (a news channel the owner wants read and not stored):
this handler never stores anything and does not go through the archiving handlers' filters.
Messages are not read, resolved or logged beyond their ids.

The owner's own "Unread messages" bar in the web UI follows Telegram's read position (handlers/on_read.py).
Telegram does not report a read to the session that did it, so after a successful acknowledgement this module records the new position itself
(best effort, and not for blocked chats, exactly like on_read.py).

Telegram ToS: section 1.4 of core.telegram.org/api/terms forbids acting on a user's behalf without their knowledge and consent,
and tampering with read statuses to hide activity.
This is a read the owner configured, was told about in plain words, and accepted with a recorded date;
it hides nothing from anyone (the chat shows as read, as it would if they had opened it).
That is the project's reading of the terms, not legal advice; the owner decides.

Failure policy: any error is logged (chat and message ids only, never names or text) and swallowed; it must never get in the way of archiving.
A failed read is simply retried by the next incoming message of that chat.

Threading: database calls are blocking, so they run through asyncio.to_thread() (see on_message.py).
"""

import asyncio
import logging
import time

from sqlalchemy.exc import OperationalError
from telethon import events, functions, types, utils

import db
import db.auto_read as auto_read_db
from handlers import ingest_filter

logger = logging.getLogger(__name__)

# The first new message of a quiet chat waits this long, so a burst of messages is acknowledged once.
FIRST_READ_DELAY_SECONDS = 5.0
# After a read, the same chat is not acknowledged again for at least this long, however many messages arrive.
MIN_SECONDS_BETWEEN_READS = 45.0

# How often the sweep asks Telegram which chosen chats still have unread messages (ONE request for all of them, whatever their number).
SWEEP_INTERVAL_SECONDS = 60.0
# The first sweep waits this long after start-up, so it does not collide with the chat-list requests the archiver makes then (on_read.py, dialog_catalog.py).
SWEEP_FIRST_DELAY_SECONDS = 20.0
# No two reads of ANY chats closer than this: choosing many unread chats at once must not become a burst of read requests.
MIN_SECONDS_BETWEEN_ANY_READS = 2.0

# Per-chat bookkeeping, all touched only from the event loop (no locks needed).
_latest: dict[int, int] = {}  # the newest incoming message id seen
_acked: dict[int, int] = {}  # the id the last successful read went up to
_last_read_at: dict[int, float] = {}  # time.monotonic() of that read
_tasks: dict[int, "asyncio.Task[None]"] = {}  # the pending read of each chat, at most one
_any_read_lock: asyncio.Lock | None = None  # serialises reads across chats (created inside the running loop)
_last_any_read_at = float("-inf")  # time.monotonic() of the most recent read of any chat


def _reset_state() -> None:
    """Forget everything (tests; and nothing else - a running archiver keeps its state for as long as it runs)."""
    for task in _tasks.values():
        task.cancel()
    _tasks.clear()
    _latest.clear()
    _acked.clear()
    _last_read_at.clear()
    global _any_read_lock, _last_any_read_at
    _any_read_lock = None
    _last_any_read_at = float("-inf")


def _is_chosen(chat_id: int) -> bool:
    """Synchronous DB work (run via asyncio.to_thread): may messages of this chat be acknowledged?"""
    with db.get_connection() as conn:
        return auto_read_db.is_auto_read_chat(conn, chat_id)


def _persist_position(chat_id: int, max_id: int) -> None:
    """Synchronous DB work: remember how far the owner's account has now read this chat (same call as handlers/on_read.py's live event)."""
    with db.get_connection() as conn:
        db.queries.record_read_inbox(conn, chat_id, max_id)


async def _acknowledge(client, chat_id: int, max_id: int) -> bool:
    """Send the read acknowledgement.
    True on success; failures are logged (ids only) and answered with False."""
    global _any_read_lock, _last_any_read_at
    try:
        if _any_read_lock is None:
            _any_read_lock = asyncio.Lock()
        async with _any_read_lock:
            await asyncio.sleep(max(0.0, _last_any_read_at + MIN_SECONDS_BETWEEN_ANY_READS - time.monotonic()))
            # Neither clear_mentions nor clear_reactions: see the module docstring.
            await client.send_read_acknowledge(chat_id, max_id=max_id)
            _last_any_read_at = time.monotonic()
        logger.info("Auto-read: chat %s marked as read up to message %s.", chat_id, max_id)
        return True
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("Auto-read: could not mark chat %s as read up to message %s.", chat_id, max_id)
        return False


async def _remember_position(chat_id: int, max_id: int) -> None:
    """Best effort: keep the web UI's "Unread messages" bar in step.
    Skipped for blocked chats (their reading activity is not recorded either)."""
    try:
        if await ingest_filter.should_skip(chat_id):
            return
        await asyncio.to_thread(_persist_position, chat_id, max_id)
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.warning("Auto-read: could not store the read position of chat %s.", chat_id)


async def _read_when_due(client, chat_id: int) -> None:
    """
    The one pending read of a chat: wait until it is allowed, then acknowledge up to the newest message seen.
    Loops while more messages kept arriving during the read.

    The last check before returning and the `finally` below have no `await` between them,
    so a message that arrives while this task is ending either is seen by that check or finds no task and starts a new one - never neither.
    """
    try:
        while True:
            due_in = _last_read_at.get(chat_id, float("-inf")) + MIN_SECONDS_BETWEEN_READS - time.monotonic()
            await asyncio.sleep(max(FIRST_READ_DELAY_SECONDS, due_in))
            target = _latest.get(chat_id, 0)
            if target <= _acked.get(chat_id, 0):
                return
            # Asked again right before acting: the owner may have removed the chat in Settings while this was waiting.
            if not await asyncio.to_thread(_is_chosen, chat_id):
                return
            if not await _acknowledge(client, chat_id, target):
                return
            _acked[chat_id] = target
            _last_read_at[chat_id] = time.monotonic()
            await _remember_position(chat_id, target)
            if _latest.get(chat_id, 0) <= target:
                return
    except asyncio.CancelledError:
        raise
    except OperationalError:
        logger.error("Auto-read: database unreachable (Docker down?); chat %s will be retried with its next message.", chat_id)
    except Exception:
        logger.exception("Auto-read: unexpected error for chat %s.", chat_id)
    finally:
        _tasks.pop(chat_id, None)


def note_incoming(client, chat_id: int, message_id: int) -> None:
    """Record a new incoming message of a CHOSEN chat and make sure a read is pending for it."""
    if message_id > _latest.get(chat_id, 0):
        _latest[chat_id] = message_id
    if chat_id not in _tasks:
        _tasks[chat_id] = asyncio.create_task(_read_when_due(client, chat_id))


def _active_chat_ids() -> list[int]:
    """Synchronous DB work: the chats the sweep may look at (chosen, and the terms accepted)."""
    with db.get_connection() as conn:
        return auto_read_db.get_active_chat_ids(conn)


async def sweep_once(client) -> int:
    """
    Ask Telegram, in ONE request, how far each chosen chat has been read, and schedule a read for every chat that still has unread messages.
    Returns how many were scheduled.

    Why this exists: the live handler only wakes up for a NEW message.
    A chat chosen while it already has unread messages (the normal case when the owner switches the feature on),
    or a message whose update never reached this session, would stay unread until the next post.
    messages.getPeerDialogs is a passive request, the same kind on_read.py makes for the whole chat list at start-up; it reads nothing and marks nothing.
    The marking itself goes through the same paced path as a live message.
    """
    wanted = await asyncio.to_thread(_active_chat_ids)
    if not wanted:
        return 0
    peers = []
    for chat_id in wanted:
        try:
            peers.append(types.InputDialogPeer(await client.get_input_entity(chat_id)))
        except Exception:
            # Typically a chat this session has never seen (left, or not cached yet).
            # The next sweep tries again.
            logger.warning("Auto-read: cannot resolve chat %s for the sweep; skipping it for now.", chat_id)
    if not peers:
        return 0
    result = await client(functions.messages.GetPeerDialogsRequest(peers=peers))
    scheduled = 0
    for dialog in getattr(result, "dialogs", []):
        chat_id = utils.get_peer_id(dialog.peer)
        if chat_id not in wanted or chat_id in _tasks:
            continue
        top = getattr(dialog, "top_message", 0) or 0
        if getattr(dialog, "unread_count", 0) > 0 and top > (getattr(dialog, "read_inbox_max_id", 0) or 0):
            note_incoming(client, chat_id, top)
            scheduled += 1
    if scheduled:
        logger.info("Auto-read sweep: %d chosen chat(s) have unread messages; reads scheduled.", scheduled)
    return scheduled


async def sweep_loop(client) -> None:
    """Background loop started by main.py: sweep_once() every SWEEP_INTERVAL_SECONDS.
    Any error is logged and the loop carries on; it never stops archiving."""
    await asyncio.sleep(SWEEP_FIRST_DELAY_SECONDS)
    while True:
        try:
            await sweep_once(client)
        except asyncio.CancelledError:
            raise
        except OperationalError:
            logger.error("Auto-read sweep: database unreachable (Docker down?); trying again in a minute.")
        except Exception:
            logger.exception("Auto-read sweep failed; trying again in a minute.")
        await asyncio.sleep(SWEEP_INTERVAL_SECONDS)


def register(client) -> None:
    """Attach the live handler to the given Telethon client."""

    @client.on(events.NewMessage(incoming=True))
    async def on_incoming(event: events.NewMessage.Event) -> None:
        """A new message arrived: if its chat is one the owner chose, schedule a (coalesced) read."""
        chat_id = event.chat_id
        if chat_id is None or event.is_private:
            return  # never a private chat, whatever the stored choice says
        message_id = getattr(event.message, "id", None)
        if isinstance(message_id, bool) or not isinstance(message_id, int):
            return
        try:
            chosen = await asyncio.to_thread(_is_chosen, chat_id)
        except OperationalError:
            logger.error("Auto-read: could not check chat %s - database unreachable (Docker down?).", chat_id)
            return
        except Exception:
            logger.exception("Auto-read: could not check whether chat %s is chosen.", chat_id)
            return
        if chosen:
            note_incoming(client, chat_id, message_id)
