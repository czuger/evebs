"""Tests for evebs/routes/admin.py."""
from datetime import UTC, datetime

from flask.testing import FlaskClient
from flask_sqlalchemy import SQLAlchemy
from redis import Redis

from evebs.core.jobs import control, journal, kinds, state
from evebs.core.models import LastUpdate, User, UserActivityLog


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


def test_shows_last_runs_and_daemon_status(db: SQLAlchemy, redis: Redis, admin_client: tuple[FlaskClient, User]) -> None:
    """The page lists each scheduled job's last run and the daemon's current work."""
    LastUpdate.set(kinds.MARKET_REFRESH, at=datetime(2026, 11, 29, 11, 45, tzinfo=UTC))
    state.register(redis, pid=42, host='nuc150')
    state.working(redis, kinds.MARKET_FORECAST, 'échéance', None)
    journal.record(redis, journal.Entry(
        kind=kinds.MARKET_HISTORIES, reason='échéance', started=datetime(2026, 11, 29, 3, 0, tzinfo=UTC),
        finished=datetime(2026, 11, 29, 3, 2, tzinfo=UTC), ok=False, message='ESI injoignable'))

    client, _ = admin_client
    body = client.get('/admin_tools').get_data(as_text=True)

    assert '2026-11-29 11:45:00 UTC' in body
    assert 'Processus 42 sur nuc150' in body
    assert 'En cours : <strong>' + kinds.label(kinds.MARKET_FORECAST) in body
    assert 'ESI injoignable' in body
    assert 'Lancer maintenant' in body


def test_run_now_forces_a_scheduled_job(redis: Redis, admin_client: tuple[FlaskClient, User]) -> None:
    """The button sets a force flag that the daemon consumes at its next turn."""
    client, _ = admin_client

    resp = client.post(f'/admin_tools/daemon/run/{kinds.MARKET_REFRESH}', data={'regions': 'all'})

    assert resp.status_code == 302
    assert control.forced(redis) == {kinds.MARKET_REFRESH: 'all'}
    assert 'lancement demandé' in client.get('/admin_tools').get_data(as_text=True)


def test_run_now_rejects_unknown_jobs(redis: Redis, admin_client: tuple[FlaskClient, User]) -> None:
    """Only scheduled jobs can be forced; user syncs go through requests."""
    client, _ = admin_client

    assert client.post(f'/admin_tools/daemon/run/{kinds.ASSETS_SYNC}').status_code == 404
    assert client.post(f'/admin_tools/daemon/run/{kinds.MARKET_REFRESH}',
                       data={'regions': 'moon'}).status_code == 400
    assert control.forced(redis) == {}


def test_run_now_is_for_admins_only(redis: Redis, auth_client: tuple[FlaskClient, User]) -> None:
    """A regular character is redirected and nothing is forced."""
    client, _ = auth_client

    resp = client.post(f'/admin_tools/daemon/run/{kinds.MARKET_FORECAST}')

    assert 'denied' in resp.location
    assert control.forced(redis) == {}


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
