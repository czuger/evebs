"""drop weekly_price_details table

Revision ID: e6bece7c1f61
Revises: 9bae17e1326f
Create Date: 2026-06-04 12:45:24.870321

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'e6bece7c1f61'
down_revision: Union[str, None] = '9bae17e1326f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Drop weekly_price_details table."""
    op.get_bind().execute(sa.text('DROP TABLE IF EXISTS weekly_price_details'))


def downgrade() -> None:
    """Require a backup when reverting the change would lose historical data.

Raises:
    NotImplementedError: This revision has no automatic reversal."""
    raise NotImplementedError('Downgrade not supported — restore from backup.')
