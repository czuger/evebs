"""Tests for evebs/routes/auth.py."""
import base64
import json
from unittest.mock import MagicMock, patch

from flask.testing import FlaskClient
from flask_sqlalchemy import SQLAlchemy

from evebs.core.models import User
from evebs.web.routes.auth import _jwt_payload

# ---------------------------------------------------------------------------
# _jwt_payload helper
# ---------------------------------------------------------------------------

def _make_jwt(char_id: int=123456789, char_name: str='Test Pilot') -> str:
    """Make jwt for the test fixture."""
    header = base64.urlsafe_b64encode(b'{"alg":"RS256"}').decode().rstrip('=')
    payload = base64.urlsafe_b64encode(
        json.dumps({'sub': f'CHARACTER:EVE:{char_id}', 'name': char_name}).encode()
    ).decode().rstrip('=')
    return f'{header}.{payload}.fakesig'


def test_decodes_sub_and_name() -> None:
    """Cover decodes sub and name."""
    tok = _make_jwt(char_id=999, char_name='Alpha')
    claims = _jwt_payload(tok)
    assert claims['sub'] == 'CHARACTER:EVE:999'
    assert claims['name'] == 'Alpha'


def test_handles_missing_padding() -> None:
    # Payload length not a multiple of 4 — padding must be added
    """Cover handles missing padding."""
    payload = base64.urlsafe_b64encode(b'{"sub":"CHARACTER:EVE:1","name":"x"}').decode().rstrip('=')
    tok = f'header.{payload}.sig'
    claims = _jwt_payload(tok)
    assert claims['sub'] == 'CHARACTER:EVE:1'


# ---------------------------------------------------------------------------
# /auth/eve_online_sso/callback
# ---------------------------------------------------------------------------

def _callback_token_resp(char_id: int=123456789, char_name: str='Test Pilot') -> MagicMock:
    """Callback token resp for the test fixture."""
    jwt = _make_jwt(char_id, char_name)
    r = MagicMock()
    r.ok = True
    r.json.return_value = {
        'access_token': jwt,
        'refresh_token': 'ref_tok',
        'expires_in': 1200,
    }
    return r


def test_missing_code_redirects_to_index(client: FlaskClient) -> None:
    """Cover missing code redirects to index."""
    resp = client.get('/auth/eve_online_sso/callback')
    assert resp.status_code == 302
    assert '/' in resp.location


def _callback_set_oauth_state(client: FlaskClient, state: str='teststate') -> None:
    """Callback set oauth state for the test fixture."""
    with client.session_transaction() as sess:
        sess['oauth_state'] = state


def test_creates_new_user_on_first_login(db: SQLAlchemy, client: FlaskClient) -> None:
    """Cover creates new user on first login."""
    _callback_set_oauth_state(client)
    with patch('evebs.web.routes.auth.requests.post', return_value=_callback_token_resp(char_id=55555)):
        resp = client.get('/auth/eve_online_sso/callback?code=testcode&state=teststate')

    u = User.query.filter_by(uid='55555').first()
    assert u is not None
    assert u.name == 'Test Pilot'
    assert resp.status_code == 302


def test_updates_existing_user_token(db: SQLAlchemy, user: User, client: FlaskClient) -> None:
    """Cover updates existing user token."""
    _callback_set_oauth_state(client)
    with patch('evebs.web.routes.auth.requests.post',
               return_value=_callback_token_resp(char_id=123456789, char_name='Renamed')):
        client.get('/auth/eve_online_sso/callback?code=testcode&state=teststate')

    db.session.expire(user)
    assert user.name == 'Renamed'


def test_failed_token_exchange_redirects(db: SQLAlchemy, client: FlaskClient) -> None:
    """Cover failed token exchange redirects."""
    r = MagicMock()
    r.ok = False
    with patch('evebs.web.routes.auth.requests.post', return_value=r):
        resp = client.get('/auth/eve_online_sso/callback?code=bad')
    assert resp.status_code == 302


def test_signout_logs_out_and_redirects(auth_client: tuple[FlaskClient, User]) -> None:
    """Cover signout logs out and redirects."""
    client, _ = auth_client
    resp = client.get('/signout')
    assert resp.status_code == 302
    # Session should no longer carry user_id
    with client.session_transaction() as sess:
        assert '_user_id' not in sess
