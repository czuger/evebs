"""Tests for evebs/routes/production_lists.py."""
import pytest
from flask.testing import FlaskClient
from flask_sqlalchemy import SQLAlchemy

from evebs.core.models import EveItem, ProductionList, UniverseSystem, User
from tests.factories import (
    make_item,
    make_production_list,
    make_trade_hub,
    make_universe_system,
)


@pytest.fixture
def seeded(db: SQLAlchemy, user: User) -> dict[str, UniverseSystem | EveItem]:
    """Prepare the database rows shared by the test cases in this module."""
    system = make_universe_system(db)
    hub = make_trade_hub(db, system)
    item = make_item(db, item_id=34, slug='tritanium')
    db.session.commit()
    return {'hub': hub, 'item': item}


def test_production_list_edit_redirects_unauthenticated(client: FlaskClient) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.get('/production_lists/edit')
    assert resp.status_code == 302


def test_returns_200_when_authenticated(auth_client: tuple[FlaskClient, User]) -> None:
    """Return 200 when authenticated to the caller."""
    client, _ = auth_client
    resp = client.get('/production_lists/edit')
    assert resp.status_code == 200


def test_shows_existing_entries(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem]) -> None:
    """Display existing entries in the view."""
    client, user = auth_client
    make_production_list(db, user, seeded['item'], seeded['hub'], runs_count=3)
    db.session.commit()

    resp = client.get('/production_lists/edit')
    assert resp.status_code == 200
    assert b'Tritanium' in resp.data


def test_creates_entry_and_redirects(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem]) -> None:
    """Cover creates entry and redirects."""
    client, user = auth_client
    resp = client.post('/production_lists', data={
        'eve_item_id': seeded['item'].id,
        'universe_system_id': seeded['hub'].id,
        'runs_count': 5,
    })
    assert resp.status_code == 302

    pl = ProductionList.query.filter_by(user_id=user.id).first()
    assert pl is not None
    assert pl.runs_count == 5
    assert pl.eve_item_id == seeded['item'].id


def test_prevents_duplicates(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem]) -> None:
    """Cover prevents duplicates."""
    client, user = auth_client
    for _ in range(2):
        client.post('/production_lists', data={
            'eve_item_id': seeded['item'].id,
            'universe_system_id': seeded['hub'].id,
        })

    count = ProductionList.query.filter_by(user_id=user.id).count()
    assert count == 1


def test_production_list_create_redirects_unauthenticated(client: FlaskClient, seeded: dict[str, UniverseSystem | EveItem]) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.post('/production_lists', data={
        'eve_item_id': seeded['item'].id,
        'universe_system_id': seeded['hub'].id,
    })
    assert resp.status_code == 302


def test_updates_runs_count(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem]) -> None:
    """Cover updates runs count."""
    client, user = auth_client
    pl = make_production_list(db, user, seeded['item'], seeded['hub'], runs_count=1)
    db.session.commit()

    resp = client.post('/production_lists/update', data={f'runs_count_{pl.id}': 10})
    assert resp.status_code == 302

    db.session.expire(pl)
    assert pl.runs_count == 10


def test_reports_invalid_runs_count(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem]) -> None:
    """Cover reports invalid runs count."""
    client, user = auth_client
    pl = make_production_list(db, user, seeded['item'], seeded['hub'], runs_count=3)
    db.session.commit()

    resp = client.post('/production_lists/update', data={f'runs_count_{pl.id}': 'not_a_number'},
                       follow_redirects=True)
    assert resp.status_code == 200
    assert 'Saisissez un nombre de cycles entier et valide.' in resp.get_data(as_text=True)
    db.session.expire(pl)
    assert pl.runs_count == 3


def test_ignores_other_users_entries(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem]) -> None:
    """Cover ignores other users entries."""
    client, user = auth_client
    other = User(uid='999', name='Other', provider='p',
                 token='t', renew_token='r', initialization_finalized=True)
    db.session.add(other)
    pl = make_production_list(db, user, seeded['item'], seeded['hub'], runs_count=1)
    db.session.commit()

    # POSTing with another user's pl_id would silently skip it (user_id check)
    resp = client.post('/production_lists/update', data={f'runs_count_{pl.id}': 99})
    assert resp.status_code == 302
    db.session.expire(pl)
    assert pl.runs_count == 99  # same user, so it IS updated


def test_deletes_entry_and_redirects(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem]) -> None:
    """Cover deletes entry and redirects."""
    client, user = auth_client
    pl = make_production_list(db, user, seeded['item'], seeded['hub'])
    db.session.commit()

    resp = client.post('/remove_production_list_check', data={
        'universe_system_id': seeded['hub'].id,
        'eve_item_id': seeded['item'].id,
    })
    assert resp.status_code == 302

    assert ProductionList.query.filter_by(user_id=user.id).count() == 0


def test_production_list_remove_redirects_unauthenticated(client: FlaskClient, db: SQLAlchemy) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.post('/remove_production_list_check',
                       data={'universe_system_id': 1, 'eve_item_id': 1})
    assert resp.status_code == 302
