"""Register the app’s route groups."""

from flask import Flask

from evebs.web.routes.admin import bp as admin_bp
from evebs.web.routes.auth import bp as auth_bp
from evebs.web.routes.blueprint_modifications import bp as blueprint_modifications_bp
from evebs.web.routes.buy_orders import bp as buy_orders_bp
from evebs.web.routes.components_to_buys import bp as components_to_buys_bp
from evebs.web.routes.copy_lists import bp as copy_lists_bp
from evebs.web.routes.daemon_requests import bp as daemon_requests_bp
from evebs.web.routes.eve_items_saved_lists import bp as eve_items_saved_lists_bp
from evebs.web.routes.industry_jobs import bp as industry_jobs_bp
from evebs.web.routes.invention_lists import bp as invention_lists_bp
from evebs.web.routes.items import bp as items_bp
from evebs.web.routes.jita_min_prices import bp as jita_min_prices_bp
from evebs.web.routes.jita_reactions import bp as jita_reactions_bp
from evebs.web.routes.list_items import bp as list_items_bp
from evebs.web.routes.main import bp as main_bp
from evebs.web.routes.market_data import bp as market_data_bp
from evebs.web.routes.market_forecasts import bp as market_forecasts_bp
from evebs.web.routes.market_groups import bp as market_groups_bp
from evebs.web.routes.my_assets import bp as my_assets_bp
from evebs.web.routes.price_forecasts import bp as price_forecasts_bp
from evebs.web.routes.price_spreads import bp as price_spreads_bp
from evebs.web.routes.production_costs import bp as production_costs_bp
from evebs.web.routes.production_lists import bp as production_lists_bp
from evebs.web.routes.reaction_lists import bp as reaction_lists_bp
from evebs.web.routes.sales_details import bp as sales_details_bp
from evebs.web.routes.sell_orders import bp as sell_orders_bp
from evebs.web.routes.trade_routes import bp as trade_routes_bp
from evebs.web.routes.user_blueprints import bp as user_blueprints_bp
from evebs.web.routes.user_industry_costs import bp as user_industry_costs_bp
from evebs.web.routes.user_sales_orders import bp as user_sales_orders_bp
from evebs.web.routes.users import bp as users_bp


def register_blueprints(app: Flask) -> None:
    """Attach all route groups in navigation order.

    Args:
        app: Application receiving the blueprints.
    """
    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(buy_orders_bp)
    app.register_blueprint(items_bp)
    app.register_blueprint(list_items_bp)
    app.register_blueprint(production_costs_bp)
    app.register_blueprint(production_lists_bp)
    app.register_blueprint(reaction_lists_bp)
    app.register_blueprint(user_sales_orders_bp)
    app.register_blueprint(users_bp)
    app.register_blueprint(blueprint_modifications_bp)
    app.register_blueprint(components_to_buys_bp)
    app.register_blueprint(market_data_bp)
    app.register_blueprint(market_forecasts_bp)
    app.register_blueprint(market_groups_bp)
    app.register_blueprint(eve_items_saved_lists_bp)
    app.register_blueprint(my_assets_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(user_blueprints_bp)
    app.register_blueprint(invention_lists_bp)
    app.register_blueprint(copy_lists_bp)
    app.register_blueprint(sales_details_bp)
    app.register_blueprint(trade_routes_bp)
    app.register_blueprint(sell_orders_bp)
    app.register_blueprint(jita_min_prices_bp)
    app.register_blueprint(price_spreads_bp)
    app.register_blueprint(price_forecasts_bp)
    app.register_blueprint(jita_reactions_bp)
    app.register_blueprint(user_industry_costs_bp)
    app.register_blueprint(industry_jobs_bp)
    app.register_blueprint(daemon_requests_bp)
