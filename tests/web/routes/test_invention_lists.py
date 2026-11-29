"""Tests for evebs/routes/invention_lists.py."""
import pytest
from flask.testing import FlaskClient
from flask_sqlalchemy import SQLAlchemy

from evebs.core.models import EveItem, InventionList, UniverseSystem, User
from tests.factories import make_item, make_trade_hub, make_universe_system


@pytest.fixture
def seeded(db: SQLAlchemy) -> dict[str, UniverseSystem | EveItem]:
    """Prepare the database rows shared by the test cases in this module."""
    system = make_universe_system(db)
    hub = make_trade_hub(db, system)
    item = make_item(db, item_id=34, slug='tritanium')
    db.session.commit()
    return {'hub': hub, 'item': item}


def test_invention_list_edit_redirects_unauthenticated(client: FlaskClient) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.get('/invention_lists/edit')
    assert resp.status_code == 302


def test_returns_200_when_authenticated(auth_client: tuple[FlaskClient, User]) -> None:
    """Return 200 when authenticated to the caller."""
    client, _ = auth_client
    resp = client.get('/invention_lists/edit')
    assert resp.status_code == 200


def test_creates_entry_and_redirects(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem]) -> None:
    """Cover creates entry and redirects."""
    client, user = auth_client
    resp = client.post('/invention_lists', data={
        'eve_item_id': seeded['item'].id,
        'universe_system_id': seeded['hub'].id,
        'runs_count': 5,
    })
    assert resp.status_code == 302

    il = InventionList.query.filter_by(user_id=user.id).first()
    assert il is not None
    assert il.runs_count == 5


def test_prevents_duplicates(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem]) -> None:
    """Cover prevents duplicates."""
    client, user = auth_client
    for _ in range(2):
        client.post('/invention_lists', data={
            'eve_item_id': seeded['item'].id,
            'universe_system_id': seeded['hub'].id,
        })

    assert InventionList.query.filter_by(user_id=user.id).count() == 1


def test_invention_list_create_redirects_unauthenticated(client: FlaskClient, seeded: dict[str, UniverseSystem | EveItem]) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.post('/invention_lists', data={
        'eve_item_id': seeded['item'].id,
        'universe_system_id': seeded['hub'].id,
    })
    assert resp.status_code == 302


def test_deletes_entry_and_returns_204(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem]) -> None:
    """Cover deletes entry and returns 204."""
    client, user = auth_client
    il = InventionList(
        user_id=user.id,
        eve_item_id=seeded['item'].id,
        universe_system_id=seeded['hub'].id,
        runs_count=1,
    )
    db.session.add(il)
    db.session.commit()

    resp = client.post('/remove_invention_list_check', data={
        'universe_system_id': seeded['hub'].id,
        'eve_item_id': seeded['item'].id,
    })
    assert resp.status_code == 204
    assert InventionList.query.filter_by(user_id=user.id).count() == 0


def test_invention_list_remove_check_redirects_unauthenticated(client: FlaskClient, db: SQLAlchemy) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.post('/remove_invention_list_check',
                       data={'universe_system_id': 1, 'eve_item_id': 1})
    assert resp.status_code == 302
