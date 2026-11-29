from types import SimpleNamespace

from flask import Blueprint as FlaskBlueprint
from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from werkzeug.wrappers import Response

from evebs.core.db import db
from evebs.core.models import Blueprint as BlueprintModel
from evebs.core.models import EveItem, ReactionList
from evebs.core.models.recipe_material import RecipeMaterial
from evebs.web.routes.run_counts import update_run_counts

bp = FlaskBlueprint('reaction_lists', __name__)

# Fuel blocks are treated as leaves (bought, not decomposed) in the reaction tree:
# Nitrogen / Hydrogen / Helium / Oxygen Fuel Block.
FUEL_BLOCK_IDS = {4051, 4246, 4247, 4312}


def _decompose(chain: dict[str, RecipeMaterial], parent_units: float, parent_prod_qtt: int, root_runs: int, rxn_ids: set[int], prodqtt: dict[int, int]) -> list[SimpleNamespace]:
    """Recursively turn a manufacturing_tree chain into display nodes.

    Sub-reaction `runs` match the parent reaction-list entry's run count (`root_runs`), so a
    checked sub-reaction is added with the same number of runs as its parent. `units` is the
    effective total quantity of each material needed (chain `quantity` is per one batch of the
    immediate parent, so it propagates as quantity * parent_units / parent_prod_qtt).

    Args:
        chain: Recipe tree keyed by material type ID.
        parent_units: Total units required from the parent reaction.
        parent_prod_qtt: Units produced by one run of the parent formula.
        root_runs: Number of runs selected for the top-level reaction.
        rxn_ids: Type IDs of products with a reaction formula.
        prodqtt: Output quantity per run keyed by product type ID.

    Returns:
        Recipe nodes for the reaction form.
    """
    nodes = []
    for mid_str, d in chain.items():
        mid = int(mid_str)
        units = d['quantity'] * parent_units / parent_prod_qtt if parent_prod_qtt else 0
        p = prodqtt.get(mid)
        is_rxn = mid in rxn_ids
        runs = root_runs if is_rxn else None
        children = (_decompose(d['chain'], units, p, root_runs, rxn_ids, prodqtt)
                    if (d.get('chain') and p and mid not in FUEL_BLOCK_IDS) else [])
        nodes.append(SimpleNamespace(item_id=mid, name=d['name'], qty=d['quantity'],
                                     units=units, is_reaction=is_rxn, runs=runs,
                                     children=children))
    return nodes


def _has_reaction(nodes: list[SimpleNamespace]) -> bool:
    """Detect sub-reactions that the user can add to the list.

    Args:
        nodes: Recipe nodes at one level of the tree.

    Returns:
        Whether a node or any of its descendants is a reaction.
    """
    return any(n.is_reaction or _has_reaction(n.children) for n in nodes)


@bp.route('/reaction_lists/edit')
@login_required
def edit() -> str:
    """Display the character's reactions and their ingredient trees."""
    user = current_user
    reaction_lists = (ReactionList.query.filter_by(user_id=user.id)
                      .join(EveItem, EveItem.id == ReactionList.eve_item_id)
                      .order_by(EveItem.name).all())

    rxn_ids = {bp_id for (bp_id,) in db.session.query(BlueprintModel.produced_type_id)
               .filter(BlueprintModel.activity_type == 'reaction').all()}
    prodqtt = {pid: qtt for pid, qtt in
               db.session.query(BlueprintModel.produced_type_id, BlueprintModel.prod_qtt).all()}

    entries = []
    for rl in reaction_lists:
        bp_obj = rl.eve_item.blueprint if rl.eve_item else None
        tree = []
        if bp_obj and bp_obj.manufacturing_tree:
            root_runs = rl.runs_count or 1
            root_units = bp_obj.prod_qtt * root_runs
            tree = _decompose(bp_obj.manufacturing_tree, root_units, bp_obj.prod_qtt,
                              root_runs, rxn_ids, prodqtt)
        entries.append(SimpleNamespace(rl=rl, tree=tree, has_reactions=_has_reaction(tree)))

    return render_template('reaction_lists/edit.html',
                           title='Liste de réactions',
                           reaction_lists=reaction_lists,
                           entries=entries,
                           user=user)


@bp.route('/reaction_lists', methods=['POST'])
@login_required
def create() -> Response:
    """Queue a reaction if the character has no entry for that item."""
    user = current_user
    eve_item_id = request.form.get('eve_item_id', type=int)
    runs_count = request.form.get('runs_count', 10, type=int)

    existing = ReactionList.query.filter_by(user_id=user.id, eve_item_id=eve_item_id).first()
    if not existing:
        db.session.add(ReactionList(user_id=user.id, eve_item_id=eve_item_id, runs_count=runs_count))
        db.session.commit()
        flash('Ajouté à la liste de réactions.', 'success')
    else:
        flash('Déjà dans la liste de réactions.', 'info')
    return redirect(request.referrer or url_for('reaction_lists.edit'))


@bp.route('/reaction_lists/add_subreactions', methods=['POST'])
@login_required
def add_subreactions() -> Response:
    """Queue the selected intermediate reactions with their submitted run counts."""
    user = current_user
    added = 0
    for item_id in request.form.getlist('sub_item', type=int):
        runs = request.form.get(f'sub_runs_{item_id}', 1, type=int)
        existing = ReactionList.query.filter_by(user_id=user.id, eve_item_id=item_id).first()
        if not existing:
            db.session.add(ReactionList(user_id=user.id, eve_item_id=item_id,
                                        runs_count=max(runs, 1)))
            added += 1
    db.session.commit()
    flash(f'Réactions intermédiaires ajoutées : {added}.'
          if added else 'Aucune nouvelle réaction intermédiaire ajoutée.',
          'success' if added else 'info')
    return redirect(url_for('reaction_lists.edit'))


@bp.route('/reaction_lists/update', methods=['POST'])
@login_required
def update() -> Response:
    """Save the user's reaction run counts and report invalid entries."""
    invalid_count = update_run_counts(ReactionList, current_user.id, request.form)
    db.session.commit()
    if invalid_count:
        flash('Saisissez un nombre de cycles entier et valide.', 'error')
    return redirect(url_for('reaction_lists.edit'))


@bp.route('/reaction_lists/clear_all', methods=['POST'])
@login_required
def clear_all() -> Response:
    """Remove all reaction entries belonging to the current character."""
    ReactionList.query.filter_by(user_id=current_user.id).delete()
    db.session.commit()
    flash('La liste de réactions a été vidée.', 'success')
    return redirect(url_for('reaction_lists.edit'))


@bp.route('/remove_reaction_list_check', methods=['POST'])
@login_required
def remove_check() -> Response:
    """Remove the character's reaction entry for the selected item."""
    user = current_user
    eve_item_id = request.form.get('eve_item_id', type=int)
    ReactionList.query.filter_by(user_id=user.id, eve_item_id=eve_item_id).delete()
    db.session.commit()
    flash('Retiré de la liste de réactions.', 'success')
    return redirect(url_for('reaction_lists.edit'))
