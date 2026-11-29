from flask import Blueprint as FlaskBlueprint
from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from werkzeug.datastructures import ImmutableMultiDict
from werkzeug.wrappers import Response

from evebs.core.db import db
from evebs.core.models import Blueprint as BlueprintModel
from evebs.core.models import BlueprintModification, EveItem

bp = FlaskBlueprint('blueprint_modifications', __name__)


def _reduction_pct(form: ImmutableMultiDict[str, str]) -> float:
    """Parse the material reduction percent from the form, clamped to [0, 100].

    Missing/non-numeric input defaults to 0 (no reduction).

    Args:
        form: Fields submitted by the settings form.

    Returns:
        The material reduction in percent between zero and 100.
    """
    try:
        value = float(form.get('reduction_pct') or 0)
    except (ValueError, TypeError):
        return 0.0
    return min(max(value, 0.0), 100.0)


def _load_blueprint(blueprint_id: int) -> tuple[BlueprintModel, EveItem | None]:
    """Find the blueprint and its manufactured item.

    Args:
        blueprint_id: Blueprint type ID from the route.

    Returns:
        The blueprint and its product if the catalog has that item.
    """
    blueprint = db.session.get(BlueprintModel, blueprint_id)
    if blueprint is None:
        abort(404)
    product = EveItem.query.get(blueprint.produced_type_id)
    return blueprint, product


@bp.route('/blueprint_modifications/<int:blueprint_id>')
@login_required
def edit(blueprint_id: int) -> str:
    """Show the character's material reduction settings for the blueprint.

    Args:
        blueprint_id: Blueprint type ID from the route.
    """
    blueprint, product = _load_blueprint(blueprint_id)
    mod = BlueprintModification.query.filter_by(
        user_id=current_user.id, blueprint_id=blueprint_id).first()
    reduction_pct = round((1 - mod.percent_modification_value) * 100, 2) if mod else 0
    return render_template('blueprint_modifications/edit.html',
                           title=f'Ajustements des matériaux pour {product.display_name if product else blueprint_id}',
                           blueprint=blueprint,
                           product=product,
                           reduction_pct=reduction_pct)


@bp.route('/blueprint_modifications/<int:blueprint_id>', methods=['POST'])
@login_required
def update(blueprint_id: int) -> Response:
    """Store the character's blueprint material reduction and return to the form.

    Args:
        blueprint_id: Blueprint type ID from the route.
    """
    _load_blueprint(blueprint_id)
    multiplier = 1 - _reduction_pct(request.form) / 100.0

    mod = BlueprintModification.query.filter_by(
        user_id=current_user.id, blueprint_id=blueprint_id).first()
    if mod is None:
        mod = BlueprintModification(user_id=current_user.id, blueprint_id=blueprint_id)
        db.session.add(mod)
    mod.percent_modification_value = multiplier
    mod.touched = True
    db.session.commit()

    flash('Les ajustements des matériaux ont été enregistrés.')
    return redirect(url_for('blueprint_modifications.edit', blueprint_id=blueprint_id))
