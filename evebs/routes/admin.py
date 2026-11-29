from flask import Blueprint as FlaskBlueprint
from flask import redirect, render_template, url_for
from flask_login import current_user, login_required
from werkzeug.wrappers import Response

from evebs.models import LastUpdate, UserActivityLog

bp = FlaskBlueprint('admin', __name__)


def require_admin() -> Response | None:
    """Redirect unauthorized characters away from administration."""
    if not current_user.is_authenticated or not current_user.admin:
        return redirect(url_for('admin.denied'))
    return None


@bp.route('/admin_tools')
@login_required
def show() -> str | Response:
    """Display the most recent maintenance activity for administrators."""
    guard = require_admin()
    if guard:
        return guard
    last_hourly = LastUpdate.query.filter_by(update_type='hourly').first()
    last_daily = LastUpdate.query.filter_by(update_type='daily').first()
    last_weekly = LastUpdate.query.filter_by(update_type='weekly').first()
    return render_template('admin/show.html',
                           title='Outils d’administration',
                           last_hourly=last_hourly,
                           last_daily=last_daily,
                           last_weekly=last_weekly)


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
