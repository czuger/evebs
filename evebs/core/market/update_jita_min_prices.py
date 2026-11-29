"""Refresh the jita_min_prices materialized view (P10 Jita sell price per item type).

The view computes, per item, the P10 ask at Jita (system 30000142) over
public_trade_orders. Refreshing recomputes it from the current orders.
"""

import logging

from sqlalchemy import text
from sqlalchemy.orm import Session

from evebs.core.db import db

logger = logging.getLogger(__name__)


def update_jita_min_prices(session: Session | None = None) -> dict[str, int]:
    """Refresh the materialized view supplying Jita reference asks.

    Args:
        session: Database session to use instead of the default Flask session.
    """
    session = session or db.session
    # Plain (non-concurrent) refresh — see CLAUDE.md. Briefly locks the view but needs no
    # unique index or AUTOCOMMIT connection, and runs fine inside the session transaction.
    session.execute(text('REFRESH MATERIALIZED VIEW jita_min_prices'))
    session.commit()

    count = session.execute(text('SELECT COUNT(*) FROM jita_min_prices')).scalar()
    logger.info('jita_min_prices refreshed: %d rows.', count)
    return {'rows': count}
