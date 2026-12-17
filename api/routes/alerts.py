"""
GET /api/alerts - the few things worth interrupting the person for, in one cheap request.

Why one endpoint and not three: the app asks about once a minute while it is open (web/js/lib/alerts.js),
and later a push notification (Phase 4) will need exactly the same decisions on the server.
Keeping "what is alert-worthy" here, in one place, means the banner and a future push can never disagree.

What counts today:
    - messages flagged as deleted since the last time the person looked (the point of the whole application),
    - the archiver is not archiving although everything is set up (messages are being lost while this is true),
    - Telegram ended the session (only linking again helps).

Privacy: the answer carries counts and states, never a message, a chat name or a sender.
Like /api/health it answers 200 for every state of the account ("not set up yet" is a state to display, not an error) and 401 only for a bad token.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError

import control_db
import db
from api.dependencies import archive_target_for_user, get_control_db, get_current_user
from api.routes.telethon import _is_running
from api.schemas import AlertsOut
from db.read_queries import count_deleted_since
from utils.security import DecodedAccessToken
from utils.validation import DATE_PARAM_MAX_LENGTH

router = APIRouter(tags=["alerts"])


def _parse_since(value: str) -> datetime:
    """An ISO 8601 timestamp from the client; one without a zone is taken as UTC (the server_time it was copied from always has one)."""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="deleted_since must be an ISO 8601 timestamp.") from exc
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


@router.get("/alerts", response_model=AlertsOut, summary="What the person should be told right now")
def get_alerts(
    deleted_since: str | None = Query(
        None,
        max_length=DATE_PARAM_MAX_LENGTH,
        description="ISO 8601. Count messages flagged as deleted after this moment. Omit on a device's first run.",
    ),
    current: DecodedAccessToken = Depends(get_current_user),
    control_conn: Connection = Depends(get_control_db),
) -> AlertsOut:
    """See the module docstring and AlertsOut."""
    since = _parse_since(deleted_since) if deleted_since is not None else None
    now = datetime.now(timezone.utc)

    user = control_db.queries.get_user_by_id(control_conn, current["user_id"])
    archive_ref = user["archive_db_ref"] if user else None
    has_session = bool(user and user["telegram_session_string"])

    if not user or not has_session or archive_ref is None:
        archiver = "not_ready"
    elif control_db.queries.telegram_session_ended(user):
        archiver = "session_ended"
    elif _is_running(current["user_id"]):
        archiver = "running"
    else:
        archiver = "stopped"

    count: int | None = None
    latest: datetime | None = None
    if since is not None and user is not None and archive_ref is not None:
        try:
            _, login = archive_target_for_user(user)
            with db.get_tenant_readonly_connection(archive_ref, login) as tenant_conn:
                count, latest = count_deleted_since(tenant_conn, since)
        except (HTTPException, SQLAlchemyError):
            # Unreachable or not migrated: "unknown" (None), not "none deleted". /api/health is where the reason is explained.
            count, latest = None, None

    return AlertsOut(server_time=now, deleted_count=count, deleted_latest_at=latest, archiver=archiver)