"""add push_subscriptions (Web Push devices)

Revision ID: a2c7e9b4d160
Revises: f1a6c3d58e92
Create Date: 2026-12-24 00:00:00.000000

One row per browser/device that switched Web Push notifications on.
See control_db/schema.py for the columns.
Nothing migrates the control database automatically: run `alembic -c alembic_control.ini upgrade head`.
Until then the application behaves as before: the Settings card for notifications answers 503 `control_database_not_migrated`
and the push loop skips its rounds quietly.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a2c7e9b4d160'
down_revision: Union[str, Sequence[str], None] = 'f1a6c3d58e92'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'push_subscriptions',
        sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('endpoint', sa.Text(), nullable=False),
        sa.Column('p256dh', sa.Text(), nullable=False),
        sa.Column('auth', sa.Text(), nullable=False),
        sa.Column('lang', sa.Text(), server_default=sa.text("'en'"), nullable=False),
        sa.Column('cursor_at', sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column('created_at', sa.TIMESTAMP(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('last_pushed_at', sa.TIMESTAMP(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('endpoint'),
    )
    op.create_index('ix_push_subscriptions_user_id', 'push_subscriptions', ['user_id'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_push_subscriptions_user_id', table_name='push_subscriptions')
    op.drop_table('push_subscriptions')
