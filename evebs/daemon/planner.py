"""Pick the next unit of work. Pure functions: no Redis, no database.

Priorities: character requests first (oldest first), then the scheduled jobs
in the order given by the schedule (market refresh, histories, Prophet
parameters, forecasts).
"""

from dataclasses import dataclass, field

from evebs.core.jobs.requests import Request


@dataclass(frozen=True)
class Unit:
    """One piece of work: a character request or a scheduled job."""

    kind: str
    reason: str
    request_id: int | None = None
    user_id: int | None = None
    options: dict[str, str] = field(default_factory=dict)

    @property
    def scheduled(self) -> bool:
        """Whether the unit comes from the schedule rather than a request."""
        return self.request_id is None


@dataclass(frozen=True)
class Snapshot:
    """What is waiting at the start of a daemon turn."""

    requests: tuple[Request, ...] = ()
    due: tuple[Unit, ...] = ()


def from_request(request: Request) -> Unit:
    """Turn a queued request into a unit.

    Args:
        request: Waiting request.
    """
    return Unit(
        kind=request.kind, reason=f'demande n°{request.id}', request_id=request.id,
        user_id=request.user_id, options=dict(request.options),
    )


def choose(snapshot: Snapshot) -> Unit | None:
    """Next unit to run, or None when there is nothing to do.

    Args:
        snapshot: Waiting requests and due scheduled units.
    """
    if snapshot.requests:
        return from_request(min(snapshot.requests, key=lambda request: request.id))
    if snapshot.due:
        return snapshot.due[0]
    return None


def upcoming(snapshot: Snapshot) -> list[Unit]:
    """Every unit in the order the daemon would run them.

    Args:
        snapshot: Waiting requests and due scheduled units.
    """
    ordered = sorted(snapshot.requests, key=lambda request: request.id)
    return [from_request(request) for request in ordered] + list(snapshot.due)
