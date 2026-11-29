import json

from flask import Blueprint as FlaskBlueprint
from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from werkzeug.wrappers import Response

from evebs.core.db import db
from evebs.core.models import EveItem, EveItemsSavedList

bp = FlaskBlueprint('eve_items_saved_lists', __name__)


@bp.route('/eve_items_saved_lists')
@login_required
def index() -> str:
    """Show the currently signed-in character's saved item selections."""
    lists = EveItemsSavedList.query.filter_by(user_id=current_user.id).all()
    return render_template('eve_items_saved_lists/index.html',
                           title='Mes listes enregistrées',
                           saved_lists=lists)


@bp.route('/eve_items_saved_lists/new')
@login_required
def new() -> str:
    """Display the form that names the current selection."""
    return render_template('eve_items_saved_lists/new.html', title='Enregistrer la liste actuelle')


@bp.route('/eve_items_saved_lists', methods=['POST'])
@login_required
def create() -> Response:
    """Store a named snapshot of the current selection."""
    user = current_user
    description = request.form.get('description', '').strip()
    if not description:
        flash('Saisissez une description.')
        return redirect(url_for('eve_items_saved_lists.new'))
    saved = EveItemsSavedList(
        user_id=user.id,
        description=description,
        saved_ids=json.dumps(user.eve_item_ids),
    )
    db.session.add(saved)
    db.session.commit()
    return redirect(url_for('eve_items_saved_lists.index'))


@bp.route('/eve_items_saved_lists/<int:list_id>/load')
@login_required
def load(list_id: int) -> Response:
    """Replace the current item selection with an owned saved list.

    Args:
        list_id: Saved list ID from the route.
    """
    user = current_user
    saved = EveItemsSavedList.query.filter_by(id=list_id, user_id=user.id).first_or_404()
    ids = saved.get_ids()
    items = EveItem.query.filter(EveItem.id.in_(ids)).all()
    user.eve_items.clear()
    for item in items:
        user.eve_items.append(item)
    db.session.commit()
    flash(f'La liste « {saved.description} » a été chargée.')
    return redirect(url_for('list_items.show'))


@bp.route('/eve_items_saved_lists/clear')
@login_required
def clear() -> Response:
    """Deselect every item without changing the stored lists."""
    current_user.eve_items.clear()
    db.session.commit()
    return redirect(url_for('list_items.show'))


@bp.route('/eve_items_saved_lists/<int:list_id>/delete', methods=['POST'])
@login_required
def delete(list_id: int) -> Response:
    """Delete a saved list owned by the signed-in character.

    Args:
        list_id: Saved list ID from the route.
    """
    saved = EveItemsSavedList.query.filter_by(id=list_id, user_id=current_user.id).first_or_404()
    db.session.delete(saved)
    db.session.commit()
    return redirect(url_for('eve_items_saved_lists.index'))
