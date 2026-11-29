#!/usr/bin/env python3
"""Download public market orders from ESI and upsert them into the database."""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evebs.core.config import setup_process_logging
from evebs.core.db import create_db_app
from evebs.core.esi.download_public_orders import download


def main() -> None:
    """Run one public-order download with the CLI scope."""
    parser = argparse.ArgumentParser(
        description='Download public market orders from ESI and upsert into DB.')
    parser.add_argument('-e', '--essentials', action='store_true',
                        help='Restrict to trade-hub regions and ammo/charges types only.')
    parser.add_argument('-f', '--forge', action='store_true',
                        help='Download only The Forge region (Jita). Takes precedence over --essentials.')
    parser.add_argument('-a', '--all-at-once', action='store_true',
                        help='Fetch all orders per region in one bulk call instead of per type_id.')
    parser.add_argument('-r', '--regions', choices=['hub', 'non_hub', 'all'], default='hub',
                        help='Region scope: hub (default), non_hub, or all.')
    args = parser.parse_args()
    setup_process_logging('download_public_orders')

    with create_db_app().app_context():
        download(essentials=args.essentials, forge_only=args.forge,
                 all_at_once=args.all_at_once, regions=args.regions)


if __name__ == '__main__':
    main()
