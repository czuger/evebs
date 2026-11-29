"""Tests for evebs/routes/copy_lists.py."""
import pytest
from flask.testing import FlaskClient
from flask_sqlalchemy import SQLAlchemy

from evebs.core.models import CopyList, EveItem, UniverseSystem, User
from tests.factories import make_item, make_trade_hub, make_universe_system


@pytest.fixture
def seeded(db: SQLAlchemy) -> dict[str, UniverseSystem | EveItem]:
    """Prepare the database rows shared by the test cases in this module."""
    system = make_universe_system(db)
    hub = make_trade_hub(db, system)
    item = make_item(db, item_id=34, slug='tritanium')
    db.session.commit()
    return {'hub': hub, 'item': item}


def test_copy_list_edit_redirects_unauthenticated(client: FlaskClient) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.get('/copy_lists/edit')
    assert resp.status_code == 302


def test_returns_200_when_authenticated(auth_client: tuple[FlaskClient, User]) -> None:
    """Return 200 when authenticated to the caller."""
    client, _ = auth_client
    resp = client.get('/copy_lists/edit')
    assert resp.status_code == 200


def test_creates_entry_and_redirects(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem]) -> None:
    """Cover creates entry and redirects."""
    client, user = auth_client
    resp = client.post('/copy_lists', data={
        'eve_item_id': seeded['item'].id,
        'universe_system_id': seeded['hub'].id,
        'runs_count': 3,
    })
    assert resp.status_code == 302

    cl = CopyList.query.filter_by(user_id=user.id).first()
    assert cl is not None
    assert cl.runs_count == 3


def test_prevents_duplicates(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem]) -> None:
    """Cover prevents duplicates."""
    client, user = auth_client
    for _ in range(2):
        client.post('/copy_lists', data={
            'eve_item_id': seeded['item'].id,
            'universe_system_id': seeded['hub'].id,
        })

    assert CopyList.query.filter_by(user_id=user.id).count() == 1


def test_copy_list_create_redirects_unauthenticated(client: FlaskClient, seeded: dict[str, UniverseSystem | EveItem]) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.post('/copy_lists', data={
        'eve_item_id': seeded['item'].id,
        'universe_system_id': seeded['hub'].id,
    })
    assert resp.status_code == 302


def test_deletes_entry_and_returns_204(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem]) -> None:
    """Cover deletes entry and returns 204."""
    client, user = auth_client
    cl = CopyList(
        user_id=user.id,
        eve_item_id=seeded['item'].id,
        universe_system_id=seeded['hub'].id,
        runs_count=1,
    )
    db.session.add(cl)
    db.session.commit()

    resp = client.post('/remove_copy_list_check', data={
        'universe_system_id': seeded['hub'].id,
        'eve_item_id': seeded['item'].id,
    })
    assert resp.status_code == 204
    assert CopyList.query.filter_by(user_id=user.id).count() == 0


def test_copy_list_remove_check_redirects_unauthenticated(client: FlaskClient, db: SQLAlchemy) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.post('/remove_copy_list_check',
                       data={'universe_system_id': 1, 'eve_item_id': 1})
    assert resp.status_code == 302
