import time
from types import SimpleNamespace

from flask import Blueprint as FlaskBlueprint
from flask import render_template, request
from flask_login import current_user, login_required

from config import set_logger
from evebs.models.tables.user import User
from evebs.routes.order_tables import load_order_badges, load_order_page
from evebs.utils import SimplePagination

bp = FlaskBlueprint('buy_orders', __name__)

_timings = set_logger('timings')

# Full-batch amount with optional run-capping. When batch capping is off the
# caller passes a very large :runs_cap so the CASE is a no-op. CASE (not LEAST)
# keeps this portable across PostgreSQL (prod) and SQLite (dev/test).
_BATCH = "(CASE WHEN b.nb_runs > :runs_cap THEN :runs_cap ELSE b.nb_runs END) * b.prod_qtt"

_SELECT = f"""
SELECT
    uic.item_name,
    uic.item_slug,
    uic.produced_type_id                                                        AS eve_item_id,
    us.name || ' (' || ur.name || ')'                                           AS trade_hub_name,
    hb.universe_system_id,
    uic.mat_cost_per_unit + uic.ind_tax_per_unit                               AS total_cost_per_unit,
    hb.buy_price,
    hb.buy_price * :sell_tax                                                    AS sell_tax_per_unit,
    hb.buy_price * (1.0 - :sell_tax) - (uic.mat_cost_per_unit + uic.ind_tax_per_unit)
                                                                                AS margin_per_unit,
    CASE WHEN hb.buy_price > 0
         THEN (hb.buy_price * (1.0 - :sell_tax) - (uic.mat_cost_per_unit + uic.ind_tax_per_unit))
              / hb.buy_price
         ELSE 0
    END                                                                         AS margin_pcent,
    hb.buy_volume,
    {_BATCH}                                                                    AS full_batch_amount,
    ({_BATCH})
        * (hb.buy_price * (1.0 - :sell_tax) - (uic.mat_cost_per_unit + uic.ind_tax_per_unit))
                                                                                AS margin_full_batch
FROM user_industry_costs uic
JOIN highest_buy hb ON hb.eve_item_id = uic.produced_type_id
JOIN blueprints b ON b.id = uic.blueprint_id
JOIN universe_systems us ON us.id = hb.universe_system_id
JOIN universe_constellations uc ON uc.id = us.universe_constellation_id
JOIN universe_regions ur ON ur.id = uc.universe_region_id
WHERE uic.user_id    = :user_id
  AND uic.activity_type = 'manufacturing'
  AND hb.buy_price * (1.0 - :sell_tax) - (uic.mat_cost_per_unit + uic.ind_tax_per_unit) > 0
  AND CASE WHEN hb.buy_price > 0
       THEN (hb.buy_price * (1.0 - :sell_tax) - (uic.mat_cost_per_unit + uic.ind_tax_per_unit)) / hb.buy_price
       ELSE 0 END >= :min_margin_pcent
  AND ({_BATCH})
      * (hb.buy_price * (1.0 - :sell_tax) - (uic.mat_cost_per_unit + uic.ind_tax_per_unit)) >= :min_batch_margin
ORDER BY margin_full_batch DESC
"""

# DISTINCT ON gives the single highest-priced buy order per (item, hub) —
# its volume_remain is the volume of that one order, not the sum of all orders.
_SQL = """
WITH highest_buy AS (
    SELECT DISTINCT ON (eve_item_id, universe_system_id)
        eve_item_id,
        universe_system_id,
        price        AS buy_price,
        volume_remain AS buy_volume
    FROM public_trade_orders
    WHERE is_buy_order = TRUE
      AND eve_item_id IN :item_ids
      AND universe_system_id IN :hub_ids
    ORDER BY eve_item_id, universe_system_id, price DESC
)
""" + _SELECT

# show_selected_items=False: no item filter — all game blueprints via user_industry_costs CROSS JOIN
_SQL_ALL = """
WITH highest_buy AS (
    SELECT DISTINCT ON (eve_item_id, universe_system_id)
        eve_item_id,
        universe_system_id,
        price        AS buy_price,
        volume_remain AS buy_volume
    FROM public_trade_orders
    WHERE is_buy_order = TRUE
      AND universe_system_id IN :hub_ids
    ORDER BY eve_item_id, universe_system_id, price DESC
)
""" + _SELECT


def _live_orders(
    user: User, page: int,
) -> tuple[list[SimpleNamespace], SimplePagination | None]:
    """Find profitable live buy orders in the character's trade hubs.

    Args:
        user: Character whose costs and market settings apply.
        page: One-based results page.

    Returns:
        Buy orders and pagination when results match.
    """
    settings = user.buy_order_filtering or {}
    show_selected = settings.get('show_selected_items', False)

    start = time.perf_counter()
    hub_ids = [hub.id for hub in user.trade_hubs]
    item_ids = [item.id for item in user.eve_items] if show_selected else None
    _timings.info('buy_orders.user_items_and_hubs', extra={
        'duration_ms': (time.perf_counter() - start) * 1000,
        'n_items': len(item_ids) if item_ids else -1,
        'n_hubs': len(hub_ids),
    })
    if not hub_ids or (show_selected and not item_ids):
        return [], None

    taxes = user.sales_taxes or {}
    sell_tax = (taxes.get('sales_taxes', 0) + taxes.get('safety_tax', 0)) / 100.0
    params: dict[str, int | float | list[int]] = {
        'user_id': user.id,
        'hub_ids': hub_ids,
        'sell_tax': sell_tax,
        'min_margin_pcent': settings.get('min_margin_percent', 20) / 100.0,
        'min_batch_margin': settings.get('min_batch_margin_amount', 5_000_000),
        'runs_cap': settings.get('batch_cap_max_runs', 10) if settings.get('batch_cap') else 10**9,
    }
    sql = _SQL if show_selected else _SQL_ALL
    expanding_parameters = ('hub_ids',)
    if item_ids is not None:
        params['item_ids'] = item_ids
        expanding_parameters += ('item_ids',)
    return load_order_page(sql, params, expanding_parameters, page, _timings, 'buy_orders')


@bp.route('/buy_orders')
@login_required
def show() -> str:
    """Render live buy orders and the character's industry badges."""
    user = current_user
    page = request.args.get('page', 1, type=int)
    orders, pagination = _live_orders(user, page)
    return render_template(
        'buy_orders/show.html',
        title="Ordres d’achat",
        buy_orders=orders,
        pagination=pagination,
        user=user,
        **load_order_badges(user.id, _timings, 'buy_orders'),
    )
