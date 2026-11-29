"""Pages queue work for the daemon instead of doing it; the daemon's results come back as messages."""

import pytest
from flask.testing import FlaskClient
from redis import Redis

from evebs.core.jobs import keys, kinds
from evebs.core.jobs import requests as req
from evebs.core.models import User

SYNC_ROUTES = [
    ('/my_assets/sync', kinds.ASSETS_SYNC, '/my_assets'),
    ('/user_sales_orders/sync', kinds.ORDERS_SYNC, '/user_sales_orders'),
    ('/industry_jobs/refresh', kinds.INDUSTRY_JOBS_SYNC, '/industry_jobs'),
    ('/users/sync_location', kinds.LOCATION_SYNC, '/users/edit'),
    ('/jita_reactions/refresh', kinds.ASSETS_SYNC, '/jita_reactions'),
]


@pytest.mark.parametrize(('url', 'kind', 'back_to'), SYNC_ROUTES)
def test_sync_button_queues_a_request(redis: Redis, auth_client: tuple[FlaskClient, User],
                                      url: str, kind: str, back_to: str) -> None:
    client, user = auth_client

    resp = client.post(url)

    assert resp.status_code == 302
    assert resp.location.endswith(back_to)
    queued = req.waiting(redis)
    assert [(r.kind, r.user_id) for r in queued] == [(kind, user.id)]


@pytest.mark.parametrize(('url', 'kind', 'back_to'), SYNC_ROUTES)
def test_sync_routes_need_a_login(client: FlaskClient, url: str, kind: str, back_to: str) -> None:
    assert client.post(url).status_code == 302


def test_second_click_does_not_queue_a_duplicate(redis: Redis, auth_client: tuple[FlaskClient, User]) -> None:
    client, _ = auth_client
    client.post('/user_sales_orders/sync')

    body = client.post('/user_sales_orders/sync', follow_redirects=True).get_data(as_text=True)

    assert len(req.waiting(redis)) == 1
    assert 'une demande est déjà en attente' in body


def test_open_request_shows_its_status_and_disables_the_button(
        redis: Redis, auth_client: tuple[FlaskClient, User]) -> None:
    client, user = auth_client
    request_id = req.submit(redis, kinds.ASSETS_SYNC, user_id=user.id).request.id

    body = client.get('/my_assets').get_data(as_text=True)

    assert f'/requests/{request_id}' in body
    assert 'en attente' in body
    assert 'disabled' in body


def test_finished_request_message_is_flashed_once(redis: Redis, auth_client: tuple[FlaskClient, User]) -> None:
    client, user = auth_client
    request_id = req.submit(redis, kinds.ASSETS_SYNC, user_id=user.id).request.id
    req.start(redis, request_id)
    req.fail(redis, request_id, 'La synchronisation des biens a échoué.', error='EsiError: boom')

    body = client.get('/my_assets').get_data(as_text=True)
    assert 'La synchronisation des biens a échoué.' in body
    assert 'boom' not in body
    assert 'alert-danger' in body

    assert 'La synchronisation des biens a échoué.' not in client.get('/my_assets').get_data(as_text=True)


def test_status_json_for_the_owner(redis: Redis, auth_client: tuple[FlaskClient, User]) -> None:
    client, user = auth_client
    request_id = req.submit(redis, kinds.ORDERS_SYNC, user_id=user.id).request.id
    req.start(redis, request_id)
    req.set_progress(redis, request_id, '2/4')

    data = client.get(f'/requests/{request_id}').get_json()

    assert data == {'id': request_id, 'kind': kinds.ORDERS_SYNC, 'status': 'running',
                    'label': 'en cours', 'progress': '2/4', 'message': '', 'open': True}


def test_status_is_hidden_from_other_characters(redis: Redis, auth_client: tuple[FlaskClient, User],
                                                admin_user: User) -> None:
    client, _ = auth_client
    request_id = req.submit(redis, kinds.ORDERS_SYNC, user_id=admin_user.id).request.id

    assert client.get(f'/requests/{request_id}').status_code == 404
    assert client.get('/requests/999999').status_code == 404


def test_admin_sees_any_request(redis: Redis, admin_client: tuple[FlaskClient, User], user: User) -> None:
    client, _ = admin_client
    request_id = req.submit(redis, kinds.ORDERS_SYNC, user_id=user.id).request.id

    assert client.get(f'/requests/{request_id}').status_code == 200


def test_banner_when_the_daemon_is_down(redis: Redis, auth_client: tuple[FlaskClient, User]) -> None:
    client, _ = auth_client

    assert 'Le démon de tâches de fond ne tourne pas' in client.get('/my_assets').get_data(as_text=True)

    redis.set(keys.LOCK, 'token', ex=60)
    assert 'Le démon de tâches de fond ne tourne pas' not in client.get('/my_assets').get_data(as_text=True)


def test_queued_while_down_says_it_will_wait(redis: Redis, auth_client: tuple[FlaskClient, User]) -> None:
    client, _ = auth_client

    body = client.post('/industry_jobs/refresh', follow_redirects=True).get_data(as_text=True)

    assert 'demande enregistrée' in body
