from collections.abc import Sequence

from flask import Blueprint as FlaskBlueprint
from flask import redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.engine import Row
from werkzeug.wrappers import Response

from evebs.core.db import db
from evebs.core.jobs import kinds
from evebs.core.models import (
    EveItem,
    UniverseStation,
    UniverseStructure,
    UnknownStructure,
    UserAsset,
)
from evebs.web.daemon_view import latest_open, request_sync
from evebs.web.routes.asset_locations import user_asset_locations

bp = FlaskBlueprint('my_assets', __name__)


def _location_label(station: UniverseStation | None, structure: UniverseStructure | None, unknown: UnknownStructure | None) -> str:
    """Choose a display label for the first known asset location.

    Args:
        station: NPC station, if the asset resolves to one.
        structure: Known player structure, if available.
        unknown: Unresolved player structure, if applicable.

    Returns:
        The station or structure name, or a placeholder.
    """
    if station:
        return station.name or str(station.id)
    if structure:
        return structure.name
    if unknown:
        return unknown.name
    return '—'


def _build_groups(rows: Sequence[Row[tuple[UserAsset, EveItem, UniverseStation | None, UniverseStructure | None, UnknownStructure | None]]]) -> list[dict[str, str | list[dict[str, str | list[tuple[UserAsset, EveItem]] | None]]]]:
    """Transform flat query rows into location→container hierarchy for the template.

    Args:
        rows: Asset query rows ordered by location and container.

    Returns:
        Location and container groups for the assets template.
    """
    item_name_by_esi_id = {
        bpc.esi_item_id: item.display_name
        for bpc, item, *_ in rows
        if bpc.esi_item_id is not None
    }

    loc_order = []
    loc_seen = {}
    for bpc, item, station, structure, unknown in rows:
        loc = _location_label(station, structure, unknown)
        if loc not in loc_seen:
            loc_seen[loc] = {'label': loc, '_containers': {}}
            loc_order.append(loc)
        container_label = (
            item_name_by_esi_id.get(bpc.parent_esi_item_id)
            if bpc.parent_esi_item_id else None
        )
        containers = loc_seen[loc]['_containers']
        if container_label not in containers:
            containers[container_label] = []
        containers[container_label].append((bpc, item))

    result = []
    for loc in loc_order:
        containers = loc_seen[loc]['_containers']
        groups = []
        if None in containers:
            groups.append({'container': None, 'rows': containers[None]})
        for cname in sorted(k for k in containers if k is not None):
            groups.append({'container': cname, 'rows': containers[cname]})
        result.append({'label': loc, 'groups': groups})
    return result


@bp.route('/my_assets')
@login_required
def show() -> str:
    """Display the character's assets and location controls."""
    user = current_user
    location_id = request.args.get('location_id', type=int)

    query = (
        db.session.query(UserAsset, EveItem, UniverseStation, UniverseStructure, UnknownStructure)
        .join(EveItem, UserAsset.eve_item_id == EveItem.id)
        .outerjoin(UniverseStation, UserAsset.universe_station_id == UniverseStation.id)
        .outerjoin(UniverseStructure, UserAsset.universe_structure_id == UniverseStructure.id)
        .outerjoin(UnknownStructure, UserAsset.universe_structure_id == UnknownStructure.id)
        .filter(UserAsset.user_id == user.id)
    )
    if location_id:
        query = query.filter(
            (UserAsset.universe_station_id == location_id) |
            (UserAsset.universe_structure_id == location_id)
        )
    rows = query.order_by(
        UserAsset.universe_station_id.nulls_last(),
        UserAsset.universe_structure_id.nulls_last(),
        UserAsset.parent_esi_item_id.nulls_first(),
        EveItem.name,
    ).all()

    locations = _build_groups(rows)

    stations, known_structures, unknown_structures = user_asset_locations(user.id)

    return render_template('my_assets/show.html',
                           title='Mes biens',
                           locations=locations,
                           stations=stations,
                           known_structures=known_structures,
                           unknown_structures=unknown_structures,
                           selected_location_id=location_id,
                           sync_request=latest_open(kinds.ASSETS_SYNC),
                           user=user)


@bp.route('/my_assets/sync', methods=['POST'])
@login_required
def sync() -> Response:
    """Ask the daemon to sync the signed-in character's assets."""
    request_sync(kinds.ASSETS_SYNC)
    return redirect(url_for('my_assets.show'))


@bp.route('/my_assets/set_assets_station', methods=['POST'])
@login_required
def set_assets_station() -> Response:
    """Save the character's default station for checking stock."""
    station_id = request.form.get('station_id', type=int)
    current_user.selected_assets_station_id = station_id
    db.session.commit()
    return redirect(url_for('my_assets.show'))
