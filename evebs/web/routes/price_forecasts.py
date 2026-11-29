from types import SimpleNamespace

from flask import Blueprint as FlaskBlueprint
from flask import render_template, request
from flask_login import login_required
from sqlalchemy import text

from evebs.core.config import PER_PAGE
from evebs.core.db import db
from evebs.core.models import (
    EveItem,
    JitaPriceForecastLinearRegression,
    JitaVolumeForecastLinearRegression,
)
from evebs.web.utils import SimplePagination

bp = FlaskBlueprint('price_forecasts', __name__)

JITA_SYSTEM_ID = 30000142

# Collected daily Jita sales over the last 30 days (the forecast training window) — the
# volume-weighted daily price and total daily volume the regressions are fitted on.
_HISTORY = """
    SELECT day,
        SUM(volume * price) / NULLIF(SUM(volume), 0) AS price,
        AVG(price)                                   AS price_raw,
        SUM(volume)                                  AS volume
    FROM sales_finals
    WHERE universe_system_id = :jita
      AND eve_item_id = :item_id
      AND day >= CURRENT_DATE - INTERVAL '30 days'
    GROUP BY day
    ORDER BY day
"""

# One row per item, taken at the +3d horizon (where the two training windows diverge most).
# Each forecast MV trains a 7-day and a 30-day regression; `f7`/`f30` are those windows'
# forecasts for CURRENT_DATE + 3, with |Spread| / |Spread %| (30d vs 7d) and per-window
# confidence. Ordered by smallest spread % first.
_LIST = """
    WITH p AS (
        SELECT type_id,
            MAX(forecast_7d)     FILTER (WHERE forecast_date = CURRENT_DATE + 3) AS f7,
            MAX(forecast_30d)    FILTER (WHERE forecast_date = CURRENT_DATE + 3) AS f30,
            MAX(spread)          FILTER (WHERE forecast_date = CURRENT_DATE + 3) AS spread,
            MAX(spread_percent)  FILTER (WHERE forecast_date = CURRENT_DATE + 3) AS spread_pct,
            MAX(confidence_7d)  AS conf_7d,
            MAX(confidence_30d) AS conf_30d
        FROM jita_price_forecast_linear_regression GROUP BY type_id
    ),
    v AS (
        SELECT type_id,
            MAX(forecast_7d)  FILTER (WHERE forecast_date = CURRENT_DATE + 3) AS f7,
            MAX(forecast_30d) FILTER (WHERE forecast_date = CURRENT_DATE + 3) AS f30,
            MAX(confidence_7d)  AS conf_7d,
            MAX(confidence_30d) AS conf_30d
        FROM jita_volume_forecast_linear_regression GROUP BY type_id
    )
    SELECT
        ei.id AS item_id, ei.name AS item_name, ei.slug AS item_slug,
        p.f7 AS price_7d, p.f30 AS price_30d,
        p.spread AS spread, p.spread_pct AS spread_pct,
        p.conf_7d AS price_conf_7d, p.conf_30d AS price_conf_30d,
        v.f7 AS vol_7d, v.f30 AS vol_30d,
        v.conf_7d AS vol_conf_7d, v.conf_30d AS vol_conf_30d
    FROM p
    JOIN eve_items ei ON ei.id = p.type_id
    LEFT JOIN v ON v.type_id = p.type_id
    {where}
    ORDER BY spread_pct ASC NULLS LAST, ei.name
"""


@bp.route('/price_forecasts')
@login_required
def index() -> str:
    """List linear-regression forecasts with an optional item search."""
    page = request.args.get('page', 1, type=int)
    q = request.args.get('q', '', type=str).strip()

    where = ''
    params = {}
    if q:
        where = 'WHERE (LOWER(ei.name) LIKE :q OR LOWER(ei.label_fr) LIKE :q)'
        params['q'] = f'%{q.lower()}%'

    total = db.session.execute(
        text('SELECT COUNT(*) FROM (SELECT DISTINCT p.type_id '
             'FROM jita_price_forecast_linear_regression p '
             'JOIN eve_items ei ON ei.id = p.type_id ' + where + ') t'),
        params,
    ).scalar()

    rows_raw = db.session.execute(
        text(_LIST.format(where=where) + ' LIMIT :limit OFFSET :offset'),
        {**params, 'limit': PER_PAGE, 'offset': (page - 1) * PER_PAGE},
    ).mappings().all()

    rows = [SimpleNamespace(**r) for r in rows_raw]
    pagination = SimplePagination(page, PER_PAGE, total) if total else None
    return render_template('price_forecasts/index.html', rows=rows, pagination=pagination, q=q)


@bp.route('/price_forecasts/<int:item_id>')
@login_required
def show(item_id: int) -> str:
    """Display Jita price and volume forecasts alongside observed sales.

    Args:
        item_id: Catalog item type ID.
    """
    item = EveItem.query.get_or_404(item_id)
    price_rows = (JitaPriceForecastLinearRegression.query
                  .filter_by(type_id=item_id)
                  .order_by(JitaPriceForecastLinearRegression.forecast_date).all())
    vol_rows = (JitaVolumeForecastLinearRegression.query
                .filter_by(type_id=item_id)
                .order_by(JitaVolumeForecastLinearRegression.forecast_date).all())
    price_series = [{'date': r.forecast_date.isoformat(), 'w7': r.forecast_7d, 'w30': r.forecast_30d}
                    for r in price_rows]
    vol_series = [{'date': r.forecast_date.isoformat(), 'w7': r.forecast_7d, 'w30': r.forecast_30d}
                  for r in vol_rows]

    history = db.session.execute(
        text(_HISTORY), {'jita': JITA_SYSTEM_ID, 'item_id': item_id}).mappings().all()
    hist_price_series = [{'date': h['day'].isoformat(), 'v': h['price'], 'raw': h['price_raw']}
                         for h in history]
    hist_vol_series = [{'date': h['day'].isoformat(), 'v': h['volume']} for h in history]

    return render_template('price_forecasts/show.html',
                           item=item,
                           price_rows=price_rows, vol_rows=vol_rows,
                           price_metrics=price_rows[0] if price_rows else None,
                           vol_metrics=vol_rows[0] if vol_rows else None,
                           price_series=price_series, vol_series=vol_series,
                           hist_price_series=hist_price_series, hist_vol_series=hist_vol_series,
                           title=f'Prévision de prix et de volume pour {item.display_name}')
