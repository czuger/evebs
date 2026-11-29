"""Tests for evebs/routes/market_groups.py."""
from flask.testing import FlaskClient
from flask_sqlalchemy import SQLAlchemy

from tests.factories import make_market_group


def test_returns_200_unauthenticated(client: FlaskClient, db: SQLAlchemy) -> None:
    """Return 200 unauthenticated to the caller."""
    resp = client.get('/market_groups')
    assert resp.status_code == 200


def test_shows_root_groups(client: FlaskClient, db: SQLAlchemy) -> None:
    """Display root groups in the view."""
    make_market_group(db, group_id=1, name='Ammunition & Charges')
    db.session.commit()
    resp = client.get('/market_groups')
    assert resp.status_code == 200
    assert 'Ammunition' in resp.data.decode()


def test_does_not_show_child_groups(client: FlaskClient, db: SQLAlchemy) -> None:
    """Cover does not show child groups."""
    parent = make_market_group(db, group_id=1, name='Parent')
    make_market_group(db, group_id=2, name='Child', parent=parent)
    db.session.commit()
    resp = client.get('/market_groups')
    assert b'Parent' in resp.data
    assert b'Child' not in resp.data
