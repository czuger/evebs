"""Queue of work requested from the web app and carried out by the daemon.

A request is a Redis hash (``keys.request(id)``). Its life:

``waiting`` (in the ``WAITING`` sorted set, oldest first) → ``running`` (in the
``RUNNING`` set) → ``done`` or ``failed``. A finished request expires after
``FINISHED_TTL`` and its id is pushed to the character's notification list so
the next page they open shows its message.

Only one open request exists per (kind, character): a second submit returns
the open one instead of queueing a duplicate.
"""

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime

from redis import Redis

from evebs.core.jobs import keys

WAITING = 'waiting'
RUNNING = 'running'
DONE = 'done'
FAILED = 'failed'

OPEN_STATUSES = (WAITING, RUNNING)
FINISHED_TTL = 24 * 3600
RECENT_KEPT = 100
WAKE_TTL = 60


@dataclass(frozen=True)
class Request:
    """One request as stored in Redis."""

    id: int
    kind: str
    user_id: int | None
    status: str
    submitted_at: datetime
    options: dict[str, str] = field(default_factory=dict)
    origin: str = 'web'
    started_at: datetime | None = None
    finished_at: datetime | None = None
    progress: str = ''
    message: str = ''
    error: str = ''
    attempts: int = 0

    @property
    def open(self) -> bool:
        """Whether the daemon still has to finish this request."""
        return self.status in OPEN_STATUSES


@dataclass(frozen=True)
class Submitted:
    """Result of a submit: the open request and whether it was just created."""

    request: Request
    created: bool


def _now(now: datetime | None) -> datetime:
    """Use the caller's clock, or the current UTC time."""
    return now or datetime.now(UTC)


def _iso(value: datetime) -> str:
    """Serialize a timestamp for a Redis field."""
    return value.isoformat()


def _parse_time(value: str | None) -> datetime | None:
    """Read back a timestamp written by ``_iso`` (empty means unset)."""
    return datetime.fromisoformat(value) if value else None


def _from_hash(fields: dict[str, str]) -> Request:
    """Build a Request from its Redis hash."""
    user_id = fields.get('user_id', '')
    return Request(
        id=int(fields['id']),
        kind=fields['kind'],
        user_id=int(user_id) if user_id else None,
        status=fields['status'],
        submitted_at=datetime.fromisoformat(fields['submitted_at']),
        options=json.loads(fields.get('options') or '{}'),
        origin=fields.get('origin', 'web'),
        started_at=_parse_time(fields.get('started_at')),
        finished_at=_parse_time(fields.get('finished_at')),
        progress=fields.get('progress', ''),
        message=fields.get('message', ''),
        error=fields.get('error', ''),
        attempts=int(fields.get('attempts') or 0),
    )


def get(r: Redis, request_id: int) -> Request | None:
    """Read one request, or None once it has expired.

    Args:
        r: Redis client.
        request_id: Request number.
    """
    fields = r.hgetall(keys.request(request_id))
    return _from_hash(fields) if fields else None


def submit(
    r: Redis, kind: str, user_id: int | None = None, options: dict[str, str] | None = None,
    origin: str = 'web', now: datetime | None = None,
) -> Submitted:
    """Queue a request unless the same kind is already open for this character.

    Args:
        r: Redis client.
        kind: Request kind (see ``evebs.core.jobs.kinds``).
        user_id: Character the work is for, or None.
        options: Small string options passed to the daemon unit.
        origin: Who asked (``web``, ``cli``…), shown on the admin page.
        now: Submission time; defaults to the current UTC time.

    Returns:
        The open request and whether this call created it.
    """
    new_id = int(r.incr(keys.REQUEST_SEQ))
    open_key = keys.open_request(kind, user_id)
    if not r.set(open_key, new_id, nx=True, ex=FINISHED_TTL):
        existing_id = r.get(open_key)
        existing = get(r, int(existing_id)) if existing_id else None
        if existing is not None and existing.open:
            return Submitted(existing, created=False)
        r.set(open_key, new_id, ex=FINISHED_TTL)

    request = Request(
        id=new_id, kind=kind, user_id=user_id, status=WAITING,
        submitted_at=_now(now), options=dict(options or {}), origin=origin,
    )
    with r.pipeline() as pipe:
        pipe.hset(keys.request(new_id), mapping={
            'id': new_id,
            'kind': kind,
            'user_id': '' if user_id is None else user_id,
            'status': WAITING,
            'submitted_at': _iso(request.submitted_at),
            'options': json.dumps(request.options),
            'origin': origin,
            'attempts': 0,
        })
        pipe.zadd(keys.WAITING, {str(new_id): new_id})
        pipe.set(keys.latest_request(kind, user_id), new_id, ex=FINISHED_TTL)
        pipe.lpush(keys.RECENT, new_id)
        pipe.ltrim(keys.RECENT, 0, RECENT_KEPT - 1)
        pipe.rpush(keys.WAKE, new_id)
        pipe.expire(keys.WAKE, WAKE_TTL)
        pipe.execute()
    return Submitted(request, created=True)


def latest(r: Redis, kind: str, user_id: int | None) -> Request | None:
    """Newest request of a kind for a character, open or recently finished.

    Args:
        r: Redis client.
        kind: Request kind.
        user_id: Character's database id, or None.
    """
    request_id = r.get(keys.latest_request(kind, user_id))
    return get(r, int(request_id)) if request_id else None


def _read_many(r: Redis, ids: list[str]) -> list[Request]:
    """Read several requests in one round-trip, skipping expired ones."""
    with r.pipeline(transaction=False) as pipe:
        for request_id in ids:
            pipe.hgetall(keys.request(int(request_id)))
        rows = pipe.execute()
    return [_from_hash(fields) for fields in rows if fields]


def waiting(r: Redis) -> list[Request]:
    """Waiting requests, oldest first.

    Args:
        r: Redis client.
    """
    return _read_many(r, r.zrange(keys.WAITING, 0, -1))


def running(r: Redis) -> list[Request]:
    """Requests the daemon has started but not finished.

    Args:
        r: Redis client.
    """
    return sorted(_read_many(r, list(r.smembers(keys.RUNNING))), key=lambda req: req.id)


def has_waiting(r: Redis) -> bool:
    """Whether any request waits for the daemon.

    Args:
        r: Redis client.
    """
    return bool(r.zcard(keys.WAITING))


def recent(r: Redis, count: int = 50) -> list[Request]:
    """Newest requests first, whatever their status.

    Args:
        r: Redis client.
        count: Maximum number of requests.
    """
    return _read_many(r, r.lrange(keys.RECENT, 0, count - 1))


def start(r: Redis, request_id: int, now: datetime | None = None) -> None:
    """Mark a request as taken by the daemon.

    Args:
        r: Redis client.
        request_id: Request number.
        now: Start time; defaults to the current UTC time.
    """
    key = keys.request(request_id)
    with r.pipeline() as pipe:
        pipe.zrem(keys.WAITING, str(request_id))
        pipe.sadd(keys.RUNNING, str(request_id))
        pipe.hset(key, mapping={'status': RUNNING, 'started_at': _iso(_now(now)), 'progress': ''})
        pipe.hincrby(key, 'attempts', 1)
        pipe.execute()


def set_progress(r: Redis, request_id: int, text: str) -> None:
    """Record a short progress text such as ``"2/4 pages"``.

    Args:
        r: Redis client.
        request_id: Request number.
        text: Progress shown while the request runs.
    """
    r.hset(keys.request(request_id), 'progress', text)


def _close(r: Redis, request: Request, status: str, message: str, error: str, now: datetime) -> None:
    """Finish a request: set its status, let it expire and notify its character."""
    key = keys.request(request.id)
    open_key = keys.open_request(request.kind, request.user_id)
    still_open = r.get(open_key) == str(request.id)
    with r.pipeline() as pipe:
        pipe.hset(key, mapping={
            'status': status, 'finished_at': _iso(now), 'message': message, 'error': error,
        })
        pipe.expire(key, FINISHED_TTL)
        pipe.srem(keys.RUNNING, str(request.id))
        pipe.zrem(keys.WAITING, str(request.id))
        if still_open:
            pipe.delete(open_key)
        if request.user_id is not None:
            notify = keys.notifications(request.user_id)
            pipe.rpush(notify, request.id)
            pipe.expire(notify, FINISHED_TTL)
        pipe.execute()


def finish(r: Redis, request_id: int, message: str = '', now: datetime | None = None) -> None:
    """Mark a request as done.

    Args:
        r: Redis client.
        request_id: Request number.
        message: French message shown to the character.
        now: End time; defaults to the current UTC time.
    """
    request = get(r, request_id)
    if request is not None:
        _close(r, request, DONE, message, '', _now(now))


def fail(r: Redis, request_id: int, message: str, error: str = '', now: datetime | None = None) -> None:
    """Mark a request as failed.

    Args:
        r: Redis client.
        request_id: Request number.
        message: French message shown to the character.
        error: Technical detail for the admin page.
        now: End time; defaults to the current UTC time.
    """
    request = get(r, request_id)
    if request is not None:
        _close(r, request, FAILED, message, error, _now(now))


def requeue(r: Redis, request_id: int) -> None:
    """Put a started request back in the waiting queue.

    Args:
        r: Redis client.
        request_id: Request number.
    """
    with r.pipeline() as pipe:
        pipe.srem(keys.RUNNING, str(request_id))
        pipe.hset(keys.request(request_id), mapping={'status': WAITING, 'progress': ''})
        pipe.zadd(keys.WAITING, {str(request_id): request_id})
        pipe.execute()


def recover_running(r: Redis, max_attempts: int = 2, now: datetime | None = None) -> tuple[list[int], list[int]]:
    """Deal with requests left running by a daemon that stopped mid-way.

    A request is put back in the queue once; after ``max_attempts`` starts it
    is marked failed so a request that crashes the daemon cannot loop forever.

    Args:
        r: Redis client.
        max_attempts: Starts allowed before giving up.
        now: Current time; defaults to the current UTC time.

    Returns:
        Ids requeued and ids marked failed.
    """
    requeued, failed = [], []
    for request in running(r):
        if request.attempts >= max_attempts:
            fail(r, request.id, 'Le démon s’est arrêté pendant cette tâche. Relancez-la.',
                 error='interrupted', now=now)
            failed.append(request.id)
        else:
            requeue(r, request.id)
            requeued.append(request.id)
    # Ids whose hash expired would otherwise stay in the running set forever.
    for request_id in r.smembers(keys.RUNNING):
        if not r.exists(keys.request(int(request_id))):
            r.srem(keys.RUNNING, request_id)
    return requeued, failed


def pop_notifications(r: Redis, user_id: int) -> list[Request]:
    """Take the finished requests a character has not been told about yet.

    Args:
        r: Redis client.
        user_id: Character's database id.
    """
    key = keys.notifications(user_id)
    with r.pipeline() as pipe:
        pipe.lrange(key, 0, -1)
        pipe.delete(key)
        ids, _ = pipe.execute()
    return _read_many(r, ids) if ids else []


def wait_for_wake(r: Redis, timeout: float) -> bool:
    """Block until a request is submitted or ``timeout`` seconds pass.

    Args:
        r: Redis client (its socket timeout must exceed ``timeout``).
        timeout: Longest wait in seconds.

    Returns:
        Whether a submit rang the bell.
    """
    rang = r.blpop([keys.WAKE], timeout=max(timeout, 0.01)) is not None
    if rang:
        r.delete(keys.WAKE)
    return rang
