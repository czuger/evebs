from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

from flask import Blueprint as FlaskBlueprint
from flask import abort, render_template, request
from flask_login import current_user, login_required
from sqlalchemy import func, or_

from evebs.core.config import PER_PAGE
from evebs.core.db import db
from evebs.core.models import (
    EveItem,
    JitaMinPrice,
    LastViewedItem,
    MarketHistory,
    PublicTradeOrder,
    UniverseSystem,
    UserAsset,
)
from evebs.core.models.tables.associations import user_blueprints
from evebs.core.models.tables.blueprint import Blueprint as BlueprintModel
from evebs.web.utils import SimplePagination

bp = FlaskBlueprint('items', __name__)

FORGE_REGION_ID = 10000002
JITA_SYSTEM_ID = 30000142
MAX_RECIPROCAL = 40


def _bp_display_name(bp_obj: BlueprintModel | None) -> str:
    """Format the blueprint name used when its market item is unavailable.

    Args:
        bp_obj: Blueprint that supplies the fallback name.

    Returns:
        A blueprint label for the item detail page.
    """
    name = (bp_obj.name if bp_obj else '') or ''
    if not name or name.casefold() == 'blueprint':
        return 'Plan de construction'
    name = name.removesuffix(' Blueprint')
    return f'Plan de construction — {name}'

_DEFAULT_MFG_TAXES = {'system_cost_index': 5.0, 'scc_tax': 4.0, 'standard_tax': 1.0}
_DEFAULT_RXN_TAXES = {'system_cost_index': 5.0, 'scc_tax': 4.0, 'reaction_tax': 1.0}


def _recipe_materials(blueprint: BlueprintModel) -> list[SimpleNamespace]:
    """Resolve the recipe’s immediate inputs to catalog items and Jita prices.

    Args:
        blueprint: Recipe with a manufacturing tree.

    Returns:
        Material rows for the cost breakdown.
    """
    chain    = blueprint.manufacturing_tree
    mat_ids  = [int(k) for k in chain]
    item_map = {ei.id: ei for ei in EveItem.query.filter(EveItem.id.in_(mat_ids)).all()}
    jma_map  = {jma.id: jma.min_sell_price
                for jma in JitaMinPrice.query.filter(JitaMinPrice.id.in_(mat_ids)).all()}

    materials = []
    for mat_id_str, mat_data in chain.items():
        mat_item = item_map.get(int(mat_id_str))
        if mat_item:
            materials.append(SimpleNamespace(
                required_qtt=mat_data['quantity'],
                eve_item=mat_item,
                jita_price=jma_map.get(int(mat_id_str)),
            ))

    return materials


def _tax_rates(activity_type: str) -> tuple[float, float, float, str]:
    """Resolve the current character’s effective industry taxes.

    Args:
        activity_type: Blueprint activity used to choose the tax settings.

    Returns:
        System index, SCC fee, activity tax, and its display label.
    """
    if activity_type == 'reaction':
        defaults, tax_key, label = _DEFAULT_RXN_TAXES, 'reaction_tax', 'Taxe de réaction'
    else:
        defaults, tax_key, label = _DEFAULT_MFG_TAXES, 'standard_tax', 'Taxe standard'
    settings = current_user.industry_modifications if current_user.is_authenticated else None
    rates = (settings or {}).get(activity_type if activity_type == 'reaction' else 'manufacturing', defaults)
    return rates.get('system_cost_index', 5.0), rates.get('scc_tax', 4.0), rates.get(tax_key, 1.0), label


def _manufacturing_context(item: EveItem) -> SimpleNamespace | None:
    """Calculate per-unit material and tax costs for the item's recipe.

    Args:
        item: Product whose blueprint supplies the recipe.

    Returns:
        The template cost context, if the item has a recipe.
    """
    bp_obj = item.blueprint
    if not bp_obj or not bp_obj.manufacturing_tree:
        return None

    materials = _recipe_materials(bp_obj)
    prod_qtt       = bp_obj.prod_qtt or 1
    batch_mat_cost = sum((m.jita_price or 0) * m.required_qtt for m in materials)
    unit_mat_cost  = batch_mat_cost / prod_qtt

    sci, scc, act_tax, act_tax_label = _tax_rates(bp_obj.activity_type)

    unit_sci_cost  = unit_mat_cost * sci / 100
    unit_scc_cost  = unit_mat_cost * scc / 100
    unit_act_cost  = unit_mat_cost * act_tax / 100
    unit_tax_total = unit_sci_cost + unit_scc_cost + unit_act_cost
    unit_total     = unit_mat_cost + unit_tax_total

    return SimpleNamespace(
        activity_type=bp_obj.activity_type,
        prod_qtt=prod_qtt,
        nb_runs=bp_obj.nb_runs,
        materials=materials,
        batch_mat_cost=batch_mat_cost,
        unit_mat_cost=unit_mat_cost,
        sci=sci,           unit_sci_cost=unit_sci_cost,
        scc=scc,           unit_scc_cost=unit_scc_cost,
        act_tax=act_tax,   unit_act_cost=unit_act_cost,
        act_tax_label=act_tax_label,
        unit_tax_total=unit_tax_total,
        unit_total=unit_total,
    )


def _record_view(item: EveItem) -> None:
    """Record a visit for ranking the user's most-viewed items.

    Args:
        item: Item displayed by the request.
    """
    row = LastViewedItem.query.filter_by(user_id=current_user.id, eve_item_id=item.id).first()
    if row:
        row.view_count += 1
        row.viewed_at = datetime.now(UTC)
    else:
        db.session.add(LastViewedItem(user_id=current_user.id, eve_item_id=item.id))
    db.session.commit()


@bp.route('/items/search')
@login_required
def search() -> str:
    """Search the item catalog and render one page of matches."""
    q = request.args.get('q', '', type=str).strip()
    page = request.args.get('page', 1, type=int)
    items, pagination = [], None
    if q:
        pattern = f"%{q.lower().replace(' ', '%')}%"
        query = EveItem.query.filter(or_(EveItem.name.ilike(pattern), EveItem.label_fr.ilike(pattern)))
        query = query.order_by(func.coalesce(EveItem.label_fr, EveItem.name))
        total = query.count()
        items = query.limit(PER_PAGE).offset((page - 1) * PER_PAGE).all()
        pagination = SimplePagination(page, PER_PAGE, total) if total else None
    return render_template('items/search.html', items=items, q=q, pagination=pagination)


@bp.route('/items/last_viewed')
@login_required
def last_viewed() -> str:
    """List the character’s most-viewed items, breaking ties by recency."""
    page = request.args.get('page', 1, type=int)
    query = (LastViewedItem.query.filter_by(user_id=current_user.id)
             .order_by(LastViewedItem.view_count.desc(), LastViewedItem.viewed_at.desc()))
    total = query.count()
    rows = query.limit(PER_PAGE).offset((page - 1) * PER_PAGE).all()
    pagination = SimplePagination(page, PER_PAGE, total) if total else None
    return render_template('items/last_viewed.html', rows=rows, pagination=pagination)


def _market_prices(item: EveItem) -> dict[str, float | None]:
    """Read the Jita reference ask and the best live orders.

    Args:
        item: Catalog item to price.

    Returns:
        Price fields for the item detail template.
    """
    jma_item  = JitaMinPrice.query.get(item.id)

    jita_min_sell = jma_item.min_sell_price if jma_item else None
    jita_max_buy  = (PublicTradeOrder.query
                     .filter_by(eve_item_id=item.id, is_buy_order=True, universe_system_id=JITA_SYSTEM_ID)
                     .with_entities(func.max(PublicTradeOrder.price)).scalar())
    universe_min_sell = (PublicTradeOrder.query
                         .filter_by(eve_item_id=item.id, is_buy_order=False)
                         .with_entities(func.min(PublicTradeOrder.price)).scalar())
    universe_max_buy  = (PublicTradeOrder.query
                         .filter_by(eve_item_id=item.id, is_buy_order=True)
                         .with_entities(func.max(PublicTradeOrder.price)).scalar())

    return {
        'jita_min_sell': jita_min_sell,
        'jita_max_buy': jita_max_buy,
        'universe_min_sell': universe_min_sell,
        'universe_max_buy': universe_max_buy,
    }


def _blueprint_origin(item: EveItem) -> tuple[EveItem | None, str | None, SimpleNamespace | None]:
    """Look up the recipe for a product or the invention source for a blueprint.

    Args:
        item: Product or blueprint market item.

    Returns:
        The producing market item, its label, and the invention source context.
    """
    bp_item = bp_name = None
    invented = None
    if item.blueprint:
        bp_item = EveItem.query.get(item.blueprint.id)
        bp_name = bp_item.display_name if bp_item else _bp_display_name(item.blueprint)
    else:
        this_bp = BlueprintModel.query.get(item.id)
        if this_bp and this_bp.is_invented_from_id:
            src_item = EveItem.query.get(this_bp.is_invented_from_id)
            src_name = (src_item.display_name if src_item
                        else _bp_display_name(BlueprintModel.query.get(this_bp.is_invented_from_id)))
            invented = SimpleNamespace(
                id=this_bp.is_invented_from_id,
                name=src_name,
                slug=src_item.slug if src_item else None,
            )

    return bp_item, bp_name, invented


def _products_using(item: EveItem) -> list[SimpleNamespace]:
    """Find products that consume the item as a direct material.

    Args:
        item: Material matched against the top level of each recipe tree.

    Returns:
        Linked products in name order.
    """
    prod_bps = (BlueprintModel.query
                .filter(BlueprintModel.manufacturing_tree[str(item.id)].isnot(None))
                .all())
    prod_ids   = [b.produced_type_id for b in prod_bps]
    prod_items = {ei.id: ei for ei in EveItem.query.filter(EveItem.id.in_(prod_ids)).all()}
    produces = sorted(
        (SimpleNamespace(id=ei.id, name=ei.display_name, slug=ei.slug)
         for pid in prod_ids if (ei := prod_items.get(pid))),
        key=lambda p: p.name,
    )
    return produces


def _inventions_from(item: EveItem) -> list[SimpleNamespace]:
    """Find the blueprints invented from the displayed item.

    Args:
        item: Source blueprint as a market item.

    Returns:
        Invention products in name order.
    """
    inv_bps  = BlueprintModel.query.filter_by(is_invented_from_id=item.id).all()
    inv_items = {ei.id: ei
                 for ei in EveItem.query.filter(EveItem.id.in_([b.id for b in inv_bps])).all()}
    return sorted(
        (SimpleNamespace(
            id=b.id,
            name=(ei.display_name if (ei := inv_items.get(b.id)) else _bp_display_name(b)),
            slug=(ei.slug if (ei := inv_items.get(b.id)) else None),
         ) for b in inv_bps),
        key=lambda v: v.name,
    )


def _ownership(item: EveItem, user_id: int | None) -> dict[str, bool]:
    """Find which ownership badges apply to this item.

    Args:
        item: Item and its related blueprints to check.
        user_id: Current character, if signed in.

    Returns:
        Ownership flags for the detail template.
    """
    has_asset = has_blueprint = has_inv_blueprint = False
    if user_id is not None:
        has_asset = db.session.query(UserAsset.id).filter_by(
            user_id=user_id, eve_item_id=item.id).first() is not None
        if item.blueprint_id:
            has_blueprint = db.session.query(user_blueprints.c.id).filter_by(
                user_id=user_id, blueprint_id=item.blueprint_id).first() is not None
        if item.blueprint and item.blueprint.is_invented_from_id:
            has_inv_blueprint = db.session.query(user_blueprints.c.id).filter_by(
                user_id=user_id,
                blueprint_id=item.blueprint.is_invented_from_id).first() is not None

    return {
        'has_asset': has_asset,
        'has_blueprint': has_blueprint,
        'has_inv_blueprint': has_inv_blueprint,
    }


def _market_history(item: EveItem) -> list[dict[str, str | float | int | None]]:
    """Load a year of Forge prices and volume for the item chart.

    Args:
        item: Catalog item whose market history is displayed.

    Returns:
        Daily observations ready for JSON serialization.
    """
    cutoff = date.today() - timedelta(days=365)
    hist_rows = (MarketHistory.query
                 .filter(MarketHistory.region_id == FORGE_REGION_ID,
                         MarketHistory.type_id == item.id,
                         MarketHistory.date >= cutoff)
                 .order_by(MarketHistory.date).all())
    return [{'date': h.date.isoformat(), 'average': h.average, 'volume': h.volume}
               for h in hist_rows]

@bp.route('/items/<slug>')
def show(slug: str) -> str:
    """Render the item's market, industry, and ownership details.

    Args:
        slug: Item slug or numeric type ID from the URL.

    Raises:
        NotFound: The item does not exist.
    """
    item = EveItem.find_by_slug(slug)
    if item is None:
        abort(404)
    user_id = current_user.id if current_user.is_authenticated else None
    if user_id is not None:
        _record_view(item)

    jita = UniverseSystem.query.filter_by(id=JITA_SYSTEM_ID, trade_hub=True).first()
    mfg = _manufacturing_context(item)
    prices = _market_prices(item)
    bp_item, bp_name, invented = _blueprint_origin(item)
    products = _products_using(item)
    produces_more = max(0, len(products) - MAX_RECIPROCAL)
    produces = products[:MAX_RECIPROCAL]
    invents = _inventions_from(item)
    ownership = _ownership(item, user_id)
    history = _market_history(item)
    return render_template('items/show.html',
                           item=item,
                           jita=jita,
                           mfg=mfg,
                           bp_item=bp_item,
                           bp_name=bp_name,
                           invented=invented,
                           produces=produces,
                           produces_more=produces_more,
                           invents=invents,
                           history=history,
                           title=item.display_name,
                           **prices, **ownership)
