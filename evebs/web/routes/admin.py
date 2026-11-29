from flask import Blueprint as FlaskBlueprint
from flask import abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from redis.exceptions import RedisError
from werkzeug.wrappers import Response

from evebs.core.jobs import kinds
from evebs.core.models import LastUpdate, UserActivityLog
from evebs.web import daemon_view

SCHEDULE_KEYS = (*kinds.SCHEDULED_KINDS, kinds.MARKET_REFRESH_ALL)
REGION_SCOPES = ('hub', 'all')

bp = FlaskBlueprint('admin', __name__)


def require_admin() -> Response | None:
    """Redirect unauthorized characters away from administration."""
    if not current_user.is_authenticated or not current_user.admin:
        return redirect(url_for('admin.denied'))
    return None


@bp.route('/admin_tools')
@login_required
def show() -> str | Response:
    """Display the daemon's status, queue, schedule and journal to administrators."""
    guard = require_admin()
    if guard:
        return guard
    try:
        overview = daemon_view.overview()
    except RedisError:
        current_app.logger.warning('Could not read the daemon status from Redis.', exc_info=True)
        overview = None
    return render_template('admin/show.html',
                           title='Outils d’administration',
                           overview=overview,
                           last_runs=LastUpdate.times(SCHEDULE_KEYS),
                           scheduled_kinds=kinds.SCHEDULED_KINDS,
                           label=kinds.label)


@bp.route('/admin_tools/daemon/run/<kind>', methods=['POST'])
@login_required
def run_now(kind: str) -> Response:
    """Ask the daemon to run a scheduled job at its next turn."""
    guard = require_admin()
    if guard:
        return guard
    if kind not in kinds.SCHEDULED_KINDS:
        abort(404)
    option = request.form.get('regions', 'hub') if kind == kinds.MARKET_REFRESH else '1'
    if option not in (*REGION_SCOPES, '1'):
        abort(400)
    try:
        daemon_view.force(kind, option)
    except RedisError:
        flash(daemon_view.REDIS_DOWN, 'error')
        return redirect(url_for('admin.show'))
    flash(f'{kinds.label(kind)} : lancement demandé au démon.', 'success')
    return redirect(url_for('admin.show'))


@bp.route('/admin_tools/denied')
@login_required
def denied() -> str:
    """Render the administrator-only access notice."""
    return render_template('admin/denied.html', title='Accès refusé')


@bp.route('/admin_tools/activity')
@login_required
def activity() -> str | Response:
    """Show the latest activity entries to an administrator."""
    guard = require_admin()
    if guard:
        return guard
    logs = UserActivityLog.query.order_by(UserActivityLog.created_at.desc()).limit(200).all()
    return render_template('admin/activity.html', title='Journal d’activité', logs=logs)
