"""
Auto-read for the CALLING account: which channels and groups TeleVault marks as read for them, and the record that they accepted what that means.

    GET /api/auto-read   - the chats the owner may choose (with the saved choice ticked), the acceptance time, the limits
    PUT /api/auto-read   - replace the chosen set; `accept_terms` records a first acceptance

What the feature does (the worker side is handlers/on_auto_read.py): for each chosen chat, when a new message arrives,
TeleVault tells Telegram the chat is read up to that message - once in a while, never one call per message.
It is exactly what happens when the owner opens the chat and the unread messages are marked read.
It is the first feature that ACTS on the real Telegram account by itself,
automatically and in the background (archiving only listens; the one other action, ending a device session in Settings, is a click the owner makes in that moment),
which is why it needs a recorded acceptance and why the rules below are strict.

The rules this module enforces (the database repeats the last two as CHECKs / queries, see db/auto_read.py):
  - Private chats are never offered and never accepted: a read there sends the other person a receipt.
    Secret chats are private chats in Telegram's list and are covered by this.
  - A chat can only be ADDED if it is in the account's own Telegram chat list (the snapshot the archiver publishes, dialog_catalog.py),
    so the client cannot make TeleVault act on a chat it was never a member of.
    Chats that are already chosen can stay even when the list no longer holds them (the owner left the channel, say).
  - Choosing any chat needs a recorded acceptance: either one exists, or this request carries `accept_terms`.
    The time is stamped by the server and never moved.
  - At most AUTO_READ_MAX_CHATS chats.

An empty `chat_ids` turns the feature off.
The acceptance stays on record (turning it off is not withdrawing a consent that was never a licence for anything else).

Archives created before this feature have no tables until `python scripts/migrate_archives.py` is run (RUNBOOK.md):
every route answers 409 "archive_outdated" for such an archive.

Privacy: a chat's name and id are the owner's own data, returned only to them.
Nothing here logs a name.
"""

from contextlib import contextmanager
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.engine import Connection
from sqlalchemy.exc import ProgrammingError

import db
import db.auto_read as auto_read_db
import dialog_catalog
from api.dependencies import get_archive_connection, get_archive_write_connection, get_current_user
from api.schemas import AutoReadIn, AutoReadOut
from utils.security import DecodedAccessToken
from utils.validation import AUTO_READ_MAX_CHATS

router = APIRouter(prefix="/auto-read", tags=["auto-read"])

# The chat types the feature accepts. "private" is deliberately absent (see the module docstring).
_ALLOWED_TYPES = ("group", "supergroup", "channel")


@contextmanager
def _needs_migrated_archive():
    """Turn "this archive has no auto-read tables" into the 409 the UI translates (reason "archive_outdated").
    Any other database error is not ours to explain."""
    try:
        yield
    except ProgrammingError as exc:
        if not db.is_undefined_table_error(exc):
            raise
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Your archive database needs updating before chats can be read automatically. Run `python scripts/migrate_archives.py` - see RUNBOOK.md.",
                "reason": "archive_outdated",
            },
        ) from exc


def _build_state(conn: Connection, user_id: int) -> dict[str, Any]:
    """
    The whole answer: every chat the owner may choose, the saved choice marked, and the acceptance time.

    The candidates are the non-private chats of the published chat list,
    plus any saved chat the list no longer holds (shown under the name saved with it, so it can still be unticked).
    Sorted by name, case-insensitively, unnamed last, like the Backfill picker.
    """
    saved = {c["chat_id"]: c for c in auto_read_db.get_auto_read_chats(conn)}
    catalog = dialog_catalog.read_catalog(user_id)

    by_id: dict[int, dict[str, Any]] = {}
    if catalog is not None:
        for chat in catalog["chats"]:
            if chat["chat_type"] in _ALLOWED_TYPES:
                by_id[chat["chat_id"]] = {"chat_id": chat["chat_id"], "name": chat["name"], "chat_type": chat["chat_type"]}
    for chat_id, row in saved.items():
        by_id.setdefault(chat_id, {"chat_id": chat_id, "name": row["name"], "chat_type": row["chat_type"]})

    chats = [{**c, "selected": c["chat_id"] in saved} for c in by_id.values()]
    chats.sort(key=lambda c: (c["name"] is None, (c["name"] or "").casefold(), c["chat_id"]))
    return {
        "terms_accepted_at": auto_read_db.get_terms_accepted_at(conn),
        "max_count": AUTO_READ_MAX_CHATS,
        "catalog_available": catalog is not None,
        "catalog_updated_at": catalog["updated_at"] if catalog is not None else None,
        "chats": chats,
    }


@router.get("", response_model=AutoReadOut, summary="The chats that can be read automatically, and the saved choice")
def get_auto_read(current: DecodedAccessToken = Depends(get_current_user), conn: Connection = Depends(get_archive_connection)) -> dict[str, Any]:
    """The chat list for the pop-up with the saved choice ticked, whether the owner has accepted the terms (and when), and the limit."""
    with _needs_migrated_archive():
        return _build_state(conn, current["user_id"])


@router.put("", response_model=AutoReadOut, summary="Choose the chats to read automatically")
def put_auto_read(
    body: AutoReadIn,
    current: DecodedAccessToken = Depends(get_current_user),
    conn: Connection = Depends(get_archive_write_connection),
) -> dict[str, Any]:
    """
    Replace the chosen set with `chat_ids` (empty = off).
    Answers the new state, exactly what the next GET would show.

        409 "terms_required"      - chats were chosen but the owner has not accepted the terms (and this request does not carry `accept_terms`)
        409 "chat_list_unavailable" - a NEW chat was chosen while the archiver has not published the chat list yet (nothing to check it against)
        409 "chat_not_allowed"    - a NEW chat is not a channel / group / supergroup of the owner's own chat list (a private chat, or an id from nowhere)
        409 "archive_outdated"    - the archive predates the feature
    """
    with _needs_migrated_archive():
        saved = {c["chat_id"]: c for c in auto_read_db.get_auto_read_chats(conn)}
        accepted = auto_read_db.get_terms_accepted_at(conn) is not None

        if body.chat_ids and not accepted and not body.accept_terms:
            raise HTTPException(
                status_code=409,
                detail={"message": "Accept what this feature does before choosing chats.", "reason": "terms_required"},
            )

        catalog = dialog_catalog.read_catalog(current["user_id"])
        listed = {c["chat_id"]: c for c in catalog["chats"]} if catalog is not None else {}

        chats: list[dict[str, Any]] = []
        for chat_id in body.chat_ids:
            if chat_id in saved:
                # Already chosen: keep it even if it has left the chat list; refresh the name when the list still has it.
                listed_chat = listed.get(chat_id)
                name = listed_chat["name"] if listed_chat is not None and listed_chat["chat_type"] in _ALLOWED_TYPES else saved[chat_id]["name"]
                chats.append({"chat_id": chat_id, "name": name, "chat_type": saved[chat_id]["chat_type"]})
                continue
            if catalog is None:
                raise HTTPException(
                    status_code=409,
                    detail={"message": "Your chat list is not available yet - it appears shortly after the archiver starts.", "reason": "chat_list_unavailable"},
                )
            listed_chat = listed.get(chat_id)
            if listed_chat is None or listed_chat["chat_type"] not in _ALLOWED_TYPES:
                raise HTTPException(
                    status_code=409,
                    detail={"message": "Only channels and groups from your own chat list can be read automatically.", "reason": "chat_not_allowed"},
                )
            chats.append({"chat_id": chat_id, "name": listed_chat["name"], "chat_type": listed_chat["chat_type"]})

        auto_read_db.save_auto_read(conn, chats, accept_terms=body.accept_terms)
        return _build_state(conn, current["user_id"])
