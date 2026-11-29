#!/usr/bin/env python3
"""Generate Prophet market forecasts for all prophet-ready items."""
import argparse
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evebs.core.config import setup_process_logging
from evebs.core.db import create_db_app
from evebs.core.esi.download_market_histories import download_market_histories
from evebs.core.market.market_forecast import (
    FORGE_REGION_ID,
    recompute_price_directions,
    run_all,
)

logger = logging.getLogger('evebs.scripts.market_forecast')


def main() -> None:
    """Run the requested market-history and forecast operations."""
    parser = argparse.ArgumentParser(
        description='Generate Prophet market forecasts for all EveItems.')
    parser.add_argument('-r', '--region', type=int, default=FORGE_REGION_ID,
                        help=f'Region id to forecast (default: The Forge {FORGE_REGION_ID}).')
    parser.add_argument('-l', '--limit', type=int, default=None,
                        help='Only process the first N items (for testing).')
    parser.add_argument('-p', '--price-direction-only', action='store_true',
                        help='Recompute only price_direction on existing forecasts (no Prophet).')
    parser.add_argument('-d', '--download-histories', action='store_true',
                        help='First download fresh market histories from ESI, then forecast.')
    args = parser.parse_args()
    setup_process_logging('market_forecast')

    with create_db_app().app_context():
        if args.download_histories:
            logger.info('market_forecast: downloading market histories first...')
            result = download_market_histories(forge_only=(args.region == FORGE_REGION_ID))
            logger.info('market_forecast: histories downloaded — %s', result)

        if args.price_direction_only:
            recompute_price_directions(args.region, logger=logger)
        else:
            counts = run_all(args.region, limit=args.limit, logger=logger)
            logger.info('market_forecast: done — %s', counts)


if __name__ == '__main__':
    main()
