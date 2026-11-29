#!/usr/bin/env python3
"""Download exact per-region market history from ESI into market_histories."""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evebs.core.config import setup_process_logging
from evebs.core.db import create_db_app
from evebs.core.esi.download_market_histories import download_market_histories


def main() -> None:
    """Run the market-history importer using the configured database."""
    parser = argparse.ArgumentParser(
        description='Download exact per-region market history from ESI into market_histories.')
    parser.add_argument('-f', '--forge', action='store_true',
                        help='Download The Forge (Jita) region only.')
    args = parser.parse_args()
    setup_process_logging('download_market_histories')

    with create_db_app().app_context():
        download_market_histories(forge_only=args.forge)


if __name__ == '__main__':
    main()
