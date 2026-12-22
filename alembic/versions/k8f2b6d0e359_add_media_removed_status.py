"""add the 'removed' media status (files wiped by the administrator)

Revision ID: k8f2b6d0e359
Revises: j7e1a5c9d248
Create Date: 2026-12-22 06:00:00.000000

`message_media.status` and `message_media_history.status` may now be 'removed': the message and its file record are kept,
the FILE was deleted from the disk on purpose (Admin -> "Remove files", api/routes/admin.py).
It is a separate word from 'skipped' on purpose:
switching a file type back on re-queues 'skipped' rows (db.queries.save_media_policy), which would quietly download a wiped file again,
and the chat view would say "you switched this type off" where the truth is "the administrator freed the disk".
Nothing re-queues a 'removed' row, and "Try again" ignores it.

This is a per-account ARCHIVE database migration (alembic/, not alembic_control/), and nothing applies it to archives that already exist:
run `python scripts/migrate_archives.py` once (RUNBOOK.md, "Updating existing archives").
Until an old archive is migrated nothing else breaks: the admin button answers 409 "archive_outdated" for it instead of failing on the old constraint.
"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'k8f2b6d0e359'
down_revision: Union[str, Sequence[str], None] = 'j7e1a5c9d248'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD_STATUSES = "status IN ('pending', 'stored', 'too_large', 'disk_full', 'unavailable', 'failed', 'skipped')"
_NEW_STATUSES = "status IN ('pending', 'stored', 'too_large', 'disk_full', 'unavailable', 'failed', 'skipped', 'removed')"

# Both tables carry the same status vocabulary and the same constraint name pattern.
_TABLES = (('message_media', 'ck_message_media_status'), ('message_media_history', 'ck_message_media_history_status'))


def upgrade() -> None:
    """Upgrade schema."""
    for table, constraint in _TABLES:
        op.drop_constraint(constraint, table, type_='check')
        op.create_check_constraint(constraint, table, _NEW_STATUSES)


def downgrade() -> None:
    """Downgrade schema.

    'removed' rows become 'unavailable' ("no longer available"): the old constraint does not know the word,
    and 'unavailable' is the nearest status that is both true (the file is gone) and never retried, so a downgrade cannot make the downloader fetch wiped files again.
    """
    for table, constraint in _TABLES:
        op.execute(f"UPDATE {table} SET status = 'unavailable' WHERE status = 'removed'")
        op.drop_constraint(constraint, table, type_='check')
        op.create_check_constraint(constraint, table, _OLD_STATUSES)
