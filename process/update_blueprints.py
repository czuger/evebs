#!/usr/bin/env python3
"""Upsert Blueprint rows from data/manufacturing_tree.json, compute manufacturing_cost,
and populate is_invented_from_id from data/eve_static_data/blueprints.jsonl.

manufacturing_cost = SUM(material_quantity × jita_prices.min_sell_price) for each
blueprint's direct materials.  NULL when any material has no Jita price.
"""
import argparse
import json
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy.orm import Session

from config import set_logger
from evebs import create_db_app
from evebs.extensions import db
from evebs.models import Blueprint, EveItem, JitaMinPrice
from evebs.models.blueprint_recipe import BlueprintRecipe
from evebs.models.recipe_material import RecipeMaterial

logger = logging.getLogger(__name__)

MANUFACTURING_TREE = os.path.join(os.path.dirname(__file__), '..', 'data', 'manufacturing_tree.json')
BLUEPRINTS_JSONL   = os.path.join(os.path.dirname(__file__), '..', 'data', 'eve_static_data', 'blueprints.jsonl')




def load_manufacturing_tree(path: str) -> dict[str, BlueprintRecipe]:
    """Load the manufacturing/reaction BOM tree from JSON.

    Args:
        path: Absolute path to manufacturing_tree.json.

    Returns:
        Dict mapping str(produced_type_id) → entry dict with keys
        name, activity_type, manufacturing_level, prod_qty, chain.
    """
    with open(path) as f:
        return json.load(f)


def build_item_map() -> dict[int, EveItem]:
    """Query all EveItem rows and index them by id.

    Returns:
        Dict mapping int type_id → EveItem instance.
    """
    item_map = {ei.id: ei for ei in EveItem.query.all()}
    logger.debug('Item map: %d items loaded.', len(item_map))
    return item_map


def build_price_map(session: Session | None = None) -> dict[int, float]:
    """Query all JitaMinPrice rows and index min_sell_price by type_id.

    Returns:
        Dict mapping int type_id → float min_sell_price.

    Args:
        session: Database session to use instead of the default Flask session.
    """
    session = session or db.session
    price_map = {jma.id: jma.min_sell_price for jma in session.query(JitaMinPrice).all()}
    logger.debug('Jita price map: %d prices loaded.', len(price_map))
    return price_map


def build_blueprint_map() -> dict[int, Blueprint]:
    """Query all Blueprint rows and index them by produced_type_id.

    Returns:
        Dict mapping int produced_type_id → Blueprint instance.
    """
    bp_map = {bp.produced_type_id: bp for bp in Blueprint.query.all()}
    logger.debug('Blueprint map: %d blueprints loaded.', len(bp_map))
    return bp_map


def build_blueprint_type_map() -> dict[int, int]:
    """Map produced_type_id → blueprint-type id (the blueprint item's own typeID) from the SDE.

    The manufacturing tree is keyed by produced_type_id and does not carry the blueprint's
    own type id, so new Blueprint rows would otherwise be created with id = produced_type_id
    (correct for nothing — a blueprint's id is the BPO / reaction-formula typeID). This map
    lets the create-path use the right id.

    Returns:
        Dict mapping int produced_type_id → int blueprint_type_id (the `_key`).
    """
    type_map: dict[int, int] = {}
    with open(BLUEPRINTS_JSONL) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            act = obj.get('activities', {})
            recipe = act.get('manufacturing') or act.get('reaction')
            products = recipe.get('products', []) if recipe else []
            if products and obj.get('_key') is not None:
                type_map[products[0]['typeID']] = obj['_key']
    return type_map


def compute_cost(chain: dict[str, RecipeMaterial], price_map: dict[int, float]) -> float | None:
    """Compute total manufacturing cost from direct materials and Jita prices.

    Args:
        chain:     Top-level BOM dict — str(mat_type_id) → {quantity, chain, ...}.
        price_map: Dict mapping int type_id → float Jita min_sell_price.

    Returns:
        Total ISK cost for one production batch, or None if any material has no price.
    """
    cost = 0.0
    for mat_id_str, mat_entry in chain.items():
        price = price_map.get(int(mat_id_str))
        if price is None:
            return None
        cost += mat_entry['quantity'] * price
    return cost


def _update_blueprint(
    blueprint: Blueprint, recipe: BlueprintRecipe, cost: float | None, dry_run: bool,
) -> None:
    """Apply a new recipe and reference cost to an existing blueprint.

    Args:
        blueprint: Existing blueprint matched by its manufactured product.
        recipe: New version of the manufacturing or reaction recipe.
        cost: Cost of the immediate inputs, if all Jita prices are available.
        dry_run: Report the update without changing the record.
    """
    if not dry_run:
        blueprint.prod_qtt = recipe['prod_qty']
        blueprint.activity_type = recipe.get('activity_type', 'manufacturing')
        blueprint.manufacturing_cost = cost
        blueprint.manufacturing_tree = recipe['chain']
    logger.debug('Updated blueprint %d (%s): prod_qtt=%d, cost=%s.',
                 blueprint.produced_type_id, blueprint.name, recipe['prod_qty'], cost)


def _create_blueprint(
    product_id: int, blueprint_id: int, recipe: BlueprintRecipe,
    name: str, cost: float | None, dry_run: bool,
) -> Blueprint | None:
    """Create a blueprint with its own EVE type ID, including reaction formulas.

    Args:
        product_id: Type ID of the output item.
        blueprint_id: Type ID of the blueprint or reaction formula.
        recipe: Required inputs and output quantity for one run.
        name: Canonical name for the local blueprint row.
        cost: Latest available reference cost for the required inputs.
        dry_run: Describe the insertion without writing it.

    Returns:
        The flushed blueprint, or no row for a dry run.
    """
    logger.debug('Creating blueprint %d (%s): produced=%d, prod_qtt=%d, cost=%s.',
                 blueprint_id, name, product_id, recipe['prod_qty'], cost)
    if dry_run:
        return None
    blueprint = Blueprint(
        id=blueprint_id,
        produced_type_id=product_id,
        nb_runs=1,
        prod_qtt=recipe['prod_qty'],
        name=name,
        activity_type=recipe.get('activity_type', 'manufacturing'),
        manufacturing_cost=cost,
        manufacturing_tree=recipe['chain'],
    )
    db.session.add(blueprint)
    db.session.flush()
    return blueprint


def upsert_blueprints(
    tree: dict[str, BlueprintRecipe],
    item_map: dict[int, EveItem],
    price_map: dict[int, float],
    bp_map: dict[int, Blueprint],
    bp_type_map: dict[int, int],
    *,
    dry_run: bool = False,
) -> tuple[int, int, int]:
    """Update recipes, prices, and catalog links from the manufacturing tree.

    Args:
        tree: Recipes keyed by product type ID in the source JSON.
        item_map: Catalog items keyed by type ID.
        price_map: Jita input prices keyed by type ID.
        bp_map: Existing blueprints keyed by their product type ID.
        bp_type_map: EVE blueprint type IDs keyed by their product type ID.
        dry_run: Count changes without mutating the catalog.

    Returns:
        Counts of new, updated, and unpriced blueprints.
    """
    new_count = updated_count = no_price_count = 0
    for type_id, recipe in tree.items():
        product_id = int(type_id)
        cost = compute_cost(recipe['chain'], price_map)
        if cost is None:
            no_price_count += 1
        product = item_map.get(product_id)
        blueprint = bp_map.get(product_id)
        if blueprint is None:
            blueprint_id = bp_type_map.get(product_id, product_id)
            item = item_map.get(blueprint_id) or product
            name = item.name if item else f'Unknown ({blueprint_id})'
            blueprint = _create_blueprint(product_id, blueprint_id, recipe, name, cost, dry_run)
            if blueprint is not None:
                bp_map[product_id] = blueprint
            new_count += 1
        else:
            _update_blueprint(blueprint, recipe, cost, dry_run)
            updated_count += 1

        if not dry_run and product is not None and blueprint is not None:
            product.production_level = recipe['manufacturing_level']
            product.blueprint_id = blueprint.id
    return new_count, updated_count, no_price_count


def _manufactured_types() -> dict[int, int]:
    """Map blueprint item type IDs to the products they manufacture."""
    bp_type_to_produced: dict[int, int] = {}
    with open(BLUEPRINTS_JSONL) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            entry = json.loads(line)
            bp_type_id   = entry.get('_key')
            mfg_products = entry.get('activities', {}).get('manufacturing', {}).get('products', [])
            if bp_type_id is not None and mfg_products:
                bp_type_to_produced[bp_type_id] = mfg_products[0]['typeID']

    return bp_type_to_produced


def update_invented_from(bp_map: dict[int, Blueprint], *, dry_run: bool = False) -> int:
    """Link each manufactured Tech II blueprint to its invention source.

    Args:
        bp_map: Local blueprints keyed by the type they produce.
        dry_run: Count matched links without changing existing blueprints.

    """
    bp_type_to_produced = _manufactured_types()
    updated = 0
    with open(BLUEPRINTS_JSONL) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            entry      = json.loads(line)
            activities = entry.get('activities', {})
            mfg        = activities.get('manufacturing')
            inv        = activities.get('invention')
            if not mfg or not inv:
                continue

            mfg_products = mfg.get('products', [])
            inv_products = inv.get('products', [])
            if not mfg_products or not inv_products:
                continue

            t1_produced_id = mfg_products[0]['typeID']
            t1_bp = bp_map.get(t1_produced_id)
            if t1_bp is None:
                continue

            for product in inv_products:
                t2_bp_type_id  = product['typeID']
                t2_produced_id = bp_type_to_produced.get(t2_bp_type_id)
                if t2_produced_id is None:
                    continue
                bp = bp_map.get(t2_produced_id)
                if bp is None:
                    continue
                if not dry_run:
                    bp.is_invented_from_id = t1_bp.id
                updated += 1
                logger.debug(
                    'Blueprint %d (%s) is_invented_from_id → blueprint %d.',
                    t2_produced_id, bp.name, t1_bp.id,
                )

    return updated


def refresh_blueprint_manufacturing_costs(session: Session | None = None) -> dict[str, int]:
    """Recompute manufacturing_cost for all blueprints from current Jita prices.

    Iterates every Blueprint that has a manufacturing_tree, recomputes the cost
    using the current JitaMinPrice prices, and commits.  Does not touch
    any other fields.

    Returns:
        {'updated': int, 'no_price': int} — counts of rows written and rows
        skipped because a required material had no Jita price.

    Args:
        session: Database session to use instead of the default Flask session.
    """
    session = session or db.session
    price_map = build_price_map(session=session)
    updated = no_price = 0

    for bp in session.query(Blueprint).filter(Blueprint.manufacturing_tree.isnot(None)).all():
        if bp.manufacturing_tree is None:
            continue
        cost = compute_cost(bp.manufacturing_tree, price_map)
        bp.manufacturing_cost = cost
        if cost is None:
            no_price += 1
        else:
            updated += 1

    session.commit()
    logger.info(
        'refresh_blueprint_manufacturing_costs: %d updated, %d skipped (no Jita price).',
        updated, no_price,
    )
    return {'updated': updated, 'no_price': no_price}


def main() -> None:
    """Parse args, open app context, and run upsert + invention-link passes."""
    set_logger(logger.name)
    parser = argparse.ArgumentParser(description='Upsert blueprints from manufacturing_tree.json.')
    parser.add_argument('-n', '--no-op', action='store_true',
                        help='Dry-run: print counts without writing.')
    args = parser.parse_args()

    with create_db_app().app_context():
        tree = load_manufacturing_tree(MANUFACTURING_TREE)

        if args.no_op:
            logger.info('Dry-run — manufacturing_tree.json has %d entries.', len(tree))
            logger.info('Blueprints in DB: %d', Blueprint.query.count())
            bp_map = build_blueprint_map()
            invented = update_invented_from(bp_map, dry_run=True)
            logger.info('Would update is_invented_from_id on %d blueprints.', invented)
            sys.exit(0)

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
