#!/usr/bin/env python3
"""Upsert Blueprint rows from data/manufacturing_tree.json and link invented blueprints."""
import argparse
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evebs.core.config import setup_process_logging
from evebs.core.db import create_db_app, db
from evebs.core.market.update_blueprints import (
    MANUFACTURING_TREE,
    build_blueprint_map,
    build_blueprint_type_map,
    build_item_map,
    build_price_map,
    load_manufacturing_tree,
    update_invented_from,
    upsert_blueprints,
)
from evebs.core.models import Blueprint

logger = logging.getLogger('evebs.scripts.update_blueprints')


def main() -> None:
    """Parse args, open the database context, and run upsert + invention-link passes."""
    parser = argparse.ArgumentParser(description='Upsert blueprints from manufacturing_tree.json.')
    parser.add_argument('-n', '--no-op', action='store_true',
                        help='Dry-run: print counts without writing.')
    args = parser.parse_args()
    setup_process_logging('update_blueprints')

    with create_db_app().app_context():
        tree = load_manufacturing_tree(MANUFACTURING_TREE)

        if args.no_op:
            logger.info('Dry-run — manufacturing_tree.json has %d entries.', len(tree))
            logger.info('Blueprints in DB: %d', Blueprint.query.count())
            bp_map = build_blueprint_map()
            invented = update_invented_from(bp_map, dry_run=True)
            logger.info('Would update is_invented_from_id on %d blueprints.', invented)
            return

        item_map    = build_item_map()
        price_map   = build_price_map()
        bp_map      = build_blueprint_map()
        bp_type_map = build_blueprint_type_map()

        new_count, updated_count, no_price_count = upsert_blueprints(
            tree, item_map, price_map, bp_map, bp_type_map,
        )
        invented_count = update_invented_from(bp_map)

        db.session.commit()
        logger.info(
            'Done — Blueprint: %d new, %d updated | %d had no Jita price (manufacturing_cost=NULL) | '
            '%d is_invented_from_id links set.',
            new_count, updated_count, no_price_count, invented_count,
        )


if __name__ == '__main__':
    main()
