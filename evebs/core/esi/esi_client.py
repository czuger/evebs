import base64
import json
import logging
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import cast

import requests

from evebs.core.config import Config
from evebs.core.db import db
from evebs.core.esi import errors as esi_errors
from evebs.core.models.tables.user import User

logger = logging.getLogger('evebs.core.esi.client')

ESI_BASE = 'https://esi.evetech.net/latest/'
EVE_TOKEN_URL = 'https://login.eveonline.com/v2/oauth/token'
TOKEN_TIMEOUT = 30


type JSONValue = None | bool | int | float | str | list[JSONValue] | dict[str, JSONValue]
type QueryValue = str | int | float | Sequence[str | int | float]


class EsiClient:
    """Retrieve EVE API data with pagination and rate-limit handling."""

    def __init__(
        self, rest_url: str | None = None, params: Mapping[str, QueryValue] | None = None,
    ) -> None:
        """Prepare an ESI request with default query parameters.

        Args:
            rest_url: Resource path relative to the ESI API.
            params: Query parameters supplied by the caller.
        """
        self.rest_url = rest_url
        self.params = dict(params or {})
        self.params['datasource'] = 'tranquility'
        self._pages_count = 0

    def get_page(self, page_number: int | None = None) -> JSONValue:
        """Fetch a page, retrying transient errors and incomplete JSON responses.

        Args:
            page_number: Page to request. When omitted, use the current query.

        Returns:
            The decoded JSON response body.

        Raises:
            EsiError: ESI rejected the request with a permanent error.
            RuntimeError: ESI returned an unrecognized failure status.
        """
        if page_number is not None:
            self.params['page'] = page_number

        url = self._build_url()
        logger.debug('Fetching: %s', url)

        while True:
            try:
                resp = requests.get(url, params=self.params, timeout=30)
                if not resp.ok:
                    self._wait_for_retry(resp, url)
                    continue

                remaining = resp.headers.get('X-Ratelimit-Remaining')
                if remaining is not None and int(remaining) < 20:
                    logger.warning('X-Ratelimit-Remaining=%s — sleeping 1s — %s', remaining, url)
                    time.sleep(1)

                self._pages_count = int(resp.headers.get('x-pages', 0))
                try:
                    return cast(JSONValue, resp.json())
                except json.JSONDecodeError:
                    logger.warning('JSON parse error, retrying...')
                    continue

            except requests.exceptions.Timeout:
                error = esi_errors.OpenTimeout('timeout')
                error.pause()
                continue
            except requests.exceptions.ConnectionError:
                error = esi_errors.SocketError('connection error')
                error.pause()
                continue

    def _wait_for_retry(self, response: requests.Response, url: str) -> None:
        """Honor the server's retry delay or raise a permanent ESI error.

        Args:
            response: Unsuccessful response from ESI.
            url: Resource URL used for logging.

        Raises:
            EsiError: The response represents a permanent API failure.
        """
        error = esi_errors.dispatch(response.status_code, response.text)
        logger.warning('%s got %s', url, error)
        if not error.should_retry():
            raise error
        retry_after = response.headers.get('Retry-After')
        if retry_after is None:
            error.pause()
        else:
            delay = float(retry_after)
            logger.warning('Retry-After: sleeping %.1fs — %s', delay, url)
            time.sleep(delay)

    def get_all_pages(self) -> list[JSONValue]:
        """Combine paginated results, treating a keyed response as one record."""
        result = []
        self.params['page'] = 1

        while True:
            logger.debug('Requesting page %s/%s', self.params['page'], self._pages_count)
            page_data = self.get_page()
            if isinstance(page_data, list):
                result.extend(page_data)
            elif isinstance(page_data, dict):
                result.append(page_data)

            if self._pages_count <= 1:
                break
            self.params['page'] += 1
            if self.params['page'] > self._pages_count:
                self.params.pop('page', None)
                break

        return result

    def set_auth_token(self, user: User) -> bool:
        """Attach the character’s token, refreshing it if it has expired.

        Args:
            user: Character whose OAuth credentials apply.

        Returns:
            Whether the character has the credentials needed for authentication.
        """
        if not (user.expires_on and user.token and user.renew_token):
            return False

        if user.expires_on.replace(tzinfo=user.expires_on.tzinfo or UTC) < datetime.now(UTC):
            self._renew_token(user)

        self.params['token'] = user.token
        return True

    def _renew_token(self, user: User) -> None:
        """Persist a renewed EVE access token on a successful refresh.

        Args:
            user: Character whose refresh token is sent to EVE SSO.
        """
        client_id = Config.ESI_CLIENT_ID
        secret_key = Config.ESI_SECRET_KEY
        auth = base64.b64encode(f'{client_id}:{secret_key}'.encode()).decode()
        resp = requests.post(EVE_TOKEN_URL, data={
            'grant_type': 'refresh_token',
            'refresh_token': user.renew_token,
        }, headers={'Authorization': f'Basic {auth}',
                    'Content-Type': 'application/x-www-form-urlencoded'}, timeout=TOKEN_TIMEOUT)
        if resp.ok:
            data = resp.json()
            user.token = data['access_token']
            user.expires_on = datetime.now(UTC).replace(tzinfo=None) + timedelta(seconds=data.get('expires_in', 1200))
            db.session.commit()

    def _build_url(self) -> str:
        """Resolve the resource URL against the configured ESI endpoint."""
        if self.rest_url is None:
            raise ValueError('An ESI resource path is required.')
        return ESI_BASE + self.rest_url.lstrip('/')
