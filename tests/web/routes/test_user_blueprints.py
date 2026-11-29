from flask.testing import FlaskClient

from evebs.core.models import User


def test_redirects_unauthenticated(client: FlaskClient) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.get('/user_blueprints')
    assert resp.status_code == 302


def test_returns_200_when_authenticated(auth_client: tuple[FlaskClient, User]) -> None:
    """Return 200 when authenticated to the caller."""
    client, _ = auth_client
    resp = client.get('/user_blueprints')
    assert resp.status_code == 200


def test_empty_state_renders(auth_client: tuple[FlaskClient, User]) -> None:
    """The rendered view displays its empty-state message with no matching rows."""
    client, _ = auth_client
    resp = client.get('/user_blueprints')
    assert b'Aucun plan' in resp.data
