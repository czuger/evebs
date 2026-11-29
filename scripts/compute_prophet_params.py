#!/usr/bin/env python3
"""Precompute per-item Prophet parameters into eve_items.prophet_parameters."""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evebs.core.config import setup_process_logging
from evebs.core.db import create_db_app
from evebs.core.market.compute_prophet_params import (
    FORGE_REGION_ID,
    compute_prophet_params,
)


def main() -> None:
    """Precompute per-item model parameters with the CLI selection."""
    parser = argparse.ArgumentParser(
        description='Precompute per-item Prophet parameters into eve_items.prophet_parameters.')
    parser.add_argument('-r', '--region', type=int, default=FORGE_REGION_ID,
                        help=f'Region id to analyse (default: The Forge {FORGE_REGION_ID}).')
    parser.add_argument('-l', '--limit', type=int, default=None,
                        help='Only process the first N items (for testing).')
    args = parser.parse_args()
    setup_process_logging('compute_prophet_params')

    with create_db_app().app_context():
        compute_prophet_params(region_id=args.region, limit=args.limit)


if __name__ == '__main__':
    main()
