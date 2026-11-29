"""Tests for evebs/routes/main.py."""

from flask.testing import FlaskClient

from evebs.core.models import User


def test_returns_200_when_unauthenticated(client: FlaskClient) -> None:
    """Return 200 when unauthenticated to the caller."""
    resp = client.get('/')
    assert resp.status_code == 200


def test_redirects_authenticated_user_to_buy_orders(auth_client: tuple[FlaskClient, User]) -> None:
    """Cover redirects authenticated user to buy orders."""
    client, _ = auth_client
    resp = client.get('/')
    assert resp.status_code == 302
    assert 'buy_orders' in resp.location
