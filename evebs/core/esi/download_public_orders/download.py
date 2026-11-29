import logging
import time
from datetime import UTC, datetime
from typing import TypedDict

from sqlalchemy.orm import Session

from evebs.core.db import db
from evebs.core.esi.download_public_orders.fetch import (
    OrderRecord,
    fetch_region_all_orders,
    fetch_region_types,
    fetch_type_orders,
)
from evebs.core.esi.download_public_orders.reference_data import load_reference_data
from evebs.core.esi.download_public_orders.upsert import (
    PendingOrder,
    apply_batch,
    classify_orders,
    load_snapshot_for,
    record_sold_out_orders,
)
from evebs.core.models import PublicTradeOrder, UniverseRegion

logger = logging.getLogger(__name__)




class _RegionCounts(TypedDict):
    name: str
    pending: int
    created: int
    updated: int
    touched: int


class _OrderRefresh(TypedDict):
    created: int
    updated: int
    touched: int
    deleted: int
    sales_created: int
    skipped_no_hub: int
    skipped_zero: int
    elapsed: float
    per_region: list[_RegionCounts]


def _region_orders(
    region: UniverseRegion, tracked_items: set[int], all_at_once: bool,
) -> list[OrderRecord]:
    """Download the region's raw orders using one of the supported scopes.

    Args:
        region: Region whose market is refreshed.
        tracked_items: Catalog types eligible for an individual request.
        all_at_once: Download region-wide pages rather than filtering by type.
    """
    if all_at_once:
        return fetch_region_all_orders(region)
    region_type_ids = fetch_region_types(region)
    relevant_types = region_type_ids & tracked_items
    logger.debug('%s: %d/%d types tracked', region.name, len(relevant_types), len(region_type_ids))
    return [order for type_id in relevant_types for order in fetch_type_orders(region, type_id)]


def _pending_orders(
    orders: list[OrderRecord], hub_map: dict[int, int], item_map: dict[int, int],
) -> tuple[list[PendingOrder], int, int]:
    """Keep in-stock orders for tracked products at supported trade hubs.

    Args:
        orders: Raw orders returned by ESI.
        hub_map: Local hub IDs keyed by ESI system ID.
        item_map: Local catalog IDs keyed by ESI item type.

    Returns:
        Orders to persist and the counts skipped for missing hubs or zero stock.
    """
    pending = []
    skipped_no_hub = skipped_zero = 0
    for order in orders:
        item_id = item_map.get(order.get('type_id'))
        if item_id is None:
            continue
        hub_id = hub_map.get(order.get('system_id'))
        if not hub_id:
            skipped_no_hub += 1
            continue
        if order.get('volume_remain', 0) == 0:
            skipped_zero += 1
            continue
        pending.append({'order_data': order, 'hub_id': hub_id, 'item_id': item_id})
    return pending, skipped_no_hub, skipped_zero


def _commit_region(
    region: UniverseRegion, pending: list[PendingOrder], session: Session,
) -> tuple[_RegionCounts, int]:
    """Compare regional orders with the inventory and persist the resulting batch.

    Args:
        region: Region used to label the refresh counts.
        pending: Orders with their local catalog and system IDs.
        session: Session used to persist changes in one transaction.

    Returns:
        Updated region statistics and the number of completed sales.
    """
    order_ids = {entry['order_data']['order_id'] for entry in pending}
    snapshot = load_snapshot_for(order_ids, session=session)
    inserts, updates, fills, touched, sales = classify_orders(pending, snapshot)
    apply_batch(inserts, updates, fills, touched, sales, session=session)
    session.commit()

    counts = _RegionCounts(name=region.name, pending=len(pending), created=len(inserts),
                           updated=len(updates) + len(fills), touched=len(touched))
    logger.debug('%s: +%d new  ~%d updated  =%d unchanged  (%d pending)',
                 counts['name'], counts['created'], counts['updated'], counts['touched'], counts['pending'])
    return counts, len(sales)


def _log_summary(stats: _OrderRefresh) -> None:
    """Summarize order and sales changes after the final commit.

    Args:
        stats: Totals collected across all regions during this refresh.
    """
    logger.info(
        'Done in %.1fs — +%d created ~%d updated =%d unchanged -%d deleted | '
        '%d sales recorded | skipped: %d no-hub  %d zero-volume',
        stats['elapsed'], stats['created'], stats['updated'], stats['touched'],
        stats['deleted'], stats['sales_created'], stats['skipped_no_hub'], stats['skipped_zero'],
    )


def download(
    essentials: bool = False, forge_only: bool = False, all_at_once: bool = True,
    regions: str = 'hub', session: Session | None = None,
) -> _OrderRefresh:
    """Import public orders for the requested regions and update concluded sales.

    Args:
        essentials: Restrict type discovery to essential market items.
        forge_only: Restrict the run to The Forge.
        all_at_once: Fetch region-wide order pages instead of individual item types.
        regions: Region scope, one of hub, non_hub, or all.
        session: Optional standalone database session.

    Returns:
        Operation counts, regional totals, and elapsed time.
    """
    session = session or db.session
    start = time.perf_counter()
    hub_map, item_map, region_list = load_reference_data(essentials, forge_only, regions, session=session)
    logger.debug('Reference data loaded: %d hubs | %d items', len(hub_map), len(item_map))
    session.query(PublicTradeOrder).update({'touched': False})
    session.flush()

    stats = _OrderRefresh(created=0, updated=0, touched=0, deleted=0, sales_created=0,
                          skipped_no_hub=0, skipped_zero=0, elapsed=0.0, per_region=[])
    tracked = set(item_map)
    for region in region_list:
        orders = _region_orders(region, tracked, all_at_once)
        pending, no_hub, zero_stock = _pending_orders(orders, hub_map, item_map)
        counts, sales = _commit_region(region, pending, session)
        stats['created'] += counts['created']
        stats['updated'] += counts['updated']
        stats['touched'] += counts['touched']
        stats['sales_created'] += sales
        stats['skipped_no_hub'] += no_hub
        stats['skipped_zero'] += zero_stock
        stats['per_region'].append(counts)

    now = datetime.now(UTC).replace(tzinfo=None)
    stats['sales_created'] += record_sold_out_orders(now, session=session)
    stale = session.query(PublicTradeOrder).filter(PublicTradeOrder.touched.is_(False))
    stats['deleted'] = stale.count()
    stale.delete()
    session.commit()
    stats['elapsed'] = time.perf_counter() - start
    _log_summary(stats)
    return stats
