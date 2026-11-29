#!/usr/bin/env python3
"""Recompute the jita_price_forecasts table."""
import argparse
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text

from evebs.core.config import setup_process_logging
from evebs.core.db import create_db_app, db
from evebs.core.market.update_price_forecasts import update_price_forecasts

logger = logging.getLogger('evebs.scripts.update_price_forecasts')


def main() -> None:
    """Recompute market forecasts unless the CLI requests a no-op run."""
    parser = argparse.ArgumentParser(description='Recompute the jita_price_forecasts table.')
    parser.add_argument('-n', '--no-op', action='store_true',
                        help='Dry-run: print current row count, do not recompute.')
    args = parser.parse_args()
    setup_process_logging('update_price_forecasts')

    with create_db_app().app_context():
        if args.no_op:
            count = db.session.execute(text('SELECT COUNT(*) FROM jita_price_forecasts')).scalar()
            logger.info('Dry-run — jita_price_forecasts currently has %d rows.', count)
            return
        update_price_forecasts()


if __name__ == '__main__':
    main()
