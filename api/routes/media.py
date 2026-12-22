"""
Downloaded media, for the CALLING account only.

    POST /api/media/retry  - put files that were refused or failed back in the download queue
    GET  /api/media/dismissed - the dismissed files ("Show dismissed")
    POST /api/media/give-up - skip dismissed files for good
    POST /api/media/dismiss - stop counting refused/failed files as a problem (Settings -> Files, "Dismiss")
    POST /api/media/stop   - take the files that are waiting out of the queue (Settings -> Files, "Stop saving")
    GET  /api/media/history/{id}/file - the file an earlier version of an edited message carried
    GET  /api/media/policy - which file types are stored (Settings -> Files)
    PUT  /api/media/policy - change that
    GET  /api/media/usage  - what the stored files take and how many wait / were refused (Settings -> Files)
    GET  /api/media/file/{message_id} - the stored file of one message, for the chat view

Why it exists:
    A file is refused ('too_large', 'disk_full') or breaks ('failed') once, and nothing retries it by itself (media_downloader.py: refused and failed rows are terminal).
    After the owner raised MEDIA_MAX_FILE_MB or MEDIA_ACCOUNT_LIMIT_GB, or freed disk space, this is the way to give those files another chance.

What it does NOT do:
    It downloads nothing.
    The rows become 'pending' and the account's live archiver (main.py) works through them at its own gentle pace,
    so a file that is still over a limit is refused again without a request to Telegram (the declared size is kept).
    'unavailable' files are never requeued - Telegram no longer has them - and a stored file is never touched.
    Nothing is deleted or overwritten; the message text is not involved at all.

The file-type policy:
    One account-wide choice - photo, video, voice, audio, document and the message text, each on or off - applies to the live archiver and to every backfill alike.
    With Text off a message is still recorded (sender, time, chat, files) but without its words (messages.text_withheld); that only affects new messages.
    A type that is off is still RECORDED (the chat view says "Photo") but never downloaded;
    saving applies at once to files already waiting ('pending' <-> 'skipped', db.queries.save_media_policy).
    Files already stored are never deleted by switching a type off.
    Everything is on by default. 409 "archive_outdated" on an archive that has not been migrated (scripts/migrate_archives.py).

Serving a file:
    The chat view fetches it with the normal bearer token (an <img src> cannot send one) and shows it from a blob.
    The caller's OWN archive decides what exists (a message id of another account simply has no row: 404),
    the path must have the exact shape the downloader writes (utils.media_files.resolve_media_file), and the type is sniffed from the file's bytes.
    Only a short allow-list (common image, video, audio and PDF formats) is shown inline;
    anything else is sent as `application/octet-stream` with `Content-Disposition: attachment`, plus `nosniff` and a sandboxing CSP on every response,
    so a hostile file archived from a chat can never run in the app's origin.
    The sender's file name is kept (message_media.file_name, cleaned) and used as the download name;
    a file without one (photos, voice messages, files saved before the migration f3a9c1e7d482) is named `televault-<id>.<ext>`.
    Plain text (txt, md, csv, log) is additionally allowed inline, as `text/plain` only, after its bytes were checked (utils.media_files.sniff_media_type).

Writes go through api.dependencies.get_archive_write_connection, which resolves the CALLER's own archive: one account can never requeue another's files.
An archive without the message_media table (not migrated yet) simply has nothing to requeue and answers 0.
"""

from contextlib import contextmanager
from datetime import datetime
from typing import Iterator, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.engine import Connection
from sqlalchemy.exc import ProgrammingError

import control_db
import db
from db import read_queries
from api.dependencies import DecodedAccessToken, get_archive_connection, get_archive_write_connection, get_control_db, get_current_user
from api.schemas.message import SenderOut
from config import settings
from db.queries import RETRYABLE_MEDIA_STATUSES
from utils.validation import DISMISSED_LIST_LIMIT, GIVE_UP_MAX_IDS
from utils.media_files import clean_file_name, content_disposition, resolve_media_file, sniff_media_type

router = APIRouter(prefix="/media", tags=["media"])

RetryableStatus = Literal["too_large", "disk_full", "failed"]


class MediaRetryIn(BaseModel):
    # Which outcomes to retry; by default all of them. At most one entry per retryable status, so the list can never grow.
    statuses: list[RetryableStatus] = Field(default_factory=lambda: list(RETRYABLE_MEDIA_STATUSES), max_length=len(RETRYABLE_MEDIA_STATUSES))


class MediaRetryOut(BaseModel):
    requeued: int


@router.post("/retry", response_model=MediaRetryOut)
def retry_media(body: MediaRetryIn, conn: Connection = Depends(get_archive_write_connection)):
    """Requeue the account's refused/failed files (see the module docstring).
    Returns how many were put back."""
    return {"requeued": db.queries.requeue_media(conn, body.statuses)}


class MediaDismissOut(BaseModel):
    dismissed: int


@router.post("/dismiss", response_model=MediaDismissOut)
def dismiss_media(conn: Connection = Depends(get_archive_write_connection)):
    """
    Dismiss the files that could not be saved (db.queries.dismiss_media()): nothing is deleted - the chat view still says why such a file is missing -
    but Settings stops reporting them ("Try again" still queues them).
    409 "archive_outdated" on an archive that has not been migrated (scripts/migrate_archives.py).
    """
    try:
        return {"dismissed": db.queries.dismiss_media(conn)}
    except LookupError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Your archive database needs updating before files can be dismissed. Run `python scripts/migrate_archives.py` - see RUNBOOK.md.",
                "reason": "archive_outdated",
            },
        ) from exc


class DismissedItem(BaseModel):
    message_id: int
    chat_id: int
    chat_name: str | None = None
    chat_type: str | None = None
    # Who sent the message (None for a post without a sender); `resolved_name` is the name to show.
    sender: SenderOut | None = None
    kind: str
    status: str
    size_bytes: int | None = None
    media_name: str | None = None
    date: datetime
    given_up: bool


class DismissedOut(BaseModel):
    items: list[DismissedItem]
    total: int


@router.get("/dismissed", response_model=DismissedOut)
def list_dismissed(conn: Connection = Depends(get_archive_connection)):
    """The dismissed files ("Show dismissed" in Settings -> Files): at most DISMISSED_LIST_LIMIT, `total` says how many there are."""
    return read_queries.list_dismissed_media(conn, DISMISSED_LIST_LIMIT)


class GiveUpIn(BaseModel):
    # messages.id values from the list above; bounded so one request can never be huge.
    message_ids: list[int] = Field(max_length=GIVE_UP_MAX_IDS)


@router.post("/give-up", response_model=MediaDismissOut)
def give_up(body: GiveUpIn, conn: Connection = Depends(get_archive_write_connection)):
    """
    Skip dismissed files for good (db.queries.give_up_media()): "Try again" never queues them.
    The response's `dismissed` is how many were newly skipped.
    409 "archive_outdated" on an archive that has not been migrated.
    """
    try:
        return {"dismissed": db.queries.give_up_media(conn, body.message_ids)}
    except LookupError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Your archive database needs updating before files can be skipped for good. Run `python scripts/migrate_archives.py` - see RUNBOOK.md.",
                "reason": "archive_outdated",
            },
        ) from exc


class MediaStopOut(BaseModel):
    stopped: int


@router.post("/stop", response_model=MediaStopOut)
def stop_media(conn: Connection = Depends(get_archive_write_connection)):
    """
    Stop saving the files that are waiting right now (see db.queries.stop_pending_media()).
    The downloader inside the archiver keeps running but finds nothing to do; saving the file types again in Settings -> Files queues the files once more.
    """
    return {"stopped": db.queries.stop_pending_media(conn)}


class MediaPolicyIn(BaseModel):
    """Which file types to store, and whether to keep the message text.
    Exactly these six switches, so the body can never grow.
    `text` defaults to on so a client that only knows the five file switches keeps working."""

    photo: bool
    video: bool
    voice: bool
    audio: bool
    document: bool
    text: bool = True


class MediaPolicyOut(MediaPolicyIn):
    # Only set by PUT: how many WAITING files the change affected (turned to 'skipped' / put back in the queue). 0 on GET.
    skipped: int = 0
    queued: int = 0


@contextmanager
def _needs_policy_table() -> Iterator[None]:
    """Turn "the table does not exist" (an archive not migrated yet) into a 409 the page can explain, like the retention card does."""
    try:
        yield
    except LookupError as exc:
        # The Text switch needs migration i6d0f4b8c137 (db.queries.save_media_policy()).
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Your archive database needs updating before the Text switch can be turned off. Run `python scripts/migrate_archives.py` - see RUNBOOK.md.",
                "reason": "archive_outdated",
            },
        ) from exc
    except ProgrammingError as exc:
        if not db.is_undefined_table_error(exc):
            raise
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Your archive database needs updating before file types can be chosen. Run `python scripts/migrate_archives.py` - see RUNBOOK.md.",
                "reason": "archive_outdated",
            },
        ) from exc


@router.get("/policy", response_model=MediaPolicyOut)
def get_media_policy(conn: Connection = Depends(get_archive_connection)):
    """Which file types are stored right now (all of them until the owner changes it)."""
    with _needs_policy_table():
        policy = db.queries.get_media_policy(conn)
        conn.rollback()
    return policy


@router.put("/policy", response_model=MediaPolicyOut)
def put_media_policy(body: MediaPolicyIn, conn: Connection = Depends(get_archive_write_connection)):
    """
    Save the choice.
    Takes effect for new files at once;
    the files already waiting are re-sorted in the same transaction (see the module docstring), and the counts say how many that was.
    """
    enabled = [kind for kind, on in body.model_dump(exclude={"text"}).items() if on]
    with _needs_policy_table():
        changed = db.queries.save_media_policy(conn, enabled, text=body.text)
    return {**body.model_dump(), **changed}


class MediaUsageOut(BaseModel):
    stored_files: int
    stored_bytes: int
    # The per-account ceiling (MEDIA_ACCOUNT_LIMIT_GB) and the per-file one (MEDIA_MAX_FILE_MB), so the page can draw the bar and explain "too large".
    limit_bytes: int
    max_file_bytes: int
    # Every status, zero when none: pending, stored, too_large, disk_full, unavailable, failed, skipped, removed.
    counts: dict[str, int]
    # Refused/failed files the owner dismissed: not in `counts`, so the page does not report them as a problem.
    # "Try again" still queues them.
    dismissed: int = 0
    # Dismissed files the owner skipped for good: "Try again" never queues them.
    given_up: int = 0


@router.get("/usage", response_model=MediaUsageOut)
def get_media_usage(
    conn: Connection = Depends(get_archive_connection),
    current: DecodedAccessToken = Depends(get_current_user),
    control_conn: Connection = Depends(get_control_db),
):
    """What the account's downloaded files take, against the limits, and how many files wait or were refused.
    The limit is the account's own when the admin set one (Admin -> Storage), else the server default."""
    user = control_db.queries.get_user_by_id(control_conn, current["user_id"]) or {}
    return {
        **read_queries.get_media_usage(conn),
        "limit_bytes": control_db.queries.effective_media_limit_bytes(user, settings.media_account_limit_bytes),
        "max_file_bytes": settings.media_max_file_bytes,
    }


@router.get("/file/{message_id}")
def get_media_file(
    message_id: int,
    conn: Connection = Depends(get_archive_connection),
    current: DecodedAccessToken = Depends(get_current_user),
):
    """The stored file of one message (see the module docstring for how it is served).
    404 `media_not_stored` for every case with nothing to send."""
    if not 0 < message_id < 2**63:
        raise HTTPException(status_code=422, detail={"message": "Invalid message id.", "reason": "invalid_id"})
    return _serve_record(read_queries.get_media_file_record(conn, message_id), current["user_id"], f"televault-{message_id}")


@router.get("/history/{history_id}/file")
def get_media_history_file(
    history_id: int,
    conn: Connection = Depends(get_archive_connection),
    current: DecodedAccessToken = Depends(get_current_user),
):
    """The file an EARLIER version of an edited message carried (kept in message_media_history), served exactly like the current one.
    404 `media_not_stored` when there is nothing to send."""
    if not 0 < history_id < 2**63:
        raise HTTPException(status_code=422, detail={"message": "Invalid id.", "reason": "invalid_id"})
    return _serve_record(read_queries.get_media_history_record(conn, history_id), current["user_id"], f"televault-edit-{history_id}")


def _serve_record(record: dict | None, user_id: int, fallback_name: str):
    """Send the stored file a media row (current or history) describes, or answer 404 `media_not_stored`; the safety rules are in the module docstring."""
    path = resolve_media_file(user_id, record["file_path"]) if record and record["status"] == "stored" else None
    if record is None or path is None:
        raise HTTPException(status_code=404, detail={"message": "This message has no stored file.", "reason": "media_not_stored"})
    # The name is cleaned again here: it is stored cleaned, but the header must stay safe even if a row was written some other way.
    name = clean_file_name(record["file_name"])
    content_type, extension, inline = sniff_media_type(path, record["kind"], mime_type=record["mime_type"], file_name=name)
    disposition = "inline" if inline else "attachment"
    name = name or f"{fallback_name}.{extension}"
    return FileResponse(
        path,
        media_type=content_type,
        headers={
            "Content-Disposition": content_disposition(disposition, name),
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cache-Control": "private, max-age=3600",
        },
    )
