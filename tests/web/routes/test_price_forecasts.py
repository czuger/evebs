"""Tests for evebs/routes/price_forecasts.py + the dual-window forecast materialized views."""
from datetime import date, timedelta

from flask.testing import FlaskClient
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text

from evebs.core.models import EveItem, UniverseSystem, User
from tests.factories import make_item, make_sales_final, make_universe_system

JITA = 30000142


def _refresh(db: SQLAlchemy) -> None:
    """Refresh for the test fixture."""
    db.session.execute(text('REFRESH MATERIALIZED VIEW jita_price_forecast_linear_regression'))
    db.session.execute(text('REFRESH MATERIALIZED VIEW jita_volume_forecast_linear_regression'))
    db.session.commit()


def _seed_sales(db: SQLAlchemy, item: EveItem, jita: UniverseSystem, n_days: int=12, base_price: float=100.0, p_slope: float=5.0, base_vol: int=1000) -> None:
    """Two Jita sales per day over the last n_days, with a clean upward price/volume trend.

    Spans 12 days so the 30-day window has data distinct from the 7-day window.
    """
    today = date.today()
    oid = item.id * 1000
    for i in range(n_days):
        d = today - timedelta(days=n_days - i)
        for vol, bump in ((base_vol + 100 * i, 0.0), (base_vol // 2, 2.0)):
            make_sales_final(db, item, jita, day=d, volume=vol,
                             price=base_price + p_slope * i + bump, order_id=oid)
            oid += 1


def test_list_and_detail(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover list and detail."""
    client, _ = auth_client
    jita = make_universe_system(db, system_id=JITA, name='Jita')
    item = make_item(db, item_id=34, name='Tritanium', slug='tritanium')
    _seed_sales(db, item, jita)
    db.session.commit()
    _refresh(db)

    # Both windows populated for the item at the +3d horizon (the furthest forecast day).
    row = db.session.execute(text(
        'SELECT forecast_7d, forecast_30d, spread, spread_percent '
        'FROM jita_price_forecast_linear_regression '
        'WHERE type_id = :t AND forecast_date = CURRENT_DATE + 3'), {'t': item.id}).first()
    assert row is not None
    assert row.forecast_7d is not None and row.forecast_30d is not None
    assert row.spread >= 0 and row.spread_percent >= 0

    resp = client.get('/price_forecasts')
    assert resp.status_code == 200
    assert b'Tritanium' in resp.data
    assert b'Prix (J+3)' in resp.data and b'Volume (J+3)' in resp.data   # both column groups
    assert '|Écart (%)|'.encode() in resp.data
    assert 'Période de 7 j'.encode() in resp.data and 'Période de 30 j'.encode() in resp.data

    resp = client.get(f'/price_forecasts/{item.id}')
    assert resp.status_code == 200
    assert b'priceChart' in resp.data
    assert b'volChart' in resp.data
    assert 'Période de 7 jours'.encode() in resp.data
    assert 'Période de 30 jours'.encode() in resp.data
    assert 'Prévision de prix (3 prochains jours)'.encode() in resp.data
    assert 'Prévision de volume (3 prochains jours)'.encode() in resp.data
    # Collected-sales history charts at the bottom.
    assert 'Ventes observées à Jita (30 derniers jours)'.encode() in resp.data
    assert b'histPriceChart' in resp.data
    assert b'histVolChart' in resp.data


def test_redirects_unauthenticated(db: SQLAlchemy, client: FlaskClient) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.get('/price_forecasts')
    assert resp.status_code == 302


def test_detail_no_data(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover detail no data."""
    client, _ = auth_client
    make_universe_system(db, system_id=JITA, name='Jita')
    item = make_item(db, item_id=34, slug='trit', name='Trit')
    db.session.commit()
    _refresh(db)

    resp = client.get(f'/price_forecasts/{item.id}')
    assert resp.status_code == 200
    assert 'Aucune prévision de prix disponible'.encode() in resp.data
    assert b'Trit' not in client.get('/price_forecasts').data   # not listed


def test_detail_404_for_missing_item(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover detail 404 for missing item."""
    client, _ = auth_client
    resp = client.get('/price_forecasts/999999')
    assert resp.status_code == 404
