from flask import Blueprint as FlaskBlueprint
from flask import redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import case, func, nullslast
from werkzeug.wrappers import Response

from evebs.core.config import PER_PAGE
from evebs.core.jobs import kinds
from evebs.core.models import ACTIVITY_LABELS, EveItem, IndustryJob
from evebs.web.daemon_view import request_sync
from evebs.web.utils import SimplePagination

bp = FlaskBlueprint('industry_jobs', __name__)


def _active_counts(user_id: int) -> dict[str | int, int]:
    """Count active jobs by display activity for the overview badges.

    Args:
        user_id: Character whose current work is displayed.

    Returns:
        Active counts by French activity label, or by ID for new activities.
    """
    active_counts = (
        IndustryJob.query.with_entities(IndustryJob.activity_id, func.count())
        .filter(IndustryJob.user_id == user_id,
                IndustryJob.status == 'active')
        .group_by(IndustryJob.activity_id)
        .all()
    )
    return {
        ACTIVITY_LABELS.get(activity_id, activity_id): count
        for activity_id, count in active_counts
    }


@bp.route('/industry_jobs')
@login_required
def show() -> str:
    """Render industry jobs and count the currently active jobs by activity."""
    page = request.args.get('page', 1, type=int)

    base_query = (
        IndustryJob.query
        .filter_by(user_id=current_user.id)
        .order_by(
            case(
                (IndustryJob.status == 'active', 0),
                (IndustryJob.status == 'paused', 1),
                else_=2,
            ),
            nullslast(case(
                (IndustryJob.status.in_(['active', 'paused']), IndustryJob.end_date),
                else_=None,
            ).asc()),
            nullslast(case(
                (IndustryJob.status.notin_(['active', 'paused']), IndustryJob.end_date),
                else_=None,
            ).desc()),
        )
    )

    total = base_query.count()
    jobs = base_query.limit(PER_PAGE).offset((page - 1) * PER_PAGE).all()
    pagination = SimplePagination(page, PER_PAGE, total) if total else None

    product_type_ids = {j.product_type_id for j in jobs if j.product_type_id}
    items_by_type_id = {
        item.id: item
        for item in EveItem.query.filter(EveItem.id.in_(product_type_ids)).all()
    } if product_type_ids else {}

    return render_template(
        'industry_jobs/show.html',
        jobs=jobs,
        pagination=pagination,
        active_counts_by_label=_active_counts(current_user.id),
        activity_labels=ACTIVITY_LABELS,
        items_by_type_id=items_by_type_id,
        user=current_user,
    )


@bp.route('/industry_jobs/refresh', methods=['POST'])
@login_required
def refresh() -> Response:
    """Ask the daemon to refresh the character's industry jobs from ESI."""
    request_sync(kinds.INDUSTRY_JOBS_SYNC)
    return redirect(url_for('industry_jobs.show'))
