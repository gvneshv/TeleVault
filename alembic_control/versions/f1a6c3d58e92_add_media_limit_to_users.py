"""let the admin give one account its own limit for stored files (users.media_limit_bytes)

Revision ID: f1a6c3d58e92
Revises: d5e8a2b70c14
Create Date: 2026-12-17 00:00:00.000000

Until now every account had the same limit, MEDIA_ACCOUNT_LIMIT_GB from .env.
This column holds an account's OWN limit in bytes, set by the admin in Admin -> Storage.
NULL means "use the .env default", which is what every existing account keeps.

Nothing migrates the control database automatically: run `alembic -c alembic_control.ini upgrade head`.
Until then the application behaves as before and the admin's "change limit" answers 503 `control_database_not_migrated`
(see control_db.queries.set_media_limit()).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f1a6c3d58e92'
down_revision: Union[str, Sequence[str], None] = 'd5e8a2b70c14'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('users', sa.Column('media_limit_bytes', sa.BigInteger(), nullable=True))
    # A zero or negative limit is never meaningful (to stop an account's downloads, lock the account or switch the file types off).
    op.create_check_constraint('ck_users_media_limit_positive', 'users', 'media_limit_bytes IS NULL OR media_limit_bytes > 0')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('ck_users_media_limit_positive', 'users', type_='check')
    op.drop_column('users', 'media_limit_bytes')
