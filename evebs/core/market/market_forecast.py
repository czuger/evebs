"""Prophet-based 5-day market forecast for a (region, type).

`generate_forecast` fits Facebook Prophet on a (region, type)'s daily `average`,
`lowest` and `volume` series from `market_histories` and stores the next 5 days of
predictions (with confidence bands) in `market_prophet_forecasts`. Only prophet-ready items
are forecast: the Prophet model is built from the item's precomputed
`EveItem.prophet_parameters` (see evebs/core/market/compute_prophet_params.py), with an optional log
transform from runtime_config. The Prophet fit is injectable via `forecaster` so callers/tests
can supply a deterministic stand-in without running Prophet.
"""
import logging
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd
from prophet import Prophet
from sqlalchemy.orm import Session

from evebs.core.db import db
from evebs.core.models import (
    EveItem,
    MarketHistory,
    MarketProphetForecast,
    MarketProphetForecastErrors,
)

# Prophet / cmdstanpy log one+ INFO line per fit — keep them quiet for callers.
logging.getLogger('prophet').setLevel(logging.WARNING)
logging.getLogger('cmdstanpy').disabled = True

FORECAST_DAYS = 5
MIN_ROWS = 30
FORGE_REGION_ID = 10000002   # The Forge (Jita)
CONFIDENCE = 0.95            # the only confidence level computed


type ForecastFit = Callable[[list[date], list[float], int, dict[str, int | float | bool | str], bool], list[tuple[float, float, float]]]


def _price_direction(last_price: float | None, avg_predicted: float | None) -> int | None:
    """Encode the predicted average vs the last market price: flat = 0, up=1, slow_up=2,
    down=-1, slow_down=-2, None when not computable.

    Args:
        last_price: Last observed daily average price.
        avg_predicted: Predicted average price for one forecast day.
    """
    if last_price is None or avg_predicted is None or avg_predicted <= 0:
        return None
    if avg_predicted > last_price * 1.05:
        return 1
    if avg_predicted > last_price * 1.001:
        return 2
    if avg_predicted < last_price * 0.95:
        return -1
    if avg_predicted < last_price * 0.999:
        return -2
    return 0


def _prophet_fit(ds_list: list[date], y_list: list[float], periods: int, params: dict[str, int | float | bool | str], log_transform: bool = False) -> list[tuple[float, float, float]]:
    """Fit Prophet with the item's stored `params` and return `periods` future
    (yhat, yhat_lower, yhat_upper) tuples. When `log_transform` is set, the series is fit in
    log1p space and the predictions are inverted with expm1.

    Args:
        ds_list: Dates in the fitting window.
        y_list: Observed values corresponding to the dates.
        periods: Number of days to forecast.
        params: Per-item Prophet configuration.
        log_transform: Fit in log space and invert the forecast outputs.
    """
    y = np.log1p(y_list) if log_transform else y_list
    df = pd.DataFrame({'ds': pd.to_datetime(ds_list), 'y': y})
    model = Prophet(
        changepoint_prior_scale=params['changepoint_prior_scale'],
        seasonality_prior_scale=params['seasonality_prior_scale'],
        seasonality_mode=params['seasonality_mode'],
        n_changepoints=params['n_changepoints'],
        changepoint_range=params['changepoint_range'],
        yearly_seasonality=params['yearly_seasonality'],
        weekly_seasonality=params['weekly_seasonality'],
        interval_width=params['interval_width'],
    )
    model.fit(df)
    future = model.make_future_dataframe(periods=periods)
    pred = model.predict(future).tail(periods)
    out = list(zip(pred['yhat'], pred['yhat_lower'], pred['yhat_upper']))
    if log_transform:
        out = [(float(np.expm1(a)), float(np.expm1(b)), float(np.expm1(c))) for a, b, c in out]
    return out


def _clear_existing(region_id: int, type_id: int, confidence: float, session: Session) -> None:
    """Drop any prior forecast rows and error marker for this (region, type).

    Args:
        region_id: Region supplying the training observations.
        type_id: EVE market type ID.
        confidence: Confidence level stored with the forecast rows.
        session: Database session used by the current job.
    """
    session.query(MarketProphetForecast).filter_by(
        region_id=region_id, type_id=type_id).delete()
    session.query(MarketProphetForecastErrors).filter_by(
        region_id=region_id, type_id=type_id, confidence=confidence).delete()


def _store_error(region_id: int, type_id: int, confidence: float, reason: str, session: Session) -> dict[str, str]:
    """Replace this (region, type, confidence)'s forecast with a single error row.

    Args:
        region_id: Region supplying the training observations.
        type_id: EVE market type ID.
        confidence: Confidence level stored with the forecast rows.
        reason: Stable reason code for an item that cannot be forecast.
        session: Database session used by the current job.
    """
    _clear_existing(region_id, type_id, confidence, session)
    session.add(MarketProphetForecastErrors(
        region_id=region_id, type_id=type_id, confidence=confidence, reason=reason))
    session.commit()
    return {"status": "error", "reason": reason}


def _forecast_rows(
    rows: list[MarketHistory], region_id: int, type_id: int, confidence: float,
    fit: ForecastFit, params: dict[str, bool | int | float | str], log_transform: bool,
) -> list[MarketProphetForecast]:
    """Build five forecast rows from the price and volume projections.

    Args:
        rows: Positive observations in chronological order.
        region_id: Region to attach to the new rows.
        type_id: Item being forecast.
        confidence: Confidence label written to the forecast.
        fit: Prophet fit or injected standalone fitting function.
        params: The item's precomputed fit settings.
        log_transform: Whether to fit and project in log space.

    Returns:
        Complete forecast rows, or an empty list if a price or volume is zero.
    """
    ds = [r.date for r in rows]
    last_date = rows[-1].date
    last_price = rows[-1].average
    forecast_dates = [last_date + timedelta(days=i) for i in range(1, FORECAST_DAYS + 1)]

    avg = fit(ds, [r.average for r in rows], FORECAST_DAYS, params, log_transform)
    low = fit(ds, [r.lowest for r in rows], FORECAST_DAYS, params, log_transform)
    high = fit(ds, [r.highest for r in rows], FORECAST_DAYS, params, log_transform)
    vol = fit(ds, [r.volume for r in rows], FORECAST_DAYS, params, log_transform)

    generated_at = datetime.now(UTC)
    new_rows = []
    for i, fc_date in enumerate(forecast_dates):
        avg_p = float(avg[i][0])
        vol_p = float(round(vol[i][0]))
        if avg_p == 0 or vol_p == 0:
            return []
        low_p, high_p = float(low[i][0]), float(high[i][0])
        vol_lo, vol_hi = float(round(vol[i][1])), float(round(vol[i][2]))
        price_spread = high_p - low_p
        new_rows.append(MarketProphetForecast(
            region_id=region_id, type_id=type_id, forecast_date=fc_date,
            generated_at=generated_at, confidence=confidence,
            avg_predicted=avg_p, avg_lower=float(avg[i][1]), avg_upper=float(avg[i][2]),
            low_predicted=low_p, low_lower=float(low[i][1]), low_upper=float(low[i][2]),
            high_predicted=high_p, high_lower=float(high[i][1]), high_upper=float(high[i][2]),
            vol_predicted=vol_p, vol_lower=vol_lo, vol_upper=vol_hi,
            price_spread=price_spread, price_spread_pct=price_spread / avg_p,
            price_direction=_price_direction(last_price, avg_p),
        ))

    return new_rows


def generate_forecast(region_id: int, type_id: int, confidence: float = CONFIDENCE, forecaster: ForecastFit | None = None, session: Session | None = None) -> dict[str, str | int]:
    """Replace an item’s region forecast with complete rows or an error marker.

    Args:
        region_id: Region supplying the training observations.
        type_id: EVE market type ID.
        confidence: Confidence level stored with the forecast rows.
        forecaster: Alternative fitting callable to inject in tests.
        session: Database session to use instead of the default Flask session.
    """
    session = session or db.session
    fit = forecaster or _prophet_fit

    item = session.get(EveItem, type_id)
    if item is None or not item.prophet_ready:
        return _store_error(region_id, type_id, confidence, 'not_prophet_ready', session)
    params = item.prophet_params
    log_transform = item.prophet_runtime.get('log_transform', False)

    rows = (session.query(MarketHistory)
            .filter_by(region_id=region_id, type_id=type_id)
            .order_by(MarketHistory.date.asc())
            .all())
    rows = [r for r in rows
            if (r.average or 0) > 0 and (r.lowest or 0) > 0
            and (r.highest or 0) > 0 and (r.volume or 0) > 0]
    if len(rows) < MIN_ROWS:
        return _store_error(region_id, type_id, confidence, 'not_enough_history', session)

    new_rows = _forecast_rows(rows, region_id, type_id, confidence, fit, params, log_transform)
    if not new_rows:
        return _store_error(region_id, type_id, confidence, 'zero_division', session)

    _clear_existing(region_id, type_id, confidence, session)
    session.bulk_save_objects(new_rows)
    session.commit()
    return {"status": "ok", "inserted": len(new_rows)}


def recompute_price_directions(region_id: int = FORGE_REGION_ID, logger: logging.Logger | None = None, session: Session | None = None) -> int:
    """Recompute price_direction on existing forecasts (no Prophet): per item, compare each
    row's avg_predicted to the most recent market_history average. Returns rows updated.

    Args:
        region_id: Region supplying the training observations.
        logger: Logger for progress and fit failures, if supplied.
        session: Database session to use instead of the default Flask session.
    """
    session = session or db.session
    type_ids = [t for (t,) in session.query(MarketProphetForecast.type_id)
                .filter_by(region_id=region_id).distinct()]
    updated = 0
    for type_id in type_ids:
        last = (session.query(MarketHistory)
                .filter_by(region_id=region_id, type_id=type_id)
                .order_by(MarketHistory.date.desc()).first())
        last_price = last.average if last else None
        for row in (session.query(MarketProphetForecast)
                    .filter_by(region_id=region_id, type_id=type_id).all()):
            row.price_direction = _price_direction(last_price, row.avg_predicted)
            updated += 1
    session.commit()
    if logger:
        logger.info('market_forecast: recomputed price_direction for %d rows (%d items)',
                    updated, len(type_ids))
    return updated


def _fmt_duration(seconds: float) -> str:
    """Format elapsed time for the progress log.

    Args:
        seconds: Elapsed time in seconds.
    """
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f'{h}h{m:02d}m{s:02d}s'
    if m:
        return f'{m}m{s:02d}s'
    return f'{s}s'


def _ready_item_ids(session: Session, after_id: int = 0, limit: int | None = None) -> list[int]:
    """Prophet-ready items (prophet_parameters.status == 'ok'), by id.

    Args:
        session: Database session.
        after_id: Only ids strictly above this one (slice cursor).
        limit: Maximum number of ids, if set.
    """
    query = (session.query(EveItem.id)
             .filter(EveItem.prophet_parameters['status'].astext == 'ok', EveItem.id > after_id)
             .order_by(EveItem.id))
    if limit:
        query = query.limit(limit)
    return [item_id for (item_id,) in query]


def _forecast_items(item_ids: list[int], region_id: int, confidence: float, forecaster: ForecastFit | None,
                    logger: logging.Logger | None, session: Session) -> dict[str, int]:
    """Forecast each item, logging progress; one item's failure does not stop the others.

    Args:
        item_ids: Items to forecast.
        region_id: Region supplying the training observations.
        confidence: Confidence level stored with the forecast rows.
        forecaster: Alternative fitting callable to inject in tests.
        logger: Logger for progress and fit failures, if supplied.
        session: Database session.

    Returns:
        Counts by result status.
    """
    total = len(item_ids)
    counts: dict[str, int] = {}
    start = time.perf_counter()
    for done, type_id in enumerate(item_ids, 1):
        try:
            result = generate_forecast(region_id, type_id, confidence=confidence,
                                       forecaster=forecaster, session=session)
            key = str(result.get('status', 'error'))
        except (ValueError, RuntimeError) as exc:
            session.rollback()
            key = 'failed'
            if logger:
                logger.warning('market_forecast: item %s failed: %s', type_id, exc)
        counts[key] = counts.get(key, 0) + 1
        if logger and (done % 100 == 0 or done == total):
            elapsed = time.perf_counter() - start
            rate = done / elapsed if elapsed > 0 else 0.0
            eta = (total - done) / rate if rate > 0 else 0.0
            logger.info('market_forecast: %d/%d items — %.1f/s, elapsed %s, ETA %s — %s',
                        done, total, rate, _fmt_duration(elapsed), _fmt_duration(eta), counts)
    return counts


def run_all(region_id: int = FORGE_REGION_ID, confidence: float = CONFIDENCE, forecaster: ForecastFit | None = None,
            limit: int | None = None, logger: logging.Logger | None = None, session: Session | None = None) -> dict[str, int]:
    """Generate forecasts for every prophet-ready EveItem (prophet_parameters.status == 'ok').
    Returns a status→count dict. A single item's Prophet failure is logged and skipped, not
    fatal to the batch. Logs progress with rate + ETA every 100 items (and on the final item).

    Args:
        region_id: Region supplying the training observations.
        confidence: Confidence level stored with the forecast rows.
        forecaster: Alternative fitting callable to inject in tests.
        limit: Maximum number of items to process, if set.
        logger: Logger for progress and fit failures, if supplied.
        session: Database session to use instead of the default Flask session.
    """
    session = session or db.session
    item_ids = _ready_item_ids(session, limit=limit)
    return _forecast_items(item_ids, region_id, confidence, forecaster, logger, session)


def forecast_slice(after_id: int, size: int, region_id: int = FORGE_REGION_ID, confidence: float = CONFIDENCE,
                   forecaster: ForecastFit | None = None, logger: logging.Logger | None = None,
                   session: Session | None = None) -> tuple[dict[str, int], int | None]:
    """Forecast the next ``size`` prophet-ready items after ``after_id``.

    Used by the daemon to spread a full run over several short units.

    Args:
        after_id: Last item id handled by the previous slice (0 to start).
        size: Number of items in this slice.
        region_id: Region supplying the training observations.
        confidence: Confidence level stored with the forecast rows.
        forecaster: Alternative fitting callable to inject in tests.
        logger: Logger for progress and fit failures, if supplied.
        session: Database session to use instead of the default Flask session.

    Returns:
        Counts by status, and the last item id handled (None when nothing was left).
    """
    session = session or db.session
    item_ids = _ready_item_ids(session, after_id=after_id, limit=size)
    counts = _forecast_items(item_ids, region_id, confidence, forecaster, logger, session)
    return counts, (item_ids[-1] if item_ids else None)
