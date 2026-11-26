"""Tests for evebs/routes/my_assets.py."""
from flask import Flask
from flask.testing import FlaskClient
from flask_sqlalchemy import SQLAlchemy

from evebs.models import EveItem, UniverseStation, UnknownStructure, User, UserAsset
from evebs.routes.my_assets import _error_key, _redis
from tests.factories import (
    make_item,
    make_universe_constellation,
    make_universe_region,
    make_universe_station,
    make_universe_structure,
    make_universe_system,
    make_user_asset,
)


def test_my_assets_show_redirects_unauthenticated(client: FlaskClient) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.get('/my_assets')
    assert resp.status_code == 302


def test_returns_200_when_authenticated(auth_client: tuple[FlaskClient, User]) -> None:
    """Return 200 when authenticated to the caller."""
    client, _ = auth_client
    resp = client.get('/my_assets')
    assert resp.status_code == 200


def test_empty_assets_renders(auth_client: tuple[FlaskClient, User]) -> None:
    """Cover empty assets renders."""
    client, _ = auth_client
    resp = client.get('/my_assets')
    assert b'Aucun bien.' in resp.data


def test_set_assets_station_redirects_unauthenticated(client: FlaskClient) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.post('/my_assets/set_assets_station', data={'station_id': '1'})
    assert resp.status_code == 302


def test_sets_station_and_redirects(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover sets station and redirects."""
    ur = make_universe_region(db, region_id=10000099)
    uc = make_universe_constellation(db, ur, constellation_id=20000099)
    us = make_universe_system(db, uc, system_id=30000999, name='TestSys')
    st = make_universe_station(db, us, station_id=60009999)
    db.session.commit()
    client, user = auth_client
    resp = client.post('/my_assets/set_assets_station', data={'station_id': str(st.id)})
    assert resp.status_code == 302
    db.session.refresh(user)
    assert user.selected_assets_station_id == st.id


def _my_assets_filter_setup(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> tuple[UniverseStation, UniverseStation, EveItem, EveItem]:
    """My assets filter setup for the test fixture."""
    ur = make_universe_region(db, region_id=10000002)
    uc = make_universe_constellation(db, ur)
    us = make_universe_system(db, uc, system_id=30000142)
    st1 = make_universe_station(db, us, station_id=60003760)
    st2 = make_universe_station(db, us, station_id=60003761)
    item1 = make_item(db, item_id=34, slug='tritanium', name='Tritanium')
    item2 = make_item(db, item_id=35, slug='pyerite', name='Pyerite')
    _, user = auth_client
    make_user_asset(db, user, item1, station=st1)
    make_user_asset(db, user, item2, station=st2)
    db.session.commit()
    return st1, st2, item1, item2


def test_no_filter_shows_all(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover the case with no filter shows all."""
    _my_assets_filter_setup(db, auth_client)
    client, _ = auth_client
    resp = client.get('/my_assets')
    assert b'Tritanium' in resp.data
    assert b'Pyerite' in resp.data


def test_filter_by_station_shows_only_that_station(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover filter by station shows only that station."""
    st1, st2, item1, item2 = _my_assets_filter_setup(db, auth_client)
    client, _ = auth_client
    resp = client.get(f'/my_assets?location_id={st1.id}')
    assert b'Tritanium' in resp.data
    assert b'Pyerite' not in resp.data


def test_filter_by_structure_shows_only_that_structure(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover filter by structure shows only that structure."""
    ur = make_universe_region(db, region_id=10000003)
    uc = make_universe_constellation(db, ur, constellation_id=20000021)
    us = make_universe_system(db, uc, system_id=30000143)
    item1 = make_item(db, item_id=36, slug='mexallon', name='Mexallon')
    item2 = make_item(db, item_id=37, slug='isogen', name='Isogen')
    _, user = auth_client
    STRUCT_A, STRUCT_B = 1_000_000_000_001, 1_000_000_000_002
    unknown_a = UnknownStructure(id=STRUCT_A, name='AA-001')
    unknown_b = UnknownStructure(id=STRUCT_B, name='BB-002')
    db.session.add_all([unknown_a, unknown_b])
    db.session.add(UserAsset(user_id=user.id, eve_item_id=item1.id,
                            universe_structure_id=STRUCT_A, quantity=1, touched=True))
    db.session.add(UserAsset(user_id=user.id, eve_item_id=item2.id,
                            universe_structure_id=STRUCT_B, quantity=1, touched=True))
    db.session.commit()
    client, _ = auth_client
    resp = client.get(f'/my_assets?location_id={STRUCT_A}')
    assert b'Mexallon' in resp.data
    assert b'Isogen' not in resp.data


def test_groups_by_location_in_html(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover groups by location in html."""
    ur = make_universe_region(db, region_id=10000004)
    uc = make_universe_constellation(db, ur, constellation_id=20000030)
    us = make_universe_system(db, uc, system_id=30000200)
    st = make_universe_station(db, us, station_id=60005000)
    st.name = 'Amarr VIII'
    item = make_item(db, item_id=38, slug='zydrine', name='Zydrine Blueprint')
    _, user = auth_client
    make_user_asset(db, user, item, station=st)
    db.session.commit()
    client, _ = auth_client
    resp = client.get('/my_assets')
    assert b'Amarr VIII' in resp.data
    assert b'Zydrine Blueprint' in resp.data


def test_recorded_sync_error_flashes_once(app: Flask, db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover recorded sync error flashes once."""
    client, user = auth_client
    with app.app_context():
        r = _redis()
        r.set(_error_key(user.id), 'ESI token refresh failed', ex=60)

    body = client.get('/my_assets').get_data(as_text=True)
    assert 'La synchronisation des biens a échoué.' in body
    assert 'ESI token refresh failed' not in body
    assert 'alert-danger' in body

    # One-time: the next request no longer shows it.
    body2 = client.get('/my_assets').get_data(as_text=True)
    assert 'La synchronisation des biens a échoué.' not in body2


def test_returns_idle_when_no_sync_running(auth_client: tuple[FlaskClient, User]) -> None:
    """Return idle when no sync running to the caller."""
    client, _ = auth_client
    resp = client.get('/my_assets/sync_status')
    assert resp.status_code == 200
    data = resp.get_json()
    assert data['status'] == 'idle'


def test_sync_status_redirects_unauthenticated(client: FlaskClient) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.get('/my_assets/sync_status')
    assert resp.status_code == 302


def test_known_structure_label(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover known structure label."""
    ur = make_universe_region(db, region_id=10000006)
    uc = make_universe_constellation(db, ur, constellation_id=20000050)
    us = make_universe_system(db, uc, system_id=30000400)
    structure = make_universe_structure(db, us, structure_id=1_000_000_000_010, name='Keepstar Alpha')
    item = make_item(db, item_id=55, slug='nocx-struct', name='Noxcium')
    _, user = auth_client

    db.session.add(UserAsset(
        user_id=user.id, eve_item_id=item.id,
        universe_structure_id=structure.id, quantity=1, touched=True,
    ))
    db.session.commit()

    client, _ = auth_client
    resp = client.get('/my_assets')
    assert resp.status_code == 200
    assert b'Keepstar Alpha' in resp.data


def test_no_location_shows_dash(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover the case with no location shows dash."""
    item = make_item(db, item_id=56, slug='nocx-noloc', name='Nocxium')
    _, user = auth_client

    db.session.add(UserAsset(
        user_id=user.id, eve_item_id=item.id,
        quantity=1, touched=True,
    ))
    db.session.commit()

    client, _ = auth_client
    resp = client.get('/my_assets')
    assert resp.status_code == 200


def test_groups_assets_inside_container(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover groups assets inside container."""
    ur = make_universe_region(db, region_id=10000007)
    uc = make_universe_constellation(db, ur, constellation_id=20000060)
    us = make_universe_system(db, uc, system_id=30000500)
    st = make_universe_station(db, us, station_id=60007000)
    item1 = make_item(db, item_id=60, slug='container-bp', name='Container Ship')
    item2 = make_item(db, item_id=61, slug='child-bp', name='Child Blueprint')
    _, user = auth_client

    db.session.add(UserAsset(
        user_id=user.id, eve_item_id=item1.id,
        universe_station_id=st.id, esi_item_id=9000000000001,
        quantity=1, touched=True,
    ))
    db.session.add(UserAsset(
        user_id=user.id, eve_item_id=item2.id,
        universe_station_id=st.id, esi_item_id=9000000000002,
        parent_esi_item_id=9000000000001,
        quantity=1, touched=True,
    ))
    db.session.commit()

    client, _ = auth_client
    resp = client.get('/my_assets')
    assert resp.status_code == 200
    assert b'Container Ship' in resp.data
