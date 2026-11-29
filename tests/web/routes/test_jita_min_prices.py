"""Tests for evebs/routes/jita_min_prices.py."""
from flask.testing import FlaskClient
from flask_sqlalchemy import SQLAlchemy

from evebs.core.models import User
from tests.factories import make_item, make_jita_min_price


def test_redirects_unauthenticated(client: FlaskClient) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.get('/jita_min_prices')
    assert resp.status_code == 302


def test_returns_200_empty(auth_client: tuple[FlaskClient, User]) -> None:
    """Return 200 empty to the caller."""
    client, _ = auth_client
    resp = client.get('/jita_min_prices')
    assert resp.status_code == 200


def test_lists_item(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover lists item."""
    client, _ = auth_client
    item = make_item(db, item_id=34, name='Tritanium', slug='tritanium')
    make_jita_min_price(db, item, min_sell_price=5.5)
    db.session.commit()

    resp = client.get('/jita_min_prices')
    assert resp.status_code == 200
    assert b'Tritanium' in resp.data


def test_search_filters_by_name(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover search filters by name."""
    client, _ = auth_client
    tri = make_item(db, item_id=34, name='Tritanium', slug='tritanium')
    pye = make_item(db, item_id=35, name='Pyerite', slug='pyerite')
    make_jita_min_price(db, tri, min_sell_price=5.5)
    make_jita_min_price(db, pye, min_sell_price=12.0)
    db.session.commit()

    resp = client.get('/jita_min_prices?q=pyer')
    assert resp.status_code == 200
    assert b'Pyerite' in resp.data
    assert b'Tritanium' not in resp.data
