"""Tests for evebs/routes/admin.py."""
from flask.testing import FlaskClient
from flask_sqlalchemy import SQLAlchemy

from evebs.models import LastUpdate, User, UserActivityLog


def test_admin_show_redirects_unauthenticated(client: FlaskClient) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.get('/admin_tools')
    assert resp.status_code == 302


def test_admin_show_redirects_non_admin_to_denied(auth_client: tuple[FlaskClient, User]) -> None:
    """Cover admin show redirects non admin to denied."""
    client, _ = auth_client
    resp = client.get('/admin_tools')
    assert resp.status_code == 302
    assert 'denied' in resp.location


def test_admin_show_returns_200_for_admin(admin_client: tuple[FlaskClient, User]) -> None:
    """Cover admin show returns 200 for admin."""
    client, _ = admin_client
    resp = client.get('/admin_tools')
    assert resp.status_code == 200


def test_shows_last_update_entries(db: SQLAlchemy, admin_client: tuple[FlaskClient, User]) -> None:
    """Display last update entries in the view."""
    LastUpdate.set('hourly')
    LastUpdate.set('daily')
    db.session.commit()

    client, _ = admin_client
    resp = client.get('/admin_tools')
    assert resp.status_code == 200


def test_admin_denied_redirects_unauthenticated(client: FlaskClient) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.get('/admin_tools/denied')
    assert resp.status_code == 302


def test_returns_200_when_authenticated(auth_client: tuple[FlaskClient, User]) -> None:
    """Return 200 when authenticated to the caller."""
    client, _ = auth_client
    resp = client.get('/admin_tools/denied')
    assert resp.status_code == 200


def test_admin_activity_redirects_unauthenticated(client: FlaskClient) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.get('/admin_tools/activity')
    assert resp.status_code == 302


def test_admin_activity_redirects_non_admin_to_denied(auth_client: tuple[FlaskClient, User]) -> None:
    """Cover admin activity redirects non admin to denied."""
    client, _ = auth_client
    resp = client.get('/admin_tools/activity')
    assert resp.status_code == 302
    assert 'denied' in resp.location


def test_admin_activity_returns_200_for_admin(admin_client: tuple[FlaskClient, User]) -> None:
    """Cover admin activity returns 200 for admin."""
    client, _ = admin_client
    resp = client.get('/admin_tools/activity')
    assert resp.status_code == 200


def test_shows_activity_log_entries(db: SQLAlchemy, admin_client: tuple[FlaskClient, User]) -> None:
    """Display activity log entries in the view."""
    log = UserActivityLog(ip='127.0.0.1', action='login', user='Test Pilot')
    db.session.add(log)
    db.session.commit()

    client, _ = admin_client
    resp = client.get('/admin_tools/activity')
    assert resp.status_code == 200
    assert b'127.0.0.1' in resp.data
