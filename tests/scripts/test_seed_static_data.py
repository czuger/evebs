"""Tests for scripts/seed_static_data.py seed functions."""
from contextlib import AbstractContextManager
from unittest.mock import MagicMock, patch

from flask_sqlalchemy import SQLAlchemy

from evebs.core.esi.esi_client import JSONValue
from evebs.core.models import (
    Blueprint,
    EveItem,
    MarketGroup,
    UniverseConstellation,
    UniverseRegion,
    UniverseStation,
    UniverseSystem,
)
from scripts.seed_static_data import (
    seed_blueprints,
    seed_items,
    seed_market_groups,
    seed_regions,
    seed_stations,
    seed_universe,
)
from tests.factories import (
    make_market_group,
    make_universe_constellation,
    make_universe_region,
    make_universe_system,
)


def _patch_jsonl(data: JSONValue) -> AbstractContextManager[MagicMock]:
    """Substitute the fixture records for the static-data stream."""
    return patch('scripts.static_data.source.read_records', return_value=iter(data))


def test_creates_new_regions(db: SQLAlchemy) -> None:
    """Cover creates new regions."""

    with _patch_jsonl([{'_key': 10000002, 'name': {'en': 'The Forge'}}]):
        seed_regions(db, UniverseRegion)

    r = db.session.get(UniverseRegion, 10000002)
    assert r is not None
    assert r.name == 'The Forge'


def test_updates_existing_region(db: SQLAlchemy) -> None:
    """Cover updates existing region."""

    make_universe_region(db, region_id=10000002, name='Old Name')
    db.session.commit()

    with _patch_jsonl([{'_key': 10000002, 'name': {'en': 'The Forge'}}]):
        seed_regions(db, UniverseRegion)

    r = db.session.get(UniverseRegion, 10000002)
    assert r.name == 'The Forge'


def test_creates_groups_with_parent_links(db: SQLAlchemy) -> None:
    """Cover creates groups with parent links."""

    data = [
        {'_key': 1, 'name': {'en': 'Root'}, 'parentGroupID': None},
        {'_key': 2, 'name': {'en': 'Child'}, 'parentGroupID': 1},
    ]
    with _patch_jsonl(data):
        seed_market_groups(db, MarketGroup)

    root = db.session.get(MarketGroup, 1)
    child = db.session.get(MarketGroup, 2)
    assert root.parent_id is None
    assert child.parent_id == 1


def test_skips_unresolved_parent(db: SQLAlchemy) -> None:
    """Cover skips unresolved parent."""

    data = [{'_key': 5, 'name': {'en': 'Orphan'}, 'parentGroupID': 9999}]
    with _patch_jsonl(data):
        seed_market_groups(db, MarketGroup)

    orphan = db.session.get(MarketGroup, 5)
    assert orphan is not None
    assert orphan.parent_id is None


def test_creates_constellations_and_systems(db: SQLAlchemy) -> None:
    """Cover creates constellations and systems."""

    make_universe_region(db, region_id=10000002)
    db.session.commit()

    const_data = [{'_key': 20000020, 'name': {'en': 'Kimotoro'}, 'regionID': 10000002}]
    system_data = [{'_key': 30000142, 'name': {'en': 'Jita'}, 'constellationID': 20000020,
                    'securityStatus': 0.946, 'securityClass': 'B', 'starID': 40009083}]

    with patch('scripts.static_data.source.read_records', side_effect=[iter(const_data), iter(system_data)]):
        seed_universe(db, UniverseConstellation, UniverseSystem, UniverseRegion)

    uc = db.session.get(UniverseConstellation, 20000020)
    us = db.session.get(UniverseSystem, 30000142)
    assert uc is not None and uc.universe_region_id == 10000002
    assert us is not None and us.universe_constellation_id == 20000020
    assert us.star_id == 40009083


def test_skips_system_with_unknown_constellation(db: SQLAlchemy) -> None:
    """Cover skips system with unknown constellation."""

    make_universe_region(db, region_id=10000002)
    db.session.commit()

    const_data = []
    system_data = [{'_key': 30000142, 'name': {'en': 'Jita'}, 'constellationID': 99999}]

    with patch('scripts.static_data.source.read_records', side_effect=[iter(const_data), iter(system_data)]):
        seed_universe(db, UniverseConstellation, UniverseSystem, UniverseRegion)

    assert UniverseSystem.query.count() == 0


def test_creates_stations(db: SQLAlchemy) -> None:
    """Cover creates stations."""

    ur = make_universe_region(db)
    uc = make_universe_constellation(db, ur)
    us = make_universe_system(db, uc, system_id=30000142)
    db.session.commit()

    data = [{'_key': 60003760, 'solarSystemID': 30000142}]
    with _patch_jsonl(data):
        seed_stations(db, UniverseStation, __import__('evebs.core.models', fromlist=['UniverseSystem']).UniverseSystem)

    st = db.session.get(UniverseStation, 60003760)
    assert st is not None
    assert st.universe_system_id == 30000142


def test_skips_station_with_unknown_system(db: SQLAlchemy) -> None:
    """Cover skips station with unknown system."""

    data = [{'_key': 60003760, 'solarSystemID': 99999999}]
    with _patch_jsonl(data):
        seed_stations(db, UniverseStation, UniverseSystem)

    assert UniverseStation.query.count() == 0


def test_creates_items(db: SQLAlchemy) -> None:
    """Keep canonical item identity while importing official French text."""

    make_market_group(db, group_id=4)
    db.session.commit()

    data = [{'_key': 34, 'name': {'en': 'Tritanium', 'fr': 'Tritanium raffiné'}, 'published': True,
             'description': {'en': 'Metal', 'fr': 'Métal'}, 'marketGroupID': 4, 'volume': 0.01}]
    with _patch_jsonl(data):
        seed_items(db, EveItem, MarketGroup)

    item = db.session.get(EveItem, 34)
    assert item is not None
    assert item.name == 'Tritanium'
    assert item.label_fr == 'Tritanium raffiné'
    assert item.description_fr == 'Métal'
    assert item.market_group_id == 4
    assert item.slug == 'tritanium'


def test_creates_item_without_market_group(db: SQLAlchemy) -> None:
    """Cover creates item without market group."""

    data = [{'_key': 34, 'name': {'en': 'Tritanium'}, 'published': True,
             'marketGroupID': None}]
    with _patch_jsonl(data):
        seed_items(db, EveItem, MarketGroup)

    item = db.session.get(EveItem, 34)
    assert item is not None
    assert item.market_group_id is None


def test_skips_unknown_market_group(db: SQLAlchemy) -> None:
    """Cover skips unknown market group."""

    data = [{'_key': 34, 'name': {'en': 'Tritanium'}, 'published': True,
             'marketGroupID': 9999}]
    with _patch_jsonl(data):
        seed_items(db, EveItem, MarketGroup)

    item = db.session.get(EveItem, 34)
    assert item.market_group_id is None


def test_skips_unpublished_items(db: SQLAlchemy) -> None:
    """Cover skips unpublished items."""

    data = [{'_key': 34, 'name': {'en': 'Tritanium'}, 'published': False}]
    with _patch_jsonl(data):
        seed_items(db, EveItem, MarketGroup)

    assert EveItem.query.count() == 0


def test_updates_existing_item(db: SQLAlchemy) -> None:
    """Cover updates existing item."""

    item = EveItem(id=34, name='Old Name', slug='old-name')
    db.session.add(item)
    db.session.commit()

    data = [{'_key': 34, 'name': {'en': 'Tritanium'}, 'published': True}]
    with _patch_jsonl(data):
        seed_items(db, EveItem, MarketGroup)

    db.session.expire(item)
    assert item.name == 'Tritanium'
    assert item.slug == 'old-name'


def test_creates_blueprint(db: SQLAlchemy) -> None:
    """Cover creates blueprint."""

    item = EveItem(id=34, name='Tritanium', slug='tritanium')
    product = EveItem(id=35, name='Pyerite', slug='pyerite')
    db.session.add_all([item, product])
    db.session.commit()

    data = [{'_key': 100035, 'maxProductionLimit': 300,
             'activities': {'manufacturing': {
                 'products': [{'typeID': 35, 'quantity': 1}],
                 'materials': [{'typeID': 34, 'quantity': 10}],
             }}}]
    with _patch_jsonl(data):
        seed_blueprints(db, Blueprint, EveItem)

    bp = db.session.get(Blueprint, 100035)
    assert bp is not None
    assert bp.produced_type_id == 35
    assert bp.nb_runs == 300
    assert bp.activity_type == 'manufacturing'
