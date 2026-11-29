from flask import Blueprint as FlaskBlueprint
from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from werkzeug.wrappers import Response

from evebs.core.db import db
from evebs.core.models import InventionList

bp = FlaskBlueprint('invention_lists', __name__)


@bp.route('/invention_lists/edit')
@login_required
def edit() -> str:
    """Show the character's pending invention jobs."""
    user = current_user
    invention_lists = InventionList.query.filter_by(user_id=user.id).all()
    return render_template('invention_lists/edit.html',
                           title='Liste d’invention',
                           invention_lists=invention_lists,
                           user=user)


@bp.route('/invention_lists', methods=['POST'])
@login_required
def create() -> Response:
    """Queue an invention job when there is no matching entry."""
    user = current_user
    eve_item_id = request.form.get('eve_item_id', type=int)
    universe_system_id = request.form.get('universe_system_id', type=int)
    runs_count = request.form.get('runs_count', 1, type=int)

    existing = InventionList.query.filter_by(
        user_id=user.id, eve_item_id=eve_item_id, universe_system_id=universe_system_id
    ).first()
    if not existing:
        il = InventionList(
            user_id=user.id,
            eve_item_id=eve_item_id,
            universe_system_id=universe_system_id,
            runs_count=runs_count,
        )
        db.session.add(il)
        db.session.commit()
        flash('Ajouté à la liste d’invention.', 'success')
    else:
        flash('Déjà dans la liste d’invention.', 'info')
    return redirect(request.referrer or url_for('invention_lists.edit'))


@bp.route('/invention_lists/clear_all', methods=['POST'])
@login_required
def clear_all() -> Response:
    """Remove all invention entries belonging to the current character."""
    InventionList.query.filter_by(user_id=current_user.id).delete()
    db.session.commit()
    flash('La liste d’invention a été vidée.', 'success')
    return redirect(url_for('invention_lists.edit'))


@bp.route('/remove_invention_list_check', methods=['POST'])
@login_required
def remove_check() -> tuple[str, int]:
    """Remove the selected invention entry without a page reload."""
    user = current_user
    universe_system_id = request.form.get('universe_system_id', type=int)
    eve_item_id = request.form.get('eve_item_id', type=int)
    InventionList.query.filter_by(
        user_id=user.id, universe_system_id=universe_system_id, eve_item_id=eve_item_id
    ).delete()
    db.session.commit()
    return ('', 204)
