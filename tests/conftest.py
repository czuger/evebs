import os
import sys
from datetime import UTC, datetime, timedelta

import pytest

# Must be set before any project import so config.py picks up the test database.
os.environ['EVEBS_TEST_DB'] = '1'

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _PROJECT_ROOT)

from collections.abc import Iterator

from flask import Flask
from flask.testing import FlaskClient
from flask_sqlalchemy import SQLAlchemy
from redis import Redis
from sqlalchemy import text

from evebs.core.config import TEST_REDIS_DB, Config
from evebs.core.db import db as _db
from evebs.core.models import User
from evebs.core.redis_client import connect
from evebs.web.app import create_app


def truncate_all_tables(db: SQLAlchemy) -> None:
    """Truncate every real table and refresh the materialized views."""
    tables = [t for t in db.metadata.sorted_tables if not t.info.get('is_view')]
    if not tables:
        return
    names = ', '.join(f'"{t.name}"' for t in tables)
    db.session.execute(text(f'TRUNCATE {names} RESTART IDENTITY CASCADE'))
    # Materialized views (excluded from the TRUNCATE as views) — refresh them so a
    # prior test's data doesn't leak.
    db.session.execute(text('REFRESH MATERIALIZED VIEW jita_min_prices'))
    db.session.execute(text('REFRESH MATERIALIZED VIEW jita_price_forecast_linear_regression'))
    db.session.execute(text('REFRESH MATERIALIZED VIEW jita_volume_forecast_linear_regression'))
    db.session.commit()


@pytest.fixture(scope='session')
def app() -> Iterator[Flask]:
    """Provide one testing app and keep its context open for the session."""
    _app = create_app()
    _app.config['TESTING'] = True
    with _app.app_context():
        yield _app


@pytest.fixture(autouse=True)
def _truncate(app: Flask) -> Iterator[None]:
    """Give each test an empty database."""
    with app.app_context():
        truncate_all_tables(_db)
    yield


@pytest.fixture(autouse=True)
def redis() -> Iterator[Redis]:
    """Give each test an empty Redis database (always the dedicated test db)."""
    assert Config.REDIS_URL.endswith(f'/{TEST_REDIS_DB}'), Config.REDIS_URL
    client = connect()
    client.flushdb()
    yield client
    client.close()


@pytest.fixture
def db(app: Flask, _truncate: None) -> Iterator[SQLAlchemy]:
    """Open app context with a clean session for direct DB access."""
    with app.app_context():
        yield _db
        _db.session.rollback()


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    """Provide the current app’s unsigned browser client."""
    return app.test_client()


@pytest.fixture
def user(db: SQLAlchemy) -> User:
    """Persist a test character with valid EVE credentials."""
    u = User(
        uid='123456789',
        name='Test Pilot',
        provider='eve_online_sso',
        token='tok_test',
        renew_token='refresh_test',
        expires_on=datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1),
        initialization_finalized=True,
    )
    db.session.add(u)
    db.session.commit()
    db.session.refresh(u)
    return u


@pytest.fixture
def admin_user(db: SQLAlchemy) -> User:
    """Persist a test character with administrator privileges."""
    u = User(
        uid='987654321',
        name='Admin Pilot',
        provider='eve_online_sso',
        token='tok_admin',
        renew_token='refresh_admin',
        expires_on=datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1),
        admin=True,
        initialization_finalized=True,
    )
    db.session.add(u)
    db.session.commit()
    db.session.refresh(u)
    return u


def _log_in(client: FlaskClient, user_id: int) -> None:
    """Set the Flask-Login state used by authenticated test clients."""
    with client.session_transaction() as sess:
        sess['_user_id'] = str(user_id)
        sess['_fresh'] = True


@pytest.fixture
def auth_client(client: FlaskClient, user: User) -> tuple[FlaskClient, User]:
    """Test client logged in as a regular user. Returns (client, user)."""
    _log_in(client, user.id)
    return client, user


@pytest.fixture
def admin_client(client: FlaskClient, admin_user: User) -> tuple[FlaskClient, User]:
    """Test client logged in as an admin. Returns (client, admin_user)."""
    _log_in(client, admin_user.id)
    return client, admin_user
