from flask import Blueprint as FlaskBlueprint
from flask import redirect, render_template, request, url_for
from flask_login import current_user, login_required
from werkzeug.wrappers import Response

from evebs.core.db import db
from evebs.core.jobs import kinds
from evebs.core.models import UserSaleOrderDetail
from evebs.web.daemon_view import request_sync

bp = FlaskBlueprint('user_sales_orders', __name__)


@bp.route('/user_sales_orders')
@login_required
def show() -> str:
    """Compare the character's live sale orders with competing listings."""
    user = current_user
    margin_min = user.sales_orders_show_margin_min
    q = UserSaleOrderDetail.query.filter_by(user_id=user.id)
    if margin_min:
        q = q.filter(UserSaleOrderDetail.min_price_margin_pcent * 100 >= margin_min)
    orders = q.order_by(UserSaleOrderDetail.price_delta.desc()).all()
    return render_template('user_sales_orders/show.html',
                           title='Mes ordres de vente',
                           orders=orders,
                           user=user)


@bp.route('/user_sales_orders/sync', methods=['POST'])
@login_required
def sync() -> Response:
    """Ask the daemon to refresh the signed-in character's ESI orders."""
    request_sync(kinds.ORDERS_SYNC)
    return redirect(url_for('user_sales_orders.show'))


@bp.route('/user_sales_orders/update', methods=['POST'])
@login_required
def update() -> Response:
    """Update the character's reminder settings for the selected sale order."""
    user = current_user
    margin_min = request.form.get('sales_orders_show_margin_min', type=int)
    user.sales_orders_show_margin_min = margin_min
    db.session.commit()
    return redirect(url_for('user_sales_orders.show'))
