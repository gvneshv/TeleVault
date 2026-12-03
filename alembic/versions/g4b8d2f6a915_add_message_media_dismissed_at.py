"""add message_media.dismissed_at

Revision ID: g4b8d2f6a915
Revises: f3a9c1e7d482
Create Date: 2026-12-03 10:00:00.000000

The moment the owner chose "Dismiss" on files that could not be saved (too large, storage full, failed).
A dismissed file keeps its status (the chat view still says why it has no file), but Settings -> Files stops counting it as a problem and "Try again" leaves it alone.
NULL for every row until then.

This is a per-account ARCHIVE database migration (alembic/, not alembic_control/), and nothing applies it to archives that already exist:
run `python scripts/migrate_archives.py` once (RUNBOOK.md, "Updating existing archives").
Until then everything keeps working; the Dismiss button answers 409 "archive_outdated".
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'g4b8d2f6a915'
down_revision: Union[str, Sequence[str], None] = 'f3a9c1e7d482'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('message_media', sa.Column('dismissed_at', sa.TIMESTAMP(timezone=True), nullable=True))


def downgrade() -> None:
    """Downgrade schema.

    Dismissed files count as problems again; nothing else is lost.
    """
    op.drop_column('message_media', 'dismissed_at')