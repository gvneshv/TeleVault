"""remember that Telegram rejected a saved session (users.telegram_session_ended_at)

Revision ID: d5e8a2b70c14
Revises: c4a1f7d29b58
Create Date: 2026-12-05 00:00:00.000000

"Linked" used to mean only "an encrypted session string is stored".
A session ended from Telegram (Settings -> Devices) left that string in place, so every screen kept saying all was well while no worker could start.
This column records when TeleVault learned that Telegram no longer accepts the session.
NULL means "not known to be ended".

Only a timestamp is stored. Nothing migrates the control database automatically: run `alembic -c alembic_control.ini upgrade head`.
Until then the application behaves as before (see control_db.queries.mark_telegram_session_ended()).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd5e8a2b70c14'
down_revision: Union[str, Sequence[str], None] = 'c4a1f7d29b58'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('users', sa.Column('telegram_session_ended_at', sa.TIMESTAMP(timezone=True), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('users', 'telegram_session_ended_at')
