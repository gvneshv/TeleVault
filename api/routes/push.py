"""
Web Push device registration: /api/push

The browser asks for notification permission, subscribes at its vendor's push service and tells the server about it here;
the server then pushes "N messages were deleted" through api/push_dispatcher.py.
Per device: switching it on in one browser changes nothing in another.
Needs a secure page (https, or http://localhost) and, on iPhones, the app installed to the home screen - that is the browser's rule, checked in the web UI.
"""

import logging
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.engine import Connection

import control_db
from api.dependencies import get_control_db, get_current_user
from api.push_dispatcher import build_payload, send_web_push
from api.schemas.push import PushEndpointIn, PushKeyOut, PushSavedOut, PushSubscriptionIn, PushTestOut
from utils.push_endpoints import is_allowed_endpoint
from utils.push_keys import load_or_create_vapid, public_key_b64
from utils.security import DecodedAccessToken

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/push", tags=["push"])

# One test push per account per this many seconds: it is a button, but a button can be held down, and each press is a request to a third party.
TEST_COOLDOWN_SECONDS = 10
_last_test: dict[int, float] = {}


def _not_migrated() -> HTTPException:
    return HTTPException(
        status_code=503,
        detail={"reason": "control_database_not_migrated", "message": "Run `alembic -c alembic_control.ini upgrade head` first."},
    )


def _bad_endpoint() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={"reason": "push_endpoint_not_allowed", "message": "This browser's push service is not supported."},
    )


@router.get("/key", response_model=PushKeyOut)
def get_public_key(current: DecodedAccessToken = Depends(get_current_user)) -> PushKeyOut:
    """The server's public key.
    Logged-in accounts only: nothing secret, but nobody has a reason to ask without an account."""
    try:
        return PushKeyOut(public_key=public_key_b64(load_or_create_vapid()))
    except OSError as exc:
        logger.error("Could not read or create the Web Push key (%s).", type(exc).__name__)
        raise HTTPException(status_code=503, detail={"reason": "push_key_unavailable", "message": "The server cannot store its notification key."}) from exc


@router.post("/subscriptions", response_model=PushSavedOut, status_code=201)
def save_subscription(
    body: PushSubscriptionIn,
    current: DecodedAccessToken = Depends(get_current_user),
    conn: Connection = Depends(get_control_db),
) -> PushSavedOut:
    """Register (or refresh) this browser. Idempotent: the Settings card calls it every time it opens."""
    if not is_allowed_endpoint(body.endpoint):
        raise _bad_endpoint()
    outcome = control_db.queries.save_push_subscription(
        conn, current["user_id"], body.endpoint, body.keys.p256dh, body.keys.auth, body.lang, datetime.now(timezone.utc)
    )
    if outcome == "not_migrated":
        raise _not_migrated()
    if outcome == "too_many":
        raise HTTPException(
            status_code=409,
            detail={"reason": "too_many_push_devices", "message": f"At most {control_db.queries.MAX_PUSH_DEVICES_PER_USER} devices can receive notifications."},
        )
    return PushSavedOut(subscribed=True)


@router.post("/unsubscribe", response_model=PushSavedOut)
def remove_subscription(
    body: PushEndpointIn,
    current: DecodedAccessToken = Depends(get_current_user),
    conn: Connection = Depends(get_control_db),
) -> PushSavedOut:
    """
    Forget this browser.
    Always answers the same (also when it was not registered): the end state is what the caller wanted.

    A POST with the address in the body, not a DELETE with it in the URL: the address identifies a device at its push service,
    and a URL lands in access logs, proxies and browser history, a body does not.
    """
    control_db.queries.delete_push_subscription(conn, current["user_id"], body.endpoint)
    return PushSavedOut(subscribed=False)


@router.post("/test", response_model=PushTestOut)
def send_test(
    body: PushEndpointIn,
    current: DecodedAccessToken = Depends(get_current_user),
    conn: Connection = Depends(get_control_db),
) -> PushTestOut:
    """Send one test notification to one of the caller's own devices, so they can see that the whole path works."""
    now = time.monotonic()
    if now - _last_test.get(current["user_id"], -1e9) < TEST_COOLDOWN_SECONDS:
        raise HTTPException(status_code=429, detail={"reason": "push_test_too_soon", "message": "Wait a few seconds."})
    sub = control_db.queries.get_push_subscription(conn, current["user_id"], body.endpoint)
    if sub is None:
        raise HTTPException(status_code=404, detail={"reason": "push_device_unknown", "message": "This device is not registered."})
    _last_test[current["user_id"]] = now
    result = send_web_push(sub, build_payload("test", 0, sub["lang"]))
    if result == "gone":
        control_db.queries.delete_push_subscription_by_id(conn, sub["id"])
    return PushTestOut(sent=result == "ok")
