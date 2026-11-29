"""Validation shared by the production and reaction list forms."""

from werkzeug.datastructures import ImmutableMultiDict

from evebs.core.db import db
from evebs.core.models import ProductionList, ReactionList

_MAX_DB_INTEGER = 2_147_483_647
_RUN_FIELD_PREFIX = 'runs_count_'


def update_run_counts(
    model: type[ProductionList] | type[ReactionList],
    user_id: int,
    form: ImmutableMultiDict[str, str],
) -> bool:
    """Apply valid quantities to the current character's list entries.

    Args:
        model: List entry type serviced by this form.
        user_id: Character allowed to modify the entries.
        form: Posted run counts keyed by list entry.

    Returns:
        Whether any owned entry had an invalid quantity.
    """
    invalid_count = False
    for key in form:
        if not key.startswith(_RUN_FIELD_PREFIX):
            continue
        try:
            entry_id = int(key.removeprefix(_RUN_FIELD_PREFIX))
        except ValueError:
            continue
        if not 0 < entry_id <= _MAX_DB_INTEGER:
            continue
        entry = db.session.get(model, entry_id)
        if entry is None or entry.user_id != user_id:
            continue
        count = form.get(key, type=int)
        if count is None or not 0 <= count <= _MAX_DB_INTEGER:
            invalid_count = True
        else:
            entry.runs_count = count
    return invalid_count
