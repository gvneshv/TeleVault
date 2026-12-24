"""
Admin-only account management: list users, lock/unlock, delete, and create/list invites.

Everything here brings an existing scripts/manage_admin.py capability into the HTTP API/web UI (per the Decisions Log) EXCEPT the two things that stay CLI-only,
by design, forever:
  - `create` (bootstrapping the very first admin without an existing one to have invited them) -
    superseded for ordinary setup by the bootstrap-admin-token path in api/routes/auth.py's register(),
    but kept as a shell-access fallback (see that script's own module docstring).
  - `delete-admin` (the sole admin removing their OWN account) - deliberately never reachable through this router, or any other, no matter who's asking:
    see that subcommand's own docstring for why "an admin cannot delete themselves" has to be enforced by not building the door at all, not by a check inside one.
  - `set-archive` (manually pointing an account at an already-existing, already-migrated database) stays a rare,
    manual fallback for when automatic provisioning (db/provisioning.py, POST /archive/provision) isn't applicable -
    there's no reason an admin UI needs a button for what's meant to be an edge-case recovery tool.

Every route here is gated at the ROUTER level (api/server.py: `dependencies=[Depends(require_admin)]`),
not per-route - unlike telegram.py/archive.py (every route self-service, gated on get_current_user only) or chats.py/messages.py/etc.
(gated per-route via get_archive_connection, since each resolves a DIFFERENT per-caller archive).
Every single route in THIS router requires the same one thing (the caller is the admin),
so a blanket router-level dependency is the right shape here (unlike backfill.py/telethon.py, whose routes are per-account and gated individually).
"""

import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text as sql_text
from sqlalchemy.engine import Connection

import control_db
from api.dependencies import archive_target_for_user, get_control_db, get_current_user
from api.process_utils import running_process_reason
from api.schemas import (
    AdminActionOut,
    AdminInviteCreateIn,
    AdminInviteListItemOut,
    AdminInviteListOut,
    AdminInviteOut,
    AdminMediaLimitIn,
    AdminStorageOut,
    AdminStorageServerOut,
    AdminStorageUserOut,
    AdminUserDeleteOut,
    AdminUserListOut,
    AdminUserOut,
    AdminWipeFilesIn,
    AdminWipeFilesOut,
)
from config import settings
import db
from db.deprovisioning import drop_archive_database
from db.queries import media_removed_status_ready, wipe_stored_media
from utils.security import DecodedAccessToken
from utils.media_files import remove_media_files
from utils.storage_usage import directory_bytes, server_disk
from utils.worker_paths import backfill_status_path, heartbeat_path, media_dir

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", tags=["admin"])


def _to_admin_user_out(row: dict) -> AdminUserOut:
    """Shared mapping from a raw control_db.queries.list_users()/get_user_by_id() row to the public shape -
    see api/schemas/admin.py's AdminUserOut docstring for why this never forwards password_hash or a live Telegram credential value, only whether one is set."""
    return AdminUserOut(
        id=row["id"],
        username=row["username"],
        is_admin=row["is_admin"],
        is_locked=row["is_locked"],
        created_at=row["created_at"],
        last_login_at=row["last_login_at"],
        has_telegram_session=row["telegram_session_string"] is not None,
        telegram_session_ended=control_db.queries.telegram_session_ended(row),
        has_archive=row["archive_db_ref"] is not None,
    )


@router.get("/users", response_model=AdminUserListOut, summary="List every account")
def list_users(control_conn: Connection = Depends(get_control_db)) -> AdminUserListOut:
    rows = control_db.queries.list_users(control_conn)
    return AdminUserListOut(users=[_to_admin_user_out(row) for row in rows])


def _archive_database_bytes(control_conn: Connection, archive_ref: str | None) -> int | None:
    """Size of one account's archive database, or None (no archive, or it is gone).
    Asked of the server's catalogue (pg_database), not of the archive itself: nothing in it is opened, so no content can be read this way.
    Selecting FROM pg_database returns no row for a missing database instead of raising, which would abort the surrounding transaction."""
    if archive_ref is None:
        return None
    size = control_conn.execute(sql_text("SELECT pg_database_size(datname) FROM pg_database WHERE datname = :name"), {"name": archive_ref}).scalar()
    return None if size is None else int(size)


@router.get("/storage", response_model=AdminStorageOut, summary="Disk space: the server and every account")
def storage_overview(control_conn: Connection = Depends(get_control_db)) -> AdminStorageOut:
    """
    How much TeleVault takes, how full the disk is, and what each account takes against its limit,
    so the admin can see who nears the limit and whether the disk can carry a higher one.

    TeleVault's own total = every account's files + every archive database + the control database.
    It is deliberately not "the disk's used space": the server may host other things, and those must not be mistaken for the archive.
    The disk numbers are still returned (the room left is a fact about the disk, whoever filled it).

    Byte counts only (see utils/storage_usage.py for why no archive is opened).
    Biggest consumer first.
    Cost: one directory walk per account, fine at this project's scale (tens of accounts); a very large instance would cache it.
    """
    default_limit = settings.media_account_limit_bytes
    users = []
    archive_db_total = 0
    for row in control_db.queries.list_users(control_conn):
        files = directory_bytes(media_dir(row["id"]))
        limit = control_db.queries.effective_media_limit_bytes(row, default_limit)
        db_bytes = _archive_database_bytes(control_conn, row["archive_db_ref"])
        archive_db_total += db_bytes or 0
        users.append(
            AdminStorageUserOut(
                id=row["id"],
                username=row["username"],
                is_locked=row["is_locked"],
                is_admin=row["is_admin"],
                files_bytes=files,
                has_archive=row["archive_db_ref"] is not None,
                database_bytes=db_bytes,
                limit_bytes=limit,
                limit_is_custom=bool(row.get("media_limit_bytes")),
                files_percent=files * 100 // limit,
            )
        )
    users.sort(key=lambda u: (-u.files_bytes, u.username.lower()))
    control_size = control_conn.execute(sql_text("SELECT pg_database_size(current_database())")).scalar()
    server = AdminStorageServerOut(
        **server_disk(settings.data_dir),
        accounts_files_bytes=sum(u.files_bytes for u in users),
        databases_bytes=archive_db_total + int(control_size or 0),
        budget_bytes=settings.storage_budget_bytes or None,
    )
    return AdminStorageOut(server=server, default_limit_bytes=default_limit, users=users)


@router.put("/users/{user_id}/media-limit", response_model=AdminActionOut, summary="Set one account's limit for stored files")
def set_media_limit(
    user_id: int,
    body: AdminMediaLimitIn,
    current: DecodedAccessToken = Depends(get_current_user),
    control_conn: Connection = Depends(get_control_db),
) -> AdminActionOut:
    """
    Give the account its own limit for stored files (whole GB counted like MEDIA_ACCOUNT_LIMIT_GB), or `null` to put it back on the default.

    What it changes: the bar in the account's Settings -> Files at once, and what the downloader enforces the next time that account's archiver starts
    (the worker reads its limit once, at start-up).
    Files already stored are never removed, so lowering a limit below what is stored only stops further downloads.
    The change is written to the audit log with the new value.
    Answers 503 `control_database_not_migrated` until `alembic -c alembic_control.ini upgrade head` has added the column.
    """
    limit_bytes = None if body.limit_gb is None else body.limit_gb * 1024**3
    outcome = control_db.queries.set_media_limit(control_conn, user_id, limit_bytes, actor_id=current["user_id"])
    if outcome == "no_user":
        raise HTTPException(status_code=404, detail="No such user.")
    if outcome == "not_migrated":
        raise HTTPException(
            status_code=503,
            detail={"reason": "control_database_not_migrated", "message": "Run `alembic -c alembic_control.ini upgrade head` first."},
        )
    return AdminActionOut()


@router.post("/users/{user_id}/wipe-files", response_model=AdminWipeFilesOut, summary="Delete one account's saved files (not its messages)")
def wipe_user_files(
    user_id: int,
    body: AdminWipeFilesIn,
    current: DecodedAccessToken = Depends(get_current_user),
    control_conn: Connection = Depends(get_control_db),
) -> AdminWipeFilesOut:
    """
    Free disk space by deleting every file TeleVault saved for the target account: photos, videos, voice messages, audio and documents.
    The MESSAGES stay, with their words, edit history and deletion flags; each file's record stays too, now with the status 'removed',
    so the chat view says "removed by the administrator" instead of showing nothing.
    Nothing here reads a message or opens a file: the admin sees counts, never content.

    This is the admin acting on ANOTHER person's data, so the guards are deliberately heavy (privacy: it is their archive, the admin only owns the disk):
      - the body must repeat the target's username (the UI makes the admin type it; checked again here, 400 `confirmation_mismatch`);
      - the target must not be the caller (400; the owner clears their own files in Settings -> Files) and cannot be an admin;
      - 409 while the target's archiver or a backfill runs (the same reasons and wording as deleting an account): a running download would race the deletion;
      - 409 `archive_outdated` for an archive that has not been migrated to k8f2b6d0e359 yet, 409 `archive_unattached` for an account without an archive.
    Afterwards the account's owner gets a note in the bell ("the administrator removed your saved files", see api/routes/alerts.py) and the audit log gets one event.

    Irreversible, and for a message that was already DELETED in Telegram the file is gone for good: it cannot be downloaded again.
    Files of messages that still exist on Telegram are not re-queued either (see the 'removed' status in db/schema.py).
    'pending' downloads are left alone: they start again when the archiver does.

    Order of events: the archive transaction commits first, the files are deleted from the disk second, the audit event is written last.
    A crash after the commit leaves unreferenced files, which the archiver's start-up sweep removes.
    A failure to delete one file (permissions) is not an error: it is counted by remove_media_files(), `bytes_freed` is what really left the disk.
    """
    if user_id == current["user_id"]:
        raise HTTPException(status_code=400, detail="Use Settings -> Files to clear your own files.")

    target = control_db.queries.get_user_by_id(control_conn, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="No such user.")
    if target["is_admin"]:
        raise HTTPException(status_code=400, detail="An admin account's files cannot be wiped here.")
    if body.confirm_username != target["username"]:
        raise HTTPException(status_code=400, detail={"message": "The typed username does not match.", "reason": "confirmation_mismatch"})
    if target["archive_db_ref"] is None:
        raise HTTPException(status_code=409, detail={"message": "This account has no archive, so there are no saved files.", "reason": "archive_unattached"})

    reason = running_process_reason(heartbeat_path(user_id), backfill_status_path(user_id))
    if reason is not None:
        raise HTTPException(
            status_code=409,
            detail={"message": "Stop the userbot and any running backfill before removing an account's files.", "reason": reason},
        )

    archive_ref, login = archive_target_for_user(target)
    before = directory_bytes(media_dir(user_id))
    conn = db.get_tenant_connection(archive_ref, login)
    try:
        if not media_removed_status_ready(conn):
            raise HTTPException(
                status_code=409,
                detail={"message": "This archive has not been updated yet. Run `python scripts/migrate_archives.py` first.", "reason": "archive_outdated"},
            )
        wiped = wipe_stored_media(conn)
    finally:
        conn.close()

    remove_media_files(user_id, wiped["media_paths"])
    control_db.queries.record_media_files_wiped(control_conn, user_id, actor_id=current["user_id"])
    logger.info("Admin wiped saved files of user id=%s: %d record(s).", user_id, wiped["files"])
    return AdminWipeFilesOut(files_removed=wiped["files"], bytes_freed=max(0, before - directory_bytes(media_dir(user_id))))


@router.post("/users/{user_id}/lock", response_model=AdminActionOut, summary="Lock an account")
def lock_user(
    user_id: int,
    current: DecodedAccessToken = Depends(get_current_user),
    control_conn: Connection = Depends(get_control_db),
) -> AdminActionOut:
    """
    Lock the target account (control_db.queries.lock_user() - see its own docstring for exactly what this does and doesn't touch).
    Reversible only by POST /users/{user_id}/unlock below - there is no automatic expiry.

    Refuses (400) to lock the caller's own account: the sole admin locking themselves out has no unlock path
    (unlocking is itself an admin-only action - see unlock_user() below) other than a shell script bypassing the API entirely,
    which is exactly the kind of self-inflicted lockout this check exists to prevent, not to merely make awkward.
    Does NOT need an "is this an admin?" check beyond that - the single-admin model
    (control_db.schema.ix_users_single_admin) means the only OTHER account that could ever be an admin is the caller's own, already covered by the self-lock check above.
    """
    if user_id == current["user_id"]:
        raise HTTPException(status_code=400, detail="You cannot lock your own account.")
    if not control_db.queries.lock_user(control_conn, user_id, actor_id=current["user_id"]):
        raise HTTPException(status_code=404, detail="No such user.")
    return AdminActionOut()


@router.post("/users/{user_id}/unlock", response_model=AdminActionOut, summary="Unlock an account")
def unlock_user(
    user_id: int,
    current: DecodedAccessToken = Depends(get_current_user),
    control_conn: Connection = Depends(get_control_db),
) -> AdminActionOut:
    if not control_db.queries.unlock_user(control_conn, user_id, actor_id=current["user_id"]):
        raise HTTPException(status_code=404, detail="No such user.")
    return AdminActionOut()


@router.delete("/users/{user_id}", response_model=AdminUserDeleteOut, summary="Permanently delete an account")
def delete_user(
    user_id: int,
    current: DecodedAccessToken = Depends(get_current_user),
    control_conn: Connection = Depends(get_control_db),
) -> AdminUserDeleteOut:
    """
    Irreversibly delete the target account: the control_db row and everything with it (see control_db.queries.delete_user_completely()'s own docstring),
    then the account's archive database itself, if it had one.
    The frontend is responsible for making the person type/confirm something before ever reaching this endpoint -
    this route itself asks nothing and assumes the confirmation already happened, same posture control_db.queries.delete_user_completely() takes toward ITS callers.

    Refuses (400) to delete the caller's own account or any other admin's -
    see this module's own docstring for why self/admin deletion is scripts/manage_admin.py's delete-admin subcommand ONLY,
    never an HTTP endpoint, regardless of who's asking.
    Under the single-admin model this is really one check (there is no "other admin" to delete),
    but both conditions are checked explicitly rather than collapsed into one, so the 400 message is specific about which rule was hit.

    Refuses (409, reusing the SAME "already_running"/"backfill_running" reasons start_archiver()'s own guards use)
    while the TARGET account's live archiver or a backfill is running - see api.process_utils.running_process_reason().
    Checked AFTER the target lookup/is_admin check above, not before:
    there's no reason to make someone stop the archiver first only to then discover their target was never a valid one anyway.

    Looks the target up FIRST (before calling delete_user_completely(),
    which would 404 via a None return - see that function's own docstring) specifically so is_admin can be checked before attempting the delete,
    and so the username is available for the response even though the row won't exist anymore by the time this returns.
    """
    if user_id == current["user_id"]:
        raise HTTPException(status_code=400, detail="You cannot delete your own account here. See scripts/manage_admin.py's delete-admin subcommand.")

    target = control_db.queries.get_user_by_id(control_conn, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="No such user.")
    if target["is_admin"]:
        raise HTTPException(status_code=400, detail="Admin accounts cannot be deleted here. See scripts/manage_admin.py's delete-admin subcommand.")

    # The TARGET's own processes - another account's running archiver is no reason to refuse (see api.process_utils.running_process_reason()).
    reason = running_process_reason(heartbeat_path(user_id), backfill_status_path(user_id))
    if reason is not None:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Stop the userbot and any running backfill before deleting an account.",
                "reason": reason,
            },
        )

    try:
        archive_db_ref = control_db.queries.delete_user_completely(control_conn, user_id, actor_id=current["user_id"])
    except ValueError as exc:
        # Only ever raised for an account that created invites - impossible for a non-admin target given the is_admin check above,
        # but delete_user_completely() itself doesn't know that;
        # surfaced as a 409 ("conflict with existing state") rather than a 400, since it's about data that exists, not a bad request.
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    if archive_db_ref is not None:
        # Best-effort: the control_db side is already fully committed by this point
        # (see delete_user_completely()'s own docstring for why archive teardown deliberately happens second and separately) -
        # a failure here leaves an orphaned-but-harmless database behind, not an inconsistent account,
        # and is logged rather than turned into a 5xx for an operation the caller would otherwise have every reason to believe already succeeded.
        try:
            drop_archive_database(archive_db_ref, role=target.get("archive_db_user"))  # the role, read from the row fetched BEFORE it was deleted
        except Exception:
            logger.exception("Deleted user %r (id=%s) but failed to drop archive database %r - orphaned, needs manual cleanup.", target["username"], user_id, archive_db_ref)

    return AdminUserDeleteOut(username=target["username"])


@router.post("/invites", response_model=AdminInviteOut, summary="Create a single-use invite token")
def create_invite(
    body: AdminInviteCreateIn,
    current: DecodedAccessToken = Depends(get_current_user),
    control_conn: Connection = Depends(get_control_db),
) -> AdminInviteOut:
    """
    HTTP equivalent of scripts/manage_admin.py's create-invite subcommand, for the caller's own admin id -
    unlike that script (which takes --created-by / --id because it has no logged-in caller to infer one from),
    there's exactly one admin who could possibly be calling this, so there's nothing to ask for.
    """
    expires_at = datetime.now(timezone.utc) + timedelta(hours=body.expires_hours)
    token = control_db.queries.create_invite(control_conn, current["user_id"], expires_at)
    return AdminInviteOut(token=token, expires_at=expires_at)


@router.delete("/invites/{invite_id}", response_model=AdminActionOut, summary="Delete an unused invite")
def delete_invite(
    invite_id: int,
    current: DecodedAccessToken = Depends(get_current_user),
    control_conn: Connection = Depends(get_control_db),
) -> AdminActionOut:
    """
    Delete an invite that has not been redeemed (see control_db.queries.delete_unused_invite() for exactly why only unused ones, and why no "revive").
    Doubles as revocation for a still-valid token: the row is gone, so registration with it fails immediately.

    404 for an unknown id;
    409 for an already-used invite (conflicts with existing state - it is kept as registration history).
    """
    try:
        deleted = control_db.queries.delete_unused_invite(control_conn, invite_id, actor_id=current["user_id"])
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="No such invite.")
    return AdminActionOut()


@router.get("/invites", response_model=AdminInviteListOut, summary="List every invite ever created")
def list_invites(control_conn: Connection = Depends(get_control_db)) -> AdminInviteListOut:
    rows = control_db.queries.list_invites(control_conn)
    return AdminInviteListOut(
        invites=[
            AdminInviteListItemOut(
                id=row["id"],
                expires_at=row["expires_at"],
                used_at=row["used_at"],
                used_by_username=row["used_by_username"],
            )
            for row in rows
        ]
    )