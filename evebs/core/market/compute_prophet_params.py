"""Precompute per-item Prophet parameters into eve_items.prophet_parameters.

For each item traded in The Forge (region 10000002), this analyses its market_histories
price series, derives item-tuned Prophet hyper-parameters + a runtime config, and stores
the result as JSON on EveItem.prophet_parameters. evebs/core/market/market_forecast.py then
fits Prophet per item using these stored params. See the EveItem.prophet_parameters comment
for the exact JSON shape.

No Flask app/context: drives the DB through a standalone SQLAlchemy session.
"""
import logging
from datetime import UTC, date, datetime

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from scipy.stats import linregress
from sqlalchemy.orm import Session

from evebs.core.db import db
from evebs.core.esi.esi_client import JSONValue
from evebs.core.models import EveItem, MarketHistory

logger = logging.getLogger(__name__)

FORGE_REGION_ID = 10000002
MIN_DAYS = 30            # below this → status='insufficient_data', no params
BATCH_SIZE = 500         # bulk_update_mappings flush size
PROGRESS_EVERY = 100

# Volatility cut-offs (std of daily pct-change) → changepoint_prior_scale tiers.
VOL_LOW = 0.05           # < VOL_LOW  → 0.05 (stable)
VOL_HIGH = 0.15          # < VOL_HIGH → 0.10 (medium); else 0.30 (volatile)




def _reliability_score(data_days: int, missing_ratio: float, volatility: float, outlier_ratio: float, trend_strength: float) -> float:
    """0-100 composite: data coverage (40) + price stability (30) + cleanliness (20) +
    trend clarity (10). Higher = more trustworthy history. Tunable.

    Args:
        data_days: Number of days with a historical observation.
        missing_ratio: Fraction of days missing in the series.
        volatility: Standard deviation of daily relative price changes.
        outlier_ratio: Fraction of observations outside the calculated bounds.
        trend_strength: R-squared of the linear price trend.
    """
    coverage = min(data_days, 365) / 365.0 * (1.0 - missing_ratio) * 40.0
    stability = max(0.0, 1.0 - (volatility or 0.0) / 0.30) * 30.0
    cleanliness = max(0.0, 1.0 - (outlier_ratio or 0.0)) * 20.0
    clarity = max(0.0, min(1.0, trend_strength or 0.0)) * 10.0
    return float(max(0.0, min(100.0, coverage + stability + cleanliness + clarity)))


def _finite(value: float, default: float = 0.0) -> float:
    """Coerce NaN/inf (which Postgres JSON rejects) to a finite default.

    Args:
        value: Statistic that can be NaN or infinite.
        default: Value substituted for a non-finite statistic.
    """
    value = float(value)
    return value if np.isfinite(value) else default


def _data_summary(dates: list[date], prices: NDArray[np.float64], volumes: NDArray[np.float64]) -> dict[str, int | float | str]:
    """Compute the data_summary metrics from one item's daily price/volume history.

    Args:
        dates: Chronologically ordered market dates.
        prices: Price observations paired with the dates.
        volumes: Traded volumes paired with the dates.
    """
    data_days = len(prices)
    span_days = (dates[-1] - dates[0]).days + 1
    missing_ratio = float(max(0.0, (span_days - data_days) / span_days)) if span_days else 0.0

    series = pd.Series(prices, dtype='float64')
    volatility = _finite(series.pct_change().std())       # NaN for a 1-row / constant series

    x = np.arange(data_days, dtype='float64')
    reg = linregress(x, prices)
    # linregress returns rvalue=NaN for a zero-variance (flat) price series.
    trend_strength = _finite(reg.rvalue ** 2)             # abs R² (always >= 0)
    trend_direction = 'up' if (np.isfinite(reg.slope) and reg.slope > 0) else 'down'

    pmin, pmax = float(np.min(prices)), float(np.max(prices))
    price_range_ratio = _finite(pmax / pmin, 1.0) if pmin > 0 else 1.0

    q1, q3 = np.percentile(prices, [25, 75])
    iqr = q3 - q1
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    outlier_ratio = float(np.mean((prices < lo) | (prices > hi)))

    return {
        'data_days': data_days,
        'missing_ratio': _finite(missing_ratio),
        'avg_price': _finite(np.mean(prices)),
        'avg_volume': _finite(np.mean(volumes)) if len(volumes) else 0.0,
        'volatility': volatility,
        'trend_strength': trend_strength,
        'trend_direction': trend_direction,
        'price_range_ratio': price_range_ratio,
        'outlier_ratio': _finite(outlier_ratio),
        'reliability_score': _finite(_reliability_score(
            data_days, missing_ratio, volatility, outlier_ratio, trend_strength)),
    }


def _derive_params(summary: dict[str, int | float | str]) -> tuple[dict[str, int | float | bool | str], dict[str, bool | int]]:
    """Map a data_summary into (prophet_params, runtime_config).

    Args:
        summary: Diagnostics for the observed price and volume history.
    """
    data_days = summary['data_days']
    volatility = summary['volatility']
    range_ratio = summary['price_range_ratio']
    reliability = summary['reliability_score']

    multiplicative = range_ratio > 3
    if volatility < VOL_LOW:
        changepoint_prior_scale = 0.05
    elif volatility < VOL_HIGH:
        changepoint_prior_scale = 0.1
    else:
        changepoint_prior_scale = 0.3

    n_changepoints = 15 if data_days < 180 else (30 if data_days < 365 else 50)

    prophet_params = {
        'changepoint_prior_scale': changepoint_prior_scale,
        'seasonality_prior_scale': 15 if multiplicative else 5,
        'seasonality_mode': 'multiplicative' if multiplicative else 'additive',
        'n_changepoints': n_changepoints,
        'changepoint_range': 0.8 if summary['missing_ratio'] > 0.1 else 0.9,
        'yearly_seasonality': data_days > 365,
        'weekly_seasonality': True,
        'interval_width': 0.80,
    }
    runtime_config = {
        'log_transform': range_ratio > 5,
        'forecast_days': 7 if reliability < 50 else (14 if reliability < 75 else 30),
    }
    return prophet_params, runtime_config


def _item_parameters(type_id: int, region_id: int, session: Session) -> dict[str, JSONValue]:
    """Derive Prophet fit settings from the valid prices of a single item.

    Args:
        type_id: Catalog type whose history is analyzed.
        region_id: Market supplying the history.
        session: Session used to read history.

    Returns:
        Fit settings and diagnostics, or an insufficient-data marker.
    """
    rows = (
        session.query(MarketHistory.date, MarketHistory.average, MarketHistory.volume)
        .filter_by(region_id=region_id, type_id=type_id)
        .order_by(MarketHistory.date.asc()).all()
    )
    valid = [row for row in rows if row.average is not None and row.average > 0]
    computed_at = datetime.now(UTC).isoformat()
    if len(valid) < MIN_DAYS:
        return {'status': 'insufficient_data', 'computed_at': computed_at, 'data_days': len(valid)}

    dates = [row.date for row in valid]
    prices = np.array([float(row.average) for row in valid], dtype='float64')
    volumes = np.array([float(row.volume or 0) for row in valid], dtype='float64')
    summary = _data_summary(dates, prices, volumes)
    prophet_params, runtime_config = _derive_params(summary)
    return {
        'status': 'ok',
        'computed_at': computed_at,
        'data_summary': summary,
        'prophet_params': prophet_params,
        'runtime_config': runtime_config,
    }


def _history_type_ids(region_id: int, session: Session, after_id: int = 0, limit: int | None = None) -> list[int]:
    """Items that exist in eve_items and have market history in the region, by id.

    Args:
        region_id: Region supplying the training observations.
        session: Database session.
        after_id: Only ids strictly above this one (slice cursor).
        limit: Maximum number of ids, if set.
    """
    query = (session.query(MarketHistory.type_id)
             .join(EveItem, EveItem.id == MarketHistory.type_id)
             .filter(MarketHistory.region_id == region_id, MarketHistory.type_id > after_id)
             .distinct()
             .order_by(MarketHistory.type_id))
    if limit:
        query = query.limit(limit)
    return [type_id for (type_id,) in query]


def _store_parameters(type_ids: list[int], region_id: int, session: Session, logger: logging.Logger) -> dict[str, int]:
    """Compute and save prophet_parameters for the given items.

    Args:
        type_ids: Items to analyse.
        region_id: Region supplying the training observations.
        session: Database session.
        logger: Logger for progress.

    Returns:
        Counts by fit-readiness status.
    """
    total = len(type_ids)
    counts: dict[str, int] = {}
    batch = []
    for done, type_id in enumerate(type_ids, 1):
        payload = _item_parameters(type_id, region_id, session)
        status = str(payload['status'])
        counts[status] = counts.get(status, 0) + 1
        batch.append({'id': type_id, 'prophet_parameters': payload})
        if len(batch) >= BATCH_SIZE:
            session.bulk_update_mappings(EveItem, batch)
            session.commit()
            batch = []
        if done % PROGRESS_EVERY == 0 or done == total:
            logger.info('compute_prophet_params: %d/%d items — %s', done, total, counts)

    if batch:
        session.bulk_update_mappings(EveItem, batch)
        session.commit()
    return counts


def compute_prophet_params(region_id: int = FORGE_REGION_ID, limit: int | None = None, session: Session | None = None, logger: logging.Logger = logger) -> dict[str, int]:
    """Compute prophet_parameters for every eve_item with Forge market history.
    Returns a status→count dict.

    Args:
        region_id: Region supplying the training observations.
        limit: Maximum number of items to process, if set.
        session: Database session to use instead of the default Flask session.
        logger: Logger for progress and fit failures, if supplied.

    Returns:
        Counts by fit-readiness status.
    """
    session = session or db.session
    type_ids = _history_type_ids(region_id, session, limit=limit)
    logger.info('compute_prophet_params: %d items with Forge history', len(type_ids))
    counts = _store_parameters(type_ids, region_id, session, logger)
    logger.info('compute_prophet_params: done — %s', counts)
    return counts


def prophet_params_slice(after_id: int, size: int, region_id: int = FORGE_REGION_ID, session: Session | None = None) -> tuple[dict[str, int], int | None]:
    """Compute prophet_parameters for the next ``size`` items after ``after_id``.

    Used by the daemon to spread a full run over several short units.

    Args:
        after_id: Last item id handled by the previous slice (0 to start).
        size: Number of items in this slice.
        region_id: Region supplying the training observations.
        session: Database session to use instead of the default Flask session.

    Returns:
        Counts by status, and the last item id handled (None when nothing was left).
    """
    session = session or db.session
    type_ids = _history_type_ids(region_id, session, after_id=after_id, limit=size)
    counts = _store_parameters(type_ids, region_id, session, logger)
    return counts, (type_ids[-1] if type_ids else None)
