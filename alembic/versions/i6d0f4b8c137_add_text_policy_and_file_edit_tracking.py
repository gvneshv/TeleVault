"""add the Text switch and file-aware edit tracking

Revision ID: i6d0f4b8c137
Revises: h5c9e3a7b026
Create Date: 2026-12-04 10:00:00.000000

Two features that both change how a message version is recorded:

1. The "Text" switch of Settings -> Files.
   `media_skipped_kinds` may now hold the kind 'text' (switched off):
   such a message is still recorded - sender, time, chat, edited/deleted flags and its file placeholders - but without its words.
   `messages.text_withheld` says "this message had text that was not saved", so the chat view can tell it from a message that never had any.

2. File-aware edit tracking.
   * `message_media.tg_media_id` is Telegram's own id of the photo/document, the fingerprint that tells "a different file" from "the same file, caption edited".
   * `message_media_history` keeps the file of an EARLIER version.
     When an edit replaces a file the old `message_media` row is moved here (same id, so the stored file on disk keeps its name and needs no copying)
     and the version in message_edits (`edit_id`) points at it.
   * `message_edits.old_text_withheld` / `new_text_withheld` say that a version's words were not saved because the Text switch was off at that time.
   * `message_edits.file_changed` says that this edit replaced, added or removed the file (so the history can tell "no file before" from "same file as before").

This is a per-account ARCHIVE database migration (alembic/, not alembic_control/): run `python scripts/migrate_archives.py` once.
Until then everything keeps working as before (edits track text only; switching Text off answers 409 "archive_outdated").
Nothing is converted: messages archived before this keep their text, and files saved before it have no fingerprint
(an edit that keeps the file's kind is then treated as "same file", never as a replacement).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'i6d0f4b8c137'
down_revision: Union[str, Sequence[str], None] = 'h5c9e3a7b026'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # 1. The Text switch.
    op.drop_constraint('ck_media_skipped_kinds_kind', 'media_skipped_kinds', type_='check')
    op.create_check_constraint(
        'ck_media_skipped_kinds_kind', 'media_skipped_kinds',
        "kind IN ('photo', 'video', 'voice', 'audio', 'document', 'text')",
    )
    op.add_column('messages', sa.Column('text_withheld', sa.Boolean(), server_default=sa.text('false'), nullable=False))

    # 2. Edit tracking.
    op.add_column('message_media', sa.Column('tg_media_id', sa.BigInteger(), nullable=True))
    op.add_column('message_edits', sa.Column('old_text_withheld', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    op.add_column('message_edits', sa.Column('new_text_withheld', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    op.add_column('message_edits', sa.Column('file_changed', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    op.create_table(
        'message_media_history',
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.Column('message_id', sa.BigInteger(), nullable=False),
        sa.Column('edit_id', sa.BigInteger(), nullable=False),
        sa.Column('kind', sa.Text(), nullable=False),
        sa.Column('status', sa.Text(), nullable=False),
        sa.Column('mime_type', sa.Text(), nullable=True),
        sa.Column('size_bytes', sa.BigInteger(), nullable=True),
        sa.Column('file_path', sa.Text(), nullable=True),
        sa.Column('file_name', sa.Text(), nullable=True),
        sa.Column('created_at', sa.TIMESTAMP(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.ForeignKeyConstraint(['message_id'], ['messages.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['edit_id'], ['message_edits.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.CheckConstraint("kind IN ('photo', 'video', 'voice', 'audio', 'document')", name='ck_message_media_history_kind'),
        sa.CheckConstraint(
            "status IN ('pending', 'stored', 'too_large', 'disk_full', 'unavailable', 'failed', 'skipped')",
            name='ck_message_media_history_status',
        ),
        sa.CheckConstraint('size_bytes IS NULL OR size_bytes >= 0', name='ck_message_media_history_size'),
        sa.CheckConstraint("(status = 'stored') = (file_path IS NOT NULL)", name='ck_message_media_history_path'),
    )
    op.create_index('idx_message_media_history_message_id', 'message_media_history', ['message_id'])
    op.create_index('idx_message_media_history_edit_id', 'message_media_history', ['edit_id'])


def downgrade() -> None:
    """Downgrade schema.

    The kept earlier files are forgotten (their rows go; the files stay on disk until the next orphan sweep removes them),
    and a switched-off Text switch is dropped (text is stored again).
    """
    op.drop_index('idx_message_media_history_edit_id', table_name='message_media_history')
    op.drop_index('idx_message_media_history_message_id', table_name='message_media_history')
    op.drop_table('message_media_history')
    op.drop_column('message_edits', 'file_changed')
    op.drop_column('message_edits', 'new_text_withheld')
    op.drop_column('message_edits', 'old_text_withheld')
    op.drop_column('message_media', 'tg_media_id')
    op.drop_column('messages', 'text_withheld')
    op.execute("DELETE FROM media_skipped_kinds WHERE kind = 'text'")
    op.drop_constraint('ck_media_skipped_kinds_kind', 'media_skipped_kinds', type_='check')
    op.create_check_constraint(
        'ck_media_skipped_kinds_kind', 'media_skipped_kinds',
        "kind IN ('photo', 'video', 'voice', 'audio', 'document')",
    )
