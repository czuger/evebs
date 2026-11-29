from flask import Blueprint as FlaskBlueprint
from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from werkzeug.wrappers import Response

from evebs.core.db import db
from evebs.core.models import CopyList

bp = FlaskBlueprint('copy_lists', __name__)


@bp.route('/copy_lists/edit')
@login_required
def edit() -> str:
    """Show the character's pending blueprint copies."""
    user = current_user
    copy_lists = CopyList.query.filter_by(user_id=user.id).all()
    return render_template('copy_lists/edit.html',
                           title='Liste de copie',
                           copy_lists=copy_lists,
                           user=user)


@bp.route('/copy_lists', methods=['POST'])
@login_required
def create() -> Response:
    """Queue an original blueprint for copying if it is absent from the list."""
    user = current_user
    eve_item_id = request.form.get('eve_item_id', type=int)
    universe_system_id = request.form.get('universe_system_id', type=int)
    runs_count = request.form.get('runs_count', 1, type=int)

    existing = CopyList.query.filter_by(
        user_id=user.id, eve_item_id=eve_item_id, universe_system_id=universe_system_id
    ).first()
    if not existing:
        cl = CopyList(
            user_id=user.id,
            eve_item_id=eve_item_id,
            universe_system_id=universe_system_id,
            runs_count=runs_count,
        )
        db.session.add(cl)
        db.session.commit()
        flash('Ajouté à la liste de copie.', 'success')
    else:
        flash('Déjà dans la liste de copie.', 'info')
    return redirect(request.referrer or url_for('copy_lists.edit'))


@bp.route('/copy_lists/clear_all', methods=['POST'])
@login_required
def clear_all() -> Response:
    """Remove all copy entries belonging to the current character."""
    CopyList.query.filter_by(user_id=current_user.id).delete()
    db.session.commit()
    flash('La liste de copie a été vidée.', 'success')
    return redirect(url_for('copy_lists.edit'))


@bp.route('/remove_copy_list_check', methods=['POST'])
@login_required
def remove_check() -> tuple[str, int]:
    """Remove the owned copy entry selected by the character."""
    user = current_user
    universe_system_id = request.form.get('universe_system_id', type=int)
    eve_item_id = request.form.get('eve_item_id', type=int)
    CopyList.query.filter_by(
        user_id=user.id, universe_system_id=universe_system_id, eve_item_id=eve_item_id
    ).delete()
    db.session.commit()
    return ('', 204)
