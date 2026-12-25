"""
All database write operations for the app, plus the read helpers writes themselves depend on
(get_message() and friends - db/read_queries.py is a separate, API-only read layer with its own, differently-shaped queries).

Design rules followed here:
  - Every function takes a connection as its first argument.
    No global state - callers control which connection is used.
  - All writes use an explicit try/commit/except-rollback pattern, same as before.
    Under SQLite this was mostly a hygiene choice;
    under Postgres it's load-bearing - Postgres aborts the ENTIRE transaction on the first error in it (not just the one failing statement),
    so any function issuing more than one statement per transaction must roll back explicitly on failure,
    or every later use of that same connection fails with an unrelated-looking error until something calls rollback().
    See db/connection.py's get_readonly_connection() docstring for the exact same lesson learned the hard way there.
  - Timestamps are stored in the local system timezone, not UTC.
    _now() returns local time; _localise() converts incoming UTC datetimes (e.g. message.date from Telethon) to local time before storage.
    Exception: chats.first_seen and senders.first_seen use Postgres's DEFAULT now() - they're metadata, not message times,
    so which timezone the default represents doesn't matter the way it would for a message's own date.
  - archived_at in insert_message is passed explicitly so it uses local time rather than falling back to the DEFAULT now().
  - INSERT ... ON CONFLICT DO NOTHING is used where duplicate arrivals are possible
    (e.g. Telegram sometimes re-delivers events on reconnect) - Postgres's equivalent of SQLite's INSERT OR IGNORE.
    The conflict target in each case is whichever column(s) carry the actual real-world identity
    (chat_id, sender_id, or the (tg_message_id, chat_id) pair) - Postgres matches ON CONFLICT against any unique index covering those columns,
    not only a formally-named constraint, so this works against schema.py's plain unique Index objects with no changes needed there.
  - Functions return meaningful values (row ID, bool, fetched row) so callers can log or react without querying again.
    Getting the generated id back now uses INSERT ... RETURNING id instead of sqlite3's cursor.lastrowid, which has no Postgres/psycopg equivalent.
  - Boolean flags in the schema are native BOOLEAN now (were INTEGER 0/1 in SQLite).
    Comparisons and assignments use Python True/False as bound parameters rather than SQL TRUE/FALSE literals or 1/0.
"""

import logging
from collections.abc import Iterable, Sequence
from datetime import datetime, timezone
from typing import Any, Literal

from sqlalchemy import text as sql_text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError, ProgrammingError

from db.connection import is_undefined_table_error
from utils.text_matching import fold
from utils.validation import RETENTION_BATCH_SIZE

logger = logging.getLogger(__name__)

# Set once the "archive predates the blocklist table" warning in is_chat_blocked() has been logged, so a busy account does not log it for every message.
_blocklist_table_missing_warned = False
# The ignore-rule tables came with a later migration than the blocklist, so an archive can have the blocklist table and not these.
# They are probed with to_regclass() like the name-history table (see _name_history_ready()), not with "try it and catch undefined_table":
# a failing statement is logged by Postgres as an ERROR for every text message of an un-migrated archive.
# Archives (by database name) known to have the tables, so the probe runs once per process. Only a positive answer is remembered:
# an archive migrated while the archiver runs starts applying rules on the very next message, no restart.
_archives_with_ignore_rules: set[str] = set()
_ignore_rules_table_missing_warned = False


def _ignore_rules_ready(conn: Connection) -> bool:
    """True when this archive has the ignore-rule tables (migration b94e2d7a1c63). Quiet when it has not; once seen, never probed again for that database."""
    name = conn.engine.url.database or ""
    if name in _archives_with_ignore_rules:
        return True
    present = bool(conn.execute(sql_text("SELECT to_regclass('public.ingest_ignore_rules') IS NOT NULL")).scalar())
    if present:
        _archives_with_ignore_rules.add(name)
    return present


# message_media came with migration c8a4e1f7b265, so an archive can lack the table.
# Probed like the ignore-rule tables (quietly, positive answers cached per database, never "try and catch undefined_table").
# Without the table a media-only message is still archived (text NULL), it just has no media row until `python scripts/migrate_archives.py` has been run.
_archives_with_message_media: set[str] = set()


def _message_media_ready(conn: Connection) -> bool:
    """True when this archive has the message_media table (migration c8a4e1f7b265).
    Quiet when it has not; once seen, never probed again for that database."""
    name = conn.engine.url.database or ""
    if name in _archives_with_message_media:
        return True
    present = bool(conn.execute(sql_text("SELECT to_regclass('public.message_media') IS NOT NULL")).scalar())
    if present:
        _archives_with_message_media.add(name)
    return present


# message_media.file_name came with migration f3a9c1e7d482, later than the table itself; probed like the chats columns below.
_archives_with_media_file_name: set[str] = set()


def media_has_file_name(conn: Connection) -> bool:
    """True when this archive's message_media has the file_name column (migration f3a9c1e7d482).
    Quiet when it has not (names are then neither stored nor shown); once seen, never probed again for that database.
    pg_attribute rather than information_schema for the reason given at _chats_column_exists."""
    name = conn.engine.url.database or ""
    if name in _archives_with_media_file_name:
        return True
    present = bool(
        conn.execute(
            sql_text(
                "SELECT EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid = to_regclass('public.message_media') "
                "AND attname = 'file_name' AND NOT attisdropped)"
            )
        ).scalar()
    )
    if present:
        _archives_with_media_file_name.add(name)
    return present


# message_media.dismissed_at came with migration g4b8d2f6a915; probed like file_name above.
_archives_with_media_dismissed: set[str] = set()


def media_has_dismissed(conn: Connection) -> bool:
    """True when this archive's message_media has the dismissed_at column (migration g4b8d2f6a915).
    Quiet when it has not; once seen, never probed again for that database."""
    name = conn.engine.url.database or ""
    if name in _archives_with_media_dismissed:
        return True
    present = bool(
        conn.execute(
            sql_text(
                "SELECT EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid = to_regclass('public.message_media') "
                "AND attname = 'dismissed_at' AND NOT attisdropped)"
            )
        ).scalar()
    )
    if present:
        _archives_with_media_dismissed.add(name)
    return present


# message_media.given_up_at came with migration h5c9e3a7b026; probed like dismissed_at above.
_archives_with_media_given_up: set[str] = set()


def media_has_given_up(conn: Connection) -> bool:
    """True when this archive's message_media has the given_up_at column (migration h5c9e3a7b026)."""
    name = conn.engine.url.database or ""
    if name in _archives_with_media_given_up:
        return True
    present = bool(
        conn.execute(
            sql_text(
                "SELECT EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid = to_regclass('public.message_media') "
                "AND attname = 'given_up_at' AND NOT attisdropped)"
            )
        ).scalar()
    )
    if present:
        _archives_with_media_given_up.add(name)
    return present


# Migration i6d0f4b8c137 brought the Text switch, messages.text_withheld, message_media.tg_media_id and message_media_history together,
# so one probe (for the history table) answers for all of them.
_archives_with_edit_tracking: set[str] = set()


def edit_tracking_ready(conn: Connection) -> bool:
    """True when this archive has the Text switch and file-aware edit tracking (migration i6d0f4b8c137).
    Quiet when it has not (edits then track text only and the Text switch cannot be turned off); once seen, never probed again for that database."""
    name = conn.engine.url.database or ""
    if name in _archives_with_edit_tracking:
        return True
    present = bool(conn.execute(sql_text("SELECT to_regclass('public.message_media_history') IS NOT NULL")).scalar())
    if present:
        _archives_with_edit_tracking.add(name)
    return present


# The 'removed' media status (migration k8f2b6d0e359) is a widened CHECK constraint, not a table or a column, so the probe reads the constraint's own definition.
# A migrated archive never goes back: positive answers are cached per database.
_archives_with_removed_status: set[str] = set()


def media_removed_status_ready(conn: Connection) -> bool:
    """True when this archive accepts the 'removed' media status (migration k8f2b6d0e359).
    Writing 'removed' to an archive that has not been migrated would die on the old CHECK constraint, so the admin's wipe asks first and answers 409 "archive_outdated"."""
    name = conn.engine.url.database or ""
    if name in _archives_with_removed_status:
        return True
    definition = conn.execute(
        sql_text(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conname = 'ck_message_media_status' AND conrelid = to_regclass('public.message_media')"
        )
    ).scalar()
    present = bool(definition and "'removed'" in definition)
    if present:
        _archives_with_removed_status.add(name)
    return present


def text_is_off(conn: Connection) -> bool:
    """True when the owner switched the Text switch off (Settings -> Files): new messages are then recorded without their words.
    Always False on an archive without the policy or without migration i6d0f4b8c137."""
    if not (media_policy_ready(conn) and edit_tracking_ready(conn)):
        return False
    return bool(conn.execute(sql_text("SELECT EXISTS (SELECT 1 FROM media_skipped_kinds WHERE kind = 'text')")).scalar())


# The file-type policy (media_skipped_kinds), the 'skipped' media status and chats.media_walked_id all arrived in ONE migration (e2b7c4d9a613),
# so one probe on the policy table answers for all three.
# Probed like the tables above: quiet, positive answers cached per database.
_archives_with_media_policy: set[str] = set()


def media_policy_ready(conn: Connection) -> bool:
    """True when this archive has the file-type policy (migration e2b7c4d9a613), which also brings the 'skipped' media status.
    Quiet when it has not; once seen, never probed again for that database."""
    name = conn.engine.url.database or ""
    if name in _archives_with_media_policy:
        return True
    present = bool(conn.execute(sql_text("SELECT to_regclass('public.media_skipped_kinds') IS NOT NULL")).scalar())
    if present:
        _archives_with_media_policy.add(name)
    return present


def _kind_is_off_sql(conn: Connection) -> str:
    """SQL condition (bind parameter :kind): the owner has switched this file type off.
    Always FALSE on an archive without the policy."""
    if not media_policy_ready(conn):
        return "FALSE"
    return "EXISTS (SELECT 1 FROM media_skipped_kinds WHERE kind = :kind)"


def _initial_media_status_sql(conn: Connection) -> str:
    """
    The SQL expression that picks a NEW media row's status, using the bind parameters :kind and :skip.

    'skipped' when the caller asked for it (:skip - a "text only" backfill records a file without fetching it) or the owner switched this file type off;
    'pending' (queued for download) otherwise.
    An archive without the policy migration has neither the table nor the 'skipped' status, so everything is 'pending' as before.
    """
    if not media_policy_ready(conn):
        return "'pending'"
    return f"CASE WHEN CAST(:skip AS boolean) OR {_kind_is_off_sql(conn)} THEN 'skipped' ELSE 'pending' END"


# The read position column (chats.read_inbox_max_id) came with a later migration than the chats table, so an archive can lack it.
# Probed like the ignore-rule tables: quietly, positive answers cached per database for the life of the process
# (an archive migrated while the archiver runs starts tracking on the next read event), and one warning - never one per event - when it is missing.
_archives_with_read_state: set[str] = set()
_read_state_missing_warned = False


def _chats_column_exists(conn: Connection, column: str, known: set[str]) -> bool:
    """
    True when the `chats` table of this archive has `column`.
    `known` is the per-column cache of database names where the answer was already yes.
    Fixed column names only - no user input.

    pg_attribute instead of information_schema: the answer must not depend on which privileges the connection's login happens to hold
    (the web UI reads through a different, read-only login than the archiver writes with).
    """
    name = conn.engine.url.database or ""
    if name in known:
        return True
    present = bool(
        conn.execute(
            sql_text(
                "SELECT EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid = to_regclass('public.chats') "
                "AND attname = :column AND NOT attisdropped)"
            ),
            {"column": column},
        ).scalar()
    )
    if present:
        known.add(name)
    return present


def chats_have_read_state(conn: Connection) -> bool:
    """True when this archive has chats.read_inbox_max_id (migration c5e9a1d3f742).
    Quiet when it has not; once seen, never probed again for that database."""
    return _chats_column_exists(conn, "read_inbox_max_id", _archives_with_read_state)


# The owner's local "Dismiss" of the unread bar (chats.unread_dismissed_id) came with the next migration (e4a8c2b6d913); probed the same way.
_archives_with_unread_dismissal: set[str] = set()


def chats_have_unread_dismissal(conn: Connection) -> bool:
    """True when this archive has chats.unread_dismissed_id (migration e4a8c2b6d913).
    Quiet when it has not."""
    return _chats_column_exists(conn, "unread_dismissed_id", _archives_with_unread_dismissal)


# Pinned chats (chats.pinned_at) came with migration l9a4d6f2b571; probed the same way.
_archives_with_pinning: set[str] = set()


def chats_have_pinning(conn: Connection) -> bool:
    """True when this archive has chats.pinned_at (migration l9a4d6f2b571).
    Quiet when it has not."""
    return _chats_column_exists(conn, "pinned_at", _archives_with_pinning)


# How far the other person has read the owner's messages (chats.read_outbox_max_id) came with the migration after that (f1c6d8a39b27); probed the same way.
_archives_with_read_outbox: set[str] = set()
_read_outbox_missing_warned = False


def chats_have_read_outbox(conn: Connection) -> bool:
    """True when this archive has chats.read_outbox_max_id (migration f1c6d8a39b27).
    Quiet when it has not."""
    return _chats_column_exists(conn, "read_outbox_max_id", _archives_with_read_outbox)


# How far a backfill has walked a chat (chats.backfill_covered_id) came with migration b6f2a8d1c394; probed like the columns above.
# Positive answers are cached per database; one warning, never one per chat, when an archive predates it.
_archives_with_backfill_marker: set[str] = set()
_backfill_marker_missing_warned = False


def chats_have_backfill_marker(conn: Connection) -> bool:
    """True when this archive has chats.backfill_covered_id (migration b6f2a8d1c394).
    Quiet when it has not; once seen, never probed again for that database."""
    return _chats_column_exists(conn, "backfill_covered_id", _archives_with_backfill_marker)


def get_backfill_covered_id(conn: Connection, chat_id: int) -> int | None:
    """
    How far an earlier backfill has walked this chat: every message with an id up to the returned value was already fetched and judged,
    so backfill.py passes it to Telethon as min_id and only asks for what is newer.
    None means "walk the whole chat": the chat was never backfilled, it is not in the archive yet, or the archive predates the column
    (warned about once - without the column nothing can be remembered, so every backfill is a full walk until `python scripts/migrate_archives.py` is run).

    Deliberately NOT the highest tg_message_id stored for the chat.
    The live archiver stores messages too, so that number says "something recent arrived", not "everything before it was fetched":
    a chat first seen live at message 1000 would have skipped its messages 1-999 for good.
    Telegram ids only grow within a chat, so a single number is enough once it is written only by a walk that really covered everything below it.
    """
    global _backfill_marker_missing_warned
    if not chats_have_backfill_marker(conn):
        if not _backfill_marker_missing_warned:
            _backfill_marker_missing_warned = True
            logger.warning(
                "This archive predates the backfill marker (chats.backfill_covered_id), so every backfill walks each chat's whole history. "
                "Run `python scripts/migrate_archives.py` (see RUNBOOK.md, 'Updating existing archives') to make repeat backfills incremental."
            )
        return None
    row = conn.execute(
        sql_text("SELECT backfill_covered_id FROM chats WHERE chat_id = :chat_id"),
        {"chat_id": chat_id},
    ).first()
    return row[0] if row and row[0] is not None else None


def record_backfill_covered_id(conn: Connection, chat_id: int, covered_id: int) -> None:
    """
    Remember that a backfill has now walked this chat up to `covered_id` (an id it actually iterated past, skipped messages included).
    Only moves forward, and does nothing for an archive without the column or a chat that is not in it.

    Does NOT commit: the caller (backfill.py) writes this inside the same transaction as the messages it covers,
    so a crash can never leave a marker that claims more than what was stored.
    """
    if not chats_have_backfill_marker(conn):
        return
    conn.execute(
        sql_text(
            "UPDATE chats SET backfill_covered_id = :covered_id "
            "WHERE chat_id = :chat_id AND (backfill_covered_id IS NULL OR backfill_covered_id < :covered_id)"
        ),
        {"chat_id": chat_id, "covered_id": covered_id},
    )


# How far a walk that also looked at FILES has covered a chat (chats.media_walked_id, migration e2b7c4d9a613); probed like the columns above.
_archives_with_media_marker: set[str] = set()
_media_marker_missing_warned = False


def chats_have_media_marker(conn: Connection) -> bool:
    """True when this archive has chats.media_walked_id (migration e2b7c4d9a613).
    Quiet when it has not; once seen, never probed again for that database."""
    return _chats_column_exists(conn, "media_walked_id", _archives_with_media_marker)


def get_media_walked_id(conn: Connection, chat_id: int) -> int | None:
    """
    How far a backfill that also looked at files ("all" or "media" mode) has walked this chat; the file twin of get_backfill_covered_id().
    None = "walk the whole chat": never walked that way, not in the archive yet, or the archive predates the column (one warning).

    A separate number because a text-only walk passes messages whose files it ignored on purpose:
    letting it move the same marker would make a later media backfill skip every file it passed.
    """
    global _media_marker_missing_warned
    if not chats_have_media_marker(conn):
        if not _media_marker_missing_warned:
            _media_marker_missing_warned = True
            logger.warning(
                "This archive predates the file marker (chats.media_walked_id), so every backfill that looks at files walks each chat's whole history. "
                "Run `python scripts/migrate_archives.py` (see RUNBOOK.md, 'Updating existing archives') to make them incremental."
            )
        return None
    row = conn.execute(sql_text("SELECT media_walked_id FROM chats WHERE chat_id = :chat_id"), {"chat_id": chat_id}).first()
    return row[0] if row and row[0] is not None else None


def record_media_walked_id(conn: Connection, chat_id: int, walked_id: int) -> None:
    """
    Remember that a backfill which looked at files has now walked this chat up to `walked_id`.
    Same rules as record_backfill_covered_id(): only moves forward, a no-op without the column, never commits (written in the batch it covers).
    """
    if not chats_have_media_marker(conn):
        return
    conn.execute(
        sql_text(
            "UPDATE chats SET media_walked_id = :walked_id "
            "WHERE chat_id = :chat_id AND (media_walked_id IS NULL OR media_walked_id < :walked_id)"
        ),
        {"chat_id": chat_id, "walked_id": walked_id},
    )


# ---------------------------------------------------------------------------
# Timezone helpers
# ---------------------------------------------------------------------------


def _now() -> datetime:
    """
    Current time in the local system timezone.
    """
    return datetime.now().astimezone()


def _localise(dt: datetime) -> datetime:
    """
    Convert any datetime to the local system timezone.

    Naive datetimes are assumed to be UTC (this is what Telethon provides for message.date).
    Timezone-aware datetimes are converted directly.

    Always returns a timezone-aware datetime - important now that the destination column is TIMESTAMPTZ:
    psycopg stores a naive datetime as whatever the session's timezone happens to be rather than raising an error, which would silently store the wrong instant. Every write in this module goes through here or _now() specifically to avoid that.
    """
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone()


def _commit(conn: Connection) -> None:
    """
    Commit the current transaction. Roll back and re-raise on failure.
    """
    try:
        conn.commit()
    except Exception:
        conn.rollback()
        raise


# ---------------------------------------------------------------------------
# Chats
# ---------------------------------------------------------------------------


def upsert_chat(
    conn: Connection,
    chat_id: int,
    name: str | None,
    chat_type: str,
    username: str | None = None,
    commit: bool = True,
) -> None:
    """
    Insert a chat record, or refresh the name/@handle of one we already have.

    The ``username`` is the @handle - present for public groups and channels, None for private chats and legacy groups without a public link.
    Stored as-is without the leading '@' for cleaner querying.

    Renames: when the chat already exists, ``name`` and ``username`` are updated to the values passed in,
    so a chat renamed in Telegram shows its current name in the archive (old messages included - there is one name per chat, not one per message).
    Two guards keep this from corrupting good data:
      - ``name=None`` means "the caller could not resolve the chat entity" (e.g. a transient lookup failure), NOT "the chat has no name".
        In that case nothing is changed, so a hiccup can never blank out a known name or handle.
      - When ``name`` IS given, ``username`` is taken as-is, including None: a public group turning private really does lose its @handle.
    The update only fires when something actually differs, so repeated events for an unchanged chat cause no writes.
    ``chat_type`` and ``first_seen`` are never changed here (a chat's type is fixed by the schema's CHECK constraint; see merge_chat for supergroup upgrades).

    commit=False
        Skip the commit, leaving the INSERT as part of the caller's ongoing transaction.
        Use this when upsert_chat and upsert_sender are called immediately before insert_message - grouping all three into one transaction lets the FK check in insert_message see the parent rows within the same transaction.

    When commit=True (the default), a RuntimeError is raised if the chat_type value fails the CHECK constraint.
    Note this fires differently than it did under SQLite:
    SQLite's INSERT OR IGNORE silently swallowed ANY constraint violation (so the failure was only detectable via a follow-up existence check);
    Postgres's ON CONFLICT DO NOTHING only suppresses a conflict on the exact target named (chat_id here) - a CHECK violation still raises immediately,
    caught below and translated into the same RuntimeError contract callers already expect.

    Note: first_seen uses Postgres's DEFAULT now().
    This column is metadata about when TeleVault first saw the chat, not a message timestamp, so which timezone the default resolves to is acceptable here.
    """
    chat_id = resolve_chat_id(conn, chat_id)

    try:
        conn.execute(
            sql_text(
                "INSERT INTO chats (chat_id, name, username, chat_type) "
                "VALUES (:chat_id, :name, :username, :chat_type) "
                "ON CONFLICT (chat_id) DO UPDATE SET name = EXCLUDED.name, username = EXCLUDED.username "
                "WHERE EXCLUDED.name IS NOT NULL "
                "AND (chats.name IS DISTINCT FROM EXCLUDED.name OR chats.username IS DISTINCT FROM EXCLUDED.username)"
            ),
            {
                "chat_id": chat_id,
                "name": name,
                "username": username,
                "chat_type": chat_type,
            },
        )
    except IntegrityError as e:
        conn.rollback()
        raise RuntimeError(
            f"upsert_chat: failed to insert chat_id={chat_id!r} "
            f"(chat_type={chat_type!r}, name={name!r}). "
            f"The chat_type value likely failed the CHECK constraint. "
            f"Valid values: 'private', 'group', 'supergroup', 'channel'."
        ) from e
    except Exception:
        conn.rollback()
        raise

    if not commit:
        return

    try:
        _commit(conn)
    except Exception:
        conn.rollback()
        raise

    # Defensive fallback only - the CHECK-violation case above is now caught (and translated) before this point is ever reached.
    # Kept in case some other, currently-unanticipated condition causes ON CONFLICT DO NOTHING to skip the row for a reason that doesn't raise.
    exists = conn.execute(
        sql_text("SELECT 1 FROM chats WHERE chat_id = :chat_id"), {"chat_id": chat_id}
    ).first()
    if not exists:
        raise RuntimeError(
            f"upsert_chat: chat_id={chat_id!r} is still absent after insert "
            f"with no exception raised - unexpected. (chat_type={chat_type!r}, name={name!r})"
        )


def merge_chat(conn: Connection, old_chat_id: int, new_chat_id: int) -> None:
    """
    Move all messages from old_chat_id to new_chat_id, then remove the old chats row.

    Rows that collide with an existing (tg_message_id, chat_id) row under new_chat_id - the same message archived twice under both IDs before this mapping existed
    - are deleted outright: backfilled rows never carry richer edit/deletion history than the surviving row already has, so there's nothing worth keeping separately.

    The bulk UPDATE below moves every row EXCEPT ones that would collide
    (a NOT EXISTS guard, checked before the move) - the Postgres equivalent of SQLite's UPDATE OR IGNORE, which has no direct Postgres counterpart.
    SQLite's OR IGNORE silently skipped just the colliding rows within one statement;
    NOT EXISTS achieves the identical end state
    (colliding rows are left behind under old_chat_id, to be caught and deleted by the leftover cleanup right below) without needing a per-row loop.

    Called automatically by record_chat_migration() right after a migration is recorded, so most migrations are cleaned up within moments of detection.
    Also safe to call directly (e.g. from merge_migrated_chats.py) to retry a mapping that didn't fully merge the first time - it's idempotent.
    """
    try:
        cursor = conn.execute(
            sql_text("""
                UPDATE messages m SET chat_id = :new_chat_id
                WHERE m.chat_id = :old_chat_id
                AND NOT EXISTS (
                    SELECT 1 FROM messages m2
                    WHERE m2.chat_id = :new_chat_id AND m2.tg_message_id = m.tg_message_id
                )
                """),
            {"new_chat_id": new_chat_id, "old_chat_id": old_chat_id},
        )
        moved = cursor.rowcount
        conn.commit()

        leftover = conn.execute(
            sql_text("SELECT id FROM messages WHERE chat_id = :old_chat_id"),
            {"old_chat_id": old_chat_id},
        ).fetchall()
        for (msg_id,) in leftover:
            conn.execute(
                sql_text("DELETE FROM message_edits WHERE message_id = :id"),
                {"id": msg_id},
            )
            conn.execute(
                sql_text("DELETE FROM message_deletions WHERE message_id = :id"),
                {"id": msg_id},
            )
            conn.execute(
                sql_text("DELETE FROM messages WHERE id = :id"), {"id": msg_id}
            )
        if leftover:
            conn.commit()

        still_remaining = conn.execute(
            sql_text("SELECT COUNT(*) FROM messages WHERE chat_id = :old_chat_id"),
            {"old_chat_id": old_chat_id},
        ).scalar()

        if still_remaining == 0:
            conn.execute(
                sql_text("DELETE FROM chats WHERE chat_id = :old_chat_id"),
                {"old_chat_id": old_chat_id},
            )
            conn.commit()
            logger.info(
                f"Merged chat {old_chat_id} -> {new_chat_id}: moved {moved}, "
                f"removed {len(leftover)} duplicate leftovers, old chat row removed."
            )
        else:
            logger.warning(
                f"Chat {old_chat_id} -> {new_chat_id}: still has {still_remaining} rows "
                f"after cleanup - needs manual review."
            )
    except Exception:
        conn.rollback()
        raise


def record_chat_migration(conn: Connection, old_chat_id: int, new_chat_id: int) -> None:
    """
    Record that old_chat_id has migrated to new_chat_id (basic group -> supergroup upgrade).

    ON CONFLICT DO NOTHING: if this migration was already recorded
    - e.g. both the MessageActionChatMigrateTo and MessageActionChannelMigrateFrom service messages fired for the same event,
    or backfill re-detects it on a later run - this is a no-op.

    Does not touch any existing chats/messages rows.
    resolve_chat_id() applies the mapping at write time going forward only;
    run merge_migrated_chats.py separately to fix up rows already stored under old_chat_id before this mapping existed.
    """
    if old_chat_id == new_chat_id:
        return
    try:
        conn.execute(
            sql_text(
                "INSERT INTO chat_migrations (old_chat_id, new_chat_id) VALUES (:old_chat_id, :new_chat_id) "
                "ON CONFLICT (old_chat_id) DO NOTHING"
            ),
            {"old_chat_id": old_chat_id, "new_chat_id": new_chat_id},
        )
        _commit(conn)
    except Exception:
        conn.rollback()
        raise
    logger.info(f"Recorded chat migration: {old_chat_id} -> {new_chat_id}.")

    # A blocked basic group must stay blocked once it becomes a supergroup - see _move_blocklist_rule().
    _move_blocklist_rule(conn, old_chat_id, new_chat_id)
    # Likewise a message ignore rule limited to that group - see _move_ignore_rule_chats().
    _move_ignore_rule_chats(conn, old_chat_id, new_chat_id)

    # Fold any pre-existing rows under old_chat_id in immediately, rather than waiting for a manual merge_migrated_chats.py run.
    # Safe every time - merge_chat() is a no-op if old_chat_id already has nothing left.
    merge_chat(conn, old_chat_id, new_chat_id)


# ---------------------------------------------------------------------------
# Ingest blocklist (chats the owner chose not to archive)
# ---------------------------------------------------------------------------
# Policy and the "why" live in handlers/ingest_filter.py; the table's shape and the no-foreign-key decision in db/schema.py.
# Every rule is keyed by the CANONICAL chat id (resolve_chat_id()), the same id insert_message() would store the message under -
# so "is this message blocked?" and "which chat would it be written to?" can never disagree, even for a group that has since been upgraded.


def is_chat_blocked(conn: Connection, chat_id: int) -> bool:
    """
    True if messages from `chat_id` must not be archived.

    Called by the live handlers (once per event, BEFORE any Telegram entity lookup or database write) and by backfill.py (once per chat).
    `chat_id` may be an old, pre-migration id: it is canonicalized first, exactly as insert_message() does.

    An archive that predates the blocklist migration has no table. That can only mean no rules exist (nobody could have created one),
    so this answers False - the same behaviour as before the feature existed - and warns ONCE that the archive needs updating (`python scripts/migrate_archives.py`).
    Any OTHER database error propagates: the caller must then skip the message rather than guess (handlers/ingest_filter.py).
    """
    global _blocklist_table_missing_warned
    try:
        canonical = resolve_chat_id(conn, chat_id)
        row = conn.execute(
            sql_text("SELECT 1 FROM ingest_blocked_chats WHERE chat_id = :chat_id"),
            {"chat_id": canonical},
        ).first()
    except ProgrammingError as exc:
        # A failed statement aborts the whole Postgres transaction - release it before this connection is used (or returned to the pool) again.
        conn.rollback()
        if not is_undefined_table_error(exc):
            raise
        if not _blocklist_table_missing_warned:
            _blocklist_table_missing_warned = True
            logger.warning(
                "This archive has no ingest_blocked_chats table yet, so no chat can be blocked. "
                "Run `python scripts/migrate_archives.py` (see RUNBOOK.md) to update it and enable the blocklist."
            )
        return False
    return row is not None


def block_chat(conn: Connection, chat_id: int, name: str | None, commit: bool = True) -> bool:
    """
    Add a chat to the blocklist. Returns True if it was newly blocked, False if it already was (the existing rule, and its name, are left alone).

    `name` is copied into the rule so the list stays readable after the chat's own row is gone - see db/schema.py's comment on the table.
    Only stops FUTURE archiving: messages already stored stay where they are (removing them is a separate, destructive action).
    """
    chat_id = resolve_chat_id(conn, chat_id)
    try:
        row = conn.execute(
            sql_text(
                "INSERT INTO ingest_blocked_chats (chat_id, name) VALUES (:chat_id, :name) "
                "ON CONFLICT (chat_id) DO NOTHING RETURNING chat_id"
            ),
            {"chat_id": chat_id, "name": name},
        ).first()
        if commit:
            _commit(conn)
    except Exception:
        conn.rollback()
        raise
    return row is not None


def unblock_chat(conn: Connection, chat_id: int, commit: bool = True) -> bool:
    """
    Remove a chat from the blocklist. Returns True if a rule was removed, False if the chat was not blocked.
    Archiving resumes from the next message - nothing that arrived while it was blocked can be recovered (it was never stored).
    """
    chat_id = resolve_chat_id(conn, chat_id)
    try:
        row = conn.execute(
            sql_text("DELETE FROM ingest_blocked_chats WHERE chat_id = :chat_id RETURNING chat_id"),
            {"chat_id": chat_id},
        ).first()
        if commit:
            _commit(conn)
    except Exception:
        conn.rollback()
        raise
    return row is not None


# ---------------------------------------------------------------------------
# Message ignore rules (text phrases that keep a message out of the archive)
# ---------------------------------------------------------------------------
# Policy in handlers/ingest_filter.py, matching semantics in utils/text_matching.py, table shape in db/schema.py.


def get_ignore_patterns(conn: Connection, chat_id: int) -> list[str]:
    """
    The folded phrases (ingest_ignore_rules.pattern_key) that apply to messages of `chat_id`: every "all chats" rule plus every rule limited to this chat.

    Called by the live handlers (once per plain-text message) and by backfill.py (once per chat); the caller compares them with utils.text_matching.matches_any().
    `chat_id` may be an old, pre-migration id: it is canonicalized first, exactly as is_chat_blocked() does.
    Returns only keys, never the original text of a rule, and nothing here logs a rule.

    An archive that predates the ignore-rule migration has no tables, which can only mean no rules exist,
    so this answers [] (archiving as before) and warns ONCE that the archive needs updating.
    Any database error on an archive that does have them propagates: the caller must then skip the message rather than guess.
    """
    global _ignore_rules_table_missing_warned
    if not _ignore_rules_ready(conn):
        if not _ignore_rules_table_missing_warned:
            _ignore_rules_table_missing_warned = True
            logger.warning(
                "This archive has no ingest_ignore_rules table yet, so no message can be ignored by a rule. "
                "Run `python scripts/migrate_archives.py` (see RUNBOOK.md) to update it and enable ignore rules."
            )
        return []
    try:
        canonical = resolve_chat_id(conn, chat_id)
        rows = conn.execute(
            sql_text(
                "SELECT r.pattern_key FROM ingest_ignore_rules r "
                "WHERE r.all_chats OR EXISTS ("
                "  SELECT 1 FROM ingest_ignore_rule_chats c WHERE c.rule_id = r.id AND c.chat_id = :chat_id"
                ")"
            ),
            {"chat_id": canonical},
        ).all()
    except Exception:
        # A failed statement aborts the whole Postgres transaction - release it before this connection is used (or returned to the pool) again.
        conn.rollback()
        raise
    return [row[0] for row in rows]


def add_ignore_rule(
    conn: Connection,
    pattern: str,
    all_chats: bool,
    chats: Sequence[tuple[int, str | None]] = (),
    commit: bool = True,
) -> int | None:
    """
    Create a rule and (unless it is an "all chats" rule) the rows that limit it to `chats`, as one transaction. Returns the new rule's id.

    Returns None, writing nothing, if a rule with the same phrase already exists (compared folded: "Тривога" and "тривога" are one rule).
    The caller (api/routes/ingest.py) is responsible for the limits and for passing CANONICAL chat ids (resolve_chat_id()) with their current names;
    an "all chats" rule must come with no chats, a limited one with at least one - checked there, since it is a request error rather than a data error.
    """
    key = fold(pattern)
    try:
        row = conn.execute(
            sql_text(
                "INSERT INTO ingest_ignore_rules (pattern, pattern_key, all_chats) VALUES (:pattern, :key, :all_chats) "
                "ON CONFLICT (pattern_key) DO NOTHING RETURNING id"
            ),
            {"pattern": pattern, "key": key, "all_chats": all_chats},
        ).first()
        if row is None:
            conn.rollback()
            return None
        rule_id = int(row[0])
        if chats:
            conn.execute(
                sql_text("INSERT INTO ingest_ignore_rule_chats (rule_id, chat_id, name) VALUES (:rule_id, :chat_id, :name)"),
                [{"rule_id": rule_id, "chat_id": chat_id, "name": name} for chat_id, name in chats],
            )
        if commit:
            _commit(conn)
    except Exception:
        conn.rollback()
        raise
    return rule_id


def remove_ignore_rule(conn: Connection, rule_id: int, commit: bool = True) -> bool:
    """Delete a rule (its chat rows go with it, ON DELETE CASCADE).
    Returns False if there was no such rule.
    Messages are archived again from the next one on."""
    try:
        row = conn.execute(
            sql_text("DELETE FROM ingest_ignore_rules WHERE id = :rule_id RETURNING id"),
            {"rule_id": rule_id},
        ).first()
        if commit:
            _commit(conn)
    except Exception:
        conn.rollback()
        raise
    return row is not None


def _move_ignore_rule_chats(conn: Connection, old_chat_id: int, new_chat_id: int) -> None:
    """
    Carry the chat scope of ignore rules over when a basic group becomes a supergroup (record_chat_migration()).

    Same reasoning as _move_blocklist_rule(): the upgrade gives the chat a brand-new id, and a rule limited to the old id would stop applying
    (get_ignore_patterns() canonicalizes to the NEW id before looking), so the announcements it was meant to keep out would start being archived.
    Rows are MOVED, not copied; a rule that already lists the new id keeps that row and the old one is dropped.

    Does nothing on an archive without the tables (see get_ignore_patterns()): there is nothing to move.
    """
    if not _ignore_rules_ready(conn):
        return
    try:
        conn.execute(
            sql_text(
                "INSERT INTO ingest_ignore_rule_chats (rule_id, chat_id, name) "
                "SELECT rule_id, :new_chat_id, name FROM ingest_ignore_rule_chats WHERE chat_id = :old_chat_id "
                "ON CONFLICT (rule_id, chat_id) DO NOTHING"
            ),
            {"old_chat_id": old_chat_id, "new_chat_id": new_chat_id},
        )
        conn.execute(
            sql_text("DELETE FROM ingest_ignore_rule_chats WHERE chat_id = :old_chat_id"),
            {"old_chat_id": old_chat_id},
        )
        _commit(conn)
    except Exception:
        conn.rollback()
        raise


def record_read_inboxes(conn: Connection, positions: Sequence[tuple[int, int]]) -> bool:
    """
    Remember how far the owner has read each chat in Telegram: `positions` is (chat_id, read_inbox_max_id) pairs.
    Returns False when nothing could be stored because the archive predates the column (warned about once; `python scripts/migrate_archives.py` fixes it), True otherwise.

    Three rules, each one a way this could silently go wrong:
      - Only chats the archive ALREADY holds are updated.
        A position for a chat with no row is dropped, not turned into an empty chat:
        that would put chats in the list that were never archived (a blocked chat above all).
      - The value only moves FORWARD.
        Telegram's read position never goes back, so an older report that arrives late (or a dialog list fetched before a newer live event) must not pull the bar back up.
        Equal or lower values change nothing, and write nothing.
      - The chat id is NOT canonicalized (resolve_chat_id) like everywhere else.
        A report under the id of a group that has since become a supergroup counts message ids of the OLD numbering;
        writing it onto the new chat would draw the bar in the wrong place.
        That chat's row was merged away, so such a report simply matches nothing.
    Read-only towards Telegram: this stores what Telegram reported and sends nothing back.
    """
    global _read_state_missing_warned
    if not positions:
        return True
    if not chats_have_read_state(conn):
        if not _read_state_missing_warned:
            _read_state_missing_warned = True
            logger.warning(
                "This archive predates the read-position column (chats.read_inbox_max_id), so the 'Unread messages' bar cannot be kept up to date. "
                "Run `python scripts/migrate_archives.py` (see RUNBOOK.md, 'Updating existing archives') and restart the archiver."
            )
        return False
    try:
        conn.execute(
            sql_text(
                "UPDATE chats SET read_inbox_max_id = :max_id "
                "WHERE chat_id = :chat_id AND (read_inbox_max_id IS NULL OR read_inbox_max_id < :max_id)"
            ),
            [{"chat_id": chat_id, "max_id": max_id} for chat_id, max_id in positions],
        )
        _commit(conn)
    except Exception:
        conn.rollback()
        raise
    return True


def record_read_inbox(conn: Connection, chat_id: int, max_id: int) -> bool:
    """One chat's read position (see record_read_inboxes(), whose rules apply)."""
    return record_read_inboxes(conn, [(chat_id, max_id)])


def dismiss_unread(conn: Connection, chat_id: int, up_to: int) -> bool | None:
    """
    The owner pressed "Dismiss" on a chat's "Unread messages" bar: treat every message with a Telegram id up to `up_to` as read, in TeleVault only.

    Returns True when the chat exists and the dismissal is stored (it may already have been there), None when there is no such chat.
    The caller checks chats_have_unread_dismissal() first: on an archive that has not been migrated (e4a8c2b6d913) the column does not exist.

    Rules, each one a way this could silently go wrong:
      - `up_to` is clamped to the newest message the archive holds for the chat.
        A larger number would pre-dismiss messages that have not arrived yet, so they would never show as unread.
        (The page sends the newest message it is showing; a message that arrived after that stays unread.)
      - The value only moves FORWARD, like the read position: dismissing an older place never brings back a bar the owner already dismissed.
      - A chat with no archived messages has nothing to dismiss; the call succeeds and stores nothing.
    Sends nothing to Telegram and marks nothing as read there: the number lives in this archive and nowhere else.
    """
    try:
        exists = conn.execute(sql_text("SELECT 1 FROM chats WHERE chat_id = :chat_id"), {"chat_id": chat_id}).first() is not None
        if not exists:
            conn.rollback()
            return None
        conn.execute(
            sql_text(
                # LEAST() ignores a NULL argument, so "no messages" (newest IS NULL) is excluded explicitly, not by the clamp.
                "UPDATE chats SET unread_dismissed_id = LEAST(:up_to, target.newest) "
                "FROM (SELECT MAX(tg_message_id) AS newest FROM messages WHERE chat_id = :chat_id) AS target "
                "WHERE chats.chat_id = :chat_id AND target.newest IS NOT NULL "
                "AND (chats.unread_dismissed_id IS NULL OR chats.unread_dismissed_id < LEAST(:up_to, target.newest))"
            ),
            {"chat_id": chat_id, "up_to": up_to},
        )
        _commit(conn)
    except Exception:
        conn.rollback()
        raise
    return True


def set_chat_pinned(conn: Connection, chat_id: int, pinned: bool, max_pinned: int) -> Literal["ok", "not_found", "too_many"]:
    """
    Pin a chat to the top of TeleVault's lists, or take the pin off.
    TeleVault only: nothing is sent to Telegram.

    "ok"         done (pinning an already pinned chat keeps its original time, unpinning a chat that is not pinned is a no-op)
    "not_found"  no such chat
    "too_many"   `max_pinned` chats are already pinned and this one is not among them
    The caller checks chats_have_pinning() first: on an archive that has not been migrated (l9a4d6f2b571) the column does not exist.

    The limit is checked and written in two statements, so two requests at the very same moment could leave one pin over it.
    That is harmless (one owner, a soft shortcut list, still bounded) and not worth a table lock.
    """
    try:
        row = conn.execute(sql_text("SELECT pinned_at IS NOT NULL FROM chats WHERE chat_id = :chat_id"), {"chat_id": chat_id}).first()
        if row is None:
            conn.rollback()
            return "not_found"
        if pinned and not row[0]:
            count = conn.execute(sql_text("SELECT COUNT(*) FROM chats WHERE pinned_at IS NOT NULL")).scalar() or 0
            if count >= max_pinned:
                conn.rollback()
                return "too_many"
        conn.execute(
            sql_text("UPDATE chats SET pinned_at = CASE WHEN :pinned THEN COALESCE(pinned_at, now()) ELSE NULL END WHERE chat_id = :chat_id"),
            {"pinned": pinned, "chat_id": chat_id},
        )
        _commit(conn)
    except Exception:
        conn.rollback()
        raise
    return "ok"


def record_read_outboxes(conn: Connection, positions: Sequence[tuple[int, int]]) -> bool:
    """
    Remember how far the OTHER person has read the owner's messages: `positions` is (chat_id, read_outbox_max_id) pairs.
    The counterpart of record_read_inboxes() (which is how far the OWNER has read), with the same rules plus one:
      - PRIVATE chats only.
        A group's or channel's position is dropped here, in the database layer, whatever a caller passes:
        a group would mean following many people's reading (flood limits, legal exposure - the owner decided against it).
      - Only chats the archive already holds, and only moving forward (an older report that arrives late must not take a check mark back).
    Returns False when nothing could be stored because the archive predates the column (warned about once), True otherwise.
    Read-only towards Telegram: this stores what Telegram reported and sends nothing, so nobody sees a read receipt of ours.
    """
    global _read_outbox_missing_warned
    if not positions:
        return True
    if not chats_have_read_outbox(conn):
        if not _read_outbox_missing_warned:
            _read_outbox_missing_warned = True
            logger.warning(
                "This archive predates the read-receipt column (chats.read_outbox_max_id), so the check marks on your messages cannot be kept up to date. "
                "Run `python scripts/migrate_archives.py` (see RUNBOOK.md, 'Updating existing archives') and restart the archiver."
            )
        return False
    try:
        conn.execute(
            sql_text(
                "UPDATE chats SET read_outbox_max_id = :max_id "
                "WHERE chat_id = :chat_id AND chat_type = 'private' AND (read_outbox_max_id IS NULL OR read_outbox_max_id < :max_id)"
            ),
            [{"chat_id": chat_id, "max_id": max_id} for chat_id, max_id in positions],
        )
        _commit(conn)
    except Exception:
        conn.rollback()
        raise
    return True


def record_read_outbox(conn: Connection, chat_id: int, max_id: int) -> bool:
    """One chat's outbox position (see record_read_outboxes(), whose rules apply)."""
    return record_read_outboxes(conn, [(chat_id, max_id)])


def record_archive_owner(conn: Connection, owner_id: int, commit: bool = True) -> None:
    """
    Remember which Telegram account this archive belongs to (db/schema.py's archive_owner: one row, overwritten).

    Called by the archiver at start-up with the id Telegram reported for the logged-in account.
    It is what lets the web UI tell the owner's messages from everybody else's without any per-message flag (see the table's comment).
    Idempotent: a restart with the same account only refreshes `recorded_at`.

    Raises ProgrammingError (undefined table) on an archive that predates the migration - the caller decides whether that is fatal
    (main.py logs a warning and carries on: archiving matters more than the colour of a bubble).
    """
    try:
        conn.execute(
            sql_text(
                "INSERT INTO archive_owner (singleton, owner_id) VALUES (TRUE, :owner_id) "
                "ON CONFLICT (singleton) DO UPDATE SET owner_id = EXCLUDED.owner_id, recorded_at = now()"
            ),
            {"owner_id": owner_id},
        )
        if commit:
            _commit(conn)
    except Exception:
        conn.rollback()
        raise


# ---------------------------------------------------------------------------
# Retention (automatic deletion of old archived messages)
# ---------------------------------------------------------------------------
# The policy is a setting (db/schema.py's retention_policy); utils/retention_rules.py holds its safeguards; retention.py is the job that applies it.
# The functions here are the database half.
# Deleting is IRREVERSIBLE, so every one of them is built so that "nothing happened" is the safe failure.


# ---------------------------------------------------------------------------
# Media download queue (media_downloader.py)
# ---------------------------------------------------------------------------
# The queue IS the message_media table: a row with status 'pending' is a job.
# Keeping it in the database (rather than in memory) means a restart, a crash or a flood wait loses nothing -
# the next archiver run simply finds the same rows still pending.
# One archiver runs per account, so a job needs no locking.


def pending_media_watermark(conn: Connection) -> int | None:
    """The highest id among the files still waiting for their download, or None when nothing waits (or the archive has no message_media table yet).
    The downloader works in id order, so "everything up to this id is settled" means the backlog that existed at this moment is done."""
    if not _message_media_ready(conn):
        conn.rollback()
        return None
    value = conn.execute(sql_text("SELECT MAX(id) FROM message_media WHERE status = 'pending'")).scalar()
    conn.rollback()
    return int(value) if value is not None else None


def pending_media_up_to(conn: Connection, watermark: int) -> int:
    """How many files with an id at or below `watermark` still wait (a re-queued one counts again).
    Served by idx_message_media_status."""
    value = conn.execute(sql_text("SELECT COUNT(*) FROM message_media WHERE status = 'pending' AND id <= :w"), {"w": watermark}).scalar()
    conn.rollback()
    return int(value or 0)


def next_pending_media(conn: Connection) -> dict[str, Any] | None:
    """
    The oldest message_media row still waiting for its download, with what the downloader needs to fetch it, or None when the queue is empty
    (also None on an archive that has no message_media table yet).
    Oldest first: fair, and a burst of photos arrives in the order it was sent.
    Served by idx_message_media_status.
    """
    if not _message_media_ready(conn):
        conn.rollback()
        return None
    row = (
        conn.execute(
            sql_text(
                "SELECT mm.id AS media_id, mm.kind, mm.size_bytes, m.chat_id, m.tg_message_id "
                "FROM message_media mm JOIN messages m ON m.id = mm.message_id "
                "WHERE mm.status = 'pending' ORDER BY mm.id LIMIT 1"
            )
        )
        .mappings()
        .first()
    )
    conn.rollback()  # end the read-only transaction; nothing here must stay open while a download runs
    return dict(row) if row is not None else None


def stored_media_bytes(conn: Connection) -> int:
    """Bytes of every file this account has stored so far - what the per-account disk limit is measured against."""
    total = conn.execute(sql_text("SELECT COALESCE(SUM(size_bytes), 0) FROM message_media WHERE status = 'stored'")).scalar()
    if edit_tracking_ready(conn):
        # The files kept for earlier versions of edited messages take disk too.
        total = int(total or 0) + int(conn.execute(sql_text("SELECT COALESCE(SUM(size_bytes), 0) FROM message_media_history WHERE status = 'stored'")).scalar() or 0)
    conn.rollback()
    return int(total or 0)


def finish_media(
    conn: Connection,
    media_id: int,
    status: str,
    *,
    file_path: str | None = None,
    mime_type: str | None = None,
    size_bytes: int | None = None,
    file_name: str | None = None,
) -> bool:
    """
    Settle a pending job: record what became of its file (`status`, see db/schema.py's message_media for the meanings).
    `size_bytes` replaces the declared size only when given (the real size of a stored file); a refused file keeps the size Telegram declared.
    `file_name` is the sender's file name, already cleaned (utils.media_files.clean_file_name); ignored on an archive without the column.

    Returns False when no pending row was changed: the message was deleted from the archive while the file was downloading
    (ON DELETE CASCADE removed the row), or another process settled it first.
    The caller then owns a file nobody refers to and must delete it.
    """
    row = conn.execute(
        sql_text(
            "UPDATE message_media SET status = :status, file_path = :file_path, mime_type = :mime_type, "
            f"size_bytes = COALESCE(:size_bytes, size_bytes){', file_name = :file_name' if media_has_file_name(conn) else ''} "
            "WHERE id = :id AND status = 'pending' RETURNING id"
        ),
        {
            "id": media_id,
            "status": status,
            "file_path": file_path,
            "mime_type": mime_type,
            "size_bytes": size_bytes,
            **({"file_name": file_name} if media_has_file_name(conn) else {}),
        },
    ).first()
    _commit(conn)
    return row is not None


def add_missing_media_row(
    conn: Connection,
    tg_message_id: int,
    chat_id: int,
    kind: str,
    size_bytes: int | None,
    commit: bool = True,
    skip: bool = False,
    media_tg_id: int | None = None,
) -> bool:
    """
    Give an ALREADY archived message its message_media row when it has none, and say whether a row was added (or a 'skipped' one queued, see below).

    Why it exists: a message archived before media archiving existed (or while its chat was blocked from downloads) is a text-only row,
    and the archive never recorded that it also carried a file.
    A history walk that ignores the "already covered" marker (backfill.py --full) meets that message again, sees its file, and calls this.
    The message itself is NOT touched (no text, date or edit state is overwritten), and a row that exists - pending, stored or refused - is never reset
    (use requeue_media() for that, deliberately).
    The one exception is a 'skipped' row (set aside by a "text only" backfill):
    a later call that is not itself `skip` turns it 'pending' - unless the owner has switched that file type off -
    because fetching those files is precisely what the second run is for.
    Does nothing for a message that is not in the archive (insert_message() is the way in) and on an archive without the message_media table.

    `skip` records it as 'skipped' instead of 'pending', exactly as for insert_message().
    commit=False lets the backfill batch it with the messages around it, like insert_message().
    """
    if not _message_media_ready(conn):
        conn.rollback()
        return False
    fingerprint = edit_tracking_ready(conn)
    try:
        added = conn.execute(
            sql_text(
                f"INSERT INTO message_media (message_id, kind, size_bytes, status{', tg_media_id' if fingerprint else ''}) "
                f"SELECT id, :kind, :size_bytes, {_initial_media_status_sql(conn)}{', :tg_media_id' if fingerprint else ''} FROM messages "
                "WHERE tg_message_id = :tg_message_id AND chat_id = :chat_id "
                # A file a "text only" run set aside is exactly what a later "files" run is for:
                # queue it, unless this run is itself text-only or the owner has switched the kind off.
                # Every other existing row (pending, stored, refused) is left alone.
                "ON CONFLICT (message_id) DO UPDATE SET status = 'pending' "
                f"WHERE message_media.status = 'skipped' AND NOT CAST(:skip AS boolean) AND NOT {_kind_is_off_sql(conn)}"
            ),
            {
                "kind": kind,
                "size_bytes": size_bytes,
                "skip": skip,
                "tg_message_id": tg_message_id,
                "chat_id": resolve_chat_id(conn, chat_id),
                **({"tg_media_id": media_tg_id} if fingerprint else {}),
            },
        ).rowcount
        if commit:
            _commit(conn)
    except Exception:
        conn.rollback()
        raise
    return added > 0


MEDIA_KINDS = ("photo", "video", "voice", "audio", "document")
# What the Settings -> Files switches cover: the file kinds plus the message text ("text" is not a file kind and never appears in message_media).
POLICY_KINDS = MEDIA_KINDS + ("text",)


def get_media_policy(conn: Connection) -> dict[str, bool]:
    """
    Which file types this archive stores: {kind: True/False} for every kind (False = switched off in Settings -> Files).
    An empty media_skipped_kinds table - the default - means everything is stored.

    Raises ProgrammingError (undefined table) on an archive that predates the migration; the route turns that into 409 `archive_outdated`.
    """
    off = {row[0] for row in conn.execute(sql_text("SELECT kind FROM media_skipped_kinds"))}
    return {kind: kind not in off for kind in POLICY_KINDS}


def save_media_policy(conn: Connection, enabled: Sequence[str], *, text: bool = True) -> dict[str, int]:
    """
    Store which file types to keep (`enabled`; every other kind is switched off) and bring the download queue in line AT ONCE, in one transaction:

    * waiting ('pending') files of a switched-off kind become 'skipped' - the downloader would otherwise still fetch them;
    * 'skipped' files of a kind that is on become 'pending' - switching a type back on is how the owner asks for the files that were withheld.
      That includes files a "text only" backfill recorded, so one account-wide rule decides what is stored.
    Files already 'stored' are never touched: switching a type off stops NEW downloads, it does not delete anything.

    Returns {"skipped": n, "queued": m}: how many waiting files each change affected.
    `text` is the Text switch (Settings -> Files): False means new messages are recorded without their words (insert_message()); it is not a file kind,
    so it is a separate argument and callers that only know file kinds keep the text on.
    It only affects NEW messages: words already stored stay, and words that were withheld cannot be brought back by switching it on again.

    Raises ValueError for an unknown kind.
    Raises ProgrammingError on an archive that predates the migration (see get_media_policy()).
    Raises LookupError when `text` is False on an archive that lacks migration i6d0f4b8c137 (the route answers 409 "archive_outdated").
    """
    wanted = tuple(dict.fromkeys(enabled))
    unknown = [kind for kind in wanted if kind not in MEDIA_KINDS]
    if unknown:
        raise ValueError(f"Unknown file type {unknown!r}; allowed: {MEDIA_KINDS!r}")
    off = [kind for kind in MEDIA_KINDS if kind not in wanted]
    text_off = not text
    if text_off and not edit_tracking_ready(conn):
        conn.rollback()
        raise LookupError("the Text switch needs migration i6d0f4b8c137")
    try:
        conn.execute(sql_text("DELETE FROM media_skipped_kinds"))
        stored_off = off + (["text"] if text_off else [])
        if stored_off:
            conn.execute(sql_text("INSERT INTO media_skipped_kinds (kind) SELECT unnest(CAST(:off AS text[]))"), {"off": stored_off})
        skipped = conn.execute(
            sql_text("UPDATE message_media SET status = 'skipped' WHERE status = 'pending' AND kind = ANY(:off)"), {"off": off}
        ).rowcount
        queued = conn.execute(
            sql_text("UPDATE message_media SET status = 'pending' WHERE status = 'skipped' AND kind = ANY(:on)"), {"on": list(wanted)}
        ).rowcount
        _commit(conn)
    except Exception:
        conn.rollback()
        raise
    return {"skipped": skipped, "queued": queued}


# The outcomes that can be tried again. 'unavailable' is deliberately absent: Telegram no longer has the file, so asking again only costs traffic.
# 'too_large' and 'disk_full' are retried after the owner raised a limit (MEDIA_MAX_FILE_MB / MEDIA_ACCOUNT_LIMIT_GB);
# 'failed' is a download that broke for some other reason.
RETRYABLE_MEDIA_STATUSES = ("too_large", "disk_full", "failed")


def requeue_media(conn: Connection, statuses: Sequence[str] = RETRYABLE_MEDIA_STATUSES) -> int:
    """
    Put refused or failed files back in the download queue ('pending'); returns how many rows were requeued.

    The file-type choice still decides: a file of a kind that is switched off in Settings -> Files goes to 'skipped' instead (not counted in the result),
    exactly as a new file of that kind would.
    Without this, "Try again" downloaded files of a kind the owner had switched off.

    Only the statuses in RETRYABLE_MEDIA_STATUSES are accepted (ValueError otherwise): a stored file must never be queued again, and an
    'unavailable' one would only cost a request that cannot succeed.
    The declared size is kept, so a file that is still over a limit is refused again without any traffic (media_downloader.refusal()).
    Dismissed files (dismiss_media) ARE requeued - dismissing only hides the note - and lose their dismissed mark, so one that fails again is reported again.
    Files skipped for good (give_up_media) are never requeued.
    The live downloader (inside the archiver) picks the rows up; nothing is downloaded by this call.
    """
    wanted = tuple(dict.fromkeys(statuses))
    unknown = [status for status in wanted if status not in RETRYABLE_MEDIA_STATUSES]
    if unknown:
        raise ValueError(f"Cannot requeue media with status {unknown!r}; allowed: {RETRYABLE_MEDIA_STATUSES!r}")
    if not wanted or not _message_media_ready(conn):
        conn.rollback()
        return 0
    try:
        off = "kind IN (SELECT kind FROM media_skipped_kinds)" if media_policy_ready(conn) else "FALSE"
        clear = ", dismissed_at = NULL" if media_has_dismissed(conn) else ""
        keep = " AND given_up_at IS NULL" if media_has_given_up(conn) else ""
        outcomes = conn.execute(
            sql_text(
                f"UPDATE message_media SET status = CASE WHEN {off} THEN 'skipped' ELSE 'pending' END{clear} "
                f"WHERE status = ANY(:statuses){keep} RETURNING status"
            ),
            {"statuses": list(wanted)},
        ).scalars().all()
        count = outcomes.count("pending")
        _commit(conn)
    except Exception:
        conn.rollback()
        raise
    return count


def dismiss_media(conn: Connection) -> int:
    """
    Mark every refused or failed file that is not dismissed yet as dismissed ("Dismiss" in Settings -> Files); returns how many were newly dismissed.

    Why a mark and not a deletion: there is nothing to delete (these files were never stored),
    and the row is what lets the chat view say "too large (2.1 GB)" instead of pretending the message never had a file.
    So the status stays and Settings stops counting these files as a problem.
    "Try again" (requeue_media) still queues them, and "Show dismissed" lists them so single files can be skipped for good (give_up_media).
    Only RETRYABLE_MEDIA_STATUSES are touched - 'unavailable' is not listed in the card at all, and stored or waiting files are never dismissed.

    Raises LookupError on an archive that lacks the column (migration g4b8d2f6a915), so the route can ask for the migration;
    returns 0 on an archive without the message_media table.
    """
    if not _message_media_ready(conn):
        conn.rollback()
        return 0
    if not media_has_dismissed(conn):
        conn.rollback()
        raise LookupError("message_media.dismissed_at is missing")
    try:
        count = conn.execute(
            sql_text("UPDATE message_media SET dismissed_at = now() WHERE status = ANY(:statuses) AND dismissed_at IS NULL"),
            {"statuses": list(RETRYABLE_MEDIA_STATUSES)},
        ).rowcount
        _commit(conn)
    except Exception:
        conn.rollback()
        raise
    return count


def give_up_media(conn: Connection, message_ids: Sequence[int]) -> int:
    """
    Skip dismissed files for good ("Skip for good" in the "Show dismissed" list); returns how many were newly skipped.

    "Try again" never queues such a file; there is no button to undo it.
    The way back is to delete the chat's data and backfill it again, which records the file anew.
    Only files that are dismissed and still refused/failed count, so a stale list (the file was requeued or stored in the meantime) cannot give up a good file.
    `message_ids` are messages.id values, as the list returned them.

    Raises LookupError on an archive that lacks the columns (migrations g4b8d2f6a915 and h5c9e3a7b026).
    """
    if not message_ids or not _message_media_ready(conn):
        conn.rollback()
        return 0
    if not (media_has_dismissed(conn) and media_has_given_up(conn)):
        conn.rollback()
        raise LookupError("message_media.given_up_at is missing")
    try:
        count = conn.execute(
            sql_text(
                "UPDATE message_media SET given_up_at = now() WHERE message_id = ANY(:ids) AND status = ANY(:statuses) "
                "AND dismissed_at IS NOT NULL AND given_up_at IS NULL"
            ),
            {"ids": list(message_ids), "statuses": list(RETRYABLE_MEDIA_STATUSES)},
        ).rowcount
        _commit(conn)
    except Exception:
        conn.rollback()
        raise
    return count


def stop_pending_media(conn: Connection) -> int:
    """
    Take every file that is still waiting for its download out of the queue ('pending' -> 'skipped'); returns how many.

    This is the "Stop saving files" button of Settings -> Files.
    The file-type choice is left as it is, so files that arrive LATER are still queued; only what waits right now is withheld.
    A download that is running at that moment is withheld too: its row is still 'pending' until the file is finished, so it becomes 'skipped' here,
    and when the downloader then cannot record 'stored' it discards the half-fetched file (media_downloader.process_one). The same happens when
    save_media_policy() switches that file's kind off during its download.
    Nothing already stored is deleted or touched.
    Undoing it is what saving the file types again does: save_media_policy() puts 'skipped' files of every switched-on kind back in the queue.
    Returns 0 on an archive without the message_media table.
    """
    if not _message_media_ready(conn):
        conn.rollback()
        return 0
    try:
        count = conn.execute(sql_text("UPDATE message_media SET status = 'skipped' WHERE status = 'pending'")).rowcount
        _commit(conn)
    except Exception:
        conn.rollback()
        raise
    return count


def backfill_cooldown_remaining(conn: Connection, cooldown_seconds: int) -> int:
    """
    Whole seconds until a new backfill may start (0 = allowed now), for the "one backfill per cooldown period" rule.

    The period runs from the end of the account's most recent COMPLETED run (backfill_runs.finished_at), whatever chat it covered.
    Runs that were cancelled, stopped by a Telegram flood wait or that failed do not count: they did not finish the job,
    so starting again is the same run resuming (the walk continues from each chat's marker) rather than a second run.
    A run still in progress does not count either - it is refused on its own grounds before this is asked.
    `cooldown_seconds` <= 0 switches the rule off.

    The database's own clock does the arithmetic (finished_at was written by it), so a skewed clock on the API host changes nothing.
    Ends its own read transaction.
    """
    if cooldown_seconds <= 0:
        return 0
    remaining = conn.execute(
        sql_text(
            "SELECT GREATEST(0, CEIL(EXTRACT(EPOCH FROM (MAX(finished_at) - now())) + :cooldown)) "
            "FROM backfill_runs WHERE status = 'completed'"
        ),
        {"cooldown": cooldown_seconds},
    ).scalar()
    conn.rollback()
    return int(remaining or 0)


def retention_table_exists(conn: Connection) -> bool:
    """True when this archive has the retention_policy table (migration a9d2e5c7b814).
    A cheap catalogue lookup, never an error on an old archive."""
    return bool(conn.execute(sql_text("SELECT to_regclass('public.retention_policy') IS NOT NULL")).scalar())


def retention_cutoff(conn: Connection, months: int) -> datetime:
    """
    The moment before which a message counts as expired: now minus `months` calendar months, as the DATABASE computes it
    (one clock, and month arithmetic that knows a month is not 30 days).
    Compared with messages.date, i.e. when the message was SENT.
    """
    return conn.execute(sql_text("SELECT now() - make_interval(months => :months)"), {"months": months}).scalar_one()


def active_retention_cutoff(conn: Connection) -> datetime | None:
    """
    The cutoff of the ENABLED retention policy, or None when there is none (no table, no row, or switched off).
    Used by the backfill to skip messages the policy would delete again on its next run (otherwise a backfill would re-import what retention removed).
    Never raises on an archive that predates the migration.
    Ends its own read transaction.
    """
    if not retention_table_exists(conn):
        conn.rollback()
        return None
    row = conn.execute(sql_text("SELECT months FROM retention_policy WHERE singleton AND enabled")).first()
    cutoff = None if row is None else retention_cutoff(conn, int(row[0]))
    conn.rollback()
    return cutoff


def save_retention_policy(
    conn: Connection, *, enabled: bool, months: int, keep_deleted: bool, confirmed_messages: int | None
) -> None:
    """
    Store the owner's policy (insert or replace the single row) and stamp `updated_at`, which makes a run due at once and releases a 'blocked' one.

    `confirmed_messages` is the count the owner saw in the preview; pass None when the policy is being switched OFF (nothing was confirmed, nothing will run).
    The caller (the API) has already checked the confirmation against a fresh count - see utils/retention_rules.preview_is_stale().
    The previous run's outcome is kept for the settings card.
    """
    try:
        conn.execute(
            sql_text(
                "INSERT INTO retention_policy (singleton, enabled, months, keep_deleted, confirmed_messages) "
                "VALUES (TRUE, :enabled, :months, :keep_deleted, :confirmed) "
                "ON CONFLICT (singleton) DO UPDATE SET enabled = EXCLUDED.enabled, months = EXCLUDED.months, "
                "keep_deleted = EXCLUDED.keep_deleted, confirmed_messages = EXCLUDED.confirmed_messages, updated_at = now()"
            ),
            {"enabled": enabled, "months": months, "keep_deleted": keep_deleted, "confirmed": confirmed_messages},
        )
        _commit(conn)
    except Exception:
        conn.rollback()
        raise


def record_retention_run(conn: Connection, *, status: str, deleted: int, clear_confirmation: bool) -> None:
    """
    Write down what a run did (`status` 'ok' | 'blocked' | 'error'; `deleted` = how many messages it removed) and stamp `last_run_at`.
    `clear_confirmation` drops `confirmed_messages` once the confirmed first run has completed, so later runs use the steady-state limit.
    An 'error' or 'blocked' run keeps the confirmation: nothing was settled.
    """
    if status not in ("ok", "blocked", "error"):
        raise ValueError(f"unknown retention run status: {status!r}")
    try:
        conn.execute(
            sql_text(
                "UPDATE retention_policy SET last_run_at = now(), last_run_status = :status, last_run_deleted = :deleted, "
                "confirmed_messages = CASE WHEN :clear THEN NULL ELSE confirmed_messages END WHERE singleton"
            ),
            {"status": status, "deleted": deleted, "clear": clear_confirmation},
        )
        _commit(conn)
    except Exception:
        conn.rollback()
        raise


def refresh_chat_summaries(conn: Connection, chat_ids: Iterable[int]) -> None:
    """
    Recompute first_message_at, last_message_at and last_message_preview of the given chats from the messages that are LEFT.

    The counters trigger keeps message_count/edited_count/deleted_count right when rows are deleted (chats_counters_ad) but cannot know the new "last message",
    so after a purge a chat that lost every message still showed its old preview and sorted as recent - an empty chat with a last message in the list.
    A chat with no messages left gets NULLs (the list sorts such chats last and shows no preview).
    Commits itself; never raises (a stale preview must not turn a successful purge into a failed one) - it logs the exception type only.
    """
    ids = list(chat_ids)
    if not ids:
        return
    try:
        conn.execute(
            sql_text(
                """
                UPDATE chats c SET
                    first_message_at = (SELECT MIN(m.date) FROM messages m WHERE m.chat_id = c.chat_id),
                    last_message_at = (SELECT MAX(m.date) FROM messages m WHERE m.chat_id = c.chat_id),
                    last_message_preview = (
                        SELECT SUBSTR(m.text, 1, 80) FROM messages m WHERE m.chat_id = c.chat_id ORDER BY m.date DESC, m.id DESC LIMIT 1
                    )
                WHERE c.chat_id = ANY(:ids)
                """
            ),
            {"ids": ids},
        )
        _commit(conn)
    except Exception as exc:
        conn.rollback()
        logger.error("Could not refresh the chat list entries after a purge (%s); previews may be out of date.", type(exc).__name__)


def repair_stale_chat_summaries(conn: Connection) -> int:
    """
    One-time repair for chats emptied BEFORE refresh_chat_summaries() existed: no messages left (message_count = 0) but still a preview or dates.
    Recomputes just those chats and returns how many it fixed (0 on a healthy archive; the check is one scan of the small chats table).
    Called when the archiver starts (retention.retention_loop), so an old stale entry heals itself without a migration.
    """
    ids = [
        row[0]
        for row in conn.execute(
            sql_text(
                "SELECT chat_id FROM chats WHERE message_count = 0 "
                "AND (last_message_preview IS NOT NULL OR last_message_at IS NOT NULL OR first_message_at IS NOT NULL)"
            )
        )
    ]
    conn.rollback()
    refresh_chat_summaries(conn, ids)
    return len(ids)


def purge_expired_messages(conn: Connection, cutoff: datetime, *, keep_deleted: bool, limit: int) -> dict[str, Any]:
    """
    Delete messages sent before `cutoff`, in small batches (utils/validation.RETENTION_BATCH_SIZE), at most `limit` of them.
    Returns counts, plus `media_paths`: the stored files of the removed messages, for the CALLER to delete from the disk (utils.media_files).

    The caller has already decided the run is allowed (retention.py checks the limit against a count first); `limit` is the backstop that makes
    "more than allowed" impossible even if the data changes between that check and now.

    Each batch is its own short transaction: it picks the oldest expired messages (FOR UPDATE SKIP LOCKED: never waits on a row the archiver is editing),
    deletes their edit history and deletion snapshots first (no ON DELETE CASCADE on those), then the messages,
    and then any sender left without a message and without a display name of the owner's (labels and their name history are never removed here).
    The per-row counter trigger (chats_counters_ad) keeps the chat counters right; small batches keep it cheap.

    `keep_deleted=True` leaves messages flagged deleted alone: the policy then only forgets what Telegram still shows.
    Chats, the blocklist, the ignore rules and the owner's labels are never touched.

    A failure rolls back the CURRENT batch only;
    batches already committed stay (each is a consistent state) and the exception propagates, carrying nothing about the content.
    """
    if limit <= 0:
        return {"messages_deleted": 0, "edits_deleted": 0, "deletions_deleted": 0, "senders_deleted": 0}
    has_labels = bool(conn.execute(sql_text("SELECT to_regclass('public.sender_display_names') IS NOT NULL")).scalar())
    deleted_filter = "AND NOT is_deleted" if keep_deleted else ""
    label_guard = "AND NOT EXISTS (SELECT 1 FROM sender_display_names d WHERE d.sender_id = s.sender_id)" if has_labels else ""
    totals: dict[str, Any] = {"messages_deleted": 0, "edits_deleted": 0, "deletions_deleted": 0, "senders_deleted": 0}
    # Stored files of the messages removed, for the caller to delete from the disk (utils.media_files) - only those whose batch COMMITTED.
    media_paths: list[str] = []
    totals["media_paths"] = media_paths
    # Chats that lost messages: their list entry (first/last date, preview) must be recomputed afterwards, see refresh_chat_summaries().
    touched_chats: set[int] = set()
    try:
        while totals["messages_deleted"] < limit:
            batch = min(RETENTION_BATCH_SIZE, limit - totals["messages_deleted"])
            try:
                ids = [
                    row[0]
                    for row in conn.execute(
                        sql_text(
                            f"SELECT id FROM messages WHERE date < :cutoff {deleted_filter} ORDER BY date, id LIMIT :batch FOR UPDATE SKIP LOCKED"
                        ),
                        {"cutoff": cutoff, "batch": batch},
                    )
                ]
                if not ids:
                    conn.rollback()
                    break
                params = {"ids": ids}
                batch_paths = _stored_media_paths(conn, "m.id = ANY(:ids)", params)
                touched_chats.update(
                    row[0] for row in conn.execute(sql_text("SELECT DISTINCT chat_id FROM messages WHERE id = ANY(:ids)"), params)
                )
                totals["deletions_deleted"] += conn.execute(sql_text("DELETE FROM message_deletions WHERE message_id = ANY(:ids)"), params).rowcount
                totals["edits_deleted"] += conn.execute(sql_text("DELETE FROM message_edits WHERE message_id = ANY(:ids)"), params).rowcount
                # Messages and the senders that became unreferenced, in ONE statement (same reasoning as purge_chat()): the sender foreign key is checked
                # at the end of the statement, and `m.id <> ALL(:ids)` hides the rows this very statement deletes from the NOT EXISTS.
                result = conn.execute(
                    sql_text(
                        f"""
                        WITH gone AS (
                            DELETE FROM messages WHERE id = ANY(:ids) RETURNING sender_id
                        ),
                        candidates AS (
                            SELECT DISTINCT sender_id FROM gone WHERE sender_id IS NOT NULL
                        ),
                        orphans AS (
                            DELETE FROM senders s USING candidates c
                            WHERE s.sender_id = c.sender_id
                              AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.sender_id = s.sender_id AND m.id <> ALL(:ids))
                              {label_guard}
                            RETURNING s.sender_id
                        )
                        SELECT (SELECT COUNT(*) FROM gone), (SELECT COUNT(*) FROM orphans)
                        """
                    ),
                    params,
                ).one()
                conn.commit()
                media_paths.extend(batch_paths)
                totals["messages_deleted"] += int(result[0])
                totals["senders_deleted"] += int(result[1])
            except Exception:
                conn.rollback()
                raise
    finally:
        # Also after a failed batch: the batches that DID commit have already removed messages, and a stale preview would outlive them.
        if touched_chats:
            refresh_chat_summaries(conn, touched_chats)
    return totals


def _move_blocklist_rule(conn: Connection, old_chat_id: int, new_chat_id: int) -> None:
    """
    Carry a blocklist rule over when a basic group becomes a supergroup (record_chat_migration()).

    The upgrade gives the chat a brand-new id. Without this, a chat the person blocked would start being archived again the moment it was upgraded -
    exactly the kind of silent surprise a blocklist exists to prevent.
    The rule is MOVED, not copied: is_chat_blocked() canonicalizes through chat_migrations first,
    so a rule left on the old id would never be looked at again and would only show up as a duplicate in the list.
    If the new id is somehow blocked already, that rule wins and the old one is simply dropped.

    Tolerates an archive without the table (see is_chat_blocked()): nothing to move there.
    """
    try:
        conn.execute(
            sql_text(
                "INSERT INTO ingest_blocked_chats (chat_id, name, blocked_at) "
                "SELECT :new_chat_id, name, blocked_at FROM ingest_blocked_chats WHERE chat_id = :old_chat_id "
                "ON CONFLICT (chat_id) DO NOTHING"
            ),
            {"old_chat_id": old_chat_id, "new_chat_id": new_chat_id},
        )
        conn.execute(
            sql_text("DELETE FROM ingest_blocked_chats WHERE chat_id = :old_chat_id"),
            {"old_chat_id": old_chat_id},
        )
        _commit(conn)
    except ProgrammingError as exc:
        conn.rollback()
        if not is_undefined_table_error(exc):
            raise
    except Exception:
        conn.rollback()
        raise


def resolve_chat_id(conn: Connection, chat_id: int) -> int:
    """
    Canonicalize a chat_id through any recorded migration chain.

    Walks chat_migrations in case a chat migrated more than once (rare, but not assumed to be a single hop).
    Returns chat_id unchanged if nothing is recorded for it.
    """
    seen = {chat_id}
    current = chat_id
    while True:
        row = conn.execute(
            sql_text(
                "SELECT new_chat_id FROM chat_migrations WHERE old_chat_id = :current"
            ),
            {"current": current},
        ).first()
        if row is None:
            return current
        current = row[0]
        if current in seen:
            logger.warning(
                f"Migration cycle detected resolving chat_id {chat_id} - stopping at {current}."
            )
            return current
        seen.add(current)


# ---------------------------------------------------------------------------
# Senders
# ---------------------------------------------------------------------------


# Archives (by database name) known to have the sender_name_history table, so the existence probe in _name_history_ready() runs once per process.
# Only a positive answer is remembered: an archive that is migrated while the archiver runs starts recording on the very next message, no restart.
_archives_with_name_history: set[str] = set()


def _name_history_ready(conn: Connection) -> bool:
    """
    True when this archive has the sender_name_history table (migration a3f81c5d7e92).

    Probed with to_regclass() instead of "try it and catch undefined_table" on purpose:
    a failing statement is logged by Postgres as an ERROR for every message of an un-migrated archive, and it would abort the caller's open transaction.
    to_regclass() answers NULL quietly.
    Once the table is seen it is never probed again for that database in this process.
    """
    name = conn.engine.url.database or ""
    if name in _archives_with_name_history:
        return True
    present = conn.execute(sql_text("SELECT to_regclass('public.sender_name_history') IS NOT NULL")).scalar()
    if present:
        _archives_with_name_history.add(name)
    return bool(present)


# One statement does the whole "has this sender's name changed?" check, so it costs a single round trip and is atomic.
#   cur    : the latest KNOWN identity - the newest history row, else the senders row (history rows rank above it).
#   merged : what we now believe: a field we were given replaces the known one, a NULL (not provided) keeps it.
# A row is inserted only if `merged` differs from `cur`; IS DISTINCT FROM treats NULL as a value, so None -> "x" counts as a change and None -> None does not.
# CAST(... AS text) is needed because psycopg sends an untyped NULL parameter that Postgres cannot type inside COALESCE.
_RECORD_NAME_CHANGE_SQL = """
    WITH cur AS (
        SELECT username, first_name, last_name FROM (
            SELECT username, first_name, last_name, 1 AS prio, id AS ord
              FROM sender_name_history WHERE sender_id = :sender_id
            UNION ALL
            SELECT username, first_name, last_name, 0 AS prio, 0 AS ord
              FROM senders WHERE sender_id = :sender_id
        ) AS known
        ORDER BY prio DESC, ord DESC
        LIMIT 1
    ),
    merged AS (
        SELECT COALESCE(CAST(:username AS text), username)     AS username,
               COALESCE(CAST(:first_name AS text), first_name) AS first_name,
               COALESCE(CAST(:last_name AS text), last_name)   AS last_name,
               username AS old_username, first_name AS old_first_name, last_name AS old_last_name
          FROM cur
    )
    INSERT INTO sender_name_history (sender_id, username, first_name, last_name)
    SELECT :sender_id, username, first_name, last_name
      FROM merged
     WHERE (username, first_name, last_name) IS DISTINCT FROM (old_username, old_first_name, old_last_name)
"""


def _record_name_change(conn: Connection, sender_id: int, username: str | None, first_name: str | None, last_name: str | None) -> None:
    """
    Append a sender_name_history row if the sender is now known under a different name.
    Never raises: name history is a bonus and must not cost a message.

    Runs inside a SAVEPOINT so that if the write fails for any reason, only this statement is undone - the caller's transaction
    (typically upsert_chat + upsert_sender + insert_message, all with commit=False) stays alive and the message is still archived.
    Skipped entirely when nothing was provided (nothing to compare) or the archive has not been migrated yet.

    Two writers seeing the same new name at the same instant (live handler + edit handler) can each add the identical row.
    That is harmless (the history list just shows one more equal entry) and not worth a row lock:
    a lock on `senders` here would deadlock against purge_chat(), which holds the chat row and then deletes senders.
    """
    if username is None and first_name is None and last_name is None:
        return
    try:
        if not _name_history_ready(conn):
            return
        with conn.begin_nested():
            conn.execute(
                sql_text(_RECORD_NAME_CHANGE_SQL),
                {"sender_id": sender_id, "username": username, "first_name": first_name, "last_name": last_name},
            )
    except Exception:
        logger.warning("Could not record a name change for sender %s; the message is archived regardless.", sender_id, exc_info=True)


def upsert_sender(
    conn: Connection,
    sender_id: int,
    username: str | None,
    first_name: str | None,
    last_name: str | None,
    commit: bool = True,
) -> None:
    """
    Insert a sender record if it doesn't exist yet.
    Same rationale as upsert_chat - the `senders` row keeps the FIRST-SEEN identity and is never rewritten.

    If the sender already exists and is now seen under a different username / first name / last name,
    the change is appended to sender_name_history instead (see _record_name_change() and db/schema.py's comment on that table).
    A None argument means "not provided", not "removed": Telegram often sends partial ("min") users without a username,
    so a removed username cannot be told apart from a missing one and is deliberately not tracked.

    Note: for anonymous admin posts in supergroups, Telegram sets the sender to the group itself, so sender_id may be a negative channel ID rather than a user ID.
    These rows end up in the senders table with whatever fields the channel entity exposes (usually just a name/username).
    This is a Telegram protocol behaviour, not a bug.

    commit=False: same semantics as upsert_chat - see its docstring.
    When commit=True, a RuntimeError is raised if the row is absent after insert with no exception - unexpected,
    since senders has no CHECK constraint (unlike chats) that could cause a legitimate silent rejection.
    """
    try:
        inserted = conn.execute(
            sql_text(
                "INSERT INTO senders (sender_id, username, first_name, last_name) "
                "VALUES (:sender_id, :username, :first_name, :last_name) "
                "ON CONFLICT (sender_id) DO NOTHING RETURNING sender_id"
            ),
            {
                "sender_id": sender_id,
                "username": username,
                "first_name": first_name,
                "last_name": last_name,
            },
        ).first() is not None
    except Exception:
        # No CHECK constraint on senders to translate into a friendlier message the way upsert_chat does - but any error here still aborts the Postgres transaction,
        # so it must still be rolled back before re-raising (see this module's docstring).
        conn.rollback()
        raise

    if not inserted:
        # A brand-new sender has nothing to compare against - its row IS the first identity.
        # Only a known sender can have changed.
        _record_name_change(conn, sender_id, username, first_name, last_name)

    if not commit:
        return

    try:
        _commit(conn)
    except Exception:
        conn.rollback()
        raise

    exists = conn.execute(
        sql_text("SELECT 1 FROM senders WHERE sender_id = :sender_id"),
        {"sender_id": sender_id},
    ).first()
    if not exists:
        raise RuntimeError(
            f"upsert_sender: failed to insert sender_id={sender_id!r} "
            f"(username={username!r}, first_name={first_name!r}, last_name={last_name!r}). "
            f"ON CONFLICT DO NOTHING silently rejected the row - the sender_id value "
            f"likely failed the CHECK constraint."
        )


def set_sender_display_name(conn: Connection, sender_id: int, display_name: str, commit: bool = True) -> dict[str, Any]:
    """
    Give a sender the owner's own label, replacing any earlier one.
    Returns {sender_id, display_name, updated_at}.

    The caller validates the text (api/schemas/sender.py) and checks that the sender exists and that the label limit is not hit (api/routes/senders.py);
    a sender that is not in the archive fails the foreign key here and raises IntegrityError.
    Raises ProgrammingError (undefined table) on an archive that predates the migration - the route turns that into a 409.
    """
    try:
        row = conn.execute(
            sql_text(
                "INSERT INTO sender_display_names (sender_id, display_name) VALUES (:sender_id, :display_name) "
                "ON CONFLICT (sender_id) DO UPDATE SET display_name = EXCLUDED.display_name, updated_at = now() "
                "RETURNING sender_id, display_name, updated_at"
            ),
            {"sender_id": sender_id, "display_name": display_name},
        ).mappings().one()
        if commit:
            _commit(conn)
    except Exception:
        conn.rollback()
        raise
    return dict(row)


def clear_sender_display_name(conn: Connection, sender_id: int, commit: bool = True) -> bool:
    """Remove a sender's label.
    Returns True if there was one, False if not (so the call is idempotent)."""
    try:
        row = conn.execute(
            sql_text("DELETE FROM sender_display_names WHERE sender_id = :sender_id RETURNING sender_id"),
            {"sender_id": sender_id},
        ).first()
        if commit:
            _commit(conn)
    except Exception:
        conn.rollback()
        raise
    return row is not None


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------


def insert_message(
    conn: Connection,
    tg_message_id: int,
    chat_id: int,
    sender_id: int | None,
    text: str | None,
    date: datetime,
    is_edited: bool = False,
    commit: bool = True,
    media_kind: str | None = None,
    media_size: int | None = None,
    media_skip: bool = False,
    media_tg_id: int | None = None,
    service: bool = False,
) -> int | None:
    """
    Store a new incoming or outgoing message.

    When the owner switched the Text switch off (Settings -> Files, text_is_off()) the words are NOT stored:
    `text` becomes NULL and messages.text_withheld is set, so the chat view can say "text not saved".
    Everything else - sender, time, chat, the file placeholder - is recorded as usual.
    `service=True` marks `text` as a label TeleVault made itself (a call record such as "[Missed call]"),
    which is data about the message, not what anybody wrote: it is always kept.
    `media_tg_id` is Telegram's id of the file (stored as the fingerprint edit tracking compares).

    `text` may be None: a media-only message (a photo with no caption) is archived with text NULL.
    When `media_kind` is given (one of handlers.media_filter.KINDS) a message_media row with status 'pending' is written in the SAME transaction as the message,
    so a message can never exist without the media row the download queue (and the chat view's "Photo" label) relies on.
    `media_size` is Telegram's declared size in bytes, or None when unknown.
    The row starts 'pending' (queued for download), or 'skipped' when `media_skip` is true (a "text only" backfill records the file without fetching it)
    or the owner switched this file type off (Settings -> Files, media_skipped_kinds).
    The media row is written only for a NEW message: a re-delivered one (ON CONFLICT) must not reset a row that may already be 'stored'.

    date (Telegram's send timestamp) is converted to local time before storage.
    archived_at is set to the current local time explicitly so it doesn't fall back to the DEFAULT now().

    `is_edited` should be True when this insert is a fallback from the edit handler - the message wasn't in the DB yet, but we know it has been edited at least once.

    commit=False lets a bulk caller (backfill.py) batch many inserts into one commit instead of forcing a WAL fsync after every single row
    - with hundreds of thousands of messages in one run, per-row commits meant per-row synchronous COMMITs, each one a round-trip fsync to Postgres's WAL before returning - batching amortizes that cost across many rows instead of paying it on every single one.
    The live handler path (on_message.py) is low-volume by nature
    (one real Telegram event at a time) and keeps the default commit=True - this only matters for bulk insert loops.

    Returns the internal row ID (messages.id) on success, or None if the message was already present (ON CONFLICT DO NOTHING - safe on re-delivery)
    """
    chat_id = resolve_chat_id(conn, chat_id)

    local_date = _localise(date)
    local_archived_at = _now()

    tracking = edit_tracking_ready(conn)
    withheld = bool(tracking and text and not service and text_is_off(conn))
    if withheld:
        text = None

    try:
        # Defensive FK upserts - ensure parent rows exist within this same transaction before the messages INSERT runs its FK check.
        #
        # In the normal flow, the caller already ran upsert_chat/upsert_sender (with commit=False), so these are always-safe no-ops on existing PKs.
        # They matter for edge cases where the parent rows weren't created first:
        #
        #   - Scheduled / auto-posted messages that bypass NewMessage (Telegram delivers them as updateShortSentMessage, which Telethon's NewMessage
        #     handler doesn't receive, so the chat is never seen before the edit).
        #   - Messages sent while TeleVault was offline - we only see the edit.
        #
        # ON CONFLICT DO NOTHING on an existing PK is a cheap, safe no-op.
        chat_stub = conn.execute(
            sql_text(
                "INSERT INTO chats (chat_id, name, chat_type) VALUES (:chat_id, NULL, 'group') "
                "ON CONFLICT (chat_id) DO NOTHING"
            ),
            {"chat_id": chat_id},
        )
        if chat_stub.rowcount > 0:
            logger.warning(
                f"insert_message: chat {chat_id} had no row before insert - "
                f"created a stub. Parent upsert may have been skipped."
            )

        if sender_id is not None:
            sender_stub = conn.execute(
                sql_text(
                    "INSERT INTO senders (sender_id, username, first_name, last_name) "
                    "VALUES (:sender_id, NULL, NULL, NULL) ON CONFLICT (sender_id) DO NOTHING"
                ),
                {"sender_id": sender_id},
            )
            if sender_stub.rowcount > 0:
                logger.warning(
                    f"insert_message: sender {sender_id} had no row before insert - "
                    f"created a stub. Parent upsert may have been skipped."
                )

        # RETURNING id replaces sqlite3's cursor.lastrowid, which has no Postgres/psycopg equivalent.
        # When ON CONFLICT DO NOTHING actually skips the insert, RETURNING yields zero rows,
        # so .first() below is None - giving exactly the same "already existed" signal the old rowcount check gave, just via a different mechanism.
        cursor = conn.execute(
            sql_text(
                f"INSERT INTO messages (tg_message_id, chat_id, sender_id, text, date, is_edited, archived_at{', text_withheld' if tracking else ''}) "
                f"VALUES (:tg_message_id, :chat_id, :sender_id, :text, :date, :is_edited, :archived_at{', :text_withheld' if tracking else ''}) "
                "ON CONFLICT (tg_message_id, chat_id) DO NOTHING "
                "RETURNING id"
            ),
            {
                "tg_message_id": tg_message_id,
                "chat_id": chat_id,
                "sender_id": sender_id,
                "text": text,
                "date": local_date,
                "is_edited": is_edited,
                "archived_at": local_archived_at,
                **({"text_withheld": withheld} if tracking else {}),
            },
        )
        row = cursor.first()
        if row is not None and media_kind is not None and _message_media_ready(conn):
            conn.execute(
                sql_text(
                    f"INSERT INTO message_media (message_id, kind, size_bytes, status{', tg_media_id' if tracking else ''}) "
                    f"VALUES (:message_id, :kind, :size_bytes, {_initial_media_status_sql(conn)}{', :tg_media_id' if tracking else ''}) "
                    "ON CONFLICT (message_id) DO NOTHING"
                ),
                {
                    "message_id": row[0], "kind": media_kind, "size_bytes": media_size, "skip": media_skip,
                    **({"tg_media_id": media_tg_id} if tracking else {}),
                },
            )
        if commit:
            _commit(conn)
    except Exception:
        conn.rollback()
        raise

    row_id = row[0] if row is not None else None

    if row_id:
        logger.debug(
            f"Inserted message {tg_message_id} from chat {chat_id} -> internal id {row_id}"
        )
    else:
        logger.debug(
            f"Message {tg_message_id} in chat {chat_id} already exists - skipped."
        )

    return row_id


def _get_chat_type(conn: Connection, chat_id: int) -> str | None:
    """
    Look up a chat's stored type ('private', 'group', 'supergroup', 'channel').

    Internal helper for flag_deleted()'s channel-admin inference below - not exported for API use
    (db/read_queries.py has its own get_chat() for that, with a different return shape).
    Returns None if the chat isn't in the DB yet, which shouldn't normally happen for a chat_id that already has a message in it, but isn't assumed.
    """
    row = (
        conn.execute(
            sql_text("SELECT chat_type FROM chats WHERE chat_id = :chat_id"),
            {"chat_id": chat_id},
        )
        .mappings()
        .first()
    )
    return row["chat_type"] if row else None


def flag_deleted(
    conn: Connection,
    tg_message_id: int,
    chat_id: int,
    deleted_at: datetime | None = None,
    self_id: int | None = None,
) -> bool:
    """
    Mark a message as deleted and record a deletion snapshot.

    The snapshot (text at time of deletion) is written to message_deletions atomically with the flag update - both succeed or both roll back.

    Actor inference (deleted_by_inference):
    computed for two cases where it's a structural fact rather than a guess, everything else stays 'unknown' (the column's own DEFAULT):

      - Broadcast channels: only admins can delete channel posts, so any deletion there is 'channel_admin'.
      - Saved Messages (chat_id == self_id, the archiving account's own Telegram user ID):
        only the account owner has access to their own Saved Messages - no one else can even see it, let alone delete from it - so any deletion there is 'self'.

    Deliberately NOT attempted for ordinary private chats, groups, or supergroups:
    Telegram allows any party to delete a message for everyone with no time limit and no record of who did it,
    so a sender_id-based guess there would be closer to a coin flip than a signal.
    See api/schemas/message.py's DeletionOut docstring for the full reasoning.

    self_id is optional (defaults to None) so existing callers/tests that don't have it handy still work - Saved Messages just won't be detected without it,
    falling back to 'unknown' same as any other private chat.

    Note the distinction from "did this deletion event carry a chat_id" - Telegram's updateDeleteChannelMessages fires for supergroups too,
    not just channels (see handlers/on_delete.py's docstring), and supergroups behave like ordinary groups for deletion permissions.
    So chat_type is checked explicitly here rather than inferred from which code path called this function.

    Returns True if the row was found and flagged, False if the message wasn't in the DB (may have been sent before TeleVault was running).
    """
    ts = _localise(deleted_at) if deleted_at else _now()
    row = get_message(conn, tg_message_id, chat_id)

    if row is None or row["is_deleted"]:
        logger.warning(
            f"Deletion event for message {tg_message_id} in chat {chat_id} - not found in DB or already flagged (possibly sent before TeleVault was running)."
        )
        return False

    deleted_by_inference = "unknown"
    inference_confidence = None
    if _get_chat_type(conn, chat_id) == "channel":
        deleted_by_inference = "channel_admin"
        inference_confidence = (
            "Only a channel admin can delete a channel post - regular "
            "subscribers cannot delete posts, including their own."
        )
    elif self_id is not None and chat_id == self_id:
        deleted_by_inference = "self"
        inference_confidence = "Saved Messages is only accessible to you - no one else can see it, let alone delete from it."

    try:
        conn.execute(
            sql_text(
                "UPDATE messages SET is_deleted = :is_deleted, deleted_at = :deleted_at WHERE id = :id"
            ),
            {"is_deleted": True, "deleted_at": ts, "id": row["id"]},
        )
        conn.execute(
            sql_text("""
                INSERT INTO message_deletions
                    (message_id, text_snapshot, deleted_at, deleted_by_inference, inference_confidence)
                VALUES (:message_id, :text_snapshot, :deleted_at, :deleted_by_inference, :inference_confidence)
                """),
            {
                "message_id": row["id"],
                "text_snapshot": row["text"],
                "deleted_at": ts,
                "deleted_by_inference": deleted_by_inference,
                "inference_confidence": inference_confidence,
            },
        )
        _commit(conn)
    except Exception:
        conn.rollback()
        raise

    logger.info(
        f"Flagged message {tg_message_id} in chat {chat_id} as deleted at {ts}."
    )

    return True


def record_edit(
    conn: Connection,
    tg_message_id: int,
    chat_id: int,
    new_text: str | None,
    edited_at: datetime | None = None,
    *,
    track_media: bool = False,
    media_kind: str | None = None,
    media_size: int | None = None,
    media_tg_id: int | None = None,
) -> bool:
    """
    Handle an edited message: record the change as one version step and update the live row.

    A version is the words AND the file. An edit is recorded when either changed:
      * words - the old text (what messages holds) differs from `new_text`;
      * file  - only with `track_media=True` (the live handler): the message now carries a different file, a file where there was none, or none where there was one.
        "Different" means another kind, or (when both sides have Telegram's file id) another id;
        a file archived before ids were kept is never called replaced by an edit that keeps its kind.
    Steps, committed atomically:
      1. a message_edits row with the before/after words;
      2. when the file changed: the old message_media row is moved to message_media_history
         (same id, so its stored file keeps its name and stays viewable from the edit history),
         and a new message_media row is written for the new file under the CURRENT file-type switches -
         so a type that is off is recorded as 'skipped' ("not saved because of the settings"), exactly as a new message would be;
      3. messages gets the new words and is marked edited.

    The Text switch applies here too: while it is off the new words are not stored (NULL, new_text_withheld).
    A message whose own words were withheld cannot be compared with the new ones, so the words cannot tell us whether it was edited.
    Telegram's own `edit_date` can: it moves when somebody edits the message, and not for most background updates (link previews, view counts).
    So for such a message an edit is recorded when `edited_at` (Telegram's edit_date) is given and newer than the last edit we recorded (or there is none yet);
    a duplicate delivery of the same event, or an event without an edit_date, is not counted.
    Nothing but the fact and the time of the edit is kept - the words stay unsaved.
    (A bot changing its own inline keyboard also moves edit_date, so that counts as an edit.)
    When the words did not change they are left exactly as stored, whatever the switch says now.

    On an archive without migration i6d0f4b8c137 only words are tracked, as before. `media_*` describe the message AFTER the edit (None = no file).

    Returns True on success, False if the message wasn't found in the DB.
    """
    ts = _localise(edited_at) if edited_at else _now()
    row = get_message(conn, tg_message_id, chat_id)

    if row is None:
        logger.warning(
            f"Edit event for message {tg_message_id} in chat {chat_id} "
            f"- not found in DB."
        )
        return False

    old_text = row["text"]
    internal_id = row["id"]
    tracking = edit_tracking_ready(conn)
    old_withheld = bool(tracking and row.get("text_withheld"))
    text_off = tracking and text_is_off(conn)

    # Telegram fires MessageEdited for non-text changes too: link preview generation, inline keyboard updates, view counts, etc.
    # A text that is identical is nothing to record - unless the file changed.
    if old_withheld:
        # No old words to compare with: removed words, or a Telegram edit_date newer than the last edit we saw (see the docstring).
        last_edit = row.get("edited_at")
        text_changed = (not new_text) or (edited_at is not None and (last_edit is None or ts > last_edit))
    else:
        text_changed = old_text != new_text

    current_media = None
    file_changed = False
    if track_media and tracking and _message_media_ready(conn):
        current_media = conn.execute(
            sql_text("SELECT id, kind, tg_media_id FROM message_media WHERE message_id = :id"), {"id": internal_id}
        ).mappings().first()
        if current_media is None or media_kind is None:
            file_changed = (current_media is None) != (media_kind is None)
        else:
            file_changed = current_media["kind"] != media_kind or (
                current_media["tg_media_id"] is not None and media_tg_id is not None and current_media["tg_media_id"] != media_tg_id
            )

    if not text_changed and not file_changed:
        logger.debug(
            f"Edit event for message {tg_message_id} in chat {chat_id} - "
            f"nothing we track changed (likely link preview or markup update). Skipping."
        )
        if current_media is not None and current_media["tg_media_id"] is None and media_tg_id is not None and media_kind == current_media["kind"]:
            # Learn the fingerprint of a file archived before ids were kept, so a LATER replacement can be told.
            try:
                conn.execute(sql_text("UPDATE message_media SET tg_media_id = :t WHERE id = :id"), {"t": media_tg_id, "id": current_media["id"]})
                _commit(conn)
            except Exception:
                conn.rollback()
                raise
        return True

    if text_changed:
        kept_text, kept_withheld = (None, bool(new_text)) if text_off else (new_text, False)
    else:
        kept_text, kept_withheld = old_text, old_withheld

    try:
        edit_columns = "message_id, old_text, new_text, edited_at"
        edit_values = ":message_id, :old_text, :new_text, :edited_at"
        edit_params: dict[str, Any] = {"message_id": internal_id, "old_text": old_text, "new_text": kept_text, "edited_at": ts}
        if tracking:
            edit_columns += ", old_text_withheld, new_text_withheld, file_changed"
            edit_values += ", :old_withheld, :new_withheld, :file_changed"
            edit_params |= {"old_withheld": old_withheld, "new_withheld": kept_withheld, "file_changed": file_changed}
        edit_id = conn.execute(
            sql_text(f"INSERT INTO message_edits ({edit_columns}) VALUES ({edit_values}) RETURNING id"), edit_params
        ).scalar_one()

        if file_changed:
            if current_media is not None:
                conn.execute(
                    sql_text(
                        "INSERT INTO message_media_history (id, message_id, edit_id, kind, status, mime_type, size_bytes, file_path, file_name) "
                        f"SELECT id, message_id, :edit_id, kind, status, mime_type, size_bytes, file_path, {'file_name' if media_has_file_name(conn) else 'NULL'} "
                        "FROM message_media WHERE id = :media_id"
                    ),
                    {"edit_id": edit_id, "media_id": current_media["id"]},
                )
                conn.execute(sql_text("DELETE FROM message_media WHERE id = :media_id"), {"media_id": current_media["id"]})
            if media_kind is not None:
                conn.execute(
                    sql_text(
                        "INSERT INTO message_media (message_id, kind, size_bytes, status, tg_media_id) "
                        f"VALUES (:message_id, :kind, :size_bytes, {_initial_media_status_sql(conn)}, :tg_media_id)"
                    ),
                    {"message_id": internal_id, "kind": media_kind, "size_bytes": media_size, "skip": False, "tg_media_id": media_tg_id},
                )

        message_update = "UPDATE messages SET text = :text, is_edited = :is_edited, edited_at = :edited_at"
        message_params: dict[str, Any] = {"text": kept_text, "is_edited": True, "edited_at": ts, "id": internal_id}
        if tracking:
            message_update += ", text_withheld = :withheld"
            message_params["withheld"] = kept_withheld
        conn.execute(sql_text(f"{message_update} WHERE id = :id"), message_params)
        _commit(conn)
    except Exception:
        conn.rollback()
        raise

    logger.info(
        f"Recorded edit for message {tg_message_id} in chat {chat_id} "
        f"(internal id {internal_id})."
    )
    return True


# ---------------------------------------------------------------------------
# Read helpers
# ---------------------------------------------------------------------------


def get_message(
    conn: Connection, tg_message_id: int, chat_id: int
) -> dict[str, Any] | None:
    """
    Fetch a single message row by its Telegram ID + chat ID.
    Returns a dict-like mapping (supports row["col"] access) or None if not found.
    """
    cursor = conn.execute(
        sql_text(
            "SELECT * FROM messages WHERE tg_message_id = :tg_message_id AND chat_id = :chat_id"
        ),
        {"tg_message_id": tg_message_id, "chat_id": chat_id},
    )
    # .mappings().first() yields a SQLAlchemy RowMapping, which type checkers (rightly) don't treat as a plain dict;
    # converting makes the declared `dict[str, Any] | None` return type true, and every caller only does row["col"] access anyway.
    row = cursor.mappings().first()
    return dict(row) if row is not None else None


def get_deleted_messages(
    conn: Connection, chat_id: int | None = None, limit: int = 100
) -> list[dict[str, Any]]:
    """
    Retrieve deleted messages, optionally filtered by chat.
    Ordered newest-deleted first.

    Each row includes chat_name and chat_username from the joined chats table, so callers don't need a second query to display context.
    """
    if chat_id is not None:
        cursor = conn.execute(
            sql_text(
                "SELECT m.*, c.name AS chat_name, c.username AS chat_username"
                " FROM messages m"
                " JOIN chats c ON m.chat_id = c.chat_id"
                " WHERE m.is_deleted = true AND m.chat_id = :chat_id"
                " ORDER BY m.deleted_at DESC LIMIT :limit"
            ),
            {"chat_id": chat_id, "limit": limit},
        )
    else:
        cursor = conn.execute(
            sql_text(
                "SELECT m.*, c.name AS chat_name, c.username AS chat_username"
                " FROM messages m"
                " JOIN chats c ON m.chat_id = c.chat_id"
                " WHERE m.is_deleted = true"
                " ORDER BY m.deleted_at DESC LIMIT :limit"
            ),
            {"limit": limit},
        )

    return [dict(r) for r in cursor.mappings().all()]


def get_edit_history(
    conn: Connection, tg_message_id: int, chat_id: int
) -> list[dict[str, Any]]:
    """
    Return the full edit history for a message, oldest edit first.
    Returns an empty list if the message isn't in the DB.
    """
    row = get_message(conn, tg_message_id, chat_id)
    if row is None:
        return []

    cursor = conn.execute(
        sql_text(
            "SELECT * FROM message_edits WHERE message_id = :message_id ORDER BY edited_at ASC"
        ),
        {"message_id": row["id"]},
    )
    return [dict(r) for r in cursor.mappings().all()]


def get_deletion_record(
    conn: Connection, tg_message_id: int, chat_id: int
) -> dict[str, Any] | None:
    """
    Fetch the deletion record for a message, if one exists.

    Returns the message_deletions row (with text_snapshot and deleted_at) or None if the message was never flagged as deleted.
    """
    row = get_message(conn, tg_message_id, chat_id)
    if row is None:
        return None

    cursor = conn.execute(
        sql_text("SELECT * FROM message_deletions WHERE message_id = :message_id"),
        {"message_id": row["id"]},
    )
    deletion = cursor.mappings().first()
    return dict(deletion) if deletion is not None else None

# ---------------------------------------------------------------------------
# Removing a chat
# ---------------------------------------------------------------------------


def _stored_media_paths(conn: Connection, where: str = "TRUE", params: dict[str, Any] | None = None) -> list[str]:
    """
    The file_path of every STORED file among message_media (and message_media_history, the files of earlier versions) rows joined to messages by `where` (SQL over `mm` = message_media, `m` = messages).
    Called BEFORE the messages are deleted, in the same transaction, because the rows go with them (ON DELETE CASCADE) and the paths with the rows.
    The caller removes the files only after its commit (utils.media_files.remove_media_files).
    [] on an archive without media records.
    """
    if not _message_media_ready(conn):
        return []
    rows = conn.execute(
        sql_text(f"SELECT mm.file_path FROM message_media mm JOIN messages m ON m.id = mm.message_id WHERE mm.file_path IS NOT NULL AND ({where})"),
        params or {},
    )
    paths = [row[0] for row in rows]
    if edit_tracking_ready(conn):
        # The files of earlier versions of edited messages go with their message too (their rows cascade away just the same).
        history = conn.execute(
            sql_text(f"SELECT h.file_path FROM message_media_history h JOIN messages m ON m.id = h.message_id WHERE h.file_path IS NOT NULL AND ({where})"),
            params or {},
        )
        paths.extend(row[0] for row in history)
    return paths


def wipe_stored_media(conn: Connection) -> dict[str, Any]:
    """
    Mark every STORED file of the archive as 'removed' and hand back where those files were,
    so the CALLER deletes them from the disk (utils.media_files.remove_media_files)
    AFTER this transaction committed - the same order every removal here follows: a crash in between leaves an unreferenced file
    (the archiver's start-up sweep deletes it), never a row that points at a file that is gone.

    Returns {"files": n, "media_paths": [...]}.
    `files` counts the current files and the kept files of earlier versions of edited messages alike:
    both use the disk and both count toward the account's limit.

    Only 'stored' rows change.
    Messages, edit history, deletion snapshots and every other media row (pending, refused, failed, skipped) are untouched:
    a 'pending' file still downloads when the archiver next runs, because wiping frees what is there now and is not a switch that turns downloading off.
    `file_path` goes to NULL in the same statement as the status (ck_message_media_path: a path exists only while the status is 'stored').
    The paths are READ first, in the same transaction: an UPDATE ... RETURNING would only give back the new, empty value.

    Requires an archive that accepts 'removed' (media_removed_status_ready); the caller checks, this does not.
    """
    tables = ["message_media"]
    if edit_tracking_ready(conn):
        tables.append("message_media_history")  # the files kept for earlier versions of edited messages
    paths: list[str] = []
    try:
        for table in tables:
            paths.extend(row[0] for row in conn.execute(sql_text(f"SELECT file_path FROM {table} WHERE status = 'stored'")))
            conn.execute(sql_text(f"UPDATE {table} SET status = 'removed', file_path = NULL WHERE status = 'stored'"))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"files": len(paths), "media_paths": paths}


def clear_all_data(conn: Connection) -> dict[str, Any]:
    """
    Remove everything the archiver has STORED from the archive, in ONE transaction: all messages (with their edit history and deletion snapshots),
    all chats, the group-migration records and the backfill history, and every sender except those the owner has given a display name.
    Returns the counts of what was removed, plus `media_paths`: the stored files that belonged to those messages,
    which the CALLER deletes from the disk once this has committed (this module never touches the file system).
    There is NO undo, and nothing here asks for confirmation - that belongs to the caller (the UI's typed confirmation).

    This is the "start from an empty archive" action (DELETE /api/archive/data); purge_chat() is its one-chat sibling.
    It is NOT account deletion: the full erasure the GDPR asks for (the account, its archive database, its Telegram session) is a separate, later feature.

    What is deliberately KEPT
        - The ingest blocklist and the archive-owner row: they are settings, not archived content.
          A block rule keeps its own copy of the chat's name.
        - The owner's display names (`sender_display_names`), and therefore the `senders` row each of them hangs on: the label has a foreign key to that row,
          so deleting the sender would silently delete the label too (ON DELETE CASCADE).
          Such a sender keeps only the identity it was first seen under (the same row the archiver would have created again);
          its recorded NAME HISTORY is removed with everything else.
          When that person writes again, the label simply applies again - which is the point of keeping it.
    What is removed that purge_chat() would keep
        - Every backfill run, including a global one ("all chats"): after a full clear there is nothing left for that log to describe.

    Concurrency (the live archiver keeps running while this executes)
        chats, senders and messages are locked in SHARE ROW EXCLUSIVE mode first,
        in the order the archiver itself touches them (upsert_chat, upsert_sender, insert_message), so the two cannot deadlock.
        A message that arrives meanwhile WAITS and is stored, into the now-empty archive, once this commits -
        none is lost (purge_chat() accepts a few-millisecond window; here the cost of a lost message is not worth paying for a rare, deliberate action).
        Without the lock, a message inserted between the statements below would make `DELETE FROM chats` fail on its foreign key and roll everything back.
        A running BACKFILL is the caller's concern, as for purge_chat(): the API refuses while one runs.

    Cost: like purge_chat(), deleting messages fires the per-row counter trigger (chats_counters_ad), so a very large archive takes a noticeable while;
    it stays one consistent transaction.
    TRUNCATE would be faster but is not used: it needs a privilege the archive login does not have and, with CASCADE, would also reach the display names.

    Any failure rolls the whole thing back, so a clear is all-or-nothing and the connection stays usable.
    """
    try:
        conn.execute(sql_text("LOCK TABLE chats, senders, messages IN SHARE ROW EXCLUSIVE MODE"))

        # Tables that are missing on archives that predate them (querying one would abort this whole transaction, see purge_chat()).
        has_labels = bool(conn.execute(sql_text("SELECT to_regclass('sender_display_names') IS NOT NULL")).scalar())
        has_history = bool(conn.execute(sql_text("SELECT to_regclass('sender_name_history') IS NOT NULL")).scalar())

        media_paths = _stored_media_paths(conn)
        # Children first: message_edits and message_deletions point at messages.id with no ON DELETE CASCADE.
        deletions_deleted = conn.execute(sql_text("DELETE FROM message_deletions")).rowcount
        edits_deleted = conn.execute(sql_text("DELETE FROM message_edits")).rowcount
        messages_deleted = conn.execute(sql_text("DELETE FROM messages")).rowcount
        conn.execute(sql_text("DELETE FROM chat_migrations"))
        backfill_runs_deleted = conn.execute(sql_text("DELETE FROM backfill_runs")).rowcount
        chats_deleted = conn.execute(sql_text("DELETE FROM chats")).rowcount

        if has_history:
            conn.execute(sql_text("DELETE FROM sender_name_history"))
        if has_labels:
            senders_deleted = conn.execute(
                sql_text("DELETE FROM senders s WHERE NOT EXISTS (SELECT 1 FROM sender_display_names d WHERE d.sender_id = s.sender_id)")
            ).rowcount
            senders_kept = int(conn.execute(sql_text("SELECT COUNT(*) FROM senders")).scalar() or 0)
        else:
            senders_deleted = conn.execute(sql_text("DELETE FROM senders")).rowcount
            senders_kept = 0
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    # Counts only - never a name or any text (see the logging rules in the project docs).
    logger.info(
        "Cleared the archive: %d messages, %d edits, %d deletion records, %d chats, %d senders (%d kept for their display names), %d backfill runs.",
        messages_deleted, edits_deleted, deletions_deleted, chats_deleted, senders_deleted, senders_kept, backfill_runs_deleted,
    )
    return {
        "messages_deleted": messages_deleted,
        "edits_deleted": edits_deleted,
        "deletions_deleted": deletions_deleted,
        "chats_deleted": chats_deleted,
        "senders_deleted": senders_deleted,
        "senders_kept": senders_kept,
        "backfill_runs_deleted": backfill_runs_deleted,
        # For the caller to delete the files from the disk AFTER this commit (utils.media_files); never sent to the client.
        "media_paths": media_paths,
    }


def purge_chat(conn: Connection, chat_id: int, *, also_unblock: bool = False) -> dict[str, Any] | None:
    """
    Remove every message-derived trace of one chat from the archive, in ONE transaction.
    Returns what was removed, or None if the chat is not in the archive.

    This is the owner's "forget this conversation" action (DELETE /api/chats/{chat_id}).
    It exists because an archive otherwise only grows:
    the chat of a Telegram account that was deleted keeps its name as a bare number, clutters every chat picker and can never be tidied up.
    There is NO undo, and nothing here asks for confirmation - that belongs to the caller (the UI's dialog).

    What is removed
        the chat's messages, their edit history and deletion snapshots
        (the old/new/snapshot TEXT goes too - a purge that kept a deleted message's snapshot would defeat its purpose),
        the `chats` row, the group-migration records that mention the chat,
        the backfill history of runs aimed ONLY at this chat (selector = its id or its @username; a run over every chat is a global log entry and stays),
        and every sender who has no message left anywhere in the archive.
    What is deliberately kept
        - An ingest-blocklist rule for the chat (`block_rule_kept` in the result), UNLESS the caller passes `also_unblock=True`.
          The rule has no foreign key to `chats` precisely so this works (db/schema.py):
          "delete what is stored AND keep ignoring the chat" must not silently stop ignoring it,
          so keeping is the default and lifting the block is always the owner's explicit, per-purge choice (a tick box in the confirmation dialog).
          The rule keeps its own copy of the chat's NAME, so that name is the one thing about the chat that survives a purge that keeps the rule.
          The rule is removed in the same transaction as everything else, so a failed purge never leaves "unblocked but not purged" behind.
        - Senders who also wrote in another chat, and any sender row that was already unreferenced before this call
          (only senders seen in THIS chat are candidates, so a purge never tidies up behind other chats).

    Concurrency (the live archiver keeps running while this executes)
        The `chats` row is locked first (SELECT ... FOR UPDATE).
        The archiver's insert_message() needs a share lock on that same row for its foreign key,
        so while a purge runs a new message for this chat WAITS instead of landing half-way.
        Once the purge commits:
        - if the message's own chat upsert came after the commit, the chat is created again, empty, from that message on (the behaviour the owner asked for);
        - the one message that was already past its upsert but still waiting on the lock fails its foreign-key check and is lost.
          That window is a few milliseconds wide per purge and the archiver logs the failure; it is not worth a retry loop in a handler that must never block.
        A running BACKFILL is the caller's concern, not this function's: it could re-insert the very history being removed, so the API refuses a purge while one runs.

    Cost: deleting messages fires the per-row counter trigger (chats_counters_ad), which updates the chat row once per message.
    That is linear and fine for a normal chat; a chat of hundreds of thousands of messages takes a noticeable while but stays one consistent transaction.

    Any failure rolls the whole thing back, so a purge is all-or-nothing and the connection stays usable.
    """
    params = {"chat_id": chat_id}
    try:
        chat = conn.execute(sql_text("SELECT username FROM chats WHERE chat_id = :chat_id FOR UPDATE"), params).first()
        if chat is None:
            conn.rollback()
            return None
        username = chat[0]

        # The blocklist table is missing on archives that predate it; look the rule up only if the table exists
        # (querying a missing table would abort this whole transaction - see is_chat_blocked() for the same hazard).
        block_rule_kept = False
        if conn.execute(sql_text("SELECT to_regclass('ingest_blocked_chats') IS NOT NULL")).scalar():
            if also_unblock:
                conn.execute(sql_text("DELETE FROM ingest_blocked_chats WHERE chat_id = :chat_id"), params)
            else:
                block_rule_kept = conn.execute(sql_text("SELECT 1 FROM ingest_blocked_chats WHERE chat_id = :chat_id"), params).first() is not None

        messages_deleted = int(conn.execute(sql_text("SELECT COUNT(*) FROM messages WHERE chat_id = :chat_id"), params).scalar() or 0)
        media_paths = _stored_media_paths(conn, "m.chat_id = :chat_id", params)

        # Children first: message_edits and message_deletions point at messages.id with no ON DELETE CASCADE.
        deletions_deleted = conn.execute(
            sql_text("DELETE FROM message_deletions d USING messages m WHERE d.message_id = m.id AND m.chat_id = :chat_id"), params
        ).rowcount
        edits_deleted = conn.execute(
            sql_text("DELETE FROM message_edits e USING messages m WHERE e.message_id = m.id AND m.chat_id = :chat_id"), params
        ).rowcount

        # Messages and the senders that become unreferenced, in ONE statement: the messages.sender_id foreign key is checked at the end of the statement,
        # when the messages are already gone, so a sender can be deleted together with the last message that mentioned it.
        # `m.chat_id <> :chat_id` is needed because the NOT EXISTS subquery still sees the messages this very statement deletes.
        senders_deleted = conn.execute(
            sql_text(
                """
                WITH gone AS (
                    DELETE FROM messages WHERE chat_id = :chat_id RETURNING sender_id
                ),
                candidates AS (
                    SELECT DISTINCT sender_id FROM gone WHERE sender_id IS NOT NULL
                )
                DELETE FROM senders s USING candidates c
                WHERE s.sender_id = c.sender_id
                  AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.sender_id = s.sender_id AND m.chat_id <> :chat_id)
                """
            ),
            params,
        ).rowcount

        conn.execute(sql_text("DELETE FROM chat_migrations WHERE old_chat_id = :chat_id OR new_chat_id = :chat_id"), params)

        # A backfill started for one chat stores that chat as its selector: a numeric id, or an @username (any case, "@" optional).
        # LTRIM(.., '@') + LOWER mirror how Telegram treats handles. CAST: a NULL username must not leave the parameter's type undecidable.
        backfill_runs_deleted = conn.execute(
            sql_text(
                "DELETE FROM backfill_runs WHERE chat_selector = :chat_id_text "
                "OR LOWER(LTRIM(chat_selector, '@')) = LOWER(CAST(:username AS text))"
            ),
            {"chat_id_text": str(chat_id), "username": username},
        ).rowcount

        conn.execute(sql_text("DELETE FROM chats WHERE chat_id = :chat_id"), params)
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    # Counts only - never a name or any text (see the logging rules in the project docs).
    logger.info(
        "Purged chat %s: %d messages, %d edits, %d deletion records, %d senders, %d backfill runs.",
        chat_id, messages_deleted, edits_deleted, deletions_deleted, senders_deleted, backfill_runs_deleted,
    )
    return {
        "chat_id": chat_id,
        "messages_deleted": messages_deleted,
        "edits_deleted": edits_deleted,
        "deletions_deleted": deletions_deleted,
        "senders_deleted": senders_deleted,
        "backfill_runs_deleted": backfill_runs_deleted,
        "block_rule_kept": block_rule_kept,
        # For the caller to delete the files from the disk AFTER this commit (utils.media_files); never sent to the client.
        "media_paths": media_paths,
    }