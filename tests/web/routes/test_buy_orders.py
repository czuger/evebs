"""Tests for evebs/routes/buy_orders.py."""
import pytest
from flask.testing import FlaskClient
from flask_sqlalchemy import SQLAlchemy

from evebs.core.models import Blueprint, EveItem, PublicTradeOrder, UniverseSystem, User
from evebs.core.models.tables.associations import (
    eve_items_users,
    trade_hubs_users,
    user_blueprints,
)
from tests.factories import (
    make_blueprint,
    make_item,
    make_jita_min_price,
    make_public_trade_order,
    make_trade_hub,
    make_universe_constellation,
    make_universe_region,
    make_universe_system,
    make_user_asset,
    remove_jita_min_price,
)


@pytest.fixture
def seeded(db: SQLAlchemy, user: User) -> dict[str, UniverseSystem | EveItem | Blueprint]:
    """Universe + watched item with blueprint, both JMA prices, and a buy order."""
    region = make_universe_region(db)
    constellation = make_universe_constellation(db, region)
    system = make_universe_system(db, constellation, system_id=60_000_001, name='TestHub')
    make_trade_hub(db, system)

    mat  = make_item(db, item_id=34, slug='tritanium', name='Tritanium')
    prod = make_item(db, item_id=35, slug='ammo',      name='Ammo')

    bp = make_blueprint(db, prod, blueprint_id=10035, nb_runs=5, prod_qtt=10)
    bp.manufacturing_tree = {'34': {'quantity': 100, 'name': 'Tritanium', 'chain': {}}}

    # UserIndustryCost view requires JMA for BOTH the material and the produced item.
    make_jita_min_price(db, mat,  min_sell_price=5.0)     # material price → cost computation
    make_jita_min_price(db, prod, min_sell_price=2000.0)  # produced item → view JOIN requirement

    db.session.execute(eve_items_users.insert().values(user_id=user.id, eve_item_id=prod.id))
    db.session.execute(trade_hubs_users.insert().values(user_id=user.id, universe_system_id=system.id))

    # Buy order: price=200_000 >> total_cost ≈ 50/unit → batch margin (50 units × ~192k) > 5M default filter
    make_public_trade_order(db, prod, system, order_id=9001, price=200_000.0,
                            is_buy=True, volume_remain=500)

    db.session.commit()
    return {'system': system, 'mat': mat, 'prod': prod, 'bp': bp}


def test_redirects_unauthenticated(client: FlaskClient) -> None:
    """A signed-out request is redirected to the login flow."""
    resp = client.get('/buy_orders')
    assert resp.status_code == 302
    assert 'login' in resp.location.lower() or '/' in resp.location


def test_returns_200_no_data(auth_client: tuple[FlaskClient, User]) -> None:
    """Return 200 no data to the caller."""
    client, _ = auth_client
    resp = client.get('/buy_orders')
    assert resp.status_code == 200


def test_pagination_param_accepted(auth_client: tuple[FlaskClient, User]) -> None:
    """Cover pagination param accepted."""
    client, _ = auth_client
    resp = client.get('/buy_orders?page=1')
    assert resp.status_code == 200


def test_shows_profitable_row(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem | Blueprint]) -> None:
    """Display profitable row in the view."""
    client, _ = auth_client
    resp = client.get('/buy_orders')
    assert resp.status_code == 200
    assert b'Ammo' in resp.data


def test_shows_all_required_columns(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem | Blueprint]) -> None:
    """Check the buy-order comparison headers in French."""
    client, _ = auth_client
    resp = client.get('/buy_orders')
    body = resp.get_data(as_text=True)
    for header in ('Place de marché', 'Objet', 'Plan', 'Coût + taxes / unité',
                   'Meilleur prix d’achat / unité', 'Taxe de vente / unité',
                   'Marge / unité', 'Vol. d’achat', 'Lot complet'):
        assert header in body, f'Missing column header containing {header}'


def test_item_name_links_to_item_page(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem | Blueprint]) -> None:
    """Cover item name links to item page."""
    client, _ = auth_client
    resp = client.get('/buy_orders')
    assert b'href="/items/ammo"' in resp.data or b'/items/35' in resp.data


def test_cost_links_to_production_costs(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem | Blueprint]) -> None:
    """Cover cost links to production costs."""
    client, _ = auth_client
    resp = client.get('/buy_orders')
    assert b'production_costs' in resp.data


def test_buy_price_links_to_trade_hub_detail(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem | Blueprint]) -> None:
    """Cover buy price links to trade hub detail."""
    client, _ = auth_client
    resp = client.get('/buy_orders')
    assert b'trade_hub_detail' in resp.data


def test_no_row_when_buy_price_below_cost(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem | Blueprint]) -> None:
    """Buy order price well below manufacturing cost must not appear."""
    client, _ = auth_client
    PublicTradeOrder.query.filter_by(order_id=9001).update({'price': 1.0})
    db.session.commit()
    resp = client.get('/buy_orders')
    assert resp.status_code == 200
    assert b'Ammo' not in resp.data


def test_no_row_when_material_has_no_jma_price(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem | Blueprint]) -> None:
    """Blueprint whose material lacks a JMA price is excluded by the view."""
    client, _ = auth_client
    remove_jita_min_price(db, seeded['mat'])
    db.session.commit()
    resp = client.get('/buy_orders')
    assert resp.status_code == 200
    assert b'Ammo' not in resp.data


def test_no_row_when_user_has_no_hubs(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem | Blueprint]) -> None:
    """Cover the case with no row when user has no hubs."""
    client, user = auth_client
    db.session.execute(
        trade_hubs_users.delete().where(trade_hubs_users.c.user_id == user.id)
    )
    db.session.commit()
    resp = client.get('/buy_orders')
    assert resp.status_code == 200
    assert b'Ammo' not in resp.data


def test_no_row_for_sell_order(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem | Blueprint]) -> None:
    """Sell orders must not appear (only buy orders are relevant)."""
    client, _ = auth_client
    PublicTradeOrder.query.filter_by(order_id=9001).update({'is_buy_order': False})
    db.session.commit()
    resp = client.get('/buy_orders')
    assert resp.status_code == 200
    assert b'Ammo' not in resp.data


def test_batch_cap_caps_displayed_full_batch(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem | Blueprint]) -> None:
    """With batch cap on, full batch uses max_runs*prod_qtt instead of nb_runs*prod_qtt."""
    client, user = auth_client
    # nb_runs=5, prod_qtt=10 → uncapped batch 50; cap to 3 runs → 30.
    user.buy_order_filtering = {
        'batch_cap': True,
        'batch_cap_max_runs': 3,
        'min_batch_margin_amount': 0,
    }
    db.session.commit()
    resp = client.get('/buy_orders')
    assert resp.status_code == 200
    assert b'30.0' in resp.data       # capped 3 * 10
    assert b'50.0' not in resp.data    # uncapped 5 * 10 must not appear


def test_batch_cap_can_drop_row_below_margin_filter(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem | Blueprint]) -> None:
    """Capping runs shrinks the full-batch margin; a row can fall below the filter."""
    client, user = auth_client
    # Uncapped batch margin (~9.6M) passes the 5M default; capping to 2 runs
    # (~3.84M) drops below it.
    user.buy_order_filtering = {'batch_cap': True, 'batch_cap_max_runs': 2}
    db.session.commit()
    resp = client.get('/buy_orders')
    assert resp.status_code == 200
    assert b'Ammo' not in resp.data


def test_warehouse_icon_when_item_in_stock(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem | Blueprint]) -> None:
    """A warehouse icon shows in Usage when the user holds the produced item."""
    client, user = auth_client
    assert b'material-symbols:warehouse.svg' not in client.get('/buy_orders').data
    make_user_asset(db, user, seeded['prod'], quantity=7)
    db.session.commit()
    resp = client.get('/buy_orders')
    assert resp.status_code == 200
    assert b'material-symbols:warehouse.svg' in resp.data


def test_bp_column_shows_manufacturing_and_invention_icons(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem | Blueprint]) -> None:
    """Owning the blueprint AND holding an invention-capable copy (e.g. the
    Scourge Fury Cruise Missile BP plus a copy) shows both the manufacturing
    (factory) and invention (science) icons together in the BP column."""
    client, user = auth_client
    # Own the blueprint → manufacturing/factory icon.
    db.session.execute(user_blueprints.insert().values(
        user_id=user.id, blueprint_id=seeded['bp'].id))
    # A copy usable for invention → invention/science icon.
    asset = make_user_asset(db, user, seeded['prod'])
    asset.is_potential = True
    asset.potential_type = 'invent'
    db.session.commit()

    resp = client.get('/buy_orders')
    assert resp.status_code == 200
    assert b'material-symbols:factory.svg' in resp.data
    assert b'material-symbols:science.svg' in resp.data


def test_highest_buy_order_volume_not_sum(db: SQLAlchemy, auth_client: tuple[FlaskClient, User], seeded: dict[str, UniverseSystem | EveItem | Blueprint]) -> None:
    """Buy volume shown is for the single highest-priced order, not the total."""
    client, _ = auth_client
    # Add a second, lower buy order with large volume
    make_public_trade_order(db, seeded['prod'], seeded['system'],
                            order_id=9002, price=900.0,
                            is_buy=True, volume_remain=9999)
    db.session.commit()

    resp = client.get('/buy_orders')
    assert resp.status_code == 200
    # The highest buy order has volume_remain=500; 9999 (sum) must NOT appear
    assert b'9\xa0999' not in resp.data  # formatted 9 999 with nbsp
    assert b'9999' not in resp.data
