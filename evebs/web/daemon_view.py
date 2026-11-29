"""Web side of the daemon: submit requests, show their status and the daemon's health.

The web app never runs background work itself; it queues a request in Redis
(``evebs.core.jobs.requests``) and the daemon carries it out.
"""

from dataclasses import dataclass
from datetime import UTC, datetime

from flask import Flask, current_app, flash, url_for
from flask_login import current_user
from redis import Redis
from redis.exceptions import RedisError

from evebs.core.jobs import control, journal, kinds, state
from evebs.core.jobs import requests as req
from evebs.core.redis_client import connect

STATUS_LABELS = {
    req.WAITING: 'en attente',
    req.RUNNING: 'en cours',
    req.DONE: 'terminée',
    req.FAILED: 'échec',
}

PROCESS_LABELS = {
    state.Process.RUNNING: 'actif',
    state.Process.STOPPED: 'arrêté',
    state.Process.UNREACHABLE: 'ne répond plus',
}

DAEMON_DOWN = 'Le démon evebs ne tourne pas : les synchronisations demandées attendront son redémarrage.'
REDIS_DOWN = 'Le service de tâches est indisponible. Réessayez dans un instant.'


@dataclass(frozen=True)
class RequestView:
    """A request as shown on a page."""

    id: int
    kind: str
    label: str
    status: str
    status_label: str
    progress: str
    message: str
    error: str
    open: bool
    user_id: int | None
    submitted_at: datetime
    finished_at: datetime | None

    def to_json(self) -> dict[str, str | int | bool | None]:
        """Fields returned to the status poller."""
        return {
            'id': self.id, 'kind': self.kind, 'status': self.status,
            'label': self.status_label, 'progress': self.progress,
            'message': self.message, 'open': self.open,
        }


def init_app(app: Flask) -> None:
    """Attach a Redis client and the daemon helpers to the app.

    Args:
        app: Web application.
    """
    app.extensions['evebs_redis'] = connect(app.config['REDIS_URL'])
    app.jinja_env.globals['daemon_running'] = daemon_running
    app.jinja_env.globals['open_request'] = latest_open


def redis() -> Redis:
    """The app's Redis client."""
    return current_app.extensions['evebs_redis']


def view(request: req.Request) -> RequestView:
    """Translate a stored request for display.

    Args:
        request: Request read from Redis.
    """
    return RequestView(
        id=request.id, kind=request.kind, label=kinds.label(request.kind),
        status=request.status, status_label=STATUS_LABELS.get(request.status, request.status),
        progress=request.progress, message=request.message, error=request.error,
        open=request.open, user_id=request.user_id,
        submitted_at=request.submitted_at, finished_at=request.finished_at,
    )


def daemon_running() -> bool:
    """Whether a daemon holds its lock; False when Redis is unreachable."""
    try:
        return state.is_running(redis())
    except RedisError:
        current_app.logger.warning('Could not check the daemon lock in Redis.', exc_info=True)
        return False


def latest_open(kind: str) -> RequestView | None:
    """The signed-in character's open request of a kind, if any.

    Args:
        kind: Request kind.
    """
    if not current_user.is_authenticated:
        return None
    try:
        request = req.latest(redis(), kind, current_user.id)
    except RedisError:
        current_app.logger.warning('Could not read request status from Redis.', exc_info=True)
        return None
    return view(request) if request is not None and request.open else None


def request_sync(kind: str) -> None:
    """Queue a sync for the signed-in character and flash what happens next.

    Args:
        kind: Request kind.
    """
    try:
        submitted = req.submit(redis(), kind, user_id=current_user.id, origin='web')
    except RedisError:
        current_app.logger.warning('Could not queue %s in Redis.', kind, exc_info=True)
        flash(REDIS_DOWN, 'error')
        return
    if not submitted.created:
        flash(f'{kinds.label(kind)} : une demande est déjà {STATUS_LABELS[submitted.request.status]}.', 'info')
    elif not daemon_running():
        flash(f'{kinds.label(kind)} : demande enregistrée. {DAEMON_DOWN}', 'warning')


def status_url(request: RequestView) -> str:
    """URL polled by the page while a request is open.

    Args:
        request: Request shown on the page.
    """
    return url_for('daemon_requests.status', request_id=request.id)


@dataclass(frozen=True)
class Overview:
    """Everything the admin page shows about the daemon."""

    process: str
    process_label: str
    current: state.DaemonState | None
    waiting: list[RequestView]
    recent: list[RequestView]
    entries: list[journal.Entry]
    forced: dict[str, str]
    paused: frozenset[str]
    campaigns: dict[str, control.Campaign]
    now: datetime


def overview() -> Overview:
    """Read the daemon's status, queue and journal for the admin page.

    Raises:
        RedisError: Redis is unreachable.
    """
    r = redis()
    now = datetime.now(UTC)
    process = state.process_state(r, now=now)
    return Overview(
        process=process,
        process_label=PROCESS_LABELS[process],
        current=state.read(r),
        waiting=[view(request) for request in req.waiting(r)],
        recent=[view(request) for request in req.recent(r, 30)],
        entries=journal.recent(r, 50),
        forced=control.forced(r),
        paused=control.paused(r),
        campaigns=control.campaigns(r),
        now=now,
    )


def force(kind: str, option: str) -> None:
    """Ask the daemon to run a scheduled job now.

    Args:
        kind: Scheduled job kind.
        option: Job option (region scope for the market refresh).
    """
    control.force(redis(), kind, option)
