"""Remove catalog rows outside the industry dependency tree."""


from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text

from evebs.core.models import EveItem, MarketGroup
from scripts.static_data import source
from scripts.static_data.progress import COMMIT_EVERY, _fmt, _step

_CHILD_TABLES = [
    'eve_items_users',
    'production_lists',
    'copy_lists',
    'invention_lists',
    'user_sale_orders',
    'user_assets',
    'public_trade_orders',
    'sales_finals',
]


def _blueprint_keep_ids() -> set[int]:
    """Type ids to keep: every blueprint item, its product(s), and its input materials.

    The union of every blueprint's direct materials covers materials at all BOM depths
    (each intermediate is itself a product; each raw leaf is a direct input of some
    blueprint). Mirrors seed_blueprints' `activity = mfg or rxn` selection.
    """
    keep = set()
    for obj in source.read_records('blueprints.jsonl'):
        activity = (obj.get('activities', {}).get('manufacturing')
                    or obj.get('activities', {}).get('reaction'))
        if not activity:
            continue
        keep.add(obj['_key'])                                            # blueprint item
        keep.update(p['typeID'] for p in activity.get('products', []))   # product(s)
        keep.update(m['typeID'] for m in activity.get('materials', []))  # input materials
    return keep


def _prune_to_keep(db: SQLAlchemy, keep_ids: set[int]) -> dict[str, int]:
    """Delete every eve_items row whose id is not in keep_ids, plus its FK children.

    Runs in a single transaction (the ON COMMIT DROP temp table stays valid until commit).
    Returns {table: rows_removed}.

    Args:
        db: Application database extension used for the import.
        keep_ids: Item type IDs included in the retained catalog.
    """
    db.session.execute(text('CREATE TEMP TABLE _keep_ids (id BIGINT PRIMARY KEY) ON COMMIT DROP'))
    ids = list(keep_ids)
    for i in range(0, len(ids), COMMIT_EVERY):
        db.session.execute(
            text('INSERT INTO _keep_ids (id) VALUES (:id) ON CONFLICT DO NOTHING'),
            [{'id': x} for x in ids[i:i + COMMIT_EVERY]],
        )

    removed = {}
    for tbl in _CHILD_TABLES:
        removed[tbl] = db.session.execute(
            text(f'DELETE FROM {tbl} WHERE eve_item_id NOT IN (SELECT id FROM _keep_ids)')
        ).rowcount
    removed['eve_items'] = db.session.execute(
        text('DELETE FROM eve_items WHERE id NOT IN (SELECT id FROM _keep_ids)')
    ).rowcount
    db.session.commit()
    return removed


def _prune_empty_market_groups(db: SQLAlchemy) -> int:
    """Delete market groups whose whole subtree holds no eve_items. Groups that contain
    items and all their ancestors are kept so the navigation hierarchy stays intact.
    Returns the number of groups removed.

    Args:
        db: Application database extension used for the import.
    """
    parent_of = {gid: pid for gid, pid in
                 db.session.execute(text('SELECT id, parent_id FROM market_groups')).all()}
    with_items = {r[0] for r in db.session.execute(
        text('SELECT DISTINCT market_group_id FROM eve_items WHERE market_group_id IS NOT NULL')).all()}

    keep = set()
    for gid in with_items:
        cur = gid
        while cur is not None and cur not in keep:
            keep.add(cur)
            cur = parent_of.get(cur)

    db.session.execute(text('CREATE TEMP TABLE _keep_groups (id INTEGER PRIMARY KEY) ON COMMIT DROP'))
    kids = list(keep)
    for i in range(0, len(kids), COMMIT_EVERY):
        db.session.execute(text('INSERT INTO _keep_groups (id) VALUES (:id) ON CONFLICT DO NOTHING'),
                           [{'id': x} for x in kids[i:i + COMMIT_EVERY]])
    # market_groups.parent_id is a plain (NO ACTION) FK, so deleting a whole empty subtree
    # in one statement is fine — the check runs once the statement is done.
    removed = db.session.execute(
        text('DELETE FROM market_groups WHERE id NOT IN (SELECT id FROM _keep_groups)')).rowcount
    db.session.commit()
    return removed


def seed_prune_items(db: SQLAlchemy, EveItem: type[EveItem], MarketGroup: type[MarketGroup]) -> None:
    """Prune the catalog to the set needed for industry.

    Args:
        db: Application database extension used for the import.
        EveItem: ORM model for catalog items.
        MarketGroup: ORM model for market groups.
    """
    done = _step('Prune items  (keep only blueprint / manufacturable / reaction-involved items)')
    keep = _blueprint_keep_ids()
    before = EveItem.query.count()
    groups_before = MarketGroup.query.count()
    print(f'    keep set: {_fmt(len(keep))} type ids (products + materials + blueprints)  |  '
          f'eve_items before: {_fmt(before)}')

    removed = _prune_to_keep(db, keep)
    groups_removed = _prune_empty_market_groups(db)

    after = EveItem.query.count()
    children = '  '.join(f'{t}={_fmt(n)}' for t, n in removed.items()
                         if t != 'eve_items' and n)
    done(f'EveItem: {_fmt(removed["eve_items"])} removed, {_fmt(after)} kept (was {_fmt(before)})'
         + (f'  |  children removed: {children}' if children else '')
         + f'  |  empty market groups removed: {_fmt(groups_removed)} (was {_fmt(groups_before)})')
