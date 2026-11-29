"""Register the app’s route groups."""

from flask import Flask

from evebs.routes.admin import bp as admin_bp
from evebs.routes.auth import bp as auth_bp
from evebs.routes.blueprint_modifications import bp as blueprint_modifications_bp
from evebs.routes.buy_orders import bp as buy_orders_bp
from evebs.routes.components_to_buys import bp as components_to_buys_bp
from evebs.routes.copy_lists import bp as copy_lists_bp
from evebs.routes.eve_items_saved_lists import bp as eve_items_saved_lists_bp
from evebs.routes.industry_jobs import bp as industry_jobs_bp
from evebs.routes.invention_lists import bp as invention_lists_bp
from evebs.routes.items import bp as items_bp
from evebs.routes.jita_min_prices import bp as jita_min_prices_bp
from evebs.routes.jita_reactions import bp as jita_reactions_bp
from evebs.routes.list_items import bp as list_items_bp
from evebs.routes.main import bp as main_bp
from evebs.routes.market_data import bp as market_data_bp
from evebs.routes.market_forecasts import bp as market_forecasts_bp
from evebs.routes.market_groups import bp as market_groups_bp
from evebs.routes.my_assets import bp as my_assets_bp
from evebs.routes.price_forecasts import bp as price_forecasts_bp
from evebs.routes.price_spreads import bp as price_spreads_bp
from evebs.routes.production_costs import bp as production_costs_bp
from evebs.routes.production_lists import bp as production_lists_bp
from evebs.routes.reaction_lists import bp as reaction_lists_bp
from evebs.routes.sales_details import bp as sales_details_bp
from evebs.routes.sell_orders import bp as sell_orders_bp
from evebs.routes.trade_routes import bp as trade_routes_bp
from evebs.routes.user_blueprints import bp as user_blueprints_bp
from evebs.routes.user_industry_costs import bp as user_industry_costs_bp
from evebs.routes.user_sales_orders import bp as user_sales_orders_bp
from evebs.routes.users import bp as users_bp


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
