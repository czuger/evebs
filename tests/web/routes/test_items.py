"""Tests for evebs/routes/items.py."""
from datetime import date, timedelta

from flask.testing import FlaskClient
from flask_sqlalchemy import SQLAlchemy

from evebs.core.models import LastViewedItem, User
from tests.factories import (
    make_blueprint,
    make_item,
    make_jita_min_price,
    make_market_history,
    make_public_trade_order,
    make_trade_hub,
    make_universe_system,
    make_user_asset,
)


def test_404_for_nonexistent_slug(client: FlaskClient, db: SQLAlchemy) -> None:
    """Keep the 404 status and localize the error in both response formats."""
    resp = client.get('/items/does-not-exist')
    assert resp.status_code == 404
    assert 'La page demandée est introuvable.' in resp.get_data(as_text=True)
    json_response = client.get('/items/does-not-exist', headers={'Accept': 'application/json'})
    assert json_response.status_code == 404
    assert json_response.json == {'error': 'La page demandée est introuvable.'}


def test_200_for_existing_slug(db: SQLAlchemy, client: FlaskClient) -> None:
    """A request succeeds for existing slug."""
    system = make_universe_system(db)
    make_trade_hub(db, system)
    item = make_item(db, item_id=34, slug='tritanium')
    db.session.commit()

    resp = client.get('/items/tritanium')
    assert resp.status_code == 200
    assert b'Tritanium' in resp.data


def test_item_found_by_numeric_id(db: SQLAlchemy, client: FlaskClient) -> None:
    """Cover item found by numeric id."""
    system = make_universe_system(db)
    make_trade_hub(db, system)
    item = make_item(db, item_id=34, slug='tritanium')
    db.session.commit()

    resp = client.get(f'/items/{item.id}')
    assert resp.status_code == 200


def test_renders_total_cost_without_material_breakdown(db: SQLAlchemy, client: FlaskClient) -> None:
    """Render total cost without material breakdown in the response."""
    system = make_universe_system(db)
    make_trade_hub(db, system)
    mat = make_item(db, item_id=34, slug='trit-items', name='Tritanium')
    crafted = make_item(db, item_id=35, slug='ammo-items', name='Ammo Items')
    bp = make_blueprint(db, crafted, prod_qtt=10)
    bp.manufacturing_tree = {'34': {'quantity': 100, 'name': 'Tritanium', 'chain': {}}}
    make_jita_min_price(db, mat, min_sell_price=50.0)
    db.session.commit()

    resp = client.get('/items/ammo-items')
    assert resp.status_code == 200
    assert b'Ammo Items' in resp.data
    assert 'Coût de production'.encode() in resp.data
    # The per-material breakdown table is removed.
    assert 'Qté par lot'.encode() not in resp.data


def test_shows_producing_blueprint(db: SQLAlchemy, client: FlaskClient) -> None:
    """Display producing blueprint in the view."""
    system = make_universe_system(db)
    make_trade_hub(db, system)
    crafted = make_item(db, item_id=35, slug='gram-ii', name='Gram II')
    bp = make_blueprint(db, crafted, blueprint_id=77777)
    db.session.commit()

    resp = client.get('/items/gram-ii')
    assert resp.status_code == 200
    assert b'Produit par' in resp.data
    assert 'Plan de construction — Gram II'.encode() in resp.data
    assert b'Type/77777_64.png' in resp.data       # blueprint icon
    assert b'Identifiant du plan' in resp.data
    assert b'77777' in resp.data


def test_reaction_product_produced_by_formula(db: SQLAlchemy, client: FlaskClient) -> None:
    """A reaction product shows 'Produced by <Reaction Formula>' with the formula type id."""
    product = make_item(db, item_id=16679, slug='fullerides', name='Fullerides')
    make_item(db, item_id=46209, slug='fullerides-reaction-formula',
              name='Fullerides Reaction Formula')
    bp = make_blueprint(db, product, blueprint_id=46209)
    bp.activity_type = 'reaction'
    db.session.commit()

    resp = client.get('/items/fullerides')
    assert resp.status_code == 200
    assert b'Produit par' in resp.data
    assert b'Fullerides Reaction Formula' in resp.data
    assert b'Type/46209_64.png' in resp.data       # formula blueprint icon
    assert b'46209' in resp.data                   # blueprint type id


def test_product_keeps_produced_by_when_blueprint_invented(db: SQLAlchemy, client: FlaskClient) -> None:
    """Cover product keeps produced by when blueprint invented."""
    system = make_universe_system(db)
    make_trade_hub(db, system)
    crafted = make_item(db, item_id=35, slug='gram-ii', name='Gram II')
    bp = make_blueprint(db, crafted, blueprint_id=77777)
    bp.is_invented_from_id = 12345      # T2 blueprint, invented from a T1 one
    db.session.commit()

    resp = client.get('/items/gram-ii')   # the product page
    assert resp.status_code == 200
    assert b'Produit par' in resp.data
    assert 'Inventé à partir de'.encode() not in resp.data


def test_blueprint_item_shows_invented_by(db: SQLAlchemy, client: FlaskClient) -> None:
    """Cover blueprint item shows invented by."""
    system = make_universe_system(db)
    make_trade_hub(db, system)
    product = make_item(db, item_id=35, slug='gram-ii', name='Gram II')
    make_item(db, item_id=1000, slug='gram-i-bp', name='Gram I Blueprint')      # source T1 bp item
    make_item(db, item_id=2000, slug='gram-ii-bp', name='Gram II Blueprint')    # the T2 bp item
    bp = make_blueprint(db, product, blueprint_id=2000)   # Blueprint 2000 produces Gram II
    bp.is_invented_from_id = 1000
    db.session.commit()

    resp = client.get('/items/gram-ii-bp')   # the T2 blueprint's own page
    assert resp.status_code == 200
    assert 'Inventé à partir de'.encode() in resp.data
    assert b'Gram I Blueprint' in resp.data
    assert b'Type/1000_64.png' in resp.data
    assert b'Produit par' not in resp.data


def test_market_prices_shown_for_blueprint_with_no_data(db: SQLAlchemy, client: FlaskClient) -> None:
    """Cover market prices shown for blueprint with no data."""
    system = make_universe_system(db)
    make_trade_hub(db, system)
    item = make_item(db, item_id=2000, slug='gram-ii-bp', name='Gram II Blueprint')
    db.session.commit()

    resp = client.get('/items/gram-ii-bp')
    assert resp.status_code == 200
    # All four market price rows show even with no blueprint/manufacturing and no data.
    for label in ('Prix de vente bas à Jita'.encode(), 'Meilleur achat à Jita'.encode(), 'Vente minimale toutes régions'.encode(), 'Meilleur achat toutes régions'.encode()):
        assert label in resp.data
    assert b'\xe2\x80\x94' in resp.data   # em dash "—" placeholder for missing data


def test_universe_prices_link_to_market_overview(db: SQLAlchemy, client: FlaskClient) -> None:
    """Cover universe prices link to market overview."""
    system = make_universe_system(db)
    make_trade_hub(db, system)
    item = make_item(db, item_id=34, slug='trit')
    make_public_trade_order(db, item, system, order_id=1, price=123.0, is_buy=False)
    db.session.commit()

    resp = client.get('/items/trit')
    assert resp.status_code == 200
    assert 'Vente minimale toutes régions'.encode() in resp.data
    assert b'market_overview' in resp.data


def test_material_modifications_link_for_manufacturing_item(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover material modifications link for manufacturing item."""
    client, _user = auth_client
    system = make_universe_system(db)
    make_trade_hub(db, system)
    item = make_item(db, item_id=34, slug='trit')
    bp = make_blueprint(db, item)
    bp.activity_type = 'manufacturing'
    db.session.commit()

    resp = client.get('/items/trit')
    assert resp.status_code == 200
    assert b'blueprint_modifications' in resp.data


def test_no_material_modifications_link_for_t2_item(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover the case with no material modifications link for t2 item."""
    client, _user = auth_client
    system = make_universe_system(db)
    make_trade_hub(db, system)
    item = make_item(db, item_id=34, slug='trit')
    bp = make_blueprint(db, item)
    bp.activity_type = 'manufacturing'
    bp.is_invented_from_id = 35   # T2: invented from a T1 blueprint
    db.session.commit()

    resp = client.get('/items/trit')
    assert resp.status_code == 200
    assert b'blueprint_modifications' not in resp.data


def test_no_material_modifications_link_for_non_manufacturing_item(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover the case with no material modifications link for non manufacturing item."""
    client, _user = auth_client
    system = make_universe_system(db)
    make_trade_hub(db, system)
    item = make_item(db, item_id=34, slug='trit')   # raw material, no blueprint
    db.session.commit()

    resp = client.get('/items/trit')
    assert resp.status_code == 200
    assert b'blueprint_modifications' not in resp.data


def test_price_history_chart_rendered(db: SQLAlchemy, client: FlaskClient) -> None:
    """Cover price history chart rendered."""
    system = make_universe_system(db)
    make_trade_hub(db, system)
    item = make_item(db, item_id=34, slug='tritanium', name='Tritanium')
    today = date.today()
    for i in range(5):
        make_market_history(db, item, hist_date=today - timedelta(days=i),
                            region_id=10000002, average=10.0 + i, volume=1000 + i)
    db.session.commit()

    resp = client.get('/items/tritanium')
    assert resp.status_code == 200
    assert b'priceHistoryChart' in resp.data
    assert b'chart.js' in resp.data


def test_no_chart_without_forge_history(db: SQLAlchemy, client: FlaskClient) -> None:
    """Cover the case with no chart without forge history."""
    system = make_universe_system(db)
    make_trade_hub(db, system)
    item = make_item(db, item_id=34, slug='tritanium', name='Tritanium')
    # History only in another region must not produce a chart.
    make_market_history(db, item, hist_date=date.today(), region_id=10000043)
    db.session.commit()

    resp = client.get('/items/tritanium')
    assert resp.status_code == 200
    assert b'priceHistoryChart' not in resp.data


def test_reaction_blueprint_with_user_industry_modifications(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover reaction blueprint with user industry modifications."""
    system = make_universe_system(db)
    make_trade_hub(db, system)
    mat = make_item(db, item_id=34, slug='full-items', name='Fullerite')
    crafted = make_item(db, item_id=36, slug='c60-items', name='Blue Pill')
    bp = make_blueprint(db, crafted, prod_qtt=1)
    bp.activity_type = 'reaction'
    bp.manufacturing_tree = {'34': {'quantity': 10, 'name': 'Fullerite', 'chain': {}}}
    make_jita_min_price(db, mat, min_sell_price=100.0)
    db.session.commit()

    client, user = auth_client
    user.industry_modifications = {
        'reaction': {'system_cost_index': 5.0, 'scc_tax': 4.0, 'reaction_tax': 2.0}
    }
    db.session.commit()

    resp = client.get('/items/c60-items')
    assert resp.status_code == 200


def test_shows_products_using_item_as_material(db: SQLAlchemy, client: FlaskClient) -> None:
    """Display products using item as material in the view."""
    system = make_universe_system(db)
    make_trade_hub(db, system)
    mat = make_item(db, item_id=34, slug='trit', name='Tritanium')
    prod = make_item(db, item_id=35, slug='ammo', name='Ammo')
    bp = make_blueprint(db, prod)
    bp.manufacturing_tree = {'34': {'quantity': 100, 'name': 'Tritanium', 'chain': {}}}
    db.session.commit()

    resp = client.get('/items/trit')
    assert resp.status_code == 200
    assert b'Entre dans la production de' in resp.data
    assert b'href="/items/ammo"' in resp.data


def test_nested_only_material_not_listed(db: SQLAlchemy, client: FlaskClient) -> None:
    """An item used only deep in the nested chain (not a direct material) is not listed."""
    system = make_universe_system(db)
    make_trade_hub(db, system)
    deep = make_item(db, item_id=34, slug='trit', name='Tritanium')
    prod = make_item(db, item_id=35, slug='ammo', name='Ammo')
    bp = make_blueprint(db, prod)
    bp.manufacturing_tree = {
        '99': {'quantity': 5, 'name': 'Intermediate',
               'chain': {'34': {'quantity': 100, 'name': 'Tritanium', 'chain': {}}}},
    }
    db.session.commit()

    resp = client.get('/items/trit')
    assert resp.status_code == 200
    assert b'Entre dans la production de' not in resp.data


def test_shows_t2_blueprints_invented_from_item(db: SQLAlchemy, client: FlaskClient) -> None:
    """Display t2 blueprints invented from item in the view."""
    system = make_universe_system(db)
    make_trade_hub(db, system)
    t1_bp = make_item(db, item_id=1000, slug='gram-i-bp', name='Gram I Blueprint')
    t2_bp = make_item(db, item_id=2000, slug='gram-ii-bp', name='Gram II Blueprint')
    product = make_item(db, item_id=35, slug='gram-ii', name='Gram II')
    bp = make_blueprint(db, product, blueprint_id=2000)   # Blueprint 2000 produces Gram II
    bp.is_invented_from_id = 1000
    db.session.commit()

    resp = client.get('/items/gram-i-bp')   # the T1 blueprint's page
    assert resp.status_code == 200
    assert 'Entre dans l’invention de'.encode() in resp.data
    assert b'href="/items/gram-ii-bp"' in resp.data


def test_plain_item_shows_neither_row(db: SQLAlchemy, client: FlaskClient) -> None:
    """Cover plain item shows neither row."""
    system = make_universe_system(db)
    make_trade_hub(db, system)
    make_item(db, item_id=34, slug='trit', name='Tritanium')
    db.session.commit()

    resp = client.get('/items/trit')
    assert resp.status_code == 200
    assert b'Entre dans la production de' not in resp.data
    assert 'Entre dans l’invention de'.encode() not in resp.data


def test_card_hidden_when_logged_out(db: SQLAlchemy, client: FlaskClient) -> None:
    """Cover card hidden when logged out."""
    make_item(db, item_id=34, slug='trit', name='Tritanium')
    db.session.commit()

    resp = client.get('/items/trit')
    assert resp.status_code == 200
    assert b'Vos possessions' not in resp.data


def test_asset_owned_shows_yes(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover asset owned shows yes."""
    client, user = auth_client
    item = make_item(db, item_id=34, slug='trit', name='Tritanium')
    make_user_asset(db, user, item, quantity=1200)
    db.session.commit()

    resp = client.get('/items/trit')
    assert resp.status_code == 200
    assert b'Vos possessions' in resp.data
    assert b'Dans vos biens' in resp.data
    assert b'<span class="badge bg-success">Oui</span>' in resp.data


def test_asset_not_owned_shows_no(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover asset not owned shows no."""
    client, user = auth_client
    make_item(db, item_id=34, slug='trit', name='Tritanium')
    db.session.commit()

    resp = client.get('/items/trit')
    assert resp.status_code == 200
    assert b'Dans vos biens' in resp.data
    assert b'<span class="badge bg-secondary">Non</span>' in resp.data


def test_blueprint_owned_shows_line(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover blueprint owned shows line."""
    client, user = auth_client
    item = make_item(db, item_id=35, slug='ammo', name='Ammo')
    bp = make_blueprint(db, item)
    user.blueprints.append(bp)
    db.session.commit()

    resp = client.get('/items/ammo')
    assert resp.status_code == 200
    assert 'Plan possédé'.encode() in resp.data


def test_blueprint_not_owned_hides_line(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover blueprint not owned hides line."""
    client, user = auth_client
    item = make_item(db, item_id=35, slug='ammo', name='Ammo')
    make_blueprint(db, item)
    db.session.commit()

    resp = client.get('/items/ammo')
    assert resp.status_code == 200
    assert 'Plan possédé'.encode() not in resp.data


def test_invention_blueprint_owned_shows_line(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover invention blueprint owned shows line."""
    client, user = auth_client
    t1_product = make_item(db, item_id=1000, slug='gram-i', name='Gram I')
    t1_bp = make_blueprint(db, t1_product, blueprint_id=1000)
    product = make_item(db, item_id=35, slug='gram-ii', name='Gram II')
    t2_bp = make_blueprint(db, product, blueprint_id=2000)
    t2_bp.is_invented_from_id = t1_bp.id
    user.blueprints.append(t1_bp)
    db.session.commit()

    resp = client.get('/items/gram-ii')
    assert resp.status_code == 200
    assert 'Plan source possédé'.encode() in resp.data



def test_item_search_redirects_unauthenticated(client: FlaskClient) -> None:
    """A signed-out request is redirected to the login flow."""
    assert client.get('/items/search').status_code == 302


def test_empty_query_renders_form(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover empty query renders form."""
    client, _ = auth_client
    resp = client.get('/items/search')
    assert resp.status_code == 200
    assert b'Rechercher des objets' in resp.data


def test_space_becomes_wildcard(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """'trit ium' should match 'Tritanium' (each space -> SQL %)."""
    client, _ = auth_client
    make_item(db, item_id=34, slug='tritanium', name='Tritanium')
    make_item(db, item_id=35, slug='pyerite', name='Pyerite')
    db.session.commit()

    resp = client.get('/items/search?q=trit+ium')
    assert resp.status_code == 200
    assert b'Tritanium' in resp.data
    assert b'Pyerite' not in resp.data
    assert b'/items/tritanium' in resp.data


def test_no_match_message(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover the case with no match message."""
    client, _ = auth_client
    make_item(db, item_id=34, slug='tritanium', name='Tritanium')
    db.session.commit()

    resp = client.get('/items/search?q=zzz')
    assert resp.status_code == 200
    assert b'Aucun objet ne correspond' in resp.data


def test_search_finds_french_catalog_label(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Search translated labels and keep the original item address."""
    client, _ = auth_client
    item = make_item(db, item_id=1228, slug='scordite', name='Scordite')
    item.label_fr = 'Scordite raffinée'
    item.description_fr = 'Utilisée en industrie.'
    db.session.commit()

    response = client.get('/items/search', query_string={'q': 'RAFFINÉE'})
    assert response.status_code == 200
    assert 'Scordite raffinée' in response.get_data(as_text=True)
    assert '/items/scordite' in response.get_data(as_text=True)
    detail = client.get('/items/scordite').get_data(as_text=True)
    assert 'Utilisée en industrie.' in detail


def test_last_viewed_items_redirects_unauthenticated(client: FlaskClient) -> None:
    """A signed-out request is redirected to the login flow."""
    assert client.get('/items/last_viewed').status_code == 302


def test_show_records_view_for_authed_user(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover show records view for authed user."""
    client, user = auth_client
    make_item(db, item_id=34, slug='tritanium', name='Tritanium')
    db.session.commit()

    client.get('/items/tritanium')
    rows = LastViewedItem.query.filter_by(user_id=user.id).all()
    assert len(rows) == 1
    assert rows[0].eve_item_id == 34


def test_revisit_bumps_without_duplicating(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover revisit bumps without duplicating."""
    client, user = auth_client
    make_item(db, item_id=34, slug='tritanium', name='Tritanium')
    db.session.commit()

    client.get('/items/tritanium')
    client.get('/items/tritanium')
    assert LastViewedItem.query.filter_by(user_id=user.id).count() == 1


def test_anonymous_show_records_nothing(db: SQLAlchemy, client: FlaskClient) -> None:
    """Cover anonymous show records nothing."""
    make_item(db, item_id=34, slug='tritanium', name='Tritanium')
    db.session.commit()

    client.get('/items/tritanium')
    assert LastViewedItem.query.count() == 0


def test_view_count_increments_on_each_view(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover view count increments on each view."""
    client, user = auth_client
    make_item(db, item_id=34, slug='tritanium', name='Tritanium')
    db.session.commit()

    client.get('/items/tritanium')
    client.get('/items/tritanium')
    client.get('/items/tritanium')
    row = LastViewedItem.query.filter_by(user_id=user.id, eve_item_id=34).one()
    assert row.view_count == 3


def test_no_item_limit(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover the case with no item limit."""
    client, user = auth_client
    for i in range(25):
        make_item(db, item_id=100 + i, slug=f'item-{i}', name=f'Item {i}')
    db.session.commit()

    for i in range(25):
        client.get(f'/items/item-{i}')

    assert LastViewedItem.query.filter_by(user_id=user.id).count() == 25


def test_listing_orders_by_view_count_desc(db: SQLAlchemy, auth_client: tuple[FlaskClient, User]) -> None:
    """Cover listing orders by view count desc."""
    client, user = auth_client
    make_item(db, item_id=34, slug='tritanium', name='Tritanium')
    make_item(db, item_id=35, slug='pyerite', name='Pyerite')
    db.session.commit()

    client.get('/items/tritanium')          # 1 view
    client.get('/items/pyerite')            # 2 views
    client.get('/items/pyerite')

    resp = client.get('/items/last_viewed')
    assert resp.status_code == 200
    body = resp.data
    assert body.index(b'Pyerite') < body.index(b'Tritanium')
