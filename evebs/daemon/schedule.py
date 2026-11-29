"""When the scheduled jobs are due. Pure functions: no Redis, no database.

Last completion times come from ``LastUpdate`` (PostgreSQL), so the schedule
survives a Redis wipe. All times are timezone-aware UTC.

- ``market_refresh`` every ``market_interval``; it covers every region when the
  last all-regions run is older than ``all_regions_every``, trade hubs otherwise.
- The nightly slot starts at ``forecast_hour`` UTC. After it:
  ``market_histories`` once, then ``prophet_params`` when older than
  ``prophet_params_every``, then ``market_forecast`` (both run in slices).
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from evebs.core.jobs import kinds
from evebs.daemon.planner import Unit

LAST_UPDATE_KEYS = (*kinds.SCHEDULED_KINDS, kinds.MARKET_REFRESH_ALL)


@dataclass(frozen=True)
class Settings:
    """Schedule settings, set from the daemon's command-line switches."""

    market_interval: timedelta = timedelta(minutes=15)
    all_regions_every: timedelta = timedelta(hours=1)
    forecast_hour: int = 3
    prophet_params_every: timedelta = timedelta(days=7)
    prophet_params_slice: int = 500
    forecast_slice: int = 200
    scheduled: bool = True


@dataclass(frozen=True)
class Inputs:
    """Everything the schedule needs to know, read once per daemon turn."""

    now: datetime
    last: dict[str, datetime | None]
    campaigns: frozenset[str] = frozenset()
    paused: frozenset[str] = frozenset()
    forced: dict[str, str] = field(default_factory=dict)


def nightly_slot(now: datetime, forecast_hour: int) -> datetime:
    """Start of the current nightly slot (today's, or yesterday's before the hour).

    Args:
        now: Current time.
        forecast_hour: Hour of the slot, UTC.
    """
    slot = now.replace(hour=forecast_hour, minute=0, second=0, microsecond=0)
    return slot if now >= slot else slot - timedelta(days=1)


def _older_than(last: datetime | None, now: datetime, age: timedelta) -> bool:
    """Whether a job never ran or ran at least ``age`` ago."""
    return last is None or now - last >= age


def _before(last: datetime | None, moment: datetime) -> bool:
    """Whether a job never ran or last ran before ``moment``."""
    return last is None or last < moment


def _region_scope(inputs: Inputs, settings: Settings) -> str:
    """Region scope of the next market refresh."""
    if inputs.forced.get(kinds.MARKET_REFRESH) in ('all', 'hub'):
        return inputs.forced[kinds.MARKET_REFRESH]
    last_all = inputs.last.get(kinds.MARKET_REFRESH_ALL)
    return 'all' if _older_than(last_all, inputs.now, settings.all_regions_every) else 'hub'


def _due_kinds(inputs: Inputs, settings: Settings) -> dict[str, str]:
    """Scheduled kinds due now, with the French reason, before pauses are applied."""
    now, last = inputs.now, inputs.last
    slot = nightly_slot(now, settings.forecast_hour)
    due: dict[str, str] = {}

    if kinds.MARKET_REFRESH in inputs.forced:
        due[kinds.MARKET_REFRESH] = 'lancé depuis l’administration'
    elif _older_than(last.get(kinds.MARKET_REFRESH), now, settings.market_interval):
        due[kinds.MARKET_REFRESH] = 'échéance périodique'

    if kinds.MARKET_HISTORIES in inputs.forced:
        due[kinds.MARKET_HISTORIES] = 'lancé depuis l’administration'
    elif _before(last.get(kinds.MARKET_HISTORIES), slot):
        due[kinds.MARKET_HISTORIES] = 'créneau de nuit'
    histories_done = not _before(last.get(kinds.MARKET_HISTORIES), slot)

    if kinds.PROPHET_PARAMS in inputs.campaigns:
        due[kinds.PROPHET_PARAMS] = 'tranche suivante'
    elif kinds.PROPHET_PARAMS in inputs.forced:
        due[kinds.PROPHET_PARAMS] = 'lancé depuis l’administration'
    elif histories_done and _older_than(last.get(kinds.PROPHET_PARAMS), now, settings.prophet_params_every):
        due[kinds.PROPHET_PARAMS] = 'échéance hebdomadaire'

    if kinds.MARKET_FORECAST in inputs.campaigns:
        due[kinds.MARKET_FORECAST] = 'tranche suivante'
    elif kinds.MARKET_FORECAST in inputs.forced:
        due[kinds.MARKET_FORECAST] = 'lancé depuis l’administration'
    elif (histories_done and kinds.PROPHET_PARAMS not in due
          and _before(last.get(kinds.MARKET_FORECAST), slot)):
        due[kinds.MARKET_FORECAST] = 'créneau de nuit'
    return due


def due_units(inputs: Inputs, settings: Settings) -> list[Unit]:
    """Scheduled units to run now, in priority order.

    Args:
        inputs: Current time, last runs, campaigns, pauses and forced runs.
        settings: Schedule settings.
    """
    if not settings.scheduled:
        return []
    units = []
    due = _due_kinds(inputs, settings)
    for kind in kinds.SCHEDULED_KINDS:
        if kind not in due or (kind in inputs.paused and kind not in inputs.forced):
            continue
        options = {'regions': _region_scope(inputs, settings)} if kind == kinds.MARKET_REFRESH else {}
        units.append(Unit(kind=kind, reason=due[kind], options=options))
    return units


def next_due(inputs: Inputs, settings: Settings) -> dict[str, datetime]:
    """When each scheduled kind is next due, for the idle wait and the admin page.

    Args:
        inputs: Current time, last runs, campaigns, pauses and forced runs.
        settings: Schedule settings.
    """
    if not settings.scheduled:
        return {}
    now, last = inputs.now, inputs.last
    due = _due_kinds(inputs, settings)
    next_slot = nightly_slot(now, settings.forecast_hour) + timedelta(days=1)
    upcoming = {}
    for kind in kinds.SCHEDULED_KINDS:
        if kind in due:
            upcoming[kind] = now
        elif kind == kinds.MARKET_REFRESH:
            upcoming[kind] = last[kind] + settings.market_interval
        elif kind == kinds.PROPHET_PARAMS and last.get(kind) is not None:
            upcoming[kind] = max(next_slot, last[kind] + settings.prophet_params_every)
        else:
            upcoming[kind] = next_slot
    return upcoming
