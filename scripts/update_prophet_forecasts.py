#!/usr/bin/env python3
"""Fit Prophet for the >=90-day tier of jita_price_forecasts."""
import argparse
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text

from evebs.core.config import setup_process_logging
from evebs.core.db import create_db_app, db
from evebs.core.market.update_prophet_forecasts import update_prophet_forecasts

logger = logging.getLogger('evebs.scripts.update_prophet_forecasts')


def main() -> None:
    """Run the Jita Prophet fit using the requested training window."""
    parser = argparse.ArgumentParser(
        description='Fit Prophet for the >=90-day tier of jita_price_forecasts.')
    parser.add_argument('-s', '--skip-baseline', action='store_true',
                        help='Do not recompute the SQL baseline first.')
    parser.add_argument('-n', '--no-op', action='store_true',
                        help='Dry-run: print current prophet row count, do not fit.')
    args = parser.parse_args()
    setup_process_logging('update_prophet_forecasts')

    with create_db_app().app_context():
        if args.no_op:
            count = db.session.execute(
                text("SELECT COUNT(*) FROM jita_price_forecasts WHERE method = 'prophet'")
            ).scalar()
            logger.info('Dry-run — %d prophet rows currently.', count)
            return
        update_prophet_forecasts(run_baseline=not args.skip_baseline)


if __name__ == '__main__':
    main()
