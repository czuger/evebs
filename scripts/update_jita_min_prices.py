#!/usr/bin/env python3
"""Refresh the jita_min_prices materialized view."""
import argparse
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text

from evebs.core.config import setup_process_logging
from evebs.core.db import create_db_app, db
from evebs.core.market.update_jita_min_prices import update_jita_min_prices

logger = logging.getLogger('evebs.scripts.update_jita_min_prices')


def main() -> None:
    """Refresh Jita prices via the database-only app."""
    parser = argparse.ArgumentParser(description='Refresh the jita_min_prices materialized view.')
    parser.add_argument('-n', '--no-op', action='store_true',
                        help='Dry-run: print current row count, do not refresh.')
    args = parser.parse_args()
    setup_process_logging('update_jita_min_prices')

    with create_db_app().app_context():
        if args.no_op:
            count = db.session.execute(text('SELECT COUNT(*) FROM jita_min_prices')).scalar()
            logger.info('Dry-run — jita_min_prices currently has %d rows.', count)
            return
        update_jita_min_prices()


if __name__ == '__main__':
    main()
