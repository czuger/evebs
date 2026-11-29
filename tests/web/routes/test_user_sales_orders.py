"""Tests for evebs/routes/user_sales_orders.py."""

from flask.testing import FlaskClient
from flask_sqlalchemy import SQLAlchemy

from evebs.core.models import User


def test_user_sales_orders_show_redirects_unauthenticated(client: FlaskClient) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.get('/user_sales_orders')
    assert resp.status_code == 302


def test_returns_200_when_authenticated(auth_client: tuple[FlaskClient, User]) -> None:
    """Return 200 when authenticated to the caller."""
    client, _ = auth_client
    resp = client.get('/user_sales_orders')
    assert resp.status_code == 200


def test_empty_list_renders(auth_client: tuple[FlaskClient, User]) -> None:
    """The rendered view displays its empty-state message with no matching rows."""
    client, _ = auth_client
    resp = client.get('/user_sales_orders')
    assert b'Aucun ordre.' in resp.data


def test_filters_by_margin_min_when_set(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover filters by margin min when set."""
    client, user = auth_client
    user.sales_orders_show_margin_min = 10
    db.session.commit()
    resp = client.get('/user_sales_orders')
    assert resp.status_code == 200


def test_user_sales_orders_update_redirects_unauthenticated(client: FlaskClient) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.post('/user_sales_orders/update', data={'sales_orders_show_margin_min': '5'})
    assert resp.status_code == 302


def test_updates_margin_and_redirects(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover updates margin and redirects."""
    client, user = auth_client
    resp = client.post('/user_sales_orders/update',
                       data={'sales_orders_show_margin_min': '10'})
    assert resp.status_code == 302
    db.session.refresh(user)
    assert user.sales_orders_show_margin_min == 10
