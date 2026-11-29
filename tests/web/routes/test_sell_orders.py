"""Tests for evebs/routes/sell_orders.py.

The route values items against MarketProphetForecast (region The Forge, confidence 0.95):
avg_predicted → forecast price, vol_predicted → forecast volume, taken from the last
forecast day. The low-quality warning/filter is driven by price_spread_pct (>= 0.30 =
Uncertain/Highly Volatile) and the Tendency column by price_direction.
"""
from datetime import date, timedelta

from flask.testing import FlaskClient
from flask_sqlalchemy import SQLAlchemy

from evebs.core.models import EveItem, MarketProphetForecast, User
from tests.factories import make_blueprint, make_item, make_jita_min_price

FORGE = 10000002


def _seed_forecast(db: SQLAlchemy, item: EveItem, price_spread_pct: float=0.1, price_direction: int=1, avg: float=1000.0, vol: float=2000.0) -> None:
    """Seed forecast for the test fixture."""
    start = date.today()
    for i in range(5):
        db.session.add(MarketProphetForecast(
            region_id=FORGE, type_id=item.id, confidence=0.95,
            forecast_date=start + timedelta(days=i + 1),
            avg_predicted=avg, avg_lower=avg - 50, avg_upper=avg + 50,
            low_predicted=avg - 100, low_lower=avg - 150, low_upper=avg - 50,
            high_predicted=avg + 100, high_lower=avg + 50, high_upper=avg + 150,
            vol_predicted=vol, vol_lower=vol - 100, vol_upper=vol + 100,
            price_spread=200.0, price_spread_pct=price_spread_pct,
            price_direction=price_direction))
    db.session.commit()


def test_redirects_unauthenticated(client: FlaskClient) -> None:
    """A signed-out request is redirected to the login flow."""
    assert client.get('/sell_orders').status_code == 302


def test_returns_200_with_nothing_seeded(auth_client: tuple[FlaskClient, User]) -> None:
    """Return 200 with nothing seeded to the caller."""
    client, _ = auth_client
    assert client.get('/sell_orders').status_code == 200


def _sell_orders_show_seed_priced_item(db: SQLAlchemy, user: User, price_spread_pct: float=0.1, price_direction: int=1) -> EveItem:
    """Sell orders show seed priced item for the test fixture."""
    user.sell_orders_filtering = {'min_margin_percent': 0, 'min_batch_margin_amount': 0}
    mat = make_item(db, item_id=34, slug='tritanium', name='Tritanium')
    prod = make_item(db, item_id=35, slug='ammo-sell', name='Ammo Sell')
    bp = make_blueprint(db, prod, blueprint_id=10035, nb_runs=1, prod_qtt=10)
    bp.activity_type = 'manufacturing'
    bp.manufacturing_tree = {'34': {'quantity': 100, 'name': 'Tritanium', 'chain': {}}}
    make_jita_min_price(db, mat, min_sell_price=5.0)      # materials priced → uic row exists
    make_jita_min_price(db, prod, min_sell_price=900.0)   # product priced → view join
    _seed_forecast(db, prod, price_spread_pct=price_spread_pct, price_direction=price_direction)
    db.session.commit()
    return prod


def test_lists_item_priced_against_forecast(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover lists item priced against forecast."""
    client, user = auth_client
    _sell_orders_show_seed_priced_item(db, user)
    resp = client.get('/sell_orders')
    assert resp.status_code == 200
    body = resp.data
    assert b'Ammo Sell' in body
    assert 'Prix prévisionnel / unité'.encode() in body
    assert 'Vol. prévisionnel'.encode() in body
    assert b'Tendance' in body
    assert b'Vendu (7 j)' in body
    assert b'&#9650;' in body                  # price_direction=1 → up tendency
    assert b'/market_forecasts/35' in body     # price links to the forecast detail


def test_low_quality_shows_warning(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover low quality shows warning."""
    client, user = auth_client
    _sell_orders_show_seed_priced_item(db, user, price_spread_pct=0.4)   # Uncertain
    resp = client.get('/sell_orders')
    assert resp.status_code == 200
    assert b'fa-exclamation-triangle' in resp.data


def test_high_quality_has_no_warning(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover high quality has no warning."""
    client, user = auth_client
    _sell_orders_show_seed_priced_item(db, user, price_spread_pct=0.05)  # Very Stable
    resp = client.get('/sell_orders')
    assert resp.status_code == 200
    assert b'fa-exclamation-triangle' not in resp.data


def test_hide_low_quality_filter_excludes_row(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover hide low quality filter excludes row."""
    client, user = auth_client
    _sell_orders_show_seed_priced_item(db, user, price_spread_pct=0.4)
    user.sell_orders_filtering = {**user.sell_orders_filtering, 'hide_low_confidence': True}
    db.session.commit()
    resp = client.get('/sell_orders')
    assert resp.status_code == 200
    assert b'Ammo Sell' not in resp.data


def test_low_quality_kept_when_filter_off(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover low quality kept when filter off."""
    client, user = auth_client
    _sell_orders_show_seed_priced_item(db, user, price_spread_pct=0.4)
    user.sell_orders_filtering = {**user.sell_orders_filtering, 'hide_low_confidence': False}
    db.session.commit()
    resp = client.get('/sell_orders')
    assert resp.status_code == 200
    assert b'Ammo Sell' in resp.data


def test_hide_low_quality_keeps_high_quality_row(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover hide low quality keeps high quality row."""
    client, user = auth_client
    _sell_orders_show_seed_priced_item(db, user, price_spread_pct=0.05)
    user.sell_orders_filtering = {**user.sell_orders_filtering, 'hide_low_confidence': True}
    db.session.commit()
    resp = client.get('/sell_orders')
    assert resp.status_code == 200
    assert b'Ammo Sell' in resp.data
