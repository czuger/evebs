from flask import Blueprint as FlaskBlueprint
from flask import redirect, render_template, url_for
from flask_login import current_user
from werkzeug.wrappers import Response

bp = FlaskBlueprint('main', __name__)


@bp.route('/')
def index() -> str | Response:
    """Show the landing page or take a signed-in character to buy orders."""
    if current_user.is_authenticated:
        return redirect(url_for('buy_orders.show'))
    return render_template('index.html', title='Conseiller commercial pour EVE Online')
