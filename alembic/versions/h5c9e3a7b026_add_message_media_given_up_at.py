"""add message_media.given_up_at

Revision ID: h5c9e3a7b026
Revises: g4b8d2f6a915
Create Date: 2026-12-03 17:00:00.000000

The moment the owner chose "Skip for good" on a dismissed file (Settings -> Files -> "Show dismissed").
A file that was dismissed (g4b8d2f6a915) is hidden from the problem note but still goes back in the queue on "Try again";
a file skipped for good never does.
Its row (and the chat view's explanation of why there is no file) stays.
NULL for every row until then.

This is a per-account ARCHIVE database migration (alembic/, not alembic_control/): run `python scripts/migrate_archives.py` once.
Until then "Skip for good" answers 409 "archive_outdated" and everything else works.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'h5c9e3a7b026'
down_revision: Union[str, Sequence[str], None] = 'g4b8d2f6a915'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('message_media', sa.Column('given_up_at', sa.TIMESTAMP(timezone=True), nullable=True))


def downgrade() -> None:
    """Downgrade schema.

    Files skipped for good become retryable again; nothing else is lost.
    """
    op.drop_column('message_media', 'given_up_at')