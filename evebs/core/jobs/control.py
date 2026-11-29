"""Flags steering the daemon's scheduled jobs: forced runs, failure back-off, slice cursors."""

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime

from redis import Redis

from evebs.core.jobs import keys, kinds

BACKOFF_SECONDS = 300
CAMPAIGN_TTL = 2 * 24 * 3600


@dataclass(frozen=True)
class Campaign:
    """Progress of a scheduled job that the daemon runs in slices."""

    kind: str
    started_at: datetime
    after_id: int = 0
    done: int = 0
    counts: dict[str, int] = field(default_factory=dict)


def force(r: Redis, kind: str, option: str = '1') -> None:
    """Ask the daemon to run a scheduled job as soon as possible.

    Args:
        r: Redis client.
        kind: Scheduled job kind.
        option: Job-specific option (``hub``/``all`` for the market refresh).
    """
    r.set(keys.forced(kind), option)
    r.rpush(keys.WAKE, kind)
    r.expire(keys.WAKE, 60)


def forced(r: Redis) -> dict[str, str]:
    """Scheduled jobs forced from the admin page, with their option.

    Args:
        r: Redis client.
    """
    values = r.mget([keys.forced(kind) for kind in kinds.SCHEDULED_KINDS])
    return {kind: value for kind, value in zip(kinds.SCHEDULED_KINDS, values, strict=True) if value}


def clear_force(r: Redis, kind: str) -> None:
    """Drop a forced-run flag once the job has run.

    Args:
        r: Redis client.
        kind: Scheduled job kind.
    """
    r.delete(keys.forced(kind))


def pause(r: Redis, kind: str, seconds: int = BACKOFF_SECONDS) -> None:
    """Keep a failed scheduled job from running again for a while.

    Args:
        r: Redis client.
        kind: Scheduled job kind.
        seconds: Length of the pause.
    """
    r.set(keys.backoff(kind), '1', ex=seconds)


def resume(r: Redis, kind: str) -> None:
    """Lift a job's pause after it succeeded.

    Args:
        r: Redis client.
        kind: Scheduled job kind.
    """
    r.delete(keys.backoff(kind))


def paused(r: Redis) -> frozenset[str]:
    """Scheduled jobs currently paused after a failure.

    Args:
        r: Redis client.
    """
    values = r.mget([keys.backoff(kind) for kind in kinds.SCHEDULED_KINDS])
    return frozenset(kind for kind, value in zip(kinds.SCHEDULED_KINDS, values, strict=True) if value)


def read_campaign(r: Redis, kind: str) -> Campaign | None:
    """Current slice cursor of a job, if a campaign is under way.

    Args:
        r: Redis client.
        kind: Scheduled job kind.
    """
    fields = r.hgetall(keys.campaign(kind))
    if not fields:
        return None
    return Campaign(
        kind=kind,
        started_at=datetime.fromisoformat(fields['started_at']),
        after_id=int(fields.get('after_id') or 0),
        done=int(fields.get('done') or 0),
        counts=json.loads(fields.get('counts') or '{}'),
    )


def campaigns(r: Redis) -> dict[str, Campaign]:
    """Campaigns under way, by kind.

    Args:
        r: Redis client.
    """
    found = {kind: read_campaign(r, kind) for kind in kinds.SCHEDULED_KINDS}
    return {kind: campaign for kind, campaign in found.items() if campaign is not None}


def save_campaign(r: Redis, campaign: Campaign) -> None:
    """Store a campaign's cursor.

    Args:
        r: Redis client.
        campaign: Progress to keep.
    """
    key = keys.campaign(campaign.kind)
    with r.pipeline() as pipe:
        pipe.hset(key, mapping={
            'started_at': campaign.started_at.isoformat(),
            'after_id': campaign.after_id,
            'done': campaign.done,
            'counts': json.dumps(campaign.counts),
        })
        pipe.expire(key, CAMPAIGN_TTL)
        pipe.execute()


def new_campaign(kind: str, now: datetime | None = None) -> Campaign:
    """Start a campaign at the first item.

    Args:
        kind: Scheduled job kind.
        now: Start time; defaults to the current UTC time.
    """
    return Campaign(kind=kind, started_at=now or datetime.now(UTC))


def clear_campaign(r: Redis, kind: str) -> None:
    """Forget a finished campaign.

    Args:
        r: Redis client.
        kind: Scheduled job kind.
    """
    r.delete(keys.campaign(kind))
