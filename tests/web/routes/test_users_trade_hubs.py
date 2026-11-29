"""Tests for the trade-hub picker on the users blueprint (users.trade_hubs)."""
import pytest
from flask.testing import FlaskClient
from flask_sqlalchemy import SQLAlchemy

from evebs.core.models import UniverseSystem, User
from tests.factories import make_trade_hub, make_universe_system


@pytest.fixture
def hubs(db: SQLAlchemy) -> dict[str, UniverseSystem]:
    """Create the trade hubs used by the request and SQL tests."""
    outer_sys = make_universe_system(db, system_id=30000142, name='Jita')
    inner_sys = make_universe_system(db, system_id=30000144, name='Perimeter')
    outer = make_trade_hub(db, outer_sys, inner=False)
    inner = make_trade_hub(db, inner_sys, inner=True)
    db.session.commit()
    return {'outer': outer, 'inner': inner}


def test_trade_hubs_edit_redirects_unauthenticated(client: FlaskClient) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.get('/users/trade_hubs')
    assert resp.status_code == 302


def test_returns_200_when_authenticated(auth_client: tuple[FlaskClient, User]) -> None:
    """Return 200 when authenticated to the caller."""
    client, _ = auth_client
    resp = client.get('/users/trade_hubs')
    assert resp.status_code == 200


def test_shows_trade_hubs(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], hubs: dict[str, UniverseSystem]) -> None:
    """Display trade hubs in the view."""
    client, _ = auth_client
    resp = client.get('/users/trade_hubs')
    assert resp.status_code == 200
    assert b'Jita' in resp.data
    assert b'Perimeter' in resp.data


def test_trade_hubs_update_redirects_unauthenticated(client: FlaskClient, db: SQLAlchemy) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.post('/users/trade_hubs/update', data={'id': 1, 'check_state': 'true'})
    assert resp.status_code == 302


def test_adds_hub_to_user(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], hubs: dict[str, UniverseSystem]) -> None:
    """Cover adds hub to user."""
    client, user = auth_client
    resp = client.post('/users/trade_hubs/update', data={
        'id': hubs['outer'].id,
        'check_state': 'true',
    })
    assert resp.status_code == 200

    db.session.expire(user)
    assert hubs['outer'] in user.trade_hubs


def test_removes_hub_from_user(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], hubs: dict[str, UniverseSystem]) -> None:
    """Cover removes hub from user."""
    client, user = auth_client
    user.trade_hubs.append(hubs['outer'])
    db.session.commit()

    resp = client.post('/users/trade_hubs/update', data={
        'id': hubs['outer'].id,
        'check_state': 'false',
    })
    assert resp.status_code == 200

    db.session.expire(user)
    assert hubs['outer'] not in user.trade_hubs


def test_404_for_nonexistent_hub(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Return a missing-resource response for nonexistent hub."""
    client, _ = auth_client
    resp = client.post('/users/trade_hubs/update', data={'id': 9999, 'check_state': 'true'})
    assert resp.status_code == 404
