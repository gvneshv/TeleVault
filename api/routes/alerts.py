"""
GET /api/alerts - the few things worth interrupting the person for, in one cheap request.

Why one endpoint and not three: the app asks about once a minute while it is open (web/js/lib/alerts.js),
and later a push notification (Phase 4) will need exactly the same decisions on the server.
Keeping "what is alert-worthy" here, in one place, means the banner and a future push can never disagree.

What counts today:
    - messages flagged as deleted since the last time the person looked (the point of the whole application),
    - the archiver is not archiving although everything is set up (messages are being lost while this is true),
    - Telegram ended the session (only linking again helps).

On top of that the answer carries `notes`, one pointer per event the person can open (see NoteOut): a deletion or an edit (-> that message),
a finished backfill, the account's storage getting almost full or full and the administrator removing the account's saved files (-> Settings -> Files),
and for the admin another account's storage getting almost full or full (-> Admin) or an account blocked by the login throttle (-> Admin).

Privacy: the answer never carries a message's words or a sender.
Notes name the chat (the person's own data, for their own eyes) and, for an admin, an account's username.
A future push notification must NOT reuse the chat name: a push service is a third party.
Like /api/health it answers 200 for every state of the account ("not set up yet" is a state to display, not an error) and 401 only for a bad token.
"""

import time
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError

import control_db
import db
from api.dependencies import archive_target_for_user, get_control_db, get_current_user
from api.routes.telethon import _is_running
from api.schemas import AlertsOut, NoteOut
from config import settings
from db.read_queries import count_deleted_since, get_media_usage, list_backfill_finished, list_deleted_notes, list_edit_notes
from utils.media_catchup import read_marker
from utils.security import DecodedAccessToken
from utils.storage_usage import directory_bytes, storage_level
from utils.validation import DATE_PARAM_MAX_LENGTH
from utils.worker_paths import media_catchup_path, media_dir

router = APIRouter(tags=["alerts"])

# How many deletions and how many edits are listed individually; the rest are counted in `notes_omitted`.
# A bell with 200 rows is not a bell.
EVENTS_PER_KIND = 15

# The admin's "who is near their limit" needs a directory walk per account (api/routes/admin.py, storage_overview), too heavy for every poll of every open tab.
# A few minutes old is fine for a note whose threshold is 90 %.
# Process-wide on purpose: it describes the server, not a viewer.
ADMIN_DISK_CACHE_SECONDS = 300
_admin_disk_cache: dict[str, Any] = {"at": None, "rows": []}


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
    notes_since: str | None = Query(
        None,
        max_length=DATE_PARAM_MAX_LENGTH,
        description="ISO 8601. List events (deletions, edits, finished backfills, throttled logins) after this moment. Omit on a device's first run.",
    ),
    current: DecodedAccessToken = Depends(get_current_user),
    control_conn: Connection = Depends(get_control_db),
) -> AlertsOut:
    """See the module docstring and AlertsOut."""
    since = _parse_since(deleted_since) if deleted_since is not None else None
    notes_since_dt = _parse_since(notes_since) if notes_since is not None else None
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

    notes: list[NoteOut] = []
    omitted = 0
    if user is not None and archive_ref is not None:
        try:
            _, login = archive_target_for_user(user)
            with db.get_tenant_readonly_connection(archive_ref, login) as tenant_conn:
                notes, omitted = _archive_notes(tenant_conn, notes_since_dt, now, _limit_for(user))
        except (HTTPException, SQLAlchemyError):
            notes, omitted = [], 0  # Same rule as the count: unreadable means "no notes", the health strip explains why.
    if notes_since_dt is not None:
        # Written by the admin's wipe (api/routes/admin.py) into the audit log; the log is the only record, so a note can never claim a wipe that did not happen.
        for row in control_db.queries.list_media_files_wiped_since(control_conn, current["user_id"], notes_since_dt, EVENTS_PER_KIND):
            notes.append(NoteOut(id=f"wipe:{row['id']}", kind="files_wiped", at=row["at"]))
    if notes_since_dt is not None:
        marker = read_marker(media_catchup_path(current["user_id"]))
        if marker is not None and marker["finished_at"] > notes_since_dt:
            partial = marker["not_saved"] > 0
            notes.append(
                NoteOut(
                    id=f"media:{marker['finished_at'].isoformat()}",
                    kind="media_saved_partial" if partial else "media_saved_all",
                    at=marker["finished_at"],
                    count=marker["saved"],
                    not_saved_count=marker["not_saved"],
                )
            )
    if current["is_admin"]:
        notes += _admin_notes(control_conn, current["user_id"], notes_since_dt, now)
    notes.sort(key=lambda n: n.at, reverse=True)

    return AlertsOut(server_time=now, notes=notes, notes_omitted=omitted, deleted_count=count, deleted_latest_at=latest, archiver=archiver)


def _limit_for(user: dict[str, Any]) -> int:
    """This account's file limit: its own when the admin set one, else the server default (the same rule as Settings -> Files)."""
    return control_db.queries.effective_media_limit_bytes(user, settings.media_account_limit_bytes)


def _archive_notes(conn: Connection, since: datetime | None, now: datetime, limit_bytes: int) -> tuple[list[NoteOut], int]:
    """The person's own notes from their archive: events after `since` (none when `since` is None) and the storage state. Each part fails alone."""
    notes: list[NoteOut] = []
    omitted = 0

    def guarded(read):
        try:
            return read()
        except SQLAlchemyError:
            conn.rollback()  # A part the archive cannot answer (an old archive) must not poison the next query.
            return None

    if since is not None:
        deleted = guarded(lambda: list_deleted_notes(conn, since, EVENTS_PER_KIND))
        if deleted:
            rows, total = deleted
            omitted += max(0, total - len(rows))
            notes += [NoteOut(id=f"del:{r['message_id']}", kind="deleted", at=r["at"], chat_id=r["chat_id"], chat_name=r["chat_name"], message_id=r["message_id"]) for r in rows]
        edited = guarded(lambda: list_edit_notes(conn, since, EVENTS_PER_KIND))
        if edited:
            rows, total = edited
            omitted += max(0, total - len(rows))
            notes += [NoteOut(id=f"edit:{r['edit_id']}", kind="edited", at=r["at"], chat_id=r["chat_id"], chat_name=r["chat_name"], message_id=r["message_id"]) for r in rows]
        runs = guarded(lambda: list_backfill_finished(conn, since, EVENTS_PER_KIND)) or []
        notes += [
            NoteOut(id=f"bf:{r['run_id']}", kind="backfill_done" if r["status"] == "completed" else "backfill_failed", at=r["at"], count=r["messages_stored"])
            for r in runs
        ]

    usage = guarded(lambda: get_media_usage(conn))
    if usage:
        # "Full" is also true when the worker already refused files for lack of room, even if the byte count dipped under the limit again.
        level = storage_level(usage["stored_bytes"], limit_bytes)
        if usage["counts"].get("disk_full", 0) > 0:
            level = "full"
        if level:
            notes.append(NoteOut(id=f"disk:{level}", kind="disk_full" if level == "full" else "disk_almost_full", at=now))
    return notes, omitted


def _admin_disk_rows(control_conn: Connection) -> list[dict[str, Any]]:
    """Every account's file bytes against its limit, cached for ADMIN_DISK_CACHE_SECONDS (see the constant for why)."""
    stamp = _admin_disk_cache["at"]
    if stamp is not None and time.monotonic() - stamp < ADMIN_DISK_CACHE_SECONDS:
        return _admin_disk_cache["rows"]
    rows = [
        {"id": u["id"], "username": u["username"], "used": directory_bytes(media_dir(u["id"])), "limit": _limit_for(u)}
        for u in control_db.queries.list_users(control_conn)
    ]
    _admin_disk_cache["at"], _admin_disk_cache["rows"] = time.monotonic(), rows
    return rows


def _admin_notes(control_conn: Connection, admin_id: int, since: datetime | None, now: datetime) -> list[NoteOut]:
    """Notes only an admin gets: another account's storage nearing or at its limit, and (after `since`) accounts blocked by the login throttle.
    The admin's own storage is not repeated here: it is already an ordinary note."""
    notes: list[NoteOut] = []
    for row in _admin_disk_rows(control_conn):
        if row["id"] == admin_id:
            continue
        level = storage_level(row["used"], row["limit"])
        if level:
            notes.append(
                NoteOut(
                    id=f"adm-disk:{row['id']}:{level}",
                    kind="admin_disk_full" if level == "full" else "admin_disk_almost_full",
                    at=now,
                    user_id=row["id"],
                    username=row["username"],
                )
            )
    if since is not None:
        for row in control_db.queries.list_login_throttled_since(control_conn, since):
            # One note per account per hour: a person hammering the form for ten minutes is one event, a second bout the next day is another.
            bucket = row["at"].strftime("%Y%m%d%H")
            notes.append(
                NoteOut(id=f"adm-throttle:{row['user_id']}:{bucket}", kind="admin_login_throttled", at=row["at"], user_id=row["user_id"], username=row["username"], count=row["attempts"])
            )
    return notes