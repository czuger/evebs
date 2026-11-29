import threading

import pytest
from werkzeug.serving import make_server

pytest.importorskip('playwright', reason='playwright not installed — skipping e2e tests')

from collections.abc import Iterator

from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from playwright.sync_api import Page

from evebs.core.models import EveItem, MarketGroup, User
from tests.factories import make_item, make_market_group


@pytest.fixture(scope='session')
def live_server_url(app: Flask) -> Iterator[str]:
    """Serve the Flask app over a local socket for browser tests."""
    srv = make_server('127.0.0.1', 5099, app)
    t = threading.Thread(target=srv.serve_forever)
    t.daemon = True
    t.start()
    yield 'http://127.0.0.1:5099'
    srv.shutdown()


@pytest.fixture
def auth_page(page: Page, user: User, live_server_url: str) -> Page:
    """Playwright page authenticated as `user` via the test-only login endpoint."""
    page.goto(live_server_url + f'/auth/test_login/{user.id}')
    yield page


@pytest.fixture
def root_group(db: SQLAlchemy) -> MarketGroup:
    """Seed a market group for the item browser."""
    grp = make_market_group(db, group_id=100, name='Ships')
    db.session.commit()
    return grp


@pytest.fixture
def leaf_group(db: SQLAlchemy, root_group: MarketGroup) -> MarketGroup:
    """Seed a leaf under the market group."""
    grp = make_market_group(db, group_id=101, name='Frigates', parent=root_group)
    db.session.commit()
    return grp


@pytest.fixture
def eve_item(db: SQLAlchemy, leaf_group: MarketGroup) -> EveItem:
    """Place a catalog item in the leaf group."""
    item = make_item(db, item_id=582, name='Rifter', slug='rifter',
                     market_group=leaf_group)
    db.session.commit()
    return item
