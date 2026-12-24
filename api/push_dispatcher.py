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
For every subscribed device: count the deletions flagged after the device's cursor (db.read_queries.count_deleted_since).
If there are any, move the cursor first (compare-and-set, at-most-once - see control_db.queries.claim_push_cursor), then push ONE message: "N messages were deleted".
Ten deletions in one round are one notification, not ten.

Privacy
-------
The payload holds a count and fixed text - never a chat name, a username or any message text.
It is end-to-end encrypted to the device (RFC 8291), so the push service (Google, Mozilla, Apple) sees only that something was sent, when, and how big it was.
"""

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Callable, Literal

from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError

import control_db
import db
from api.dependencies import archive_target_for_user
from config import settings
from db.read_queries import count_deleted_since
from utils.push_keys import load_or_create_vapid

logger = logging.getLogger(__name__)

SendResult = Literal["ok", "gone", "error"]
Sender = Callable[[dict[str, Any], dict[str, Any]], SendResult]

# A push the device cannot be reached for is kept by the push service this long, then dropped.
# A deletion notice older than a day is stale news.
PUSH_TTL_SECONDS = 24 * 3600
PUSH_TIMEOUT_SECONDS = 10

# Where tapping the notification leads: the chat list, where the Deleted tab is.
CLICK_URL = "/#/chats"

_TEXT = {
    "en": {"one": "A message was deleted", "many": "{n} messages were deleted", "test": "Notifications are working on this device"},
    "uk": {"one": "Повідомлення видалено", "many": "Видалено повідомлень: {n}", "test": "Сповіщення працюють на цьому пристрої"},
}


def build_payload(kind: Literal["deleted", "test"], count: int, lang: str) -> dict[str, Any]:
    """The JSON the service worker shows.
    Fixed texts and a count only (see the module docstring)."""
    texts = _TEXT.get(lang, _TEXT["en"])
    if kind == "test":
        body = texts["test"]
    else:
        body = texts["one"] if count == 1 else texts["many"].format(n=count)
    return {"title": "TeleVault", "body": body, "tag": f"televault-{kind}", "url": CLICK_URL}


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


def dispatch_once(sender: Sender = send_web_push, now: datetime | None = None) -> int:
    """
    One round, blocking.
    Returns how many notifications were handed to the push services.
    Never raises for a single device or account: an unreachable archive or a failing push service skips that device until the next round.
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
            count, latest = count_deleted_since(tenant_conn, sub["cursor_at"])
    except (HTTPException, SQLAlchemyError):
        return 0  # archive unreachable or not migrated: try again next round
    if count == 0 or latest is None:
        return 0
    if not control_db.queries.claim_push_cursor(conn, sub["id"], sub["cursor_at"], latest):
        return 0  # another round or process took this range
    result = sender(sub, build_payload("deleted", count, sub["lang"]))
    if result == "gone":
        control_db.queries.delete_push_subscription_by_id(conn, sub["id"])
        return 0
    return 1 if result == "ok" else 0


async def run_forever(interval: int) -> None:
    """The background loop: one round every `interval` seconds, in a worker thread so the event loop never waits on the network."""
    logger.info("Web Push loop started (every %d s).", interval)
    while True:
        await asyncio.sleep(interval)
        try:
            await asyncio.to_thread(dispatch_once)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error("Push round failed (%s).", type(exc).__name__)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
