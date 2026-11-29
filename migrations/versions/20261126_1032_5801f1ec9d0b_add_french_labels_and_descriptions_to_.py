"""add French labels and descriptions to catalog items

Revision ID: 5801f1ec9d0b
Revises: 24e65aabae4b
Create Date: 2026-11-26 10:32:06.529600

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '5801f1ec9d0b'
down_revision: Union[str, None] = '24e65aabae4b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add optional French catalog text alongside the original SDE values."""
    op.add_column('eve_items', sa.Column('label_fr', sa.String(), nullable=True))
    op.add_column('eve_items', sa.Column('description_fr', sa.Text(), nullable=True))


def downgrade() -> None:
    """Remove the French catalog text columns."""
    op.drop_column('eve_items', 'description_fr')
    op.drop_column('eve_items', 'label_fr')
