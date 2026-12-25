"""add pinned chats

Revision ID: l9a4d6f2b571
Revises: k8f2b6d0e359
Create Date: 2026-12-25 09:00:00.000000

Adds `chats.pinned_at`: when the owner pinned the chat to the top of TeleVault's lists.
NULL means "not pinned" (the normal case).

It is TeleVault's own bookkeeping, like the unread "Dismiss": nothing is sent to Telegram and Telegram's own pins are neither read nor changed.
It lives in the archive (not in the control database) because the chat list is paginated in SQL:
"pinned first" has to be part of the same ORDER BY, otherwise a pinned chat on page 3 could not come to the top of page 1.

This is a per-account ARCHIVE database migration (alembic/, not alembic_control/), and nothing applies it to archives that already exist:
run `python scripts/migrate_archives.py` once (RUNBOOK.md, "Updating existing archives").
Archives provisioned after this change get it automatically (db/provisioning.py runs the whole chain).
Until an old archive is migrated nothing breaks: the lists keep their order, no chat shows as pinned and the pin button answers 409 "archive_outdated".

A plain nullable column with no default: adding it rewrites nothing, so it is instant however many messages the archive holds.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'l9a4d6f2b571'
down_revision: Union[str, Sequence[str], None] = 'k8f2b6d0e359'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('chats', sa.Column('pinned_at', sa.TIMESTAMP(timezone=True), nullable=True))


def downgrade() -> None:
    """Downgrade schema.

    Forgets every pin (the owner's own choice, which nothing can refill); the chats themselves are untouched.
    """
    op.drop_column('chats', 'pinned_at')
