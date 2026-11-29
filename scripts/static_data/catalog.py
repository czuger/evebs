"""Import market groups and their item and blueprint data."""


import re
import sys

from flask_sqlalchemy import SQLAlchemy

from evebs.core.esi.esi_client import JSONValue
from evebs.core.models import Blueprint, EveItem, MarketGroup
from scripts.static_data import source
from scripts.static_data.progress import (
    COMMIT_EVERY,
    PROGRESS_EVERY,
    _fmt,
    _progress,
    _step,
)
from scripts.static_data.source import _en, _french_value


def _slugify(name: str) -> str:
    """Derive a stable URL suffix from a canonical item name.

    Args:
        name: Canonical English name from the SDE.
    """
    return re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')


def seed_market_groups(db: SQLAlchemy, MarketGroup: type[MarketGroup]) -> None:
    """Import market groups and link their parent IDs after all rows exist.

    Args:
        db: Application database extension used for the import.
        MarketGroup: ORM model for market groups.
    """
    done = _step('Market groups  (marketGroups.jsonl → MarketGroup)')

    existing = {mg.id: mg for mg in MarketGroup.query.all()}
    print(f'    existing: {_fmt(len(existing))} MarketGroup')
    new = updated = 0
    parent_map = {}  # group_id → parent_id (raw EVE ID, resolved in pass 2)

    for obj in source.read_records('marketGroups.jsonl'):
        group_id   = obj['_key']
        name       = _en(obj)
        parent_id  = obj.get('parentGroupID')

        mg = existing.get(group_id)
        if mg:
            mg.name = name
            updated += 1
        else:
            mg = MarketGroup(id=group_id, name=name, parent_id=None)
            db.session.add(mg)
            existing[group_id] = mg
            new += 1

        if parent_id:
            parent_map[group_id] = parent_id

    db.session.commit()
    print(f'    pass 1: {_fmt(new)} new, {_fmt(updated)} updated')

    print('    pass 2: resolving parent links…')
    sys.stdout.flush()
    linked = skipped = 0
    for group_id, parent_id in parent_map.items():
        mg = existing.get(group_id)
        if mg and parent_id in existing and mg.parent_id != parent_id:
            mg.parent_id = parent_id
            linked += 1
        elif parent_id not in existing:
            skipped += 1

    db.session.commit()
    done(f'MarketGroup: {_fmt(new)} new, {_fmt(updated)} updated  '
         f'|  {_fmt(linked)} parent links set  |  {_fmt(skipped)} unresolved parents')


def _item_fields(
    record: dict[str, JSONValue], name: str, group_ids: set[int],
) -> dict[str, str | int | float | None]:
    """Build catalog fields shared by item inserts and updates.

    Args:
        record: Item entry from the EVE static data export.
        name: Canonical name used by exports and legacy search.
        group_ids: Known market group IDs.
    """
    group_id = record.get('marketGroupID')
    return {
        'name': name,
        'label_fr': _french_value(record, 'name'),
        'description': _en(record, 'description') or None,
        'description_fr': _french_value(record, 'description'),
        'market_group_id': group_id if group_id in group_ids else None,
        'volume': record.get('volume'),
        'mass': record.get('mass'),
    }


def seed_items(db: SQLAlchemy, EveItem: type[EveItem], MarketGroup: type[MarketGroup]) -> None:
    """Refresh published catalog items while preserving their existing slugs.

    Args:
        db: Database extension used for the import.
        EveItem: Model receiving the item records.
        MarketGroup: Model used to validate group IDs.
    """
    done = _step('Eve items  (types.jsonl → EveItem)')
    group_ids = {group.id for group in MarketGroup.query.all()}
    existing = {item.id: item for item in EveItem.query.all()}
    used_slugs = {item.slug for item in existing.values() if item.slug}
    print(f'    existing: {_fmt(len(existing))} EveItem  |  market group count: {_fmt(len(group_ids))}')
    created = updated = unpublished = unnamed = collisions = 0
    for record in source.read_records('types.jsonl'):
        if not record.get('published', False):
            unpublished += 1
            continue
        name = _en(record)
        if not name:
            unnamed += 1
            continue

        type_id = record['_key']
        fields = _item_fields(record, name, group_ids)
        item = existing.get(type_id)
        if item is None:
            slug = _slugify(name)
            if slug in used_slugs:
                slug = f'{slug}-{type_id}'
                collisions += 1
            used_slugs.add(slug)
            item = EveItem(id=type_id, slug=slug, **fields)
            db.session.add(item)
            existing[type_id] = item
            created += 1
        else:
            for field, value in fields.items():
                setattr(item, field, value)
            updated += 1
        _report_catalog_progress(db, created + updated, 'types')

    db.session.commit()
    done(f'EveItem: {_fmt(created)} new, {_fmt(updated)} updated  '
         f'|  skipped: {_fmt(unpublished)} unpublished, {_fmt(unnamed)} no-name  '
         f'|  {_fmt(collisions)} slug collisions resolved')


def _report_catalog_progress(db: SQLAlchemy, count: int, label: str) -> None:
    """Flush large imports in batches and report their progress.

    Args:
        db: Database extension with the current import session.
        count: Number of records processed so far.
        label: Source record type for the progress log.
    """
    if count % COMMIT_EVERY == 0:
        db.session.flush()
    if count % PROGRESS_EVERY == 0:
        _progress(count, label)


def _blueprint_fields(
    record: dict[str, JSONValue], items: dict[int, EveItem],
) -> tuple[dict[str, int | str] | None, str | None]:
    """Resolve the manufacturing or reaction output and prepare its fields.

    Args:
        record: Blueprint source entry.
        items: Existing catalog items keyed by their EVE type IDs.

    Returns:
        Fields for the database row, or a skip reason for incomplete entries.
    """
    activities = record.get('activities', {})
    manufacturing = activities.get('manufacturing')
    activity = manufacturing or activities.get('reaction')
    if not activity:
        return None, 'activity'
    products = activity.get('products', [])
    if not products:
        return None, 'product'
    product = products[0]
    type_id = product['typeID']
    item = items.get(type_id)
    return {
        'produced_type_id': type_id,
        'nb_runs': record.get('maxProductionLimit', 1),
        'prod_qtt': product.get('quantity', 1),
        'name': item.name if item else f'Unknown ({type_id})',
        'activity_type': 'manufacturing' if manufacturing else 'reaction',
    }, None


def seed_blueprints(db: SQLAlchemy, Blueprint: type[Blueprint], EveItem: type[EveItem]) -> None:
    """Import supported blueprints and attach them to their products.

    Args:
        db: Database extension used to persist the import.
        Blueprint: Model receiving the blueprint records.
        EveItem: Model used to resolve and link products.
    """
    done = _step('Blueprints  (blueprints.jsonl → Blueprint)')
    items = {item.id: item for item in EveItem.query.all()}
    by_id = {blueprint.id: blueprint for blueprint in Blueprint.query.all()}
    by_product = {blueprint.produced_type_id: blueprint for blueprint in by_id.values()}
    print(f'    existing: {_fmt(len(by_id))} Blueprint  |  item map size: {_fmt(len(items))}')
    created = updated = unknown_products = 0
    skipped: dict[str, int] = {'activity': 0, 'product': 0}
    for record in source.read_records('blueprints.jsonl'):
        fields, reason = _blueprint_fields(record, items)
        if fields is None:
            skipped[reason] += 1
            continue
        blueprint_id = record['_key']
        product_id = fields['produced_type_id']
        blueprint = by_id.get(blueprint_id) or by_product.get(product_id)
        if blueprint is None:
            blueprint = Blueprint(id=blueprint_id, **fields)
            db.session.add(blueprint)
            db.session.flush()
            by_id[blueprint_id] = by_product[product_id] = blueprint
            created += 1
        else:
            for field, value in fields.items():
                setattr(blueprint, field, value)
            updated += 1
        item = items.get(product_id)
        if item is None:
            unknown_products += 1
        else:
            item.blueprint_id = blueprint.id
        _report_catalog_progress(db, created + updated, 'blueprints')

    db.session.commit()
    done(f'Blueprint: {_fmt(created)} new, {_fmt(updated)} updated  '
         f'|  skipped: {_fmt(skipped["activity"])} no-mfg, {_fmt(skipped["product"])} no-product  '
         f'|  {_fmt(unknown_products)} unknown product items')
