"""Display potential margins using the latest Jita Prophet forecasts."""

import time
from types import SimpleNamespace

from flask import Blueprint as FlaskBlueprint
from flask import render_template, request
from flask_login import current_user, login_required

from evebs.core.config import set_logger
from evebs.core.models.tables.user import User
from evebs.web.routes.order_tables import load_order_badges, load_order_page
from evebs.web.utils import SimplePagination

bp = FlaskBlueprint('sell_orders', __name__)

_timings = set_logger('timings')

JITA_SYSTEM_ID = 30000142

_SQL = """
SELECT
    uic.item_name,
    uic.item_slug,
    uic.produced_type_id                                                         AS eve_item_id,
    {jita}                                                                       AS universe_system_id,
    uic.mat_cost_per_unit + uic.ind_tax_per_unit                                AS total_cost_per_unit,
    mpf.avg_predicted                                                            AS sell_price,
    mpf.price_spread_pct                                                         AS price_spread_pct,
    mpf.price_direction                                                          AS price_direction,
    mpf.avg_predicted * :sell_fee                                                AS sell_fee_per_unit,
    mpf.avg_predicted * (1.0 - :sell_fee) - (uic.mat_cost_per_unit + uic.ind_tax_per_unit)
                                                                                 AS margin_per_unit,
    CASE WHEN mpf.avg_predicted > 0
         THEN (mpf.avg_predicted * (1.0 - :sell_fee) - (uic.mat_cost_per_unit + uic.ind_tax_per_unit))
              / mpf.avg_predicted
         ELSE 0
    END                                                                          AS margin_pcent,
    mpf.vol_predicted                                                            AS sell_volume,
    COALESCE(s.sold_7d, 0)::bigint                                               AS sold_7d,
    b.nb_runs * b.prod_qtt                                                       AS full_batch_raw,
    LEAST(b.nb_runs * b.prod_qtt, mpf.vol_predicted)                             AS full_batch_amount,
    LEAST(b.nb_runs * b.prod_qtt, mpf.vol_predicted)
        * (mpf.avg_predicted * (1.0 - :sell_fee) - (uic.mat_cost_per_unit + uic.ind_tax_per_unit))
                                                                                 AS margin_full_batch
FROM user_industry_costs uic
JOIN blueprints b ON b.id = uic.blueprint_id
JOIN (
    SELECT DISTINCT ON (type_id)
           type_id, avg_predicted, vol_predicted, price_spread_pct, price_direction
    FROM market_prophet_forecasts
    WHERE region_id = 10000002 AND confidence = 0.95
    ORDER BY type_id, forecast_date DESC
) mpf ON mpf.type_id = uic.produced_type_id
LEFT JOIN (
    SELECT eve_item_id, SUM(volume) AS sold_7d
    FROM sales_finals
    WHERE universe_system_id = 30000142 AND day >= CURRENT_DATE - INTERVAL '7 days'
    GROUP BY eve_item_id
) s ON s.eve_item_id = uic.produced_type_id
WHERE uic.user_id    = :user_id
  AND uic.activity_type = 'manufacturing'
  {item_filter}
  {quality_filter}
  AND mpf.avg_predicted * (1.0 - :sell_fee) - (uic.mat_cost_per_unit + uic.ind_tax_per_unit) > 0
  AND CASE WHEN mpf.avg_predicted > 0
       THEN (mpf.avg_predicted * (1.0 - :sell_fee) - (uic.mat_cost_per_unit + uic.ind_tax_per_unit)) / mpf.avg_predicted
       ELSE 0 END >= :min_margin_pcent
  AND (b.nb_runs * b.prod_qtt)
      * (mpf.avg_predicted * (1.0 - :sell_fee) - (uic.mat_cost_per_unit + uic.ind_tax_per_unit)) >= :min_batch_margin
ORDER BY margin_full_batch DESC
"""


def _forecast_orders(
    user: User, page: int,
) -> tuple[list[SimpleNamespace], SimplePagination | None]:
    """Find profitable forecasts under the character's sell-order preferences.

    Args:
        user: Character whose costs and market settings apply.
        page: One-based results page.

    Returns:
        Forecast orders and pagination when results match.
    """
    settings = user.sell_orders_filtering or {}
    show_selected = settings.get('show_selected_items', False)

    start = time.perf_counter()
    item_ids = [item.id for item in user.eve_items] if show_selected else None
    _timings.info('sell_orders.user_items', extra={
        'duration_ms': (time.perf_counter() - start) * 1000,
        'n_items': len(item_ids) if item_ids else -1,
    })
    if show_selected and not item_ids:
        return [], None

    taxes = user.sales_taxes or {}
    sell_fee = (taxes.get('broker_fee_taxes', 0) + taxes.get('sales_taxes', 0)
                + taxes.get('safety_tax', 0)) / 100.0
    # A spread of 30% or higher falls in the two lowest forecast quality bands.
    quality_filter = 'AND mpf.price_spread_pct < 0.30' if settings.get('hide_low_confidence') else ''
    item_filter = 'AND uic.produced_type_id IN :item_ids' if show_selected else ''
    sql = _SQL.format(jita=JITA_SYSTEM_ID, item_filter=item_filter, quality_filter=quality_filter)
    params: dict[str, int | float | list[int]] = {
        'user_id': user.id,
        'sell_fee': sell_fee,
        'min_margin_pcent': settings.get('min_margin_percent', 20) / 100.0,
        'min_batch_margin': settings.get('min_batch_margin_amount', 5_000_000),
    }
    expanding_parameters = ()
    if item_ids is not None:
        params['item_ids'] = item_ids
        expanding_parameters = ('item_ids',)
    return load_order_page(sql, params, expanding_parameters, page, _timings, 'sell_orders')


@bp.route('/sell_orders')
@login_required
def show() -> str:
    """Render forecast margins and the character's industry badges."""
    user = current_user
    page = request.args.get('page', 1, type=int)
    orders, pagination = _forecast_orders(user, page)
    return render_template(
        'sell_orders/show.html',
        title='Mes ordres de vente',
        sell_orders=orders,
        pagination=pagination,
        user=user,
        **load_order_badges(user.id, _timings, 'sell_orders'),
    )
