"""
Read-only query layer used exclusively by the API server.

All functions accept an SQLAlchemy Connection opened read-only
(see db/connection.py's get_readonly_connection()) and return plain dicts or lists of dicts - no ORM, no Pydantic here.
Pydantic validation happens in the route layer so this module stays dependency-free and easily testable.

Pagination convention throughout:
    page     : 1-based page number
    per_page : rows per page (capped at 200 in the API layer)
    Returns  : {"items": [...], "total": int}
    The caller assembles the full PaginatedResponse envelope.

All datetimes are TIMESTAMPTZ;
returned as Python datetime objects
(psycopg converts natively - unlike the SQLite version, there's no ISO-string step here, since there was never a string to begin with).
"""

import re
from collections.abc import Sequence
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import bindparam, text as sql_text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import ProgrammingError

from db.connection import is_undefined_table_error
from db.queries import (
    MEDIA_KINDS,
    _message_media_ready,
    edit_tracking_ready,
    media_has_dismissed,
    media_has_file_name,
    media_has_given_up,
    chats_have_read_outbox,
    chats_have_pinning,
    chats_have_read_state,
    chats_have_unread_dismissal,
    retention_cutoff,
)
from utils.validation import SENDER_HISTORY_MAX_ENTRIES, UNREAD_COUNT_CAP

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _like_pattern(q: str) -> str:
    """
    Build a safe ILIKE pattern treating the whole input as a literal substring,
    not as LIKE wildcard syntax - % and _ are wildcards to LIKE/ILIKE,
    so an unescaped user search containing either would silently match more (or differently) than the literal text the person typed.

    Replaces db/read_queries.py's old _fts5_phrase_query(),
    which existed for the same reason under FTS5's MATCH syntax
    (different special characters, same underlying goal: treat user input as a literal phrase).

    Backslash is Postgres's default LIKE/ILIKE escape character, so escaping backslash, %, and _ here
    (in that order, to avoid double-escaping the backslashes just inserted) is sufficient - no explicit ESCAPE clause is needed in the query itself.
    """
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _rows_to_dicts(cursor) -> list[dict[str, Any]]:
    """Convert all cursor rows to plain dicts keyed by column name."""
    return [dict(r) for r in cursor.mappings().all()]


def _shape_message_row(row: dict[str, Any], has_chat_columns: bool) -> dict[str, Any]:
    """
    Reshape a flat SQL row into the nested structure MessageOut/MessageDetail actually expect: {"chat": {...} | None, "sender": {...} | None, ...}.

    BUG THIS FIXES: without this step, a flat row (e.g. with a top-level "sender_id" and "chat_name" key, as produced by dict(zip(cols, row)))
    has no key literally named "chat" or "sender" at all.
    FastAPI/Pydantic validates the dict against MessageOut, finds neither key,
    and silently falls back to each field's declared default of None - for every row, always, regardless of the SQL join actually having the data.
    This was invisible in testing because Optional[None] doesn't raise a validation error; it just quietly renders as "-" in the frontend.
    Confirmed via testing that this affected 100% of rows in the Messages and Deleted views, not an occasional edge case.

    Args:
        row              : flat dict with message columns, sender_* columns, and chat_name/chat_type if has_chat_columns.
        has_chat_columns : whether this row's SELECT joined the chats table.
                           False for get_chat_messages() (chat is intentionally omitted there - see its docstring), True for get_messages() and get_message_detail().
    """
    sender = None
    if row["sender_id"] is not None:
        sender = {
            "sender_id": row["sender_id"],
            "username": row["sender_username"],
            "first_name": row["sender_first_name"],
            "last_name": row["sender_last_name"],
            # Not stored yet - Phase 3 feature, see SenderOut's docstring.
            "display_name": None,
        }

    chat = None
    if has_chat_columns:
        chat = {
            "chat_id": row["chat_id"],
            "name": row.get("chat_name"),
            "chat_type": row.get("chat_type"),
        }

    return {
        "id": row["id"],
        "tg_message_id": row["tg_message_id"],
        "chat": chat,
        "sender": sender,
        "text": row["text"],
        # The message had words that were not saved because the Text switch was off (Settings -> Files); False when it never had any.
        "text_withheld": bool(row.get("text_withheld")),
        "date": row["date"],
        "archived_at": row["archived_at"],
        "is_edited": row["is_edited"],
        "edited_at": row["edited_at"],
        "is_deleted": row["is_deleted"],
        "deleted_at": row["deleted_at"],
        "edit_count": row["edit_count"],
        # Which kind of file the message carries (None for plain text).
        # A media-only message has text None and this set.
        "media_kind": row.get("media_kind"),
        # The file's download state and size, so the chat view can say "waiting", "too large", ... or load it (GET /api/media/file/{id}).
        "media_status": row.get("media_status"),
        "media_size": row.get("media_size"),
        # The sender's file name for a document (None for photos, voice messages and files saved before names were kept).
        "media_name": row.get("media_name"),
    }


def _paginate(
    query: str, params: dict, conn: Connection, page: int, per_page: int
) -> dict[str, Any]:
    """
    Run a SELECT query with LIMIT/OFFSET pagination.

    Wraps the caller's query in a COUNT subquery to get the total without a second round-trip, then fetches the page.

    Args:
        query    : SQL without LIMIT/OFFSET - must be a SELECT.
        params   : Named parameters matching the query's :placeholders.
        conn     : Open read-only connection.
        page     : 1-based page number.
        per_page : Rows per page.

    Returns:
        {"items": list[dict], "total": int}

    Note the "AS count_sub" alias below - unlike SQLite, Postgres requires every subquery in a FROM clause to be aliased.
    """
    count_sql = f"SELECT COUNT(*) FROM ({query}) AS count_sub"
    # COUNT(*) always yields exactly one row, so `or 0` never changes a real result - it only narrows scalar()'s `Any | None`.
    total = int(conn.execute(sql_text(count_sql), params).scalar() or 0)

    offset = (page - 1) * per_page
    paged_sql = f"{query} LIMIT :_limit OFFSET :_offset"
    cursor = conn.execute(
        sql_text(paged_sql), {**params, "_limit": per_page, "_offset": offset}
    )
    items = _rows_to_dicts(cursor)

    return {"items": items, "total": total}


def _is_whole_word_match(text: str, word: str) -> bool:
    """
    Check if `word` appears in `text` as a standalone word, not merely as a substring.
    Uses lookaround instead of \\b so Unicode word boundaries (Cyrillic included) are handled correctly.
    """
    pattern = r"(?<!\w)" + re.escape(word) + r"(?!\w)"
    return re.search(pattern, text, re.IGNORECASE) is not None


def _paginate_filtered(
    query: str, params: dict, conn: Connection, page: int, per_page: int, predicate
) -> dict[str, Any]:
    """
    Like _paginate(), but for filters that can't be expressed in SQL (whole-word matching over pg_trgm's substring results).
    Fetches every matching row - no LIMIT/OFFSET at the SQL level - applies `predicate` to each row, then paginates the filtered list in Python.
    Only used for whole-word search.
    """
    cursor = conn.execute(sql_text(query), params)
    all_rows = _rows_to_dicts(cursor)
    filtered = [r for r in all_rows if predicate(r)]
    offset = (page - 1) * per_page
    return {"items": filtered[offset : offset + per_page], "total": len(filtered)}


# ---------------------------------------------------------------------------
# Chats
# ---------------------------------------------------------------------------


def _read_state_column(conn: Connection, alias: str = "") -> str:
    """
    The SQL expression for a chat's EFFECTIVE read position: how far the chat counts as read, for the bar and the badge alike.
    That is the larger of Telegram's own position (chats.read_inbox_max_id) and the owner's local "Dismiss" (chats.unread_dismissed_id).
    Each column came with its own migration (c5e9a1d3f742, e4a8c2b6d913), so on an archive that lacks one the expression degrades:
    only the read position, or a typed NULL, so the chat list keeps working until `python scripts/migrate_archives.py` has been run.
    GREATEST() ignores a NULL argument, so a dismissal alone (no position reported yet) still counts, and two NULLs stay NULL ("unknown").
    `alias` is the table alias to qualify the columns with, "" for none.
    Fixed strings only - no user input.
    """
    if not chats_have_read_state(conn):
        return "CAST(NULL AS BIGINT)"
    prefix = f"{alias}." if alias else ""
    if chats_have_unread_dismissal(conn):
        return f"GREATEST({prefix}read_inbox_max_id, {prefix}unread_dismissed_id)"
    return f"{prefix}read_inbox_max_id"


def _pinned_column(conn: Connection, alias: str = "") -> str:
    """
    The SQL expression for "is this chat pinned" (chats.pinned_at, migration l9a4d6f2b571): a plain boolean, FALSE on an archive that has not been migrated.
    `alias` is the table alias to qualify the column with, "" for none.
    Fixed strings only - no user input.
    """
    if not chats_have_pinning(conn):
        return "FALSE"
    prefix = f"{alias}." if alias else ""
    return f"({prefix}pinned_at IS NOT NULL)"


def _pinned_first(conn: Connection, alias: str = "") -> str:
    """
    The ORDER BY term that puts pinned chats first ("" on an archive that has not been migrated, so nothing changes there).
    Ends with a comma and a space so it can be placed in front of the real ordering.
    """
    return f"{_pinned_column(conn, alias)} DESC, " if chats_have_pinning(conn) else ""


def _read_outbox_column(conn: Connection) -> str:
    """
    The SQL expression for how far the other person has read the owner's messages (chats.read_outbox_max_id), PRIVATE chats only:
    NULL for any other chat even if a number were somehow stored, and a typed NULL on an archive that predates the column (migration f1c6d8a39b27).
    The third guard of three (see handlers/on_outbox_read.py): groups never reach the page. Fixed strings only - no user input.
    """
    if not chats_have_read_outbox(conn):
        return "CAST(NULL AS BIGINT)"
    return "CASE WHEN chat_type = 'private' THEN read_outbox_max_id END"


def _attach_unread_counts(conn: Connection, chats: list[dict[str, Any]]) -> None:
    """
    Add `unread_count` to every chat dict in place: how many messages of the chat the owner has not read in Telegram, capped at UNREAD_COUNT_CAP.

    Counted from the ARCHIVE, not asked of Telegram, so it is what TeleVault can show: messages that were ignored (ignore rules),
    arrived while the chat was blocked, or predate the archive are not in it, and it can be lower than the number in the Telegram app.
    Same definition as the "Unread messages" bar in the chat view:
    archived messages with a Telegram id above the chat's effective read position (see _read_state_column) that the owner did not write themselves.
    A message that was deleted since still counts (the bar is drawn before it too) - for an archive of deleted messages, a missed one is the point.

    `unread_count` is None, never 0, when it cannot be told: the read position is unknown (not reported yet, or an archive that has not been migrated)
    or the owner's own Telegram id is unknown (their own messages could not be left out, so the number would be wrong).

    Done AFTER pagination, for the rows of the page only, and in one statement: _paginate() runs its query twice (a COUNT over all rows, then the page),
    and a subquery per chat inside it would be evaluated for every chat of the archive on every request.
    """
    for chat in chats:
        chat["unread_count"] = None
    owner_id = get_archive_owner(conn)
    candidates = [c["chat_id"] for c in chats if c.get("read_inbox_max_id") is not None]
    position = _read_state_column(conn, "c")
    if owner_id is None or not candidates:
        return
    rows = conn.execute(
        sql_text(
            f"""
            SELECT c.chat_id,
                   (SELECT COUNT(*) FROM (
                        SELECT 1 FROM messages m
                        WHERE m.chat_id = c.chat_id
                          AND m.tg_message_id > {position}
                          AND m.sender_id IS DISTINCT FROM :owner_id
                        LIMIT :cap
                    ) AS unread) AS unread_count
            FROM chats c
            WHERE c.chat_id IN :chat_ids AND {position} IS NOT NULL
            """
        ).bindparams(bindparam("chat_ids", expanding=True)),
        {"owner_id": owner_id, "cap": UNREAD_COUNT_CAP, "chat_ids": candidates},
    ).all()
    counts = {int(r[0]): int(r[1]) for r in rows}
    for chat in chats:
        chat["unread_count"] = counts.get(chat["chat_id"])


def get_chats(
    conn: Connection,
    page: int = 1,
    per_page: int = 50,
    order: str = "desc",
) -> dict[str, Any]:
    """
    Return all known chats sorted by most recent activity (i.e. the same ordering as the Telegram sidebar) by default.

    message_count/deleted_count/last_message_at/last_message_preview are denormalized columns on chats itself
    (see the chats-counter triggers in the Alembic baseline migration),
    kept in sync by triggers on the messages table - this used to be a LEFT JOIN + GROUP BY across every message on every request,
    which got slow as the archive grew since it always scanned the whole messages table regardless of which page was requested.
    Now it's a plain, constant-cost read over the (small) chats table.

    order: "desc" (most recently active first, default) or "asc" (least recently active / longest untouched first).
    Chats with no messages yet (last_message_at IS NULL) always sort last regardless of direction - there's no "recency" to invert for them,
    and surfacing empty chats first on an asc sort would be more confusing than helpful. (NULLS LAST works identically in Postgres and SQLite here.)

    Columns returned:
        chat_id, name, username, chat_type, first_seen, message_count, deleted_count, edited_count, last_message_at, last_message_preview,
        read_inbox_max_id (how far the chat counts as read: Telegram's own position or the owner's local "Dismiss", whichever is further;
        null when unknown or on an archive that has not been migrated),
        read_outbox_max_id (how far the other person has read the owner's messages; private chats only, null otherwise or when unknown),
        unread_count (see _attach_unread_counts; null when it cannot be told)
    """
    direction = "ASC" if order == "asc" else "DESC"
    sql = f"""
        SELECT
            chat_id, name, username, chat_type, first_seen,
            message_count, deleted_count, edited_count, last_message_at, last_message_preview,
            {_read_state_column(conn)} AS read_inbox_max_id,
            {_read_outbox_column(conn)} AS read_outbox_max_id,
            {_pinned_column(conn)} AS pinned
        FROM chats
        ORDER BY {_pinned_first(conn)}last_message_at {direction} NULLS LAST
    """
    result = _paginate(sql, {}, conn, page, per_page)
    _attach_unread_counts(conn, result["items"])
    return result


def get_chat_options(conn: Connection) -> list[dict[str, Any]]:
    """
    Return every chat's {chat_id, name, chat_type}, unpaginated - for populating the chat-filter dropdown on the Messages/Deleted views,
    not for the main chat list (which stays paginated via get_chats()).

    Named chats sort alphabetically (case-insensitive) first;
    chats with no name yet (name IS NULL - possible right after first contact, before Telegram's own metadata arrives)
    sort last, ordered by chat_id, rather than clumping at the top of an alphabetical sort.
    """
    sql = """
        SELECT chat_id, name, chat_type
        FROM chats
        ORDER BY (name IS NULL) ASC, LOWER(name) ASC, chat_id ASC
    """
    return _rows_to_dicts(conn.execute(sql_text(sql)))


def get_blocked_chats(conn: Connection) -> list[dict[str, Any]]:
    """
    Return every chat on the ingest blocklist as {chat_id, name, blocked_at}, newest block first.

    Unpaginated: the API caps the list's size (utils/validation.py's INGEST_BLOCKLIST_MAX_COUNT), so it is bounded by construction.
    Reads the rule's own copy of the name, not `chats.name`, so an entry still has a label after its chat's row is gone.
    Raises ProgrammingError (undefined table) on an archive that predates the blocklist migration - api/routes/ingest.py turns that into a clear 409.
    """
    sql = """
        SELECT chat_id, name, blocked_at
        FROM ingest_blocked_chats
        ORDER BY blocked_at DESC, chat_id ASC
    """
    return _rows_to_dicts(conn.execute(sql_text(sql)))


def get_ignore_rules(conn: Connection) -> list[dict[str, Any]]:
    """
    Every message ignore rule as {id, pattern, all_chats, created_at, chats: [{chat_id, name}]}, newest first.

    Unpaginated: the API caps the number of rules and the chats per rule (utils/validation.py's IGNORE_RULE_MAX_COUNT / IGNORE_RULE_MAX_CHATS),
    so it is bounded by construction.
    Chat names are the rule's own copy (not `chats.name`), so they survive the chat's data being deleted.
    Raises ProgrammingError (undefined table) on an archive that predates the migration - api/routes/ingest.py turns that into a clear 409.
    """
    rules = _rows_to_dicts(
        conn.execute(sql_text("SELECT id, pattern, all_chats, created_at FROM ingest_ignore_rules ORDER BY created_at DESC, id DESC"))
    )
    by_rule: dict[int, list[dict[str, Any]]] = {r["id"]: [] for r in rules}
    for row in conn.execute(sql_text("SELECT rule_id, chat_id, name FROM ingest_ignore_rule_chats ORDER BY name NULLS LAST, chat_id")):
        by_rule.setdefault(row[0], []).append({"chat_id": row[1], "name": row[2]})
    for rule in rules:
        rule["chats"] = by_rule[rule["id"]]
    return rules


def sender_exists(conn: Connection, sender_id: int) -> bool:
    """True if the archive has a `senders` row for this id (the only senders that can be given a label)."""
    return conn.execute(sql_text("SELECT 1 FROM senders WHERE sender_id = :sender_id"), {"sender_id": sender_id}).first() is not None


def get_sender_display_names(conn: Connection) -> list[dict[str, Any]]:
    """
    Every display-name override as {sender_id, display_name}, ordered by sender id for a stable response.

    Unpaginated: the API caps the number of overrides (utils/validation.py's DISPLAY_NAME_MAX_COUNT), so the list is bounded by construction.
    An archive that predates the migration has no overrides by definition, so it answers [] instead of failing -
    the web UI loads this list on every chat-view start, and an old archive must keep working until `python scripts/migrate_archives.py` is run.
    Any OTHER database error propagates.
    """
    try:
        return _rows_to_dicts(conn.execute(sql_text("SELECT sender_id, display_name FROM sender_display_names ORDER BY sender_id")))
    except ProgrammingError as exc:
        # A failed statement aborts the Postgres transaction - release it before the connection goes back to the pool.
        conn.rollback()
        if not is_undefined_table_error(exc):
            raise
        return []


def get_sender_detail(conn: Connection, sender_id: int) -> dict[str, Any] | None:
    """
    One sender with their label and name history, or None if the archive has never seen this id.

    Returns {sender_id, username, first_name, last_name, first_seen, display_name, display_name_updated_at, history}.
    The plain name fields are the identity stored when the sender was first seen (the `senders` row, which is never rewritten).
    `history` is every identity TeleVault has seen, NEWEST first and including that first one as its last entry, so the first row is the latest known name.
    It holds at most SENDER_HISTORY_MAX_ENTRIES rows; for a sender beyond that, the oldest entries (including the first-seen one) are cut.

    On an archive that predates the migration the label is None and `history` has just the first-seen identity, rather than an error:
    this is a read, and the dialog that shows it must still open.
    """
    sender = conn.execute(
        sql_text("SELECT sender_id, username, first_name, last_name, first_seen FROM senders WHERE sender_id = :sender_id"),
        {"sender_id": sender_id},
    ).mappings().first()
    if sender is None:
        return None
    detail: dict[str, Any] = dict(sender)
    detail["display_name"] = None
    detail["display_name_updated_at"] = None
    first = {k: sender[k] for k in ("username", "first_name", "last_name")} | {"seen_at": sender["first_seen"]}
    detail["history"] = [first]

    params = {"sender_id": sender_id, "limit": SENDER_HISTORY_MAX_ENTRIES}
    try:
        label = conn.execute(
            sql_text("SELECT display_name, updated_at FROM sender_display_names WHERE sender_id = :sender_id"), params
        ).first()
        # The first-seen row is appended in SQL (not in Python) so the LIMIT applies to the whole timeline, newest first, in one ordering.
        history = _rows_to_dicts(
            conn.execute(
                sql_text(
                    """
                    SELECT username, first_name, last_name, seen_at FROM (
                        SELECT username, first_name, last_name, seen_at, 1 AS prio, id AS ord
                          FROM sender_name_history WHERE sender_id = :sender_id
                        UNION ALL
                        SELECT username, first_name, last_name, first_seen AS seen_at, 0 AS prio, 0 AS ord
                          FROM senders WHERE sender_id = :sender_id
                    ) AS timeline
                    ORDER BY prio DESC, ord DESC
                    LIMIT :limit
                    """
                ),
                params,
            )
        )
    except ProgrammingError as exc:
        conn.rollback()
        if not is_undefined_table_error(exc):
            raise
        return detail
    if label is not None:
        detail["display_name"], detail["display_name_updated_at"] = label
    detail["history"] = history
    return detail


def get_archive_owner(conn: Connection) -> int | None:
    """
    The Telegram user id of the account this archive belongs to, or None when it is not known (yet).

    "Not known" covers two cases the UI treats the same way - draw everything on the left, as before:
    the archiver has not recorded it yet (never started since the update), or the archive predates the migration and has no table.
    The second is expected on an old archive, so it is answered with None instead of an error; any OTHER database error propagates.
    """
    try:
        row = conn.execute(sql_text("SELECT owner_id FROM archive_owner WHERE singleton")).first()
    except ProgrammingError as exc:
        # A failed statement aborts the Postgres transaction - release it before the connection goes back to the pool.
        conn.rollback()
        if not is_undefined_table_error(exc):
            raise
        return None
    return None if row is None else int(row[0])


def get_retention_policy(conn: Connection) -> dict[str, Any] | None:
    """
    The owner's retention policy and the outcome of its last run, or None when nothing is saved yet (= off).

    Raises ProgrammingError (undefined table) on an archive that predates the migration; the route turns that into 409 `archive_outdated`.
    """
    row = conn.execute(
        sql_text(
            "SELECT enabled, months, keep_deleted, confirmed_messages, updated_at, last_run_at, last_run_status, last_run_deleted "
            "FROM retention_policy WHERE singleton"
        )
    ).mappings().first()
    return None if row is None else dict(row)


def count_retention_candidates(conn: Connection, months: int, keep_deleted: bool) -> dict[str, Any]:
    """
    What the policy would delete RIGHT NOW with these settings: how many messages, and the date of the oldest and newest of them.
    The preview behind the confirmation (POST /api/archive/retention/preview): counts and dates only, never any content.

    `total` (the whole archive) is returned too, because the job's per-run limit is a share of it.
    """
    cutoff = retention_cutoff(conn, months)
    deleted_filter = "AND NOT is_deleted" if keep_deleted else ""
    row = conn.execute(
        sql_text(f"SELECT COUNT(*), MIN(date), MAX(date) FROM messages WHERE date < :cutoff {deleted_filter}"),
        {"cutoff": cutoff},
    ).one()
    total = int(conn.execute(sql_text("SELECT COUNT(*) FROM messages")).scalar() or 0)
    return {"cutoff": cutoff, "count": int(row[0]), "oldest": row[1], "newest": row[2], "total": total}


def _attach_media_counts(conn: Connection, chat: dict[str, Any]) -> None:
    """
    Add `media_count` (every file record of the chat) and `media_unsaved_count` (those still 'pending': waiting for the archiver) to ONE chat record.

    Computed here, not kept as denormalized columns like message_count: only the open chat's header needs them,
    and a counter column would have to follow every status change the downloader, the backfill, the policy switch and the admin's wipe make.
    One indexed join for one chat; the chat LIST never calls this, so it stays a constant-cost read.
    Both are None on an archive that has no message_media table yet.
    Only 'pending' counts as unsaved: a refused, failed, skipped or removed file would not be saved by running the archiver.
    """
    chat["media_count"] = None
    chat["media_unsaved_count"] = None
    if not _message_media_ready(conn):
        conn.rollback()
        return
    row = conn.execute(
        sql_text(
            "SELECT COUNT(*) AS total, COUNT(*) FILTER (WHERE mm.status = 'pending') AS waiting "
            "FROM message_media mm JOIN messages m ON m.id = mm.message_id WHERE m.chat_id = :chat_id"
        ),
        {"chat_id": chat["chat_id"]},
    ).one()
    conn.rollback()  # a read-only transaction: do not leave it open
    chat["media_count"] = int(row[0])
    chat["media_unsaved_count"] = int(row[1])


def get_chat(conn: Connection, chat_id: int) -> dict[str, Any] | None:
    """
    Return a single chat record with aggregate counts.
    Returns None if the chat_id is not in the database.

    See get_chats()'s docstring - counts are denormalized columns, not computed here (except unread_count, see _attach_unread_counts).
    """
    sql = f"""
        SELECT
            chat_id, name, username, chat_type, first_seen,
            message_count, deleted_count, edited_count, last_message_at, last_message_preview,
            {_read_state_column(conn)} AS read_inbox_max_id,
            {_read_outbox_column(conn)} AS read_outbox_max_id,
            {_pinned_column(conn)} AS pinned
        FROM chats
        WHERE chat_id = :chat_id
    """
    row = conn.execute(sql_text(sql), {"chat_id": chat_id}).mappings().first()
    if row is None:
        return None
    chat = dict(row)
    _attach_unread_counts(conn, [chat])
    _attach_media_counts(conn, chat)
    return chat


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------


def _media_kind_column(conn: Connection) -> str:
    """
    The SQL expression for a message's media kind (photo, video, voice, audio, document), or NULL when it has none.
    A correlated lookup on message_media.message_id (unique, so index-served; a page is at most 200 rows).
    On an archive that predates message_media (migration c8a4e1f7b265) a typed NULL,
    so the message lists keep working until `python scripts/migrate_archives.py` has been run.
    Fixed strings only - no user input.
    """
    if not _message_media_ready(conn):
        return "CAST(NULL AS TEXT)"
    return "(SELECT mm.kind FROM message_media mm WHERE mm.message_id = m.id)"


def _media_status_column(conn: Connection) -> str:
    """Like _media_kind_column(), for the file's download state (pending, stored, too_large, disk_full, unavailable, failed, skipped, removed)."""
    if not _message_media_ready(conn):
        return "CAST(NULL AS TEXT)"
    return "(SELECT mm.status FROM message_media mm WHERE mm.message_id = m.id)"


def _media_size_column(conn: Connection) -> str:
    """Like _media_kind_column(), for the file's size in bytes (the real size once stored, Telegram's declared size before; NULL when unknown)."""
    if not _message_media_ready(conn):
        return "CAST(NULL AS BIGINT)"
    return "(SELECT mm.size_bytes FROM message_media mm WHERE mm.message_id = m.id)"


def _media_name_column(conn: Connection) -> str:
    """Like _media_kind_column(), for the sender's file name; also NULL on an archive that has the table but not the file_name column."""
    if not _message_media_ready(conn) or not media_has_file_name(conn):
        return "CAST(NULL AS TEXT)"
    return "(SELECT mm.file_name FROM message_media mm WHERE mm.message_id = m.id)"


def _text_withheld_column(conn: Connection) -> str:
    """Whether the message had words that were not saved (the Text switch was off); FALSE on an archive without migration i6d0f4b8c137."""
    return "m.text_withheld" if edit_tracking_ready(conn) else "FALSE"


def _media_columns(conn: Connection) -> str:
    """The media columns every message list selects, plus text_withheld (it travels with them), as one SQL fragment (fixed strings only)."""
    return (
        f"{_text_withheld_column(conn)} AS text_withheld, "
        f"{_media_kind_column(conn)} AS media_kind, "
        f"{_media_status_column(conn)} AS media_status, "
        f"{_media_size_column(conn)} AS media_size, "
        f"{_media_name_column(conn)} AS media_name"
    )


def _base_message_select(conn: Connection) -> str:
    """
    Core SELECT joining messages -> senders.
    Used by both get_messages() and get_chat_messages() to keep column lists consistent - changing the projection in one place changes both.

    Note: chat columns are NOT joined here;
    get_messages() adds them, while get_chat_messages() omits them (they're redundant per-chat).
    """
    return f"""
        SELECT
            m.id,
            m.tg_message_id,
            m.chat_id,
            m.text,
            m.date,
            m.archived_at,
            m.is_edited,
            m.edited_at,
            m.is_deleted,
            m.deleted_at,
            -- How many times the message was edited. A correlated count served by idx_message_edits_message_id; a page is at most 200 rows,
            -- so this is at most 200 index lookups, and it saves the chat view one request per "Edited N times" chip.
            (SELECT COUNT(*) FROM message_edits e WHERE e.message_id = m.id) AS edit_count,
            {_media_columns(conn)},
            -- sender fields prefixed to avoid collision with message columns
            s.sender_id    AS sender_id,
            s.username     AS sender_username,
            s.first_name   AS sender_first_name,
            s.last_name    AS sender_last_name
        FROM messages m
        LEFT JOIN senders s ON s.sender_id = m.sender_id
    """


def get_messages(
    conn: Connection,
    page: int = 1,
    per_page: int = 50,
    q: str | None = None,
    chat_ids: list[int] | None = None,
    sender_id: int | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    only_deleted: bool = False,
    only_edited: bool = False,
    whole_word: bool = False,
    order: str = "desc",
) -> dict[str, Any]:
    """
    Global message search with optional filters.

    Used by:
        GET /api/messages          (global feed)
        GET /api/deleted           (only_deleted=True)

    Filter behaviour:
        q            : case-insensitive substring match on message text.
        chat_ids     : restrict to one or more chats (the Messages/Deleted views' chat-filter dropdown - empty/None means no restriction, i.e. all chats).
        sender_id    : restrict to one sender.
        date_from    : ISO 8601 string, inclusive lower bound on m.date.
        date_to      : ISO 8601 string, inclusive upper bound on m.date.
        only_deleted : if True, return only messages where is_deleted is true.
        only_edited  : if True, return only messages where is_edited is true.
        order        : "desc" (newest first, default) or "asc" (oldest first).
                       Validated by the route layer (Literal["asc","desc"]) before reaching here,
                       but re-checked with a plain if/else rather than trusted and interpolated directly - this string ends up in the SQL text
                       (can't be a bound parameter for ORDER BY direction), so a stray value must fall back safely, not open a SQL-injection path.

    Also joins chat name/type for inline display (avoids a second request per row on the global feed and deleted views).

    Search implementation:
    an ILIKE substring match, backed by the pg_trgm GIN index on messages.text (idx_messages_text_trgm)
    - replaces SQLite's FTS5 MATCH against a separate messages_fts virtual table.
    Same substring-anywhere, case-insensitive, Cyrillic-friendly behaviour as before,
    just via a different mechanism (see db/schema.py's module docstring for why pg_trgm was chosen).
    """
    select = f"""
        SELECT
            m.id,
            m.tg_message_id,
            m.chat_id,
            c.name         AS chat_name,
            c.chat_type    AS chat_type,
            m.text,
            m.date,
            m.archived_at,
            m.is_edited,
            m.edited_at,
            m.is_deleted,
            m.deleted_at,
            -- How many times the message was edited. A correlated count served by idx_message_edits_message_id; a page is at most 200 rows,
            -- so this is at most 200 index lookups, and it saves the chat view one request per "Edited N times" chip.
            (SELECT COUNT(*) FROM message_edits e WHERE e.message_id = m.id) AS edit_count,
            {_media_columns(conn)},
            s.sender_id    AS sender_id,
            s.username     AS sender_username,
            s.first_name   AS sender_first_name,
            s.last_name    AS sender_last_name
        FROM messages m
        LEFT JOIN senders s ON s.sender_id = m.sender_id
        LEFT JOIN chats c   ON c.chat_id   = m.chat_id
    """

    conditions: list[str] = []
    params: dict[str, Any] = {}

    if q:
        conditions.append("m.text ILIKE :q_pattern")
        params["q_pattern"] = _like_pattern(q)
    if chat_ids:
        # Named, individually-bound placeholders (:chat_id_0, :chat_id_1, ...) rather than a single array bound to ANY(:chat_ids)
        # - keeps this consistent with every other filter here (plain named params, no driver-specific array adaptation to reason about)
        # at the cost of one param per selected chat, which is fine for a dropdown of realistically at most a few hundred chats.
        placeholders = ", ".join(f":chat_id_{i}" for i in range(len(chat_ids)))
        conditions.append(f"m.chat_id IN ({placeholders})")
        for i, cid in enumerate(chat_ids):
            params[f"chat_id_{i}"] = cid
    if sender_id is not None:
        conditions.append("m.sender_id = :sender_id")
        params["sender_id"] = sender_id
    if date_from:
        conditions.append("m.date >= :date_from")
        params["date_from"] = date_from
    if date_to:
        conditions.append("m.date <= :date_to")
        params["date_to"] = date_to
    if only_deleted:
        conditions.append("m.is_deleted = true")
    if only_edited:
        conditions.append("m.is_edited = true")

    direction = "ASC" if order == "asc" else "DESC"
    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    # The Deleted list shows the deletions of pinned chats first (the owner's choice); Messages and everything else stay purely by date.
    pinned_first = _pinned_first(conn, "c") if only_deleted else ""
    sql = f"{select} {where} ORDER BY {pinned_first}m.date {direction}"

    if whole_word and q:
        result = _paginate_filtered(
            sql,
            params,
            conn,
            page,
            per_page,
            predicate=lambda r: _is_whole_word_match(r["text"] or "", q),
        )
    else:
        result = _paginate(sql, params, conn, page, per_page)

    result["items"] = [
        _shape_message_row(r, has_chat_columns=True) for r in result["items"]
    ]
    return result


def get_chat_messages(
    conn: Connection,
    chat_id: int,
    page: int = 1,
    per_page: int = 50,
    q: str | None = None,
    sender_id: int | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    whole_word: bool = False,
    order: str = "desc",
) -> dict[str, Any]:
    """
    Messages within a single chat, newest first by default (see `order`).

    Used by GET /api/chats/{chat_id}/messages.
    Chat columns are omitted (redundant in a per-chat context).
    All other filters mirror get_messages().
    """
    select = _base_message_select(conn)

    conditions: list[str] = ["m.chat_id = :chat_id"]
    params: dict[str, Any] = {"chat_id": chat_id}

    if q:
        conditions.append("m.text ILIKE :q_pattern")
        params["q_pattern"] = _like_pattern(q)
    if sender_id is not None:
        conditions.append("m.sender_id = :sender_id")
        params["sender_id"] = sender_id
    if date_from:
        conditions.append("m.date >= :date_from")
        params["date_from"] = date_from
    if date_to:
        conditions.append("m.date <= :date_to")
        params["date_to"] = date_to

    direction = "ASC" if order == "asc" else "DESC"
    where = "WHERE " + " AND ".join(conditions)
    sql = f"{select} {where} ORDER BY m.date {direction}"

    if whole_word and q:
        result = _paginate_filtered(
            sql,
            params,
            conn,
            page,
            per_page,
            predicate=lambda r: _is_whole_word_match(r["text"] or "", q),
        )
    else:
        result = _paginate(sql, params, conn, page, per_page)

    result["items"] = [
        _shape_message_row(r, has_chat_columns=False) for r in result["items"]
    ]
    return result


def _window_anchor(conn: Connection, chat_id: int, message_id: int) -> tuple[datetime, int] | None:
    """
    The (date, id) sort key of one message of THIS chat, or None.

    The chat filter is part of the lookup on purpose: a message id belonging to another chat is "not found" here,
    so a cursor can never be used to read, or even to probe the existence of, a message outside the chat the request names.
    """
    row = conn.execute(
        sql_text("SELECT date, id FROM messages WHERE chat_id = :chat_id AND id = :message_id"),
        {"chat_id": chat_id, "message_id": message_id},
    ).first()
    return (row[0], row[1]) if row else None


WindowKind = Literal["all", "edited", "deleted"]


def chat_window_media_filter_ready(conn: Connection) -> bool:
    """
    Can the chat window be narrowed by the kind of a message's file?
    False on an archive that predates `message_media` (migration c8a4e1f7b265),
    where the route answers 409 "archive_outdated" instead of quietly showing every message as if the filter had matched them all.
    """
    return _message_media_ready(conn)


def _window_filter(kind: WindowKind, q: str | None, media: Sequence[str] = ()) -> tuple[str, dict[str, Any]]:
    """
    The optional narrowing of a chat window as an SQL fragment ("" or " AND ...") plus its bind parameters.

    One helper feeds every read of get_chat_window() (the newest page, both scroll directions, the anchor lookup of a date jump),
    so a filtered conversation can never mix filtered and unfiltered rows - the failure mode of adding a condition to two of three queries.

    kind  "edited" / "deleted" keep only messages with that flag (the same flags the old Messages / Deleted lists used); "all" adds nothing.
    q     literal, case-insensitive substring of the message text (ILIKE, served by the pg_trgm index on messages.text);
          % and _ are escaped by _like_pattern() so they search for themselves. Empty or None adds nothing.
    media kinds of file (photo, video, voice, audio, document): keep only messages whose file is one of them -
          ANY of the given kinds, not all of them (a message has one file at most).
          The file's status does not matter: a "Photo - waiting to be saved" placeholder is still a photo message.
          Only the file the message has NOW counts; an earlier file that an edit replaced lives in message_media_history and is not matched.
          Empty adds nothing. The caller must have checked chat_window_media_filter_ready() first.

    The kinds become individually bound placeholders (:media_0, :media_1, ...), like the chat ids of get_messages():
    the SQL text then only ever contains this function's own fixed strings, and an unknown kind is refused here as well as by the route.
    """
    sql = ""
    params: dict[str, Any] = {}
    if kind == "edited":
        sql += " AND m.is_edited = true"
    elif kind == "deleted":
        sql += " AND m.is_deleted = true"
    if q:
        sql += " AND m.text ILIKE :q_pattern"
        params["q_pattern"] = _like_pattern(q)
    if media:
        unknown = [k for k in media if k not in MEDIA_KINDS]
        if unknown:
            raise ValueError(f"Unknown file type {unknown!r}; allowed: {MEDIA_KINDS!r}")
        wanted = list(dict.fromkeys(media))  # repeated kinds mean the same as one
        placeholders = []
        for i, k in enumerate(wanted):
            params[f"media_{i}"] = k
            placeholders.append(f":media_{i}")
        # EXISTS on message_media.message_id (unique, so index-served); kind is checked on the one row it finds.
        sql += f" AND EXISTS (SELECT 1 FROM message_media mm WHERE mm.message_id = m.id AND mm.kind IN ({', '.join(placeholders)}))"
    return sql, params


def _window_side(
    conn: Connection,
    chat_id: int,
    key: tuple[datetime, int] | None,
    side: Literal["older", "newer"],
    n: int,
    kind: WindowKind = "all",
    q: str | None = None,
    media: Sequence[str] = (),
) -> tuple[list[dict[str, Any]], bool]:
    """
    Up to `n` messages of the chat strictly older (or newer) than `key`, returned oldest-first, plus whether even more exist beyond them.

    `key=None` means "no bound on that side" (the newest page of a chat, where nothing is newer to exclude).

    Keyset ("seek") pagination: the bound is the row value (date, id), compared as a PAIR.
    The id is the tie-breaker that makes the order total - backfill stores whole bursts of messages with an identical timestamp,
    and comparing the date alone would then skip or repeat rows at a page boundary.
    Unlike OFFSET it also stays correct when rows appear or disappear between two requests, and costs the same at any depth.

    One extra row is requested and thrown away: that is how "is there more?" is answered without a second COUNT query.

    `kind` / `q` / `media` narrow the rows (see _window_filter());
    "is there more?" then means "more MATCHING rows", because the extra row is fetched with the same filter.
    """
    select = _base_message_select(conn)
    filter_sql, filter_params = _window_filter(kind, q, media)
    where = "WHERE m.chat_id = :chat_id" + filter_sql
    params: dict[str, Any] = {"chat_id": chat_id, "fetch": n + 1, **filter_params}
    if key is not None:
        op = "<" if side == "older" else ">"
        where += f" AND (m.date, m.id) {op} (:key_date, :key_id)"
        params["key_date"], params["key_id"] = key
    direction = "DESC" if side == "older" else "ASC"
    sql = f"{select} {where} ORDER BY m.date {direction}, m.id {direction} LIMIT :fetch"
    rows = _rows_to_dicts(conn.execute(sql_text(sql), params))
    has_more = len(rows) > n
    rows = rows[:n]
    if side == "older":
        rows.reverse()  # fetched nearest-first (descending); the conversation reads oldest-first
    return [_shape_message_row(r, has_chat_columns=False) for r in rows], has_more


def get_chat_window(
    conn: Connection,
    chat_id: int,
    *,
    limit: int,
    around: int | None = None,
    around_date: datetime | None = None,
    before: int | None = None,
    after: int | None = None,
    kind: WindowKind = "all",
    q: str | None = None,
    media: Sequence[str] = (),
) -> dict[str, Any] | None:
    """
    One chat's messages as a WINDOW of a conversation, oldest first - what the chat view renders - addressed by a message instead of a page number.

    Used by GET /api/chats/{chat_id}/window. Page numbers do not fit a conversation: the view opens at the newest message or at a search hit,
    and then grows in both directions, so the client needs "the rows just older than this one", not "page 7".
    At most ONE anchor may be given:

        none         the newest `limit` messages (the normal way to open a chat).
        around       window containing that message (an internal message id), roughly half of it on each side.
                     This is what opens a search hit or a deleted message in context.
        around_date  like `around`, anchored on the first message at or after that moment;
                     if the date is later than every message, on the chat's last one. (Jump-to-date.)
        before       the `limit` messages just older than that message (scrolling up).
        after        the `limit` messages just newer than that message (scrolling down).

    Returns {"items", "has_older", "has_newer", "anchor_id"}, or None when `around`/`before`/`after` names a message that is not in THIS chat.
    The client keeps asking `before=<id of its first row>` while has_older is true, and `after=<id of its last row>` while has_newer is true.
    `anchor_id` is the message the window was built around (None without an anchor, or for an empty chat) so the view knows what to scroll to.

    A window around a message near either end of the chat is shorter than `limit` on that side - the unused room is not given to the other side.
    That keeps the rule simple (a window is exactly the neighbours on each side, never a different set depending on distance to the ends),
    and the view fills the gap by asking for the older/newer rows anyway.

    Filters - `kind` ("all" / "edited" / "deleted"), `q` (a literal substring of the text) and `media` (kinds of file, any of them) -
    narrow EVERY read below the same way (see _window_filter()), so the window is a filtered conversation:
    the newest matches, the matches around a point, the matches just before / after a cursor.
    Three rules decide the corner cases:

      - The ANCHOR of `around` is always returned, even if it does not match: the caller asked for that very message (a search hit, a deleted message),
        and hiding it behind a filter would leave the view with nothing to scroll to.
        Its neighbours are filtered.
      - `around_date` anchors on the first MATCHING message at or after the date (the last matching one if the date is later than all of them);
        a chat with no match at all gives an empty window.
      - A cursor (`before` / `after`) only needs to be a message of this chat, matching or not, so a client can keep walking after its filter changed.
        The side that contains the cursor is reported as "has more" without checking,
        which is exact for a cursor the client got from a filtered window and at worst one empty follow-up request for any other (clients stop on an empty answer).
    """
    if sum(a is not None for a in (around, around_date, before, after)) > 1:
        raise ValueError("get_chat_window() takes at most one of: around, around_date, before, after")

    def window(items: list[dict[str, Any]], has_older: bool, has_newer: bool, anchor_id: int | None) -> dict[str, Any]:
        return {"items": items, "has_older": has_older, "has_newer": has_newer, "anchor_id": anchor_id}

    # Scrolling up / down from a message the client already has.
    if before is not None or after is not None:
        cursor = before if before is not None else after
        assert cursor is not None
        key = _window_anchor(conn, chat_id, cursor)
        if key is None:
            return None
        if before is not None:
            items, has_older = _window_side(conn, chat_id, key, "older", limit, kind, q, media)
            return window(items, has_older, True, None)  # the cursor message itself is newer
        items, has_newer = _window_side(conn, chat_id, key, "newer", limit, kind, q, media)
        return window(items, True, has_newer, None)

    # Anchored on a message, or on a moment in time.
    anchor_id = around
    if around_date is not None:
        # "First message at or after the date", else the newest one before it - among the messages that match the filter, if any.
        # Two cheap index-ordered LIMIT 1 reads.
        filter_sql, filter_params = _window_filter(kind, q, media)
        row = conn.execute(
            sql_text(f"SELECT m.id FROM messages m WHERE m.chat_id = :chat_id AND m.date >= :moment{filter_sql} ORDER BY m.date, m.id LIMIT 1"),
            {"chat_id": chat_id, "moment": around_date, **filter_params},
        ).first() or conn.execute(
            sql_text(f"SELECT m.id FROM messages m WHERE m.chat_id = :chat_id{filter_sql} ORDER BY m.date DESC, m.id DESC LIMIT 1"),
            {"chat_id": chat_id, **filter_params},
        ).first()
        if row is None:
            return window([], False, False, None)  # nothing archived in this chat at all (or nothing matching the filter)
        anchor_id = row[0]

    if anchor_id is not None:
        key = _window_anchor(conn, chat_id, anchor_id)
        if key is None:
            return None
        anchor_rows = _rows_to_dicts(
            conn.execute(
                sql_text(f"{_base_message_select(conn)} WHERE m.chat_id = :chat_id AND m.id = :message_id"),
                {"chat_id": chat_id, "message_id": anchor_id},
            )
        )
        older_n = limit // 2
        newer_n = max(limit - 1 - older_n, 0)
        older, has_older = _window_side(conn, chat_id, key, "older", older_n, kind, q, media)
        newer, has_newer = _window_side(conn, chat_id, key, "newer", newer_n, kind, q, media)
        anchor = [_shape_message_row(r, has_chat_columns=False) for r in anchor_rows]
        return window(older + anchor + newer, has_older, has_newer, anchor_id)

    # No anchor: the newest page.
    items, has_older = _window_side(conn, chat_id, None, "older", limit, kind, q, media)
    return window(items, has_older, False, None)


def get_message_detail(
    conn: Connection,
    message_id: int,
) -> dict[str, Any] | None:
    """
    Single message with full edit history and deletion record.
    Used by GET /api/messages/{id}.

    Returns None if message_id does not exist.

    Edits are attached as a list under the key 'edits'.
    Deletion record (if any) is attached under the key 'deletion'.
    """
    # Base message row.
    # Previously used _base_message_select(conn) (sender-only, no chats join)
    # - added the chats join explicitly here since this endpoint's response (MessageDetail) includes a chat field same as MessageOut,
    # and there was no documented reason to omit it the way get_chat_messages() intentionally does.
    select = f"""
        SELECT
            m.id,
            m.tg_message_id,
            m.chat_id,
            c.name         AS chat_name,
            c.chat_type    AS chat_type,
            m.text,
            m.date,
            m.archived_at,
            m.is_edited,
            m.edited_at,
            m.is_deleted,
            m.deleted_at,
            -- How many times the message was edited. A correlated count served by idx_message_edits_message_id; a page is at most 200 rows,
            -- so this is at most 200 index lookups, and it saves the chat view one request per "Edited N times" chip.
            (SELECT COUNT(*) FROM message_edits e WHERE e.message_id = m.id) AS edit_count,
            {_media_columns(conn)},
            s.sender_id    AS sender_id,
            s.username     AS sender_username,
            s.first_name   AS sender_first_name,
            s.last_name    AS sender_last_name
        FROM messages m
        LEFT JOIN senders s ON s.sender_id = m.sender_id
        LEFT JOIN chats c   ON c.chat_id   = m.chat_id
    """
    row = (
        conn.execute(
            sql_text(f"{select} WHERE m.id = :message_id"), {"message_id": message_id}
        )
        .mappings()
        .first()
    )
    if row is None:
        return None

    result = _shape_message_row(dict(row), has_chat_columns=True)

    # Edit history - oldest first so the UI can render a timeline
    tracking = edit_tracking_ready(conn)
    flags = "old_text_withheld, new_text_withheld, file_changed" if tracking else "FALSE AS old_text_withheld, FALSE AS new_text_withheld, FALSE AS file_changed"
    edits_cursor = conn.execute(
        sql_text(f"""
            SELECT id, old_text, new_text, edited_at, {flags}
            FROM message_edits
            WHERE message_id = :message_id
            ORDER BY edited_at ASC, id ASC
            """),
        {"message_id": message_id},
    )
    result["edits"] = _rows_to_dicts(edits_cursor)
    if tracking:
        _attach_edit_files(conn, message_id, result["edits"])

    # Deletion record with actor inference
    del_row = (
        conn.execute(
            sql_text("""
            SELECT id, text_snapshot, deleted_at, deleted_by_inference, inference_confidence
            FROM message_deletions
            WHERE message_id = :message_id
            LIMIT 1
            """),
            {"message_id": message_id},
        )
        .mappings()
        .first()
    )
    result["deletion"] = dict(del_row) if del_row else None

    return result


def _attach_edit_files(conn: Connection, message_id: int, edits: list[dict[str, Any]]) -> None:
    """
    Give every edit `old_file` and `new_file`: the file the message carried before and after it (None = no file),
    as {"kind", "status", "size_bytes", "name", "history_id"};
    `history_id` is set for a kept earlier file (served by /api/media/history/{id}/file), None for the message's current file (served as usual).

    The file only changes at edits with `file_changed`, and the file BEFORE such an edit is its message_media_history row (none when there was no file).
    So the state after edit i is the "before" state of the next file-changing edit, or the live row when there is none;
    the state before edit i is the state after edit i-1 (and for the first edit, its own history row when it changed the file).
    """
    def ref(row: Any, history: bool) -> dict[str, Any] | None:
        if row is None:
            return None
        return {"kind": row["kind"], "status": row["status"], "size_bytes": row["size_bytes"], "name": row["file_name"], "history_id": row["id"] if history else None}

    name_sql = "file_name" if media_has_file_name(conn) else "CAST(NULL AS TEXT) AS file_name"
    history = {
        row["edit_id"]: row
        for row in conn.execute(
            sql_text(f"SELECT id, edit_id, kind, status, size_bytes, {name_sql} FROM message_media_history WHERE message_id = :id"), {"id": message_id}
        ).mappings()
    }
    live = (
        conn.execute(
            sql_text(f"SELECT id, kind, status, size_bytes, {name_sql} FROM message_media WHERE message_id = :id"), {"id": message_id}
        ).mappings().first()
        if _message_media_ready(conn)
        else None
    )
    live_ref = ref(live, False)
    after: list[dict[str, Any] | None] = [live_ref] * len(edits)
    next_before = live_ref
    for i in range(len(edits) - 1, -1, -1):
        after[i] = next_before
        if edits[i]["file_changed"]:
            next_before = ref(history.get(edits[i]["id"]), True)
    for i, edit in enumerate(edits):
        edit["new_file"] = after[i]
        edit["old_file"] = after[i - 1] if i > 0 else (ref(history.get(edit["id"]), True) if edit["file_changed"] else after[0])


def get_media_history_record(conn: Connection, history_id: int) -> dict[str, Any] | None:
    """The kept file of an earlier version (kind, status, file_path, mime_type, file_name) or None.
    Like get_media_file_record()."""
    if not edit_tracking_ready(conn):
        return None
    name_column = "file_name" if media_has_file_name(conn) else "CAST(NULL AS TEXT) AS file_name"
    row = conn.execute(
        sql_text(f"SELECT kind, status, file_path, mime_type, {name_column} FROM message_media_history WHERE id = :id"), {"id": history_id}
    ).mappings().first()
    conn.rollback()
    return dict(row) if row else None


# ---------------------------------------------------------------------------
# Stats
# ---------------------------------------------------------------------------


def get_stats(conn: Connection) -> dict[str, Any]:
    """
    Aggregate statistics for the /api/stats endpoint.

    Runs three queries:
        1. Global totals - SUM over the same denormalized per-chat counters the per-chat breakdown below already uses
        (see the chats-counter triggers in the Alembic baseline migration),
        instead of the COUNT(*)+SUM(CASE...) scan across every row in messages this used to run on every request.
        archiving_since is served by a primary-key-order lookup instead: `id` is a BigInteger IDENTITY column,
        so (barring a rollback leaving a gap) the lowest id is the first-ever archived row, and Postgres answers
        "smallest id" straight from the primary key's own index without scanning any other row.
        2. total_chats / total_senders - trivial COUNT(*) on small tables.
        3. Per-chat breakdown - reads the denormalized counters on chats directly instead of a LEFT JOIN + GROUP BY across every message,
        which used to make this endpoint slower the larger the archive grew.

    Stats are not latency-critical - they're for a dashboard, not a hot path -
    but there's no reason for it to be slow just because it's not urgent.
    """
    totals_row = conn.execute(sql_text("""
            SELECT
                COALESCE(SUM(message_count), 0) AS total_messages,
                COALESCE(SUM(deleted_count), 0) AS total_deleted,
                COALESCE(SUM(edited_count), 0)  AS total_edited
            FROM chats
            """)).first() or (0, 0, 0)
    # ^ An aggregate with no GROUP BY always returns exactly one row; the (0, 0, 0) fallback is defensive and satisfies the type checker.

    archiving_since = conn.execute(
        sql_text("SELECT archived_at FROM messages ORDER BY id ASC LIMIT 1")
    ).scalar()

    total_chats = conn.execute(sql_text("SELECT COUNT(*) FROM chats")).scalar()
    total_senders = conn.execute(sql_text("SELECT COUNT(*) FROM senders")).scalar()

    per_chat_cursor = conn.execute(sql_text("""
            SELECT
                chat_id, name, chat_type,
                message_count, deleted_count, edited_count,
                first_message_at, last_message_at
            FROM chats
            ORDER BY message_count DESC
            """))
    per_chat = _rows_to_dicts(per_chat_cursor)

    return {
        "total_messages": totals_row[0] or 0,
        "total_deleted": totals_row[1] or 0,
        "total_edited": totals_row[2] or 0,
        "total_chats": total_chats,
        "total_senders": total_senders,
        "archiving_since": archiving_since,
        "per_chat": per_chat,
    }


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------


def get_message_count(conn: Connection) -> int:
    """
    Quick sanity check used by the health endpoint.
    Returns total row count from the messages table.
    """
    return int(conn.execute(sql_text("SELECT COUNT(*) FROM messages")).scalar() or 0)


def count_deleted_since(conn: Connection, since: datetime) -> tuple[int, datetime | None]:
    """
    How many messages were flagged as deleted AFTER `since` (a timestamp, compared with `deleted_at`), and when the newest of them was flagged.

    Feeds the "N new deleted messages" alert (api/routes/alerts.py).
    Uses the partial index on is_deleted, so the cost follows the number of deleted messages, not the size of the archive.
    `since` must be timezone-aware (the column is TIMESTAMPTZ).
    """
    row = conn.execute(
        sql_text("SELECT COUNT(*), MAX(deleted_at) FROM messages WHERE is_deleted AND deleted_at > :since"),
        {"since": since},
    ).one()
    return int(row[0]), row[1]


def deleted_since_summary(conn: Connection, since: datetime) -> dict[str, Any]:
    """
    What the Web Push needs to know about the deletions flagged AFTER `since`, in one indexed query (api/push_dispatcher.py):
      count      how many
      latest     when the newest was flagged (the push cursor moves there)
      chat_id    the chat they all belong to, or None when they span several chats (or there are none)
      message_id the archive id of THE message when exactly one was deleted, else None
    The ids end up only inside the end-to-end-encrypted push payload, so tapping the notification can open the right place;
    they are opaque numbers - no chat name or text is read here.
    """
    row = conn.execute(
        sql_text(
            "SELECT COUNT(*) AS n, MAX(deleted_at) AS latest, COUNT(DISTINCT chat_id) AS chats, MIN(chat_id) AS chat_id, MIN(id) AS message_id "
            "FROM messages WHERE is_deleted AND deleted_at > :since"
        ),
        {"since": since},
    ).one()
    count = int(row.n)
    return {
        "count": count,
        "latest": row.latest,
        "chat_id": int(row.chat_id) if row.chats == 1 and row.chat_id is not None else None,
        "message_id": int(row.message_id) if count == 1 and row.message_id is not None else None,
    }


# ---------------------------------------------------------------------------
# Backfill
# ---------------------------------------------------------------------------


def get_backfill_history(
    conn: Connection, page: int = 1, per_page: int = 20
) -> dict[str, Any]:
    """
    Return past backfill runs, most recent first.

    Was previously a plain `LIMIT 50` in api/routes/backfill.py with no paging - fine while there were only ever a handful of runs,
    but the history table only grows, never trims itself.
    Switched to the same _paginate() envelope every other list endpoint (chats/messages) already uses,
    so the frontend can reuse the shared pagination component instead of everything landing on one page.

    Columns returned:
        id, started_at, finished_at, status, chats_total, chats_done,
        messages_stored, messages_skipped, error_message
    """
    sql = """
        SELECT id, started_at, finished_at, status, chats_total, chats_done,
               messages_stored, messages_skipped, error_message
        FROM backfill_runs
        ORDER BY started_at DESC
    """
    return _paginate(sql, {}, conn, page, per_page)

def get_media_usage(conn: Connection) -> dict[str, Any]:
    """
    What the account's downloaded files take and how the rest stand, for Settings -> Files:
    {"stored_files", "stored_bytes", "counts": {status: n for every status}, "dismissed": n, "given_up": n}.
    Files the owner dismissed (queries.dismiss_media) are not in `counts` - they no longer count as problems - but in `dismissed` (still retryable);
    those skipped for good (queries.give_up_media) are in `given_up` only.
    Zeros on an archive without media records.
    One grouped scan of message_media (an index-free table far smaller than messages).
    """
    statuses = ("pending", "stored", "too_large", "disk_full", "unavailable", "failed", "skipped", "removed")
    counts = {status: 0 for status in statuses}
    stored_bytes = 0
    dismissed = 0
    given_up = 0
    if _message_media_ready(conn):
        # Dismissed rows are left out of the per-status numbers and counted on their own (an archive without the column has none).
        live, hidden_sql = ("dismissed_at IS NULL", "dismissed_at IS NOT NULL") if media_has_dismissed(conn) else ("TRUE", "FALSE")
        if media_has_given_up(conn):
            hidden_sql += " AND given_up_at IS NULL"
            given_up = int(conn.execute(sql_text("SELECT COUNT(*) FROM message_media WHERE given_up_at IS NOT NULL")).scalar() or 0)
        for status, n, size, hidden in conn.execute(
            sql_text(
                f"SELECT status, COUNT(*) FILTER (WHERE {live}), COALESCE(SUM(size_bytes) FILTER (WHERE {live}), 0), COUNT(*) FILTER (WHERE {hidden_sql}) "
                "FROM message_media GROUP BY status"
            )
        ):
            counts[status] = int(n)
            dismissed += int(hidden)
            if status == "stored":
                stored_bytes = int(size)
    stored_files = counts["stored"]
    if edit_tracking_ready(conn):
        # Files kept for earlier versions of edited messages are stored files too (they use the disk and count toward the limit).
        kept_files, kept_bytes = conn.execute(
            sql_text("SELECT COUNT(*), COALESCE(SUM(size_bytes), 0) FROM message_media_history WHERE status = 'stored'")
        ).one()
        stored_files += int(kept_files)
        stored_bytes += int(kept_bytes)
    conn.rollback()
    return {"stored_files": stored_files, "stored_bytes": stored_bytes, "counts": counts, "dismissed": dismissed, "given_up": given_up}


def list_dismissed_media(conn: Connection, limit: int) -> dict[str, Any]:
    """
    The dismissed files for the "Show dismissed" list: {"items": [...], "total": n}, newest message first, files skipped for good last.
    Each item: message_id (messages.id), chat_id, chat_name and chat_type (None when the chat row is gone),
    sender (as in a message row, None for a message without one, e.g. a channel post), kind, status, size_bytes, media_name, date, given_up.
    At most `limit` items; `total` is how many there are, so the page can say "showing 500 of 1200".
    Empty on an archive without the columns (nothing can have been dismissed there).
    """
    empty: dict[str, Any] = {"items": [], "total": 0}
    if not (_message_media_ready(conn) and media_has_dismissed(conn)):
        conn.rollback()
        return empty
    given_up_sql = "(mm.given_up_at IS NOT NULL)" if media_has_given_up(conn) else "FALSE"
    name_sql = "mm.file_name" if media_has_file_name(conn) else "CAST(NULL AS TEXT)"
    rows = conn.execute(
        sql_text(
            f"SELECT m.id AS message_id, m.chat_id, c.name AS chat_name, c.chat_type, "
            "s.sender_id, s.username AS sender_username, s.first_name AS sender_first_name, s.last_name AS sender_last_name, "
            f"mm.kind, mm.status, mm.size_bytes, {name_sql} AS media_name, "
            f"m.date, {given_up_sql} AS given_up, COUNT(*) OVER () AS total "
            "FROM message_media mm JOIN messages m ON m.id = mm.message_id LEFT JOIN chats c ON c.chat_id = m.chat_id LEFT JOIN senders s ON s.sender_id = m.sender_id "
            "WHERE mm.dismissed_at IS NOT NULL "
            "ORDER BY given_up, m.date DESC, m.id DESC LIMIT :limit"
        ),
        {"limit": limit},
    ).mappings().all()
    conn.rollback()
    if not rows:
        return empty
    items = []
    for r in rows:
        item = {k: v for k, v in dict(r).items() if k != "total" and not k.startswith("sender_")}
        item["sender"] = (
            {"sender_id": r["sender_id"], "username": r["sender_username"], "first_name": r["sender_first_name"], "last_name": r["sender_last_name"]}
            if r["sender_id"] is not None
            else None
        )
        items.append(item)
    return {"items": items, "total": int(rows[0]["total"])}


def get_media_file_record(conn: Connection, message_id: int) -> dict[str, Any] | None:
    """The media row of one message (kind, status, file_path, mime_type, file_name) or None when the message has no file record.
    `file_name` is None on an archive without that column.
    The route decides what to do with the row."""
    if not _message_media_ready(conn):
        return None
    name_column = "file_name" if media_has_file_name(conn) else "CAST(NULL AS TEXT) AS file_name"
    row = conn.execute(
        sql_text(f"SELECT kind, status, file_path, mime_type, {name_column} FROM message_media WHERE message_id = :message_id"),
        {"message_id": message_id},
    ).mappings().first()
    conn.rollback()
    return dict(row) if row else None


# ---------------------------------------------------------------------------
# Notes (GET /api/alerts): what happened since the person last looked
# ---------------------------------------------------------------------------
# Each returns the NEWEST `limit` events after `since` plus the total, so the page can say "and 14 more" instead of growing without bound.
# A row carries ids and the chat's name only: never the message's words or the sender (a note is a pointer, the chat view is where the content is).


def list_deleted_notes(conn: Connection, since: datetime, limit: int) -> tuple[list[dict[str, Any]], int]:
    """Messages flagged as deleted after `since`, newest first: (events, total).
    `message_id` is the archive's own id (what the chat route carries)."""
    rows = conn.execute(
        sql_text(
            """
            SELECT m.id AS message_id, m.chat_id, c.name AS chat_name, m.deleted_at AS at
            FROM messages m
            LEFT JOIN chats c ON c.chat_id = m.chat_id
            WHERE m.is_deleted AND m.deleted_at > :since
            ORDER BY m.deleted_at DESC, m.id DESC
            LIMIT :limit
            """
        ),
        {"since": since, "limit": limit},
    ).mappings().all()
    total = count_deleted_since(conn, since)[0]
    return [dict(r) for r in rows], total


def list_edit_notes(conn: Connection, since: datetime, limit: int) -> tuple[list[dict[str, Any]], int]:
    """Edits recorded after `since`, newest first: (events, total).
    One row per edit, so a message edited twice gives two notes (`edit_id` tells them apart)."""
    rows = conn.execute(
        sql_text(
            """
            SELECT e.id AS edit_id, m.id AS message_id, m.chat_id, c.name AS chat_name, e.edited_at AS at
            FROM message_edits e
            JOIN messages m ON m.id = e.message_id
            LEFT JOIN chats c ON c.chat_id = m.chat_id
            WHERE e.edited_at > :since
            ORDER BY e.edited_at DESC, e.id DESC
            LIMIT :limit
            """
        ),
        {"since": since, "limit": limit},
    ).mappings().all()
    total = int(conn.execute(sql_text("SELECT COUNT(*) FROM message_edits WHERE edited_at > :since"), {"since": since}).scalar() or 0)
    return [dict(r) for r in rows], total


def list_backfill_finished(conn: Connection, since: datetime, limit: int) -> list[dict[str, Any]]:
    """Backfill runs that ended after `since`, newest first, with how they ended ('completed' or 'error'; a run the person cancelled is not news)."""
    rows = conn.execute(
        sql_text(
            """
            SELECT id AS run_id, status, messages_stored, finished_at AS at
            FROM backfill_runs
            WHERE finished_at > :since AND status IN ('completed', 'error')
            ORDER BY finished_at DESC, id DESC
            LIMIT :limit
            """
        ),
        {"since": since, "limit": limit},
    ).mappings().all()
    return [dict(r) for r in rows]