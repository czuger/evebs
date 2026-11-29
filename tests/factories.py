"""Simple factory helpers — each takes a live `db` and returns the new object."""
import json
from datetime import date, datetime

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text

from evebs.core.models import (
    Blueprint,
    EveItem,
    EveItemsSavedList,
    JitaPriceForecast,
    MarketGroup,
    MarketHistory,
    ProductionList,
    PublicTradeOrder,
    SalesFinal,
    UniverseConstellation,
    UniverseRegion,
    UniverseStation,
    UniverseStructure,
    UniverseSystem,
    User,
    UserAsset,
    UserSaleOrder,
)

JITA_SYSTEM_ID = 30000142


def make_universe_region(db: SQLAlchemy, region_id: int=10000002, name: str='The Forge') -> UniverseRegion:
    """Make universe region for the test fixture."""
    ur = UniverseRegion(id=region_id, name=name)
    db.session.add(ur)
    db.session.flush()
    return ur


def make_universe_constellation(db: SQLAlchemy, universe_region: UniverseRegion, constellation_id: int=20000020, name: str='Kimotoro') -> UniverseConstellation:
    """Make universe constellation for the test fixture."""
    uc = UniverseConstellation(
        id=constellation_id,
        name=name,
        universe_region_id=universe_region.id,
    )
    db.session.add(uc)
    db.session.flush()
    return uc


def make_universe_system(db: SQLAlchemy, constellation: UniverseConstellation | None=None, system_id: int=30000142, name: str='Jita') -> UniverseSystem:
    """Make universe system for the test fixture."""
    us = UniverseSystem(
        id=system_id,
        name=name,
        security_status=0.9,
        universe_constellation_id=constellation.id if constellation else None,
    )
    db.session.add(us)
    db.session.flush()
    return us


def make_universe_station(db: SQLAlchemy, system: UniverseSystem, station_id: int=60003760) -> UniverseStation:
    """Make universe station for the test fixture."""
    st = UniverseStation(
        id=station_id,
        name='Jita IV - Moon 4 - Caldari Navy Assembly Plant',
        office_rental_cost=0.0,
        universe_system_id=system.id,
    )
    db.session.add(st)
    db.session.flush()
    return st


def make_trade_hub(db: SQLAlchemy, system: UniverseSystem, inner: bool=False) -> UniverseSystem:
    """Make trade hub for the test fixture."""
    system.trade_hub = True
    system.is_inner = inner
    db.session.flush()
    return system


def make_market_group(db: SQLAlchemy, group_id: int=1, name: str='Minerals', parent: MarketGroup | None=None) -> MarketGroup:
    """Make market group for the test fixture."""
    mg = MarketGroup(
        id=group_id,
        name=name,
        parent_id=parent.id if parent else None,
    )
    db.session.add(mg)
    db.session.flush()
    return mg


def make_item(db: SQLAlchemy, item_id: int=34, name: str='Tritanium', slug: str='tritanium',
              market_group: MarketGroup | None=None, base_item: bool=False, production_level: int | None=None) -> EveItem:
    """Make item for the test fixture."""
    item = EveItem(
        id=item_id,
        name=name,
        slug=slug,
        base_item=base_item,
        market_group_id=market_group.id if market_group else None,
        production_level=production_level,
    )
    db.session.add(item)
    db.session.flush()
    return item


def make_sales_final(db: SQLAlchemy, item: EveItem, trade_hub: UniverseSystem, volume: int=100, price: float=1000.0,
                     day: date | None=None, order_id: int=9001) -> SalesFinal:
    """Make sales final for the test fixture."""
    sf = SalesFinal(
        day=day or date.today(),
        universe_system_id=trade_hub.id,
        eve_item_id=item.id,
        volume=volume,
        price=price,
        order_id=order_id,
    )
    db.session.add(sf)
    db.session.flush()
    return sf


def make_blueprint(db: SQLAlchemy, item: EveItem, blueprint_id: int | None=None, nb_runs: int=1, prod_qtt: int=1, manufacturing_cost: float | None=None) -> Blueprint:
    """Make blueprint for the test fixture."""
    blueprint_id = blueprint_id or (item.id + 100000)
    bp = Blueprint(
        id=blueprint_id,
        produced_type_id=item.id,
        nb_runs=nb_runs,
        prod_qtt=prod_qtt,
        name=f'{item.name} Blueprint',
        manufacturing_cost=manufacturing_cost,
    )
    db.session.add(bp)
    db.session.flush()
    item.blueprint_id = bp.id
    return bp


def make_production_list(db: SQLAlchemy, user: User, item: EveItem, trade_hub: UniverseSystem, runs_count: int=1) -> ProductionList:
    """Make production list for the test fixture."""
    pl = ProductionList(
        user_id=user.id,
        eve_item_id=item.id,
        universe_system_id=trade_hub.id,
        runs_count=runs_count,
    )
    db.session.add(pl)
    db.session.flush()
    return pl


def make_public_trade_order(db: SQLAlchemy, item: EveItem, trade_hub: UniverseSystem, order_id: int=1001, price: float=5000.0,
                             is_buy: bool=False, volume_remain: int=100) -> PublicTradeOrder:
    """Make public trade order for the test fixture."""
    o = PublicTradeOrder(
        order_id=order_id,
        universe_system_id=trade_hub.id,
        eve_item_id=item.id,
        is_buy_order=is_buy,
        end_time=datetime(2026, 12, 31),
        price=price,
        range='station',
        volume_remain=volume_remain,
        volume_total=1000,
        min_volume=1,
    )
    db.session.add(o)
    db.session.flush()
    return o


def make_market_history(db: SQLAlchemy, item: EveItem, hist_date: date, region_id: int=10000002, average: float=100.0,
                        volume: int=1000, highest: float | None=None, lowest: float | None=None, order_count: int | None=None) -> MarketHistory:
    """Make market history for the test fixture."""
    h = MarketHistory(
        region_id=region_id,
        type_id=item.id,
        date=hist_date,
        average=average,
        highest=highest if highest is not None else average,
        lowest=lowest if lowest is not None else average,
        order_count=order_count,
        volume=volume,
    )
    db.session.add(h)
    db.session.flush()
    return h


def make_user_sale_order(db: SQLAlchemy, user: User, item: EveItem, trade_hub: UniverseSystem, price: float=10000.0) -> UserSaleOrder:
    """Make user sale order for the test fixture."""
    o = UserSaleOrder(
        user_id=user.id,
        eve_item_id=item.id,
        universe_system_id=trade_hub.id,
        price=price,
    )
    db.session.add(o)
    db.session.flush()
    return o


def make_universe_structure(db: SQLAlchemy, system: UniverseSystem, structure_id: int=1_000_000_000_001,
                            name: str='Test Structure', owner_id: int=1, type_id: int=35835) -> UniverseStructure:
    """Make universe structure for the test fixture."""
    s = UniverseStructure(
        id=structure_id,
        name=name,
        owner_id=owner_id,
        type_id=type_id,
        universe_system_id=system.id,
    )
    db.session.add(s)
    db.session.flush()
    return s


def make_user_asset(db: SQLAlchemy, user: User, item: EveItem, quantity: int=5, station: UniverseStation | None=None, esi_item_id: int | None=None,
                   structure_id: int | None=None, is_blueprint_copy: bool=False) -> UserAsset:
    """Make user asset for the test fixture."""
    a = UserAsset(
        user_id=user.id,
        eve_item_id=item.id,
        quantity=quantity,
        universe_station_id=station.id if station else None,
        universe_structure_id=structure_id,
        esi_item_id=esi_item_id,
        is_blueprint_copy=is_blueprint_copy,
        touched=True,
    )
    db.session.add(a)
    db.session.flush()
    return a


def _ensure_jita_system(db: SQLAlchemy) -> None:
    """Ensure jita system for the test fixture."""
    if db.session.get(UniverseSystem, JITA_SYSTEM_ID) is None:
        db.session.add(UniverseSystem(id=JITA_SYSTEM_ID, name='Jita', security_status=0.9))
        db.session.flush()


def _delete_jita_sell_orders(db: SQLAlchemy, item: EveItem) -> None:
    """Delete jita sell orders for the test fixture."""
    db.session.execute(
        text('DELETE FROM public_trade_orders WHERE eve_item_id = :iid '
             'AND universe_system_id = :sid AND is_buy_order = FALSE'),
        {'iid': item.id, 'sid': JITA_SYSTEM_ID})


def make_jita_min_price(db: SQLAlchemy, item: EveItem, min_sell_price: float=1000.0) -> PublicTradeOrder:
    """Set the item's Jita P10 min sell price (jita_min_prices materialized view) by
    seeding a single Jita sell order at that price and refreshing the view. A lone order
    makes the P10 resolve to exactly `min_sell_price`. Replaces any prior Jita sell order
    for the item so repeated calls overwrite the price."""
    _ensure_jita_system(db)
    _delete_jita_sell_orders(db, item)
    o = PublicTradeOrder(
        order_id=9_000_000_000 + item.id,
        universe_system_id=JITA_SYSTEM_ID,
        eve_item_id=item.id,
        is_buy_order=False,
        end_time=datetime(2026, 12, 31),
        price=min_sell_price,
        range='region',
        volume_remain=1_000_000,
        volume_total=1_000_000,
        min_volume=1,
    )
    db.session.add(o)
    db.session.flush()
    db.session.execute(text('REFRESH MATERIALIZED VIEW jita_min_prices'))
    return o


def remove_jita_min_price(db: SQLAlchemy, item: EveItem) -> None:
    """Drop the item's Jita price (delete its Jita sell order) and refresh the view."""
    _delete_jita_sell_orders(db, item)
    db.session.flush()
    db.session.execute(text('REFRESH MATERIALIZED VIEW jita_min_prices'))


def make_jita_price_forecast(db: SQLAlchemy, item: EveItem, price_forecast_3d: float=100.0, method: str='linear') -> JitaPriceForecast:
    """Make jita price forecast for the test fixture."""
    f = JitaPriceForecast(id=item.id, price_forecast_3d=price_forecast_3d, method=method)
    db.session.add(f)
    db.session.flush()
    return f


def make_saved_list(db: SQLAlchemy, user: User, description: str='My List', item_ids: list[int] | None=None) -> EveItemsSavedList:
    """Make saved list for the test fixture."""
    sl = EveItemsSavedList(
        user_id=user.id,
        description=description,
        saved_ids=json.dumps(item_ids or []),
    )
    db.session.add(sl)
    db.session.flush()
    return sl
