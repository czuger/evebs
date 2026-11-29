#!/usr/bin/env python3
"""Fetch station names from ESI."""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evebs.core.config import setup_process_logging
from evebs.core.db import create_db_app
from evebs.core.esi.download_universe_stations import DownloadUniverseStations


def main() -> None:
    """Run the station refresh against the configured database."""
    parser = argparse.ArgumentParser(description='Fetch station names from ESI.')
    parser.add_argument('-a', '--all', action='store_true',
                        help='Update all stations, not just those with empty names.')
    args = parser.parse_args()
    setup_process_logging('download_universe_stations')

    with create_db_app().app_context():
        DownloadUniverseStations().download(empty_only=not args.all)


if __name__ == '__main__':
    main()
