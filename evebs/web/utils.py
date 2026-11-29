import json
import os
from collections.abc import Iterable
from functools import lru_cache
from typing import Protocol

from evebs.core.config import DATA_DIR
from evebs.web.simple_pagination import SimplePagination as SimplePagination

_BLUEPRINTS_FILE = os.path.join(DATA_DIR, 'eve_static_data', 'blueprints.jsonl')


@lru_cache(maxsize=1)
def blueprint_type_to_produced() -> dict[int, int]:
    """Map each manufacturing blueprintTypeID → produced item type_id (from the EVE SDE).

    Used to resolve copying/invention industry jobs (keyed by blueprint type id) back
    to the manufactured item shown in the buy/sell order tables.
    """
    mapping = {}
    with open(_BLUEPRINTS_FILE) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            bp = json.loads(line)
            bp_id = bp.get('_key')
            products = bp.get('activities', {}).get('manufacturing', {}).get('products', [])
            if bp_id is not None and products:
                mapping[bp_id] = products[0]['typeID']
    return mapping


_COPYING_ACTIVITY = 5
_INVENTION_ACTIVITY = 8


class _IndustryJobRow(Protocol):
    activity_id: int
    product_type_id: int | None
    blueprint_type_id: int | None


def active_job_item_sets(jobs: Iterable[_IndustryJobRow]) -> tuple[set[int], set[int], set[int]]:
    """Split active industry jobs into produced-item IDs by activity.

    Args:
        jobs: Active or paused jobs with the blueprint and product type IDs.

    Returns:
        Manufacturing, copying, and invention product IDs in that order.
    """
    bp_to_produced = blueprint_type_to_produced()
    manufacturing_item_ids, copying_item_ids, inventing_item_ids = set(), set(), set()
    for job in jobs:
        if job.activity_id == _COPYING_ACTIVITY:
            produced = bp_to_produced.get(job.blueprint_type_id)
            if produced is not None:
                copying_item_ids.add(produced)
        elif job.activity_id == _INVENTION_ACTIVITY:
            produced = bp_to_produced.get(job.product_type_id)
            if produced is not None:
                inventing_item_ids.add(produced)
        elif job.product_type_id is not None:
            manufacturing_item_ids.add(job.product_type_id)
    return manufacturing_item_ids, copying_item_ids, inventing_item_ids
