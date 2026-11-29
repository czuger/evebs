import logging

from sqlalchemy.orm import Session

from evebs.core.db import db
from evebs.core.models import EveItem, MarketGroup, UniverseRegion, UniverseSystem

logger = logging.getLogger(__name__)

FORGE_REGION_ID = 10000002




def _ammo_market_group_ids(session: Session) -> set[int]:
    """Collect ammunition group IDs for essential market downloads.

    Args:
        session: Database session used by the current job.
    """
    all_groups = session.query(MarketGroup).all()
    children_map = {}
    for g in all_groups:
        children_map.setdefault(g.id, [])
        if g.parent_id is not None:
            children_map.setdefault(g.parent_id, []).append(g.id)

    roots = [g.id for g in all_groups if g.name and 'Ammunition' in g.name and g.parent_id is None]

    result = set()
    stack = list(roots)
    while stack:
        gid = stack.pop()
        result.add(gid)
        stack.extend(children_map.get(gid, []))
    return result


def load_reference_data(
    essentials: bool = False,
    forge_only: bool = False,
    regions: str = 'hub',
    session: Session | None = None,
) -> tuple[dict[int, int], dict[int, int], list[UniverseRegion]]:
    """Load reference data for order downloads.

    Args:
        essentials: Limit the download to essential market items.
        forge_only: Restrict the download to the Forge region.
        regions: Region scope, one of hub, non_hub, or all.
        session: Database session to use instead of the default Flask session.

    Returns:
        Hub and item lookups, followed by the regions to process.
    """
    session = session or db.session
    trade_hubs = session.query(UniverseSystem).filter_by(trade_hub=True).all()
    hub_map = {us.id: us.id for us in trade_hubs}
    item_map = {ei.id: ei.id for ei in session.query(EveItem).all()}

    hub_region_ids = {
        us.universe_constellation.universe_region.id
        for us in trade_hubs
        if us.universe_constellation and us.universe_constellation.universe_region
    }
    all_regions = session.query(UniverseRegion).all()
    if regions == 'hub':
        region_list = [r for r in all_regions if r.id in hub_region_ids]
    elif regions == 'non_hub':
        region_list = [r for r in all_regions if r.id not in hub_region_ids]
    else:
        region_list = all_regions

    if forge_only:
        region_list = [r for r in region_list if r.id == FORGE_REGION_ID]
        logger.info('[orders] forge-only mode: region %d', FORGE_REGION_ID)

    elif essentials:
        ammo_group_ids = _ammo_market_group_ids(session)
        ammo_cpp_ids = {
            item.id
            for item in session.query(EveItem).filter(EveItem.market_group_id.in_(ammo_group_ids)).all()
        }
        item_map = {k: v for k, v in item_map.items() if k in ammo_cpp_ids}
        logger.info('[orders] essentials mode: %d hub regions, %d ammo/charges types',
                    len(region_list), len(item_map))

    return hub_map, item_map, region_list
