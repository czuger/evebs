from flask import Blueprint as FlaskBlueprint
from flask import render_template, request
from flask_login import login_required
from sqlalchemy import or_

from evebs.core.config import PER_PAGE
from evebs.core.models import EveItem, JitaPriceSpread
from evebs.web.utils import SimplePagination

bp = FlaskBlueprint('price_spreads', __name__)


@bp.route('/price_spreads')
@login_required
def show() -> str:
    """Compare Jita reference prices with projected three-day prices."""
    page = request.args.get('page', 1, type=int)
    q = request.args.get('q', '', type=str).strip()

    query = JitaPriceSpread.query
    if q:
        pattern = f'%{q}%'
        query = query.join(EveItem, EveItem.id == JitaPriceSpread.id).filter(
            or_(JitaPriceSpread.item_name.ilike(pattern), EveItem.label_fr.ilike(pattern)),
        )

    total = query.count()
    rows = (query.order_by(JitaPriceSpread.spread_pcent.desc().nullslast(),
                           JitaPriceSpread.item_name)
            .limit(PER_PAGE)
            .offset((page - 1) * PER_PAGE)
            .all())

    pagination = SimplePagination(page, PER_PAGE, total) if total else None

    return render_template('price_spreads/show.html', rows=rows, pagination=pagination, q=q)
