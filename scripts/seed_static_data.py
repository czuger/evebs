#!/usr/bin/env python3
"""
Seed the database from data/eve_static_data JSONL files.

Usage:
  python scripts/seed_static_data.py --all
  python scripts/seed_static_data.py --regions --market-groups
  python scripts/seed_static_data.py --regions --universe --stations --market-groups --items --blueprints
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evebs import create_db_app
from evebs.extensions import db
from evebs.models import (
    Blueprint,
    EveItem,
    MarketGroup,
    UniverseConstellation,
    UniverseRegion,
    UniverseStation,
    UniverseSystem,
)
from scripts.static_data.catalog import seed_blueprints, seed_items, seed_market_groups
from scripts.static_data.progress import _print_summary
from scripts.static_data.prune import (
    _prune_empty_market_groups as _prune_empty_market_groups,
)
from scripts.static_data.prune import _prune_to_keep as _prune_to_keep
from scripts.static_data.prune import seed_prune_items
from scripts.static_data.universe import (
    seed_regions,
    seed_stations,
    seed_trade_hubs,
    seed_universe,
)

__all__ = [
    'seed_blueprints', 'seed_items', 'seed_market_groups', 'seed_prune_items', 'seed_regions',
    'seed_stations', 'seed_trade_hubs', 'seed_universe',
]




def main() -> None:
    """Import the selected static data sets in dependency order."""
    parser = argparse.ArgumentParser(
        description='Seed the database from data/eve_static_data JSONL files.'
    )
    parser.add_argument('--all',           action='store_true', help='Seed everything in dependency order')
    parser.add_argument('--regions',       action='store_true', help='Seed UniverseRegion')
    parser.add_argument('--market-groups', action='store_true', help='Seed MarketGroup')
    parser.add_argument('--universe',      action='store_true', help='Seed UniverseConstellation + UniverseSystem (requires --regions first)')
    parser.add_argument('--stations',      action='store_true', help='Seed UniverseStation (requires --universe first)')
    parser.add_argument('--items',         action='store_true', help='Seed EveItem (requires --market-groups first)')
    parser.add_argument('--blueprints',    action='store_true', help='Seed Blueprint (requires --items first)')
    parser.add_argument('--prune-items',   action='store_true', help='Remove EveItems that are not blueprints / manufacturable / reaction-involved / their materials (requires --items + --blueprints data)')
    parser.add_argument('--trade-hubs',    action='store_true', help='Seed TradeHub (requires --regions first)')
    args = parser.parse_args()

    if not any(vars(args).values()):
        parser.print_help()
        sys.exit(1)

    app = create_db_app()
    wall_t0 = time.perf_counter()

    with app.app_context():
        if args.all or args.regions:
            seed_regions(db, UniverseRegion)
        if args.all or args.market_groups:
            seed_market_groups(db, MarketGroup)
        if args.all or args.universe:
            seed_universe(db, UniverseConstellation, UniverseSystem, UniverseRegion)
        if args.all or args.stations:
            seed_stations(db, UniverseStation, UniverseSystem)
        if args.all or args.items:
            seed_items(db, EveItem, MarketGroup)
        if args.all or args.blueprints:
            seed_blueprints(db, Blueprint, EveItem)
        if args.all or args.prune_items:
            seed_prune_items(db, EveItem, MarketGroup)
        if args.all or args.trade_hubs:
            seed_trade_hubs(db, UniverseSystem)

    _print_summary(time.perf_counter() - wall_t0)


if __name__ == '__main__':
    main()
