"""Tests for DownloadMyAssets.update — ESI HTTP mocked, real DB."""
import re
from datetime import datetime
from unittest.mock import patch

import pytest
from flask_sqlalchemy import SQLAlchemy

from evebs.core.esi.download_my_assets import (
    STRUCTURE_ID_MIN,
    DownloadMyAssets,
    _resolve_root_location,
)
from evebs.core.esi.esi_client import JSONValue
from evebs.core.models import (
    EveItem,
    UniverseStation,
    UniverseStructure,
    UniverseSystem,
    UnknownStructure,
    User,
    UserAsset,
)
from tests.factories import (
    make_item,
    make_universe_constellation,
    make_universe_region,
    make_universe_station,
    make_universe_structure,
    make_universe_system,
    make_user_asset,
)

STRUCTURE_ID = STRUCTURE_ID_MIN + 1


@pytest.fixture
def seeded(db: SQLAlchemy) -> dict[str, UniverseSystem | UniverseStation | EveItem]:
    """Prepare the database rows shared by the test cases in this module."""
    ur = make_universe_region(db)
    uc = make_universe_constellation(db, ur)
    us = make_universe_system(db, uc)
    station = make_universe_station(db, us, station_id=60003760)
    item = make_item(db, item_id=34, slug='tritanium')
    db.session.commit()
    return {'system': us, 'station': station, 'item': item}


def _esi_asset(type_id: int=34, location_id: int=60003760, quantity: int=5, item_id: int=1,
               location_flag: str='Hangar', location_type: str='station',
               is_blueprint_copy: bool=False) -> dict[str, JSONValue]:
    """Esi asset for the test fixture."""
    return {
        'item_id': item_id,
        'type_id': type_id,
        'location_id': location_id,
        'quantity': quantity,
        'location_flag': location_flag,
        'location_type': location_type,
        'is_blueprint_copy': is_blueprint_copy,
    }


def _esi_structure_asset(type_id: int=34, quantity: int=5) -> dict[str, JSONValue]:
    """Esi structure asset for the test fixture."""
    return {
        'item_id': 2,
        'type_id': type_id,
        'location_id': STRUCTURE_ID,
        'quantity': quantity,
        'location_flag': 'Hangar',
        'location_type': 'item',
    }



def test_creates_bpc_asset(db: SQLAlchemy, user: User, seeded: dict[str, UniverseSystem | UniverseStation | EveItem]) -> None:
    """Cover creates bpc asset."""
    with patch('evebs.core.esi.client.EsiClient.get_all_pages', return_value=[_esi_asset()]), \
         patch('evebs.core.esi.client.EsiClient.set_auth_token', return_value=True):
        DownloadMyAssets().update(user)

    assets = UserAsset.query.filter_by(user_id=user.id).all()
    assert len(assets) == 1
    assert assets[0].quantity == 5
    assert assets[0].eve_item_id == seeded['item'].id
    assert assets[0].universe_station_id == seeded['station'].id
    assert assets[0].location_flag == 'Hangar'
    assert assets[0].location_type == 'station'
    assert assets[0].esi_item_id == 1
    assert assets[0].parent_esi_item_id is None
    assert assets[0].is_blueprint_copy is False


def test_updates_quantity_on_existing_asset(db: SQLAlchemy, user: User, seeded: dict[str, UniverseSystem | UniverseStation | EveItem]) -> None:
    """Cover updates quantity on existing asset."""
    existing = make_user_asset(db, user, seeded['item'], quantity=3, esi_item_id=1)
    db.session.commit()

    with patch('evebs.core.esi.client.EsiClient.get_all_pages', return_value=[_esi_asset(quantity=10)]), \
         patch('evebs.core.esi.client.EsiClient.set_auth_token', return_value=True):
        DownloadMyAssets().update(user)

    db.session.expire(existing)
    assert existing.quantity == 10
    assert existing.touched is True


def test_deletes_assets_not_in_esi_response(db: SQLAlchemy, user: User, seeded: dict[str, UniverseSystem | UniverseStation | EveItem]) -> None:
    """Cover deletes assets not in esi response."""
    stale = make_user_asset(db, user, seeded['item'], quantity=7)
    db.session.commit()

    item2 = make_item(db, item_id=35, slug='pyerite')
    db.session.commit()

    with patch('evebs.core.esi.client.EsiClient.get_all_pages',
               return_value=[_esi_asset(type_id=35)]), \
         patch('evebs.core.esi.client.EsiClient.set_auth_token', return_value=True):
        DownloadMyAssets().update(user)

    ids = [a.eve_item_id for a in UserAsset.query.filter_by(user_id=user.id).all()]
    assert seeded['item'].id not in ids
    assert item2.id in ids


def test_skips_locked_user(db: SQLAlchemy, user: User, seeded: dict[str, UniverseSystem | UniverseStation | EveItem]) -> None:
    """Cover skips locked user."""
    user.locked = True
    db.session.commit()

    with patch('evebs.core.esi.client.EsiClient.get_all_pages') as mock_pages:
        DownloadMyAssets().update(user)
        mock_pages.assert_not_called()


def test_skips_unknown_item_type(db: SQLAlchemy, user: User, seeded: dict[str, UniverseSystem | UniverseStation | EveItem]) -> None:
    """Cover skips unknown item type."""
    with patch('evebs.core.esi.client.EsiClient.get_all_pages',
               return_value=[_esi_asset(type_id=99999)]), \
         patch('evebs.core.esi.client.EsiClient.set_auth_token', return_value=True):
        DownloadMyAssets().update(user)

    assert UserAsset.query.filter_by(user_id=user.id).count() == 0


def test_updates_download_flags(db: SQLAlchemy, user: User, seeded: dict[str, UniverseSystem | UniverseStation | EveItem]) -> None:
    """Cover updates download flags."""
    before = datetime.utcnow()
    with patch('evebs.core.esi.client.EsiClient.get_all_pages', return_value=[_esi_asset()]), \
         patch('evebs.core.esi.client.EsiClient.set_auth_token', return_value=True):
        DownloadMyAssets().update(user)

    db.session.expire(user)
    assert user.download_assets_running is False
    assert user.last_assets_download >= before


def test_stores_is_blueprint_copy_true(db: SQLAlchemy, user: User, seeded: dict[str, UniverseSystem | UniverseStation | EveItem]) -> None:
    """Cover stores is blueprint copy true."""
    with patch('evebs.core.esi.client.EsiClient.get_all_pages',
               return_value=[_esi_asset(is_blueprint_copy=True)]), \
         patch('evebs.core.esi.client.EsiClient.set_auth_token', return_value=True):
        DownloadMyAssets().update(user)

    asset = UserAsset.query.filter_by(user_id=user.id).first()
    assert asset.is_blueprint_copy is True


def test_same_type_in_two_containers_creates_two_rows(db: SQLAlchemy, user: User, seeded: dict[str, UniverseSystem | UniverseStation | EveItem]) -> None:
    """Cover same type in two containers creates two rows."""
    pages = [
        _esi_asset(type_id=34, item_id=101, location_id=60003760,
                   location_type='station', quantity=5),
        _esi_asset(type_id=34, item_id=102, location_id=60003760,
                   location_type='station', quantity=3),
    ]
    with patch('evebs.core.esi.client.EsiClient.get_all_pages', return_value=pages), \
         patch('evebs.core.esi.client.EsiClient.set_auth_token', return_value=True):
        DownloadMyAssets().update(user)

    assets = UserAsset.query.filter_by(user_id=user.id).all()
    assert len(assets) == 2
    esi_ids = {a.esi_item_id for a in assets}
    assert esi_ids == {101, 102}


def test_item_in_container_sets_parent_esi_item_id(db: SQLAlchemy, user: User, seeded: dict[str, UniverseSystem | UniverseStation | EveItem]) -> None:
    """Cover item in container sets parent esi item id."""
    pages = [
        {'item_id': 10, 'type_id': 17366, 'location_id': 60003760,
         'location_type': 'station', 'location_flag': 'Hangar',
         'quantity': 1, 'is_blueprint_copy': False},
        _esi_asset(type_id=34, item_id=20, location_id=10,
                   location_type='item', location_flag='Cargo'),
    ]
    with patch('evebs.core.esi.client.EsiClient.get_all_pages', return_value=pages), \
         patch('evebs.core.esi.client.EsiClient.set_auth_token', return_value=True):
        DownloadMyAssets().update(user)

    inner = UserAsset.query.filter_by(user_id=user.id, esi_item_id=20).first()
    assert inner is not None
    assert inner.parent_esi_item_id == 10
    assert inner.universe_station_id == seeded['station'].id


def test_stores_structure_id_when_known(db: SQLAlchemy, user: User, seeded: dict[str, UniverseSystem | UniverseStation | EveItem]) -> None:
    """Cover stores structure id when known."""
    make_universe_structure(db, seeded['system'], structure_id=STRUCTURE_ID)
    db.session.commit()

    with patch('evebs.core.esi.client.EsiClient.get_all_pages', return_value=[_esi_structure_asset()]), \
         patch('evebs.core.esi.client.EsiClient.set_auth_token', return_value=True):
        DownloadMyAssets().update(user)

    assets = UserAsset.query.filter_by(user_id=user.id).all()
    assert len(assets) == 1
    assert assets[0].universe_structure_id == STRUCTURE_ID
    assert assets[0].universe_station_id is None


def test_stores_raw_structure_id_when_unknown(db: SQLAlchemy, user: User, seeded: dict[str, UniverseSystem | UniverseStation | EveItem]) -> None:
    """Cover stores raw structure id when unknown."""
    with patch('evebs.core.esi.client.EsiClient.get_all_pages', return_value=[_esi_structure_asset()]), \
         patch('evebs.core.esi.client.EsiClient.set_auth_token', return_value=True):
        DownloadMyAssets().update(user)

    assert db.session.get(UniverseStructure, STRUCTURE_ID) is None
    unknown = db.session.get(UnknownStructure, STRUCTURE_ID)
    assert unknown is not None
    assert re.match(r'^[A-Z]{2}-\d{3}$', unknown.name)
    assets = UserAsset.query.filter_by(user_id=user.id).all()
    assert len(assets) == 1
    assert assets[0].universe_structure_id == STRUCTURE_ID


def test_reuses_existing_unknown_structure(db: SQLAlchemy, user: User, seeded: dict[str, UniverseSystem | UniverseStation | EveItem]) -> None:
    """Cover reuses existing unknown structure."""
    item2 = make_item(db, item_id=35, slug='pyerite')
    db.session.commit()

    with patch('evebs.core.esi.client.EsiClient.get_all_pages', return_value=[_esi_structure_asset()]), \
         patch('evebs.core.esi.client.EsiClient.set_auth_token', return_value=True):
        DownloadMyAssets().update(user)

    with patch('evebs.core.esi.client.EsiClient.get_all_pages',
               return_value=[_esi_structure_asset(type_id=35)]), \
         patch('evebs.core.esi.client.EsiClient.set_auth_token', return_value=True):
        DownloadMyAssets().update(user)

    assert UnknownStructure.query.filter_by(id=STRUCTURE_ID).count() == 1


def test_direct_station_asset() -> None:
    """Cover direct station asset."""
    asset = {'item_id': 1, 'type_id': 34, 'location_id': 60003760, 'location_type': 'station'}
    assert _resolve_root_location(asset, {1: asset}) is asset


def test_asset_in_container_at_station() -> None:
    """Cover asset in container at station."""
    container = {'item_id': 10, 'location_id': 60003760, 'location_type': 'station'}
    item = {'item_id': 20, 'location_id': 10, 'location_type': 'item'}
    index = {10: container, 20: item}
    result = _resolve_root_location(item, index)
    assert result is container
    assert result['location_id'] == 60003760


def test_nested_containers() -> None:
    """Cover nested containers."""
    station_asset = {'item_id': 10, 'location_id': 60003760, 'location_type': 'station'}
    outer_can  = {'item_id': 20, 'location_id': 10, 'location_type': 'item'}
    inner_can  = {'item_id': 30, 'location_id': 20, 'location_type': 'item'}
    deep_item  = {'item_id': 40, 'location_id': 30, 'location_type': 'item'}
    index = {10: station_asset, 20: outer_can, 30: inner_can, 40: deep_item}
    result = _resolve_root_location(deep_item, index)
    assert result is station_asset


def test_asset_in_structure() -> None:
    """Cover asset in structure."""
    structure = {'item_id': 10, 'location_id': STRUCTURE_ID, 'location_type': 'item'}
    item = {'item_id': 20, 'location_id': 10, 'location_type': 'item'}
    index = {10: structure, 20: item}
    result = _resolve_root_location(item, index)
    assert result is structure


def test_orphaned_container_stops_gracefully() -> None:
    """Cover orphaned container stops gracefully."""
    item = {'item_id': 20, 'location_id': 99999, 'location_type': 'item'}
    index = {20: item}
    result = _resolve_root_location(item, index)
    assert result is item


def test_integration_container_at_station(db: SQLAlchemy, user: User, seeded: dict[str, UniverseSystem | UniverseStation | EveItem]) -> None:
    """Cover integration container at station."""
    container_id = 9_000_000_001
    pages = [
        {'item_id': container_id, 'type_id': 17366,
         'location_id': seeded['station'].id, 'location_type': 'station',
         'location_flag': 'Hangar', 'quantity': 1},
        {'item_id': 9_000_000_002, 'type_id': 34,
         'location_id': container_id, 'location_type': 'item',
         'location_flag': 'Cargo', 'quantity': 5},
    ]
    with patch('evebs.core.esi.client.EsiClient.get_all_pages', return_value=pages), \
         patch('evebs.core.esi.client.EsiClient.set_auth_token', return_value=True):
        DownloadMyAssets().update(user)

    assets = UserAsset.query.filter_by(user_id=user.id).all()
    eve_ids = {a.universe_station_id for a in assets}
    assert seeded['station'].id in eve_ids
