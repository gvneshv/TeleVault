"""
Sends the "a message was deleted" Web Push to subscribed devices.

Where it runs, and why there
----------------------------
In the API server process, as a background task started by the app's lifespan (api/server.py) - NOT in the archiver:
- the archiver keeps no control-database connection (it reads its account once and lets go), and a push-service hiccup must never stall the Telegram event loop;
- the API server is the process that already reads every account's archive and subscriptions;
- a stopped API only delays pushes: the per-device cursor remembers what was already announced, and the next round catches up.
Trade-off: a deletion reaches the phone within PUSH_POLL_SECONDS (default 15 s) instead of instantly.

What a round does (dispatch_once)
---------------------------------
For every subscribed device: summarise the deletions flagged after the device's cursor (db.read_queries.deleted_since_summary).
If there are any, move the cursor first (compare-and-set, at-most-once - see control_db.queries.claim_push_cursor), then push ONE message: "N messages were deleted".
Ten deletions in one round are one notification, not ten.

Privacy
-------
The payload holds a count, fixed text and a link made of two opaque numbers (chat id, message id) so a tap opens the right place -
never a chat name, a username or any message text.
It is end-to-end encrypted to the device (RFC 8291), so the push service (Google, Mozilla, Apple) sees only that something was sent, when, and how big it was -
not the numbers.
"""

import logging
import threading
from datetime import datetime
from typing import Any, Callable, Literal

from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError

import control_db
import db
from api.dependencies import archive_target_for_user
from config import settings
from db.read_queries import deleted_since_summary
from utils.push_keys import load_or_create_vapid

logger = logging.getLogger(__name__)

SendResult = Literal["ok", "gone", "error"]
Sender = Callable[[dict[str, Any], dict[str, Any]], SendResult]

# A push the device cannot be reached for is kept by the push service this long, then dropped.
# A deletion notice older than a day is stale news.
PUSH_TTL_SECONDS = 24 * 3600
PUSH_TIMEOUT_SECONDS = 10

# Where tapping the notification leads when it cannot be more precise: the chat list, where the Deleted tab is.
CLICK_URL = "/#/chats"

_TEXT = {
    "en": {"one": "A message was deleted", "many": "{n} messages were deleted", "test": "Notifications are working on this device"},
    "uk": {"one": "Повідомлення видалено", "many": "Видалено повідомлень: {n}", "test": "Сповіщення працюють на цьому пристрої"},
}


def click_url(chat_id: int | None, message_id: int | None) -> str:
    """
    Where a tap leads, using the same routes as the bell: the exact message when one was deleted,
    its chat when several were deleted in one chat, else the chat list.
    """
    if chat_id is not None and message_id is not None:
        return f"/#/chats/{chat_id}/m/{message_id}"
    if chat_id is not None:
        return f"/#/chats/{chat_id}"
    return CLICK_URL


def build_payload(
    kind: Literal["deleted", "test"], count: int, lang: str, chat_id: int | None = None, message_id: int | None = None
) -> dict[str, Any]:
    """
    The JSON the service worker shows: fixed texts, a count and a link of two opaque numbers (see the module docstring).
    Never a name or message text.
    """
    texts = _TEXT.get(lang, _TEXT["en"])
    if kind == "test":
        body = texts["test"]
    else:
        body = texts["one"] if count == 1 else texts["many"].format(n=count)
    url = click_url(chat_id, message_id) if kind == "deleted" else CLICK_URL
    return {"title": "TeleVault", "body": body, "tag": f"televault-{kind}", "url": url}


def send_web_push(subscription: dict[str, Any], payload: dict[str, Any]) -> SendResult:
    """
    Post one encrypted message through the device's push service.
    Blocking (network): call it from a thread.
    "gone" = the service says the subscription no longer exists (404/410): the caller deletes it.
    "error" = anything else (logged without the address).
    """
    import json

    from pywebpush import WebPushException, webpush

    try:
        vapid = load_or_create_vapid()
        webpush(
            subscription_info={"endpoint": subscription["endpoint"], "keys": {"p256dh": subscription["p256dh"], "auth": subscription["auth"]}},
            data=json.dumps(payload),
            vapid_private_key=vapid,
            vapid_claims={"sub": settings.vapid_contact},
            ttl=PUSH_TTL_SECONDS,
            timeout=PUSH_TIMEOUT_SECONDS,
        )
        return "ok"
    except WebPushException as exc:
        status = getattr(exc.response, "status_code", None)
        if status in (404, 410):
            return "gone"
        logger.warning("Web Push refused (HTTP %s).", status)
        return "error"
    except Exception as exc:  # network down, bad key file, malformed subscription: never let one device stop the round
        logger.warning("Web Push failed (%s).", type(exc).__name__)
        return "error"


def dispatch_once(sender: Sender = send_web_push, should_stop: Callable[[], bool] = lambda: False) -> int:
    """
    One round, blocking.
    Returns how many notifications were handed to the push services.
    Never raises for a single device or account: an unreachable archive or a failing push service skips that device until the next round.
    `should_stop` is asked before every device so a round started just before shutdown ends within one device's work, not after the whole list.
    """
    sent = 0
    try:
        with control_db.get_connection() as conn:
            subscriptions = control_db.queries.list_push_subscriptions(conn)
            if not subscriptions:
                return 0
            users: dict[int, dict[str, Any] | None] = {}
            for sub in subscriptions:
                uid = sub["user_id"]
                if uid not in users:
                    users[uid] = control_db.queries.get_user_by_id(conn, uid)
            for sub in subscriptions:
                if should_stop():
                    break
                try:
                    sent += _dispatch_one(conn, sub, users[sub["user_id"]], sender)
                except Exception as exc:
                    logger.error("Push round skipped one device (%s).", type(exc).__name__)
    except SQLAlchemyError as exc:
        logger.error("Push round skipped, control database unavailable (%s).", type(exc).__name__)
    return sent


def _dispatch_one(conn, sub: dict[str, Any], user: dict[str, Any] | None, sender: Sender) -> int:
    if user is None or user["is_locked"] or user["archive_db_ref"] is None:
        return 0
    try:
        _, login = archive_target_for_user(user)
        with db.get_tenant_readonly_connection(user["archive_db_ref"], login) as tenant_conn:
            summary = deleted_since_summary(tenant_conn, sub["cursor_at"])
    except (HTTPException, SQLAlchemyError):
        return 0  # archive unreachable or not migrated: try again next round
    count, latest = summary["count"], summary["latest"]
    if count == 0 or latest is None:
        return 0
    if not control_db.queries.claim_push_cursor(conn, sub["id"], sub["cursor_at"], latest):
        return 0  # another round or process took this range
    result = sender(sub, build_payload("deleted", count, sub["lang"], summary["chat_id"], summary["message_id"]))
    if result == "gone":
        control_db.queries.delete_push_subscription_by_id(conn, sub["id"])
        return 0
    return 1 if result == "ok" else 0


class PushLoop:
    """
    The background loop: one round every `interval` seconds, on its OWN daemon thread.

    Why a plain daemon thread (and not asyncio.to_thread / the default executor): Python waits for executor threads when the process exits.
    A round that was stuck on a slow database or push service while the server shut down therefore kept the whole process alive for minutes
    (seen on 2026-12-24: "Goodbye." was logged, then nothing for ~2.5 minutes until the round gave up).
    A daemon thread never holds the process.
    `stop()` also sets an event that dispatch_once() checks between devices, so an ordinary round ends promptly on its own.
    """

    def __init__(self, interval: int, round_fn: Callable[[Callable[[], bool]], Any] | None = None) -> None:
        self._interval = interval
        self._round = round_fn or (lambda should_stop: dispatch_once(should_stop=should_stop))
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="push-loop", daemon=True)
        self._thread.start()
        logger.info("Web Push loop started (every %d s).", self._interval)

    def stop(self, timeout: float = 3.0) -> None:
        """Ask the loop to end and wait up to `timeout` seconds.
        It may still be finishing a round afterwards; being a daemon thread, it cannot hold the process."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            try:
                self._round(self._stop.is_set)
            except Exception as exc:  # a round must never end the loop
                logger.error("Push round failed (%s).", type(exc).__name__)