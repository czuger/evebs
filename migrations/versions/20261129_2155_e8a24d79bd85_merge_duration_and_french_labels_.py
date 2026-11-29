"""merge duration and french labels branches

Revision ID: e8a24d79bd85
Revises: e70b2b415e1a, 5801f1ec9d0b
Create Date: 2026-11-29 21:55:23.090213

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e8a24d79bd85'
down_revision: Union[str, None] = ('e70b2b415e1a', '5801f1ec9d0b')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Apply merge duration and french labels branches."""
    pass


def downgrade() -> None:
    """Restore the definitions expected by the previous revision."""
    pass
