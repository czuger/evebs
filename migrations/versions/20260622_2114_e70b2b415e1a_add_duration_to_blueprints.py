"""add duration to blueprints

Revision ID: e70b2b415e1a
Revises: 24e65aabae4b
Create Date: 2026-06-22 21:14:52.673627

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e70b2b415e1a'
down_revision: Union[str, None] = '24e65aabae4b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('blueprints', sa.Column('duration', sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column('blueprints', 'duration')
