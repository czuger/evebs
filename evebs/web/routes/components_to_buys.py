import math
from types import SimpleNamespace
from typing import Literal

from flask import Blueprint as FlaskBlueprint
from flask import render_template, request
from flask_login import current_user, login_required
from sqlalchemy import func

from evebs.core.db import db
from evebs.core.models import (
    BlueprintModification,
    EveItem,
    JitaMinPrice,
    ProductionList,
    ReactionList,
    User,
    UserAsset,
)
from evebs.web.routes.asset_locations import user_asset_locations

bp = FlaskBlueprint('components_to_buys', __name__)

# Tech II blueprints (invented from a T1) consume 2% fewer materials.
TECH2_MATERIAL_FACTOR = 0.98


def _material_quantities(
    user: User, kind: Literal['production', 'reaction'],
) -> dict[int, int]:
    """Add up material requirements after character and blueprint reductions.

    Args:
        user: Character whose active runs and material modifiers apply.
        kind: Production or reaction list to calculate.

    Returns:
        Required units by material type ID.
    """
    material_qtys: dict[int, int] = {}
    if kind == 'production':
        entries = ProductionList.query.filter_by(user_id=user.id).filter(ProductionList.runs_count > 0).all()
        modifiers = {
            mod.blueprint_id: mod.percent_modification_value
            for mod in BlueprintModification.query.filter_by(user_id=user.id).all()
        }
        reaction_factor = 1.0
    else:
        entries = ReactionList.query.filter_by(user_id=user.id).filter(ReactionList.runs_count > 0).all()
        modifiers = {}
        reaction_factor = 1.0 + (user.reaction_modifications or {}).get('material_consumption', 0) / 100.0

    for entry in entries:
        item = entry.eve_item
        if not item or not item.blueprint_id or not item.blueprint:
            continue
        blueprint = item.blueprint
        factor = modifiers.get(item.blueprint_id, reaction_factor)
        if kind == 'production' and blueprint.is_invented_from_id is not None:
            factor *= TECH2_MATERIAL_FACTOR
        for material_id, material in (blueprint.manufacturing_tree or {}).items():
            type_id = int(material_id)
            quantity = math.ceil(material['quantity'] * entry.runs_count * factor)
            material_qtys[type_id] = material_qtys.get(type_id, 0) + quantity
    return material_qtys


def _compute_components(
    user: User, kind: Literal['production', 'reaction'],
) -> list[SimpleNamespace]:
    """Price the direct materials needed for all active runs of one activity.

    Args:
        user: Character whose queues determine the required materials.
        kind: Production or reaction list to calculate.

    Returns:
        Purchase rows sorted by their canonical catalog name.
    """
    material_qtys = _material_quantities(user, kind)
    if not material_qtys:
        return []

    mat_ids = list(material_qtys)
    item_map = {ei.id: ei for ei in EveItem.query.filter(EveItem.id.in_(mat_ids)).all()}
    jma_map = {jma.id: jma.min_sell_price
               for jma in JitaMinPrice.query.filter(JitaMinPrice.id.in_(mat_ids)).all()}

    results = []
    for mat_id, qty_needed in material_qtys.items():
        mat_item = item_map.get(mat_id)
        if not mat_item:
            continue
        results.append(SimpleNamespace(
            eve_item_id=mat_id,
            eve_item_name=mat_item.name,
            display_name=mat_item.display_name,
            qtt_to_buy=qty_needed,
            total_cost=qty_needed * (jma_map.get(mat_id) or 0),
            required_volume=qty_needed * (mat_item.volume or 0),
            base_item=mat_item.base_item,
        ))

    return sorted(results, key=lambda r: r.eve_item_name)


def _render(kind: Literal["production", "reaction"], title: str, default_station_id: int | None) -> str:
    """Render the component list with optional deductions for stock already on hand.

    Args:
        kind: Activity used to select the recipes.
        title: Localized page title.
        default_station_id: Stored default location for this activity.
    """
    user = current_user
    # A fresh visit (no station_id in the query) defaults to the user's saved station for
    # this activity; selecting an option or Clear submits station_id explicitly and overrides.
    if 'station_id' in request.args:
        station_id = request.args.get('station_id', type=int)
    else:
        station_id = default_station_id

    components = _compute_components(user, kind)

    stations, known_structures, unknown_structures = user_asset_locations(user.id)

    asset_qty = {}
    if station_id:
        rows = (
            db.session.query(UserAsset.eve_item_id, func.sum(UserAsset.quantity))
            .filter(
                UserAsset.user_id == user.id,
                db.or_(
                    UserAsset.universe_station_id == station_id,
                    UserAsset.universe_structure_id == station_id,
                ),
            )
            .group_by(UserAsset.eve_item_id)
            .all()
        )
        asset_qty = {row[0]: int(row[1]) for row in rows}

    return render_template('components_to_buys/show.html',
                           title=title,
                           components=components,
                           stations=stations,
                           known_structures=known_structures,
                           unknown_structures=unknown_structures,
                           selected_station_id=station_id,
                           asset_qty=asset_qty,
                           user=user)


@bp.route('/components_to_buys_for_production')
@login_required
def for_production() -> str:
    """Show purchases for production, defaulting to the selected industry station."""
    default = (current_user.industry_modifications or {}).get('current_industry_station')
    return _render('production', 'Composants à acheter — production', default)


@bp.route('/components_to_buys_for_reaction')
@login_required
def for_reaction() -> str:
    """Show purchases for reactions, defaulting to the selected reaction station."""
    default = (current_user.reaction_modifications or {}).get('current_reaction_station')
    return _render('reaction', 'Composants à acheter — réactions', default)
