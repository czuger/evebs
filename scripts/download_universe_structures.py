#!/usr/bin/env python3
"""Download all known public structures from the EveRef bulk dataset."""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evebs.core.config import setup_process_logging
from evebs.core.db import create_db_app
from evebs.core.esi.download_universe_structures import DownloadUniverseStructures


def main() -> None:
    """Import the EveRef structures into the configured database."""
    parser = argparse.ArgumentParser(description='Download public structures from EveRef.')
    parser.add_argument('-v', '--verbose', action='store_true', help='Log at DEBUG level.')
    args = parser.parse_args()
    setup_process_logging('download_universe_structures', verbose=args.verbose)

    with create_db_app().app_context():
        DownloadUniverseStructures().download()


if __name__ == '__main__':
    main()
