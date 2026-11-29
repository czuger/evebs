"""rename industry_taxes to industry_modifications

Revision ID: 0a8f7147cc87
Revises: 7712d16b56e7
Create Date: 2026-06-20 06:33:29.356152

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0a8f7147cc87'
down_revision: Union[str, None] = '7712d16b56e7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # PostgreSQL auto-updates the user_industry_costs view's column references on rename.
    """Rename industry_taxes to industry_modifications."""
    op.alter_column('users', 'industry_taxes', new_column_name='industry_modifications')


def downgrade() -> None:
    """Restore the table and view definitions expected by the previous revision."""
    op.alter_column('users', 'industry_modifications', new_column_name='industry_taxes')
