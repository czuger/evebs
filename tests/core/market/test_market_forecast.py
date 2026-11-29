"""Tests for evebs/core/market/market_forecast.py.

A deterministic `forecaster` is injected so the suite never runs Prophet."""
from datetime import date, timedelta

import pytest
from flask_sqlalchemy import SQLAlchemy

from evebs.core.market.market_forecast import (
    FORECAST_DAYS,
    _price_direction,
    forecast_slice,
    generate_forecast,
    recompute_price_directions,
    run_all,
)
from evebs.core.models import (
    EveItem,
    MarketProphetForecast,
    MarketProphetForecastErrors,
)
from tests.factories import make_item, make_market_history

REGION = 10000002


def fake_fit(ds: list[date], y: list[float], periods: int, params: dict[str, str | bool | int | float], log_transform: bool=False) -> list[tuple[float, float, float]]:
    """Return `periods` deterministic (yhat, lower, upper) tuples off the last value."""
    base = float(y[-1])
    return [(base + i, base + i - 1.0, base + i + 1.0) for i in range(periods)]


_READY_PARAMS = {
    'status': 'ok', 'computed_at': '2026-01-01T00:00:00+00:00',
    'data_summary': {'reliability_score': 80.0},
    'prophet_params': {'changepoint_prior_scale': 0.1, 'seasonality_prior_scale': 5,
                       'seasonality_mode': 'additive', 'n_changepoints': 25,
                       'changepoint_range': 0.9, 'yearly_seasonality': False,
                       'weekly_seasonality': True, 'interval_width': 0.8},
    'runtime_config': {'log_transform': False, 'forecast_days': 14},
}


def _make_ready(db: SQLAlchemy, item: EveItem) -> None:
    """Give the item fit parameters without running the parameter computation."""
    item.prophet_parameters = {**_READY_PARAMS}
    db.session.commit()


def _seed(db: SQLAlchemy, item: EveItem, n: int, region: int=REGION, volume: int=1000, ready: bool=True) -> None:
    """Seed for the test fixture."""
    start = date.today() - timedelta(days=n + 1)
    for i in range(n):
        make_market_history(db, item, start + timedelta(days=i + 1), region_id=region,
                            average=100.0 + i, lowest=90.0 + i, volume=volume)
    if ready:
        item.prophet_parameters = {**_READY_PARAMS}
    db.session.commit()


def test_not_enough_history_records_error(db: SQLAlchemy) -> None:
    """Cover not enough history records error."""
    item = make_item(db, item_id=34, slug='trit')
    _seed(db, item, 10)   # < 30 rows
    result = generate_forecast(REGION, item.id, forecaster=fake_fit)
    assert result == {"status": "error", "reason": "not_enough_history"}
    # An error row is written; no forecast rows.
    err = MarketProphetForecastErrors.query.filter_by(region_id=REGION, type_id=item.id).one()
    assert err.reason == 'not_enough_history'
    assert MarketProphetForecast.query.filter_by(region_id=REGION, type_id=item.id).count() == 0


def test_not_prophet_ready_records_error(db: SQLAlchemy) -> None:
    """Cover not prophet ready records error."""
    item = make_item(db, item_id=34, slug='trit')
    _seed(db, item, 40, ready=False)   # plenty of history but no prophet_parameters
    result = generate_forecast(REGION, item.id, forecaster=fake_fit)
    assert result == {"status": "error", "reason": "not_prophet_ready"}
    assert MarketProphetForecast.query.filter_by(region_id=REGION, type_id=item.id).count() == 0


def test_forecast_clears_prior_error(db: SQLAlchemy) -> None:
    """Cover forecast clears prior error."""
    item = make_item(db, item_id=34, slug='trit')
    db.session.add(MarketProphetForecastErrors(
        region_id=REGION, type_id=item.id, confidence=0.95, reason='not_enough_history'))
    db.session.commit()
    _seed(db, item, 40)
    generate_forecast(REGION, item.id, forecaster=fake_fit)
    assert MarketProphetForecast.query.filter_by(region_id=REGION, type_id=item.id).count() == FORECAST_DAYS
    assert MarketProphetForecastErrors.query.filter_by(region_id=REGION, type_id=item.id).count() == 0


def test_generates_five_rows(db: SQLAlchemy) -> None:
    """Cover generates five rows."""
    item = make_item(db, item_id=34, slug='trit')
    _seed(db, item, 40)
    result = generate_forecast(REGION, item.id, forecaster=fake_fit)
    assert result == {"status": "ok", "inserted": FORECAST_DAYS}

    rows = (MarketProphetForecast.query
            .filter_by(region_id=REGION, type_id=item.id)
            .order_by(MarketProphetForecast.forecast_date).all())
    assert len(rows) == FORECAST_DAYS
    last_hist = date.today() - timedelta(days=1)
    assert [r.forecast_date for r in rows] == [
        last_hist + timedelta(days=i) for i in range(1, FORECAST_DAYS + 1)]
    first = rows[0]
    assert first.confidence == 0.95
    assert first.avg_predicted is not None and first.low_predicted is not None
    assert first.high_predicted is not None
    # Volume is forecast (rows have volume > 0) and rounded to an integer value.
    assert first.vol_predicted is not None
    assert first.vol_predicted == float(round(first.vol_predicted))
    # Price spread is computed and non-null.
    assert first.price_spread == pytest.approx(first.high_predicted - first.low_predicted)
    assert first.price_spread_pct == pytest.approx(first.price_spread / first.avg_predicted)
    # fake_fit's first prediction equals the last seeded average → flat (0).
    assert first.price_direction == 0


def test_regenerate_replaces_existing(db: SQLAlchemy) -> None:
    """Cover regenerate replaces existing."""
    item = make_item(db, item_id=34, slug='trit')
    _seed(db, item, 40)
    generate_forecast(REGION, item.id, forecaster=fake_fit)
    generate_forecast(REGION, item.id, forecaster=fake_fit)
    assert MarketProphetForecast.query.filter_by(
        region_id=REGION, type_id=item.id).count() == FORECAST_DAYS


def test_custom_confidence_stored(db: SQLAlchemy) -> None:
    """Cover custom confidence stored."""
    item = make_item(db, item_id=34, slug='trit')
    _seed(db, item, 40)
    generate_forecast(REGION, item.id, confidence=0.8, forecaster=fake_fit)
    assert MarketProphetForecast.query.first().confidence == 0.8


def test_encoding() -> None:
    """Cover encoding."""
    assert _price_direction(None, 100) is None
    assert _price_direction(100, None) is None
    assert _price_direction(100, 0) is None
    assert _price_direction(100, 100) == 0       # flat
    assert _price_direction(100, 106) == 1       # > +5% → up
    assert _price_direction(100, 100.5) == 2     # > +0.1% → slow_up
    assert _price_direction(100, 94) == -1       # < -5% → down
    assert _price_direction(100, 99.5) == -2     # < -0.1% → slow_down


def test_corrects_stored_direction(db: SQLAlchemy) -> None:
    """Cover corrects stored direction."""
    item = make_item(db, item_id=34, slug='trit')
    # Last market-history average = 100.
    make_market_history(db, item, date.today(), region_id=REGION,
                        average=100.0, lowest=95.0, volume=500)
    # Forecast rows predict 110 (well above 100 → 'up') but carry a wrong code.
    for i in range(FORECAST_DAYS):
        db.session.add(MarketProphetForecast(
            region_id=REGION, type_id=item.id, confidence=0.95,
            forecast_date=date.today() + timedelta(days=i + 1),
            avg_predicted=110.0, avg_lower=105.0, avg_upper=115.0,
            low_predicted=100.0, low_lower=95.0, low_upper=105.0,
            high_predicted=120.0, high_lower=115.0, high_upper=125.0,
            vol_predicted=500.0, vol_lower=490.0, vol_upper=510.0,
            price_spread=20.0, price_spread_pct=20.0 / 110.0, price_direction=-1))
    db.session.commit()

    n = recompute_price_directions(region_id=REGION)
    assert n == FORECAST_DAYS
    rows = MarketProphetForecast.query.filter_by(region_id=REGION, type_id=item.id).all()
    assert all(r.price_direction == 1 for r in rows)   # 110 > 100 * 1.05 → up


def test_processes_only_prophet_ready_items(db: SQLAlchemy) -> None:
    """Cover processes only prophet ready items."""
    ok_item = make_item(db, item_id=34, slug='ok-item')
    thin_item = make_item(db, item_id=35, slug='thin-item')
    skip_item = make_item(db, item_id=36, slug='skip-item')
    _seed(db, ok_item, 40)              # ready + enough history → forecast
    _seed(db, thin_item, 5)            # ready but too little history → error marker
    _seed(db, skip_item, 40, ready=False)  # not prophet-ready → skipped entirely

    counts = run_all(region_id=REGION, forecaster=fake_fit)
    assert counts == {'ok': 1, 'error': 1}
    assert MarketProphetForecast.query.filter_by(type_id=ok_item.id).count() == FORECAST_DAYS
    assert MarketProphetForecastErrors.query.filter_by(
        type_id=thin_item.id).one().reason == 'not_enough_history'
    # The not-ready item is never visited (no forecast and no error row).
    assert MarketProphetForecast.query.filter_by(type_id=skip_item.id).count() == 0
    assert MarketProphetForecastErrors.query.filter_by(type_id=skip_item.id).count() == 0


def test_limit(db: SQLAlchemy) -> None:
    """Cover limit."""
    a = make_item(db, item_id=34, slug='a-item')
    b = make_item(db, item_id=35, slug='b-item')
    _seed(db, a, 40)
    _seed(db, b, 40)
    counts = run_all(region_id=REGION, forecaster=fake_fit, limit=1)
    assert sum(counts.values()) == 1


def test_forecast_slice_walks_items_by_id(db: SQLAlchemy) -> None:
    """Each slice forecasts the next items after the cursor, then reports the end."""
    for item_id, slug in ((34, 'a-item'), (35, 'b-item'), (36, 'c-item')):
        _seed(db, make_item(db, item_id=item_id, slug=slug), 40)

    first, last_first = forecast_slice(0, 2, region_id=REGION, forecaster=fake_fit)
    second, last_second = forecast_slice(last_first, 2, region_id=REGION, forecaster=fake_fit)
    third, last_third = forecast_slice(last_second, 2, region_id=REGION, forecaster=fake_fit)

    assert (sum(first.values()), last_first) == (2, 35)
    assert (sum(second.values()), last_second) == (1, 36)
    assert (third, last_third) == ({}, None)
