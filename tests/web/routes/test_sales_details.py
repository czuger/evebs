"""Tests for evebs/routes/sales_details.py."""
from datetime import date

from flask.testing import FlaskClient
from flask_sqlalchemy import SQLAlchemy

from evebs.core.models import User
from tests.factories import make_item, make_sales_final, make_universe_system

JITA = 30000142


def test_redirects_unauthenticated(client: FlaskClient) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.get('/sales_details/34')
    assert resp.status_code == 302


def test_404_for_missing_item(auth_client: tuple[FlaskClient, User]) -> None:
    """Return a missing-resource response for missing item."""
    client, _ = auth_client
    resp = client.get('/sales_details/999999')
    assert resp.status_code == 404


def test_lists_sales_for_item(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover lists sales for item."""
    client, _ = auth_client
    jita = make_universe_system(db, system_id=JITA, name='Jita')
    item = make_item(db, item_id=34, slug='tritanium', name='Tritanium')
    make_sales_final(db, item, jita, day=date(2026, 6, 10), volume=500, price=12.5, order_id=111)
    make_sales_final(db, item, jita, day=date(2026, 6, 11), volume=700, price=13.0, order_id=222)
    db.session.commit()

    resp = client.get(f'/sales_details/{item.id}')
    assert resp.status_code == 200
    body = resp.data
    assert b'Tritanium' in body
    assert 'Détail des ventes'.encode() in body
    assert b'Jita' in body
    assert b'111' in body and b'222' in body


def test_empty_when_no_sales(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover empty when no sales."""
    client, _ = auth_client
    item = make_item(db, item_id=35, slug='ammo', name='Ammo')
    db.session.commit()

    resp = client.get(f'/sales_details/{item.id}')
    assert resp.status_code == 200
    assert 'Aucune vente enregistrée pour cet objet.'.encode() in resp.data
