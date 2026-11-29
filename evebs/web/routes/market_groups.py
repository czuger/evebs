from flask import Blueprint as FlaskBlueprint
from flask import render_template

from evebs.core.models import MarketGroup

bp = FlaskBlueprint('market_groups', __name__)


@bp.route('/market_groups')
def index() -> str:
    """Show the top-level groups in the item catalog."""
    groups = MarketGroup.roots().all()
    return render_template('market_groups/index.html',
                           title='Groupes de marché',
                           groups=groups)
