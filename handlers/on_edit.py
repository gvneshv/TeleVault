"""
Handles Telethon's MessageEdited event - fired when a message's text is changed by its sender.

Why we bother archiving edits:
  A common pattern is editing -> deleting.
  Someone writes something, edits it (maybe to soften it), then deletes it.
  Without the edit history, the archive shows only the final text before deletion. With it, you get the full picture.

Flow per event:
  1. Skip the event if its chat is on the ingest blocklist, or if the edited text matches a message ignore rule, before anything else -
     see handlers/ingest_filter.py (which also says what happens to a message edited INTO or OUT OF a rule).
     An edit is NOT harmless to ignore the filter for: it stores the new text of a known message, and for an unknown one it inserts the whole message,
     so a blocked chat would otherwise keep leaking its content through edits.
  2. Confirm the edited message has text or a file we store (a media-only message edited before we saw it is archived with text NULL).
     Removing the text of a message that has a file is an edit too, and is recorded like any other (old text -> NULL).
  3. Call queries.record_edit, which:
       a. Fetches the current text from the DB (becomes old_text).
       b. Writes a row to message_edits with old -> new.
       c. Updates messages with the new text and sets is_edited = TRUE.
  4. Ensure the chat and sender are in the DB first, same as on_message.
     (Edge case: a message could be edited in a chat we somehow missed archiving - the FK would fail without the upsert guard.)

Threading note (Postgres migration):
    Step 2/3's DB calls are blocking network round-trips to Postgres now rather than local SQLite file I/O,
    so they run via asyncio.to_thread() instead of inline - see on_message.py's module docstring for the full reasoning, which applies identically here.
"""

import asyncio
import logging

from telethon import events
from sqlalchemy.exc import OperationalError

import db
from handlers import ingest_filter
from handlers.helpers import get_chat_type, get_sender_fields
from handlers.media_filter import media_kind, media_size, media_tg_id

logger = logging.getLogger(__name__)


def _persist_edit(
    chat_id: int,
    chat_name: str | None,
    chat_type: str,
    chat_username: str | None,
    sender_id: int | None,
    username: str | None,
    first_name: str | None,
    last_name: str | None,
    tg_message_id: int,
    new_text: str | None,
    edited_at,
    date,
    media_kind: str | None = None,
    media_size: int | None = None,
    media_tg_id: int | None = None,
) -> None:
    """
    Synchronous DB work for a single edit event - see this module's docstring for why this runs via asyncio.to_thread() rather than inline.

    `new_text` is None when the message now carries no text (a media message without a caption).
    That is still a change when the archived version HAD a caption:
    removing text is an edit like any other, so it is recorded (old text -> NULL) and the message is marked edited.
    record_edit() itself ignores an event that changes nothing (NULL -> NULL, link previews, ...).
    The insert below only runs for the "we never saw the original" case, where a media-only message would otherwise be missing from the archive entirely.

    A file REPLACED by an edit (a different photo, same caption), added or removed is tracked as well:
    the version is recorded and the old file is kept in the edit history (db.queries.record_edit()).
    `media_*` describe the message as it is NOW (None = no file we store).
    """
    with db.get_connection() as conn:
        # Guard: ensure the chat and sender rows exist.
        # If this edit arrives for a message we never archived (e.g. TeleVault was offline when it was sent),
        # the upserts create the parent rows so the FK constraints don't blow up.
        db.queries.upsert_chat(
            conn,
            chat_id=chat_id,
            name=chat_name,
            chat_type=chat_type,
            username=chat_username,
            commit=False,
        )

        if sender_id is not None:
            db.queries.upsert_sender(
                conn,
                sender_id=sender_id,
                username=username,
                first_name=first_name,
                last_name=last_name,
                commit=False,
            )

        found = db.queries.record_edit(
            conn,
            tg_message_id=tg_message_id,
            chat_id=chat_id,
            new_text=new_text,
            edited_at=edited_at,
            track_media=True,
            media_kind=media_kind,
            media_size=media_size,
            media_tg_id=media_tg_id,
        )

        if not found:
            # The original message isn't in our DB - insert it now with the current (post-edit) text.
            # Not ideal, but better than having no record of this message at all.
            if new_text is not None:
                logger.info(
                    f"Edit received for unknown message {tg_message_id} in chat {chat_id} - inserting current version as a new record."
                )
            inserted = db.queries.insert_message(
                conn,
                tg_message_id=tg_message_id,
                chat_id=chat_id,
                sender_id=sender_id,
                text=new_text,
                date=date,
                is_edited=True,
                media_kind=media_kind,
                media_size=media_size,
                media_tg_id=media_tg_id,
            )
            if new_text is None and inserted:
                logger.info(f"Edit received for unknown media message {tg_message_id} in chat {chat_id} - inserted as a new record.")


def register(client) -> None:
    """
    Attach the MessageEdited handler to the given Telethon client.
    """

    @client.on(events.MessageEdited)
    async def on_message_edited(event: events.MessageEdited.Event) -> None:
        """
        Record a message edit: snapshot old text, store new text, update the live row in `messages`.
        """
        message = event.message

        # Telethon types event.chat_id as Optional (it can be None for odd service updates).
        # The DB layer needs a real id for its FK upserts, so bail out early - same guard on_message.py applies.
        # Binding it to a local also narrows the type for the whole handler.
        chat_id = event.chat_id
        if chat_id is None:
            logger.warning("Skipping edit event for message %s - no chat_id in event.", message.id)
            return

        # A self-destructing message is never archived, and its edits must not be either:
        # an edit of a message we do not hold is inserted as a new row,
        # which would store the very content Telegram means to remove (handlers/ingest_filter.py, "Self-destructing messages").
        # Metadata only - no database call.
        if ingest_filter.is_self_destructing(message):
            logger.debug("Skipping edit of message %s in chat %s - it is set to self-destruct.", message.id, chat_id)
            return

        # Before every other check (and so before any content or entity is touched) - see this module's docstring, step 0.
        if await ingest_filter.should_skip(chat_id):
            logger.debug(
                "Skipping edit of message %s in chat %s - chat is blocked (or the blocklist could not be read).",
                message.id,
                chat_id,
            )
            return

        # The edited text matches an ignore rule: drop the edit, so the stored version keeps its last text.
        # Ids only in the log - never the text or the phrase.
        if await ingest_filter.should_ignore_text(chat_id, message):
            logger.debug(
                "Skipping edit of message %s in chat %s - ignored by a rule (or the rules could not be read).",
                message.id,
                chat_id,
            )
            return

        if event.sender_id is None:
            logger.warning(
                f"Edit event for message {message.id} in chat {chat_id} - no sender ID in event."
            )
            return

        # Skip an edit with neither text nor a file we store (same rule as on_message).
        kind = media_kind(message)
        if not message.text and kind is None:
            logger.debug(
                f"Skipping non-text edit for message {message.id} in chat {chat_id}."
            )
            return

        try:
            chat = await event.get_chat()
            sender = await event.get_sender()

            chat_type = get_chat_type(chat)
            chat_name = getattr(chat, "title", None) or getattr(
                chat, "first_name", None
            )
            chat_username = (getattr(chat, "username", None) or "").lstrip("@") or None
            username, first_name, last_name = get_sender_fields(sender)

            # edit_date is set by Telegram when the message is edited.
            # Fall back to None - queries.record_edit uses _now() in that case.
            edit_date = getattr(message, "edit_date", None)

            await asyncio.to_thread(
                _persist_edit,
                chat_id,
                chat_name,
                chat_type,
                chat_username,
                event.sender_id,
                username,
                first_name,
                last_name,
                message.id,
                message.text or None,
                edit_date,
                message.date,
                kind,
                media_size(message) if kind else None,
                media_tg_id(message) if kind else None,
            )
        except OperationalError:
            logger.error(
                "Could not record edit for message %s in chat %s - database unreachable (Docker down?).",
                message.id,
                chat_id,
            )
        except Exception:
            logger.exception(
                f"Failed to record edit for message {message.id} in chat {chat_id}."
            )