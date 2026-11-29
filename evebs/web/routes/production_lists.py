from flask import Blueprint as FlaskBlueprint
from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from werkzeug.wrappers import Response

from evebs.core.db import db
from evebs.core.models import ProductionList
from evebs.web.routes.run_counts import update_run_counts

bp = FlaskBlueprint('production_lists', __name__)


@bp.route('/production_lists/edit')
@login_required
def edit() -> str:
    """Show production quantities for the signed-in character."""
    user = current_user
    production_lists = ProductionList.query.filter_by(user_id=user.id).all()
    return render_template('production_lists/edit.html',
                           title='Liste de production',
                           production_lists=production_lists,
                           user=user)


@bp.route('/production_lists', methods=['POST'])
@login_required
def create() -> Response:
    """Queue a new production entry for a selected item and system."""
    user = current_user
    eve_item_id = request.form.get('eve_item_id', type=int)
    universe_system_id = request.form.get('universe_system_id', type=int)
    runs_count = request.form.get('runs_count', 1, type=int)

    existing = ProductionList.query.filter_by(
        user_id=user.id, eve_item_id=eve_item_id, universe_system_id=universe_system_id
    ).first()
    if not existing:
        pl = ProductionList(
            user_id=user.id,
            eve_item_id=eve_item_id,
            universe_system_id=universe_system_id,
            runs_count=runs_count,
        )
        db.session.add(pl)
        db.session.commit()
        flash('Ajouté à la liste de production.', 'success')
    else:
        flash('Déjà dans la liste de production.', 'info')
    return redirect(request.referrer or url_for('production_lists.edit'))


@bp.route('/production_lists/update', methods=['POST'])
@login_required
def update() -> Response:
    """Save the user's production run counts and report invalid entries."""
    invalid_count = update_run_counts(ProductionList, current_user.id, request.form)
    db.session.commit()
    if invalid_count:
        flash('Saisissez un nombre de cycles entier et valide.', 'error')
    return redirect(url_for('production_lists.edit'))


@bp.route('/production_lists/clear_all', methods=['POST'])
@login_required
def clear_all() -> Response:
    """Remove all production entries belonging to the current character."""
    ProductionList.query.filter_by(user_id=current_user.id).delete()
    db.session.commit()
    flash('La liste de production a été vidée.', 'success')
    return redirect(url_for('production_lists.edit'))


@bp.route('/remove_production_list_check', methods=['POST'])
@login_required
def remove_check() -> Response:
    """Remove the character's production entry for the selected item and system."""
    user = current_user
    universe_system_id = request.form.get('universe_system_id', type=int)
    eve_item_id = request.form.get('eve_item_id', type=int)
    ProductionList.query.filter_by(
        user_id=user.id, universe_system_id=universe_system_id, eve_item_id=eve_item_id
    ).delete()
    db.session.commit()
    flash('Retiré de la liste de production.', 'success')
    return redirect(url_for('production_lists.edit'))
