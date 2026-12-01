"""add message_media.file_name

Revision ID: f3a9c1e7d482
Revises: e2b7c4d9a613
Create Date: 2026-12-01 14:30:00.000000

The name the sender gave a stored file ("report.xlsx"), cleaned by utils.media_files.clean_file_name().
Without it a document could only be offered as `televault-<id>.bin`: the archive named files by number, and a xlsx, txt or md cannot be recognised from its bytes.

This is a per-account ARCHIVE database migration (alembic/, not alembic_control/), and nothing applies it to archives that already exist:
run `python scripts/migrate_archives.py` once (RUNBOOK.md, "Updating existing archives").
Until then everything keeps working: files are stored as before, they just have no name (the chat view says "File" and saves them under `televault-<id>.<extension>`).
Files stored BEFORE the migration keep no name: Telegram is the only source for it and nothing goes back to ask.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f3a9c1e7d482'
down_revision: Union[str, Sequence[str], None] = 'e2b7c4d9a613'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('message_media', sa.Column('file_name', sa.Text(), nullable=True))
    op.create_check_constraint('ck_message_media_file_name', 'message_media', 'file_name IS NULL OR char_length(file_name) BETWEEN 1 AND 255')


def downgrade() -> None:
    """Downgrade schema.

    The names are lost; the files themselves are untouched.
    """
    op.drop_constraint('ck_message_media_file_name', 'message_media', type_='check')
    op.drop_column('message_media', 'file_name')
