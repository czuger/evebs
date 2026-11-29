"""Request status for the pages' pollers, and the messages of finished requests."""

from flask import Blueprint as FlaskBlueprint
from flask import abort, current_app, flash, jsonify, request
from flask_login import current_user, login_required
from redis.exceptions import RedisError
from werkzeug.wrappers import Response

from evebs.core.jobs import requests as req
from evebs.web.daemon_view import redis, view

bp = FlaskBlueprint('daemon_requests', __name__)

_SKIP_NOTIFICATIONS = frozenset({'daemon_requests.status', 'static'})


@bp.before_app_request
def _flash_finished_requests() -> None:
    """Show the messages of the signed-in character's finished requests once."""
    if request.endpoint in _SKIP_NOTIFICATIONS or not current_user.is_authenticated:
        return
    try:
        finished = req.pop_notifications(redis(), current_user.id)
    except RedisError:
        current_app.logger.warning('Could not read request notifications from Redis.', exc_info=True)
        return
    for item in finished:
        if item.message:
            flash(item.message, 'success' if item.status == req.DONE else 'error')


@bp.route('/requests/<int:request_id>')
@login_required
def status(request_id: int) -> Response:
    """Return a request's status to the page polling it."""
    try:
        found = req.get(redis(), request_id)
    except RedisError:
        return jsonify({'error': 'Redis indisponible.'}), 503
    if found is None or (found.user_id != current_user.id and not current_user.admin):
        abort(404)
    return jsonify(view(found).to_json())
