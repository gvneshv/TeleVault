"""
Auto-read, at the database level: which chats the owner chose, and when they accepted what the feature does.

The feature (handlers/on_auto_read.py) marks new messages of the chosen channels and groups as read in Telegram, as if the owner had opened the chat.
It is the one automatic thing in TeleVault that ACTS on the real account, so two rules live here rather than in the callers:

  1. No consent, no chats.
     `is_auto_read_chat()` (what the worker uses) answers False unless `auto_read_settings` holds the owner's acceptance, whatever `auto_read_chats` contains.
     The API refuses to store chats without consent as well; this is the belt behind those braces.
  2. Private chats never.
     A read in a private chat sends the other person a receipt.
     The table's CHECK allows group / supergroup / channel only.

The tables come with migration j7e1a5c9d248, so an archive can lack them (see the module docstring of that migration).
The worker's read is quiet about that
(a to_regclass() probe, like db/queries.py's ignore-rule probe: a failing statement would be an ERROR line in Postgres's log every time);
the API's write and read go through the normal "archive_outdated" 409 instead.

Nothing here logs chat names or ids beyond what the callers choose to.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import text as sql_text
from sqlalchemy.engine import Connection


def auto_read_tables_ready(conn: Connection) -> bool:
    """True when this archive has the auto-read tables.
    Quiet when it has not (the archive simply was not migrated yet)."""
    return bool(conn.execute(sql_text("SELECT to_regclass('public.auto_read_chats') IS NOT NULL AND to_regclass('public.auto_read_settings') IS NOT NULL")).scalar())


def get_terms_accepted_at(conn: Connection) -> datetime | None:
    """When the owner accepted the feature's terms, or None if they never did."""
    return conn.execute(sql_text("SELECT terms_accepted_at FROM auto_read_settings WHERE id = 1")).scalar()


def get_auto_read_chats(conn: Connection) -> list[dict[str, Any]]:
    """The chosen chats as {chat_id, name, chat_type, created_at}, oldest choice first."""
    rows = conn.execute(sql_text("SELECT chat_id, name, chat_type, created_at FROM auto_read_chats ORDER BY created_at, chat_id")).mappings().all()
    return [dict(r) for r in rows]


def get_active_chat_ids(conn: Connection) -> list[int]:
    """
    The chats the live archiver may act on right now: the chosen ones, and only if the owner has accepted the terms (the same rule as is_auto_read_chat()).
    Empty when the archive has no auto-read tables yet.
    Used by the periodic sweep in handlers/on_auto_read.py.
    """
    if not auto_read_tables_ready(conn):
        return []
    rows = conn.execute(
        sql_text("SELECT c.chat_id FROM auto_read_chats c WHERE EXISTS (SELECT 1 FROM auto_read_settings s WHERE s.id = 1) ORDER BY c.created_at, c.chat_id")
    ).all()
    return [int(r[0]) for r in rows]


# Archives (by database name) known to have the tables, so the probe in is_auto_read_chat() runs once per process.
# Only a positive answer is remembered: an archive migrated while the archiver runs starts working on the very next message, no restart.
_archives_with_tables: set[str] = set()


def is_auto_read_chat(conn: Connection, chat_id: int) -> bool:
    """
    Whether the live archiver may acknowledge messages of `chat_id` as read.
    One indexed lookup, asked for every incoming message and again right before a read is sent:
    like the ingest blocklist (handlers/ingest_filter.py) there is no in-memory copy,
    so a change in Settings takes effect on the very next message and nothing can go stale.

    False when the archive has no auto-read tables yet, and False when the owner has not accepted the terms (rule 1 above), whatever auto_read_chats holds.
    """
    name = conn.engine.url.database or ""
    if name not in _archives_with_tables:
        if not auto_read_tables_ready(conn):
            return False
        _archives_with_tables.add(name)
    row = conn.execute(
        sql_text(
            "SELECT 1 FROM auto_read_chats c WHERE c.chat_id = :chat_id AND EXISTS (SELECT 1 FROM auto_read_settings s WHERE s.id = 1)"
        ),
        {"chat_id": chat_id},
    ).first()
    return row is not None


def save_auto_read(conn: Connection, chats: list[dict[str, Any]], accept_terms: bool) -> datetime | None:
    """
    Make the chosen set exactly `chats` ([{chat_id, name, chat_type}, ...]) and, when `accept_terms` is set and no acceptance exists yet, record it now.

    One transaction.
    Chats that stay keep their original `created_at`; removed ones are deleted; new ones inserted.
    The acceptance time is written ONCE, by the database's clock, and never overwritten: accepting again later must not move the date the owner first agreed.
    Returns the stored acceptance time (or None).
    The caller has already validated the chats and the consent rule (api/routes/auto_read.py); the CHECK constraints are the backstop, not the validation.
    """
    if accept_terms:
        conn.execute(sql_text("INSERT INTO auto_read_settings (id, terms_accepted_at) VALUES (1, now()) ON CONFLICT (id) DO NOTHING"))
    wanted = [int(c["chat_id"]) for c in chats]
    conn.execute(sql_text("DELETE FROM auto_read_chats WHERE NOT (chat_id = ANY(:ids))"), {"ids": wanted})
    for chat in chats:
        conn.execute(
            sql_text(
                "INSERT INTO auto_read_chats (chat_id, name, chat_type) VALUES (:chat_id, :name, :chat_type) "
                "ON CONFLICT (chat_id) DO UPDATE SET name = EXCLUDED.name, chat_type = EXCLUDED.chat_type"
            ),
            {"chat_id": int(chat["chat_id"]), "name": chat.get("name"), "chat_type": chat["chat_type"]},
        )
    conn.commit()
    return get_terms_accepted_at(conn)
