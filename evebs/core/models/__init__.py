from evebs.core.models.materialized_views import (
    JitaMinPrice,
    JitaPriceForecastLinearRegression,
    JitaVolumeForecastLinearRegression,
)
from evebs.core.models.tables.associations import eve_items_users, trade_hubs_users
from evebs.core.models.tables.blueprint import Blueprint
from evebs.core.models.tables.blueprint_modification import BlueprintModification
from evebs.core.models.tables.bpc_assets_station import BpcAssetsStation
from evebs.core.models.tables.copy_list import CopyList
from evebs.core.models.tables.eve_item import EveItem
from evebs.core.models.tables.eve_items_saved_list import EveItemsSavedList
from evebs.core.models.tables.industry_job import ACTIVITY_LABELS, IndustryJob
from evebs.core.models.tables.invention_list import InventionList
from evebs.core.models.tables.jita_price_forecast import JitaPriceForecast
from evebs.core.models.tables.last_update import LastUpdate
from evebs.core.models.tables.last_viewed_item import LastViewedItem
from evebs.core.models.tables.market_group import MarketGroup
from evebs.core.models.tables.market_history import MarketHistory
from evebs.core.models.tables.market_prophet_forecast import MarketProphetForecast
from evebs.core.models.tables.market_prophet_forecast_error import (
    MarketProphetForecastErrors,
)
from evebs.core.models.tables.production_list import ProductionList
from evebs.core.models.tables.public_trade_order import PublicTradeOrder
from evebs.core.models.tables.reaction_list import ReactionList
from evebs.core.models.tables.sales_final import SalesFinal
from evebs.core.models.tables.trade_route_buy import TradeRouteBuy
from evebs.core.models.tables.universe_constellation import UniverseConstellation
from evebs.core.models.tables.universe_region import UniverseRegion
from evebs.core.models.tables.universe_station import UniverseStation
from evebs.core.models.tables.universe_structure import UniverseStructure
from evebs.core.models.tables.universe_system import UniverseSystem
from evebs.core.models.tables.unknown_structure import UnknownStructure
from evebs.core.models.tables.user import User
from evebs.core.models.tables.user_activity_log import UserActivityLog
from evebs.core.models.tables.user_asset import UserAsset
from evebs.core.models.tables.user_sale_order import UserSaleOrder
from evebs.core.models.tables.user_to_user_duplication_request import (
    UserToUserDuplicationRequest,
)
from evebs.core.models.views import (
    JitaPriceSpread,
    UserBlueprintExtended,
    UserIndustryCost,
    UserSaleOrderDetail,
)

__all__ = [
    'eve_items_users', 'trade_hubs_users',
    'User',
    'MarketGroup',
    'Blueprint',
    'EveItem',
    'BlueprintModification',
    'PublicTradeOrder',
    'SalesFinal',
    'ProductionList',
    'ReactionList',
    'InventionList',
    'CopyList',
    'TradeRouteBuy',
    'UserSaleOrder',
    'EveItemsSavedList',
    'LastViewedItem',
    'UniverseRegion',
    'UniverseConstellation',
    'UniverseSystem',
    'UniverseStation',
    'UniverseStructure',
    'LastUpdate',
    'UserAsset',
    'BpcAssetsStation',
    'UnknownStructure',
    'UserToUserDuplicationRequest',
    'UserActivityLog',
    'UserSaleOrderDetail',
    'UserIndustryCost',
    'UserBlueprintExtended',
    'JitaPriceSpread',
    'JitaMinPrice',
    'JitaPriceForecastLinearRegression',
    'JitaVolumeForecastLinearRegression',
    'MarketHistory',
    'JitaPriceForecast',
    'MarketProphetForecast',
    'MarketProphetForecastErrors',
    'IndustryJob',
    'ACTIVITY_LABELS',
]
