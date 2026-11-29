"""Daemon status shared with the web app: one Redis hash plus the instance lock.

The daemon holds ``keys.LOCK`` while it runs (renewed every few seconds by its
heartbeat thread), so the web app knows whether a daemon is alive by checking
that key.
"""

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from redis import Redis

from evebs.core.jobs import keys

LOCK_TTL = 60                      # seconds; renewed every HEARTBEAT seconds
HEARTBEAT = 15                     # seconds between two heartbeats
STALE_AFTER = timedelta(seconds=90)


class Status(StrEnum):
    """What the daemon is doing."""

    WORKING = 'working'
    WAITING = 'waiting'
    STOPPED = 'stopped'


class Process(StrEnum):
    """Whether a daemon process is alive, as seen from the web app."""

    RUNNING = 'running'
    STOPPED = 'stopped'
    UNREACHABLE = 'unreachable'


@dataclass(frozen=True)
class DaemonState:
    """Last status written by the daemon."""

    status: str
    pid: int | None = None
    host: str = ''
    started_at: datetime | None = None
    heartbeat: datetime | None = None
    unit_kind: str = ''
    unit_reason: str = ''
    unit_since: datetime | None = None
    request_id: int | None = None
    until: datetime | None = None
    schedule: dict[str, str] = field(default_factory=dict)


def _now(now: datetime | None) -> datetime:
    """Use the caller's clock, or the current UTC time."""
    return now or datetime.now(UTC)


def _time(value: str | None) -> datetime | None:
    """Parse an ISO timestamp field (empty means unset)."""
    return datetime.fromisoformat(value) if value else None


def register(r: Redis, pid: int, host: str, now: datetime | None = None) -> None:
    """Start a fresh status for a daemon that just took the lock.

    Args:
        r: Redis client.
        pid: Daemon process id.
        host: Host or container name.
        now: Start time; defaults to the current UTC time.
    """
    stamp = _now(now).isoformat()
    with r.pipeline() as pipe:
        pipe.delete(keys.STATE)
        pipe.hset(keys.STATE, mapping={
            'status': Status.WAITING, 'pid': pid, 'host': host,
            'started_at': stamp, 'heartbeat': stamp,
        })
        pipe.execute()


def working(
    r: Redis, kind: str, reason: str, request_id: int | None = None, now: datetime | None = None,
) -> None:
    """Record the unit the daemon has just started.

    Args:
        r: Redis client.
        kind: Unit kind.
        reason: Why it runs (French, shown on the admin page).
        request_id: Request carried out, if any.
        now: Start time; defaults to the current UTC time.
    """
    r.hset(keys.STATE, mapping={
        'status': Status.WORKING, 'unit_kind': kind, 'unit_reason': reason,
        'unit_since': _now(now).isoformat(),
        'request_id': '' if request_id is None else request_id, 'until': '',
    })


def waiting(
    r: Redis, until: datetime, schedule: dict[str, datetime], now: datetime | None = None,
) -> None:
    """Record that the daemon is idle until ``until`` (or the next request).

    Args:
        r: Redis client.
        until: When the next scheduled unit is due.
        schedule: Next due time per scheduled kind.
        now: Current time; defaults to the current UTC time.
    """
    r.hset(keys.STATE, mapping={
        'status': Status.WAITING, 'unit_kind': '', 'unit_reason': '', 'unit_since': '',
        'request_id': '', 'until': until.isoformat(), 'heartbeat': _now(now).isoformat(),
        'schedule': json.dumps({kind: when.isoformat() for kind, when in schedule.items()}),
    })


def beat(r: Redis, now: datetime | None = None) -> None:
    """Refresh the heartbeat timestamp.

    Args:
        r: Redis client.
        now: Current time; defaults to the current UTC time.
    """
    r.hset(keys.STATE, 'heartbeat', _now(now).isoformat())


def stopped(r: Redis, now: datetime | None = None) -> None:
    """Record a clean stop.

    Args:
        r: Redis client.
        now: Stop time; defaults to the current UTC time.
    """
    r.hset(keys.STATE, mapping={
        'status': Status.STOPPED, 'unit_kind': '', 'unit_reason': '', 'unit_since': '',
        'request_id': '', 'until': '', 'heartbeat': _now(now).isoformat(),
    })


def read(r: Redis) -> DaemonState | None:
    """Read the last status written by a daemon, if any.

    Args:
        r: Redis client.
    """
    fields = r.hgetall(keys.STATE)
    if not fields:
        return None
    return DaemonState(
        status=fields.get('status', Status.STOPPED),
        pid=int(fields['pid']) if fields.get('pid') else None,
        host=fields.get('host', ''),
        started_at=_time(fields.get('started_at')),
        heartbeat=_time(fields.get('heartbeat')),
        unit_kind=fields.get('unit_kind', ''),
        unit_reason=fields.get('unit_reason', ''),
        unit_since=_time(fields.get('unit_since')),
        request_id=int(fields['request_id']) if fields.get('request_id') else None,
        until=_time(fields.get('until')),
        schedule=json.loads(fields.get('schedule') or '{}'),
    )


def is_running(r: Redis) -> bool:
    """Whether a daemon holds the instance lock.

    Args:
        r: Redis client.
    """
    return bool(r.exists(keys.LOCK))


def process_state(r: Redis, now: datetime | None = None) -> Process:
    """Tell running, stopped, or unreachable (lock held but no recent heartbeat).

    Args:
        r: Redis client.
        now: Current time; defaults to the current UTC time.
    """
    if not is_running(r):
        return Process.STOPPED
    current = read(r)
    if current is None or current.heartbeat is None:
        return Process.UNREACHABLE
    if _now(now) - current.heartbeat > STALE_AFTER:
        return Process.UNREACHABLE
    return Process.RUNNING
