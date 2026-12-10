"""add auto-read (chats read automatically, and the owner's agreement)

Revision ID: j7e1a5c9d248
Revises: i6d0f4b8c137
Create Date: 2026-12-10 18:00:00.000000

Adds `auto_read_chats` (the channels and groups the owner chose to have marked as read automatically) and `auto_read_settings`
(one row, written once: when the owner accepted that this feature acts on their real Telegram account).
The live archiver's handlers/on_auto_read.py reads both; the owner edits them in Settings -> Auto-read (api/routes/auto_read.py).

This is a per-account ARCHIVE database migration (alembic/, not alembic_control/), and nothing applies it to archives that already exist:
run `python scripts/migrate_archives.py` once (RUNBOOK.md, "Updating existing archives").
Archives provisioned after this change get it automatically (db/provisioning.py runs the whole chain).
Until an old archive is migrated nothing breaks: the worker treats missing tables as "nothing chosen" and acts on nothing,
and the endpoints answer 409 "archive_outdated".

auto_read_chats has no foreign key to `chats` on purpose: the point of the feature is chats that are often NOT archived (a blocked news channel),
and a choice must survive "Delete stored data".
The name and type are copied from the chat list when the chat is chosen.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'j7e1a5c9d248'
down_revision: Union[str, Sequence[str], None] = 'i6d0f4b8c137'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('auto_read_chats',
    sa.Column('chat_id', sa.BigInteger(), autoincrement=False, nullable=False),
    sa.Column('name', sa.Text(), nullable=True),
    sa.Column('chat_type', sa.Text(), nullable=False),
    sa.Column('created_at', sa.TIMESTAMP(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("chat_type IN ('group', 'supergroup', 'channel')", name='ck_auto_read_chats_chat_type'),
    sa.PrimaryKeyConstraint('chat_id')
    )
    op.create_table('auto_read_settings',
    sa.Column('id', sa.SmallInteger(), autoincrement=False, nullable=False),
    sa.Column('terms_accepted_at', sa.TIMESTAMP(timezone=True), nullable=False),
    sa.CheckConstraint('id = 1', name='ck_auto_read_settings_single_row'),
    sa.PrimaryKeyConstraint('id')
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('auto_read_settings')
    op.drop_table('auto_read_chats')
