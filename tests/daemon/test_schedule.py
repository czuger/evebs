from datetime import UTC, datetime, timedelta

from evebs.core.jobs import kinds
from evebs.daemon import schedule
from evebs.daemon.schedule import Inputs, Settings

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)          # after the 03:00 slot
SLOT = datetime(2026, 11, 29, 3, 0, tzinfo=UTC)
SETTINGS = Settings()


def _all_fresh(now: datetime = NOW) -> dict[str, datetime | None]:
    """Every job ran recently: nothing is due."""
    return {
        kinds.MARKET_REFRESH: now - timedelta(minutes=1),
        kinds.MARKET_REFRESH_ALL: now - timedelta(minutes=10),
        kinds.MARKET_HISTORIES: SLOT + timedelta(minutes=5),
        kinds.PROPHET_PARAMS: SLOT + timedelta(minutes=30),
        kinds.MARKET_FORECAST: SLOT + timedelta(hours=1),
    }


def _due(last: dict[str, datetime | None], **extra: object) -> list[str]:
    inputs = Inputs(now=extra.pop('now', NOW), last=last, **extra)
    return [unit.kind for unit in schedule.due_units(inputs, SETTINGS)]


def test_nothing_due_when_everything_is_fresh() -> None:
    assert _due(_all_fresh()) == []


def test_everything_due_on_first_start_except_what_waits_for_histories() -> None:
    last = dict.fromkeys(schedule.LAST_UPDATE_KEYS)

    assert _due(last) == [kinds.MARKET_REFRESH, kinds.MARKET_HISTORIES]


def test_market_refresh_every_interval() -> None:
    last = _all_fresh()
    last[kinds.MARKET_REFRESH] = NOW - timedelta(minutes=14)
    assert _due(last) == []
    last[kinds.MARKET_REFRESH] = NOW - timedelta(minutes=15)
    assert _due(last) == [kinds.MARKET_REFRESH]


def test_market_refresh_scope_switches_to_all_regions_hourly() -> None:
    last = _all_fresh()
    last[kinds.MARKET_REFRESH] = NOW - timedelta(minutes=20)
    unit = schedule.due_units(Inputs(now=NOW, last=last), SETTINGS)[0]
    assert unit.options == {'regions': 'hub'}

    last[kinds.MARKET_REFRESH_ALL] = NOW - timedelta(hours=1)
    unit = schedule.due_units(Inputs(now=NOW, last=last), SETTINGS)[0]
    assert unit.options == {'regions': 'all'}


def test_nightly_slot_before_and_after_the_hour() -> None:
    assert schedule.nightly_slot(NOW, 3) == SLOT
    early = datetime(2026, 11, 29, 2, 0, tzinfo=UTC)
    assert schedule.nightly_slot(early, 3) == SLOT - timedelta(days=1)


def test_histories_then_params_then_forecast() -> None:
    last = _all_fresh()
    last[kinds.MARKET_HISTORIES] = SLOT - timedelta(hours=1)
    last[kinds.PROPHET_PARAMS] = NOW - timedelta(days=8)
    last[kinds.MARKET_FORECAST] = SLOT - timedelta(hours=1)
    assert _due(last) == [kinds.MARKET_HISTORIES]

    last[kinds.MARKET_HISTORIES] = SLOT + timedelta(minutes=5)
    assert _due(last) == [kinds.PROPHET_PARAMS]

    last[kinds.PROPHET_PARAMS] = SLOT + timedelta(minutes=30)
    assert _due(last) == [kinds.MARKET_FORECAST]


def test_prophet_params_only_weekly() -> None:
    last = _all_fresh()
    last[kinds.PROPHET_PARAMS] = NOW - timedelta(days=6)
    last[kinds.MARKET_FORECAST] = SLOT - timedelta(hours=1)

    assert _due(last) == [kinds.MARKET_FORECAST]


def test_campaign_keeps_its_job_due() -> None:
    assert _due(_all_fresh(), campaigns=frozenset({kinds.MARKET_FORECAST})) == [kinds.MARKET_FORECAST]


def test_paused_job_is_skipped_unless_forced() -> None:
    last = _all_fresh()
    last[kinds.MARKET_REFRESH] = NOW - timedelta(hours=1)
    assert _due(last, paused=frozenset({kinds.MARKET_REFRESH})) == []
    assert _due(last, paused=frozenset({kinds.MARKET_REFRESH}),
                forced={kinds.MARKET_REFRESH: 'hub'}) == [kinds.MARKET_REFRESH]


def test_forced_refresh_uses_requested_scope() -> None:
    inputs = Inputs(now=NOW, last=_all_fresh(), forced={kinds.MARKET_REFRESH: 'all'})
    units = schedule.due_units(inputs, SETTINGS)

    assert [(u.kind, u.options) for u in units] == [(kinds.MARKET_REFRESH, {'regions': 'all'})]


def test_no_schedule_setting_disables_everything() -> None:
    inputs = Inputs(now=NOW, last=dict.fromkeys(schedule.LAST_UPDATE_KEYS))
    settings = Settings(scheduled=False)

    assert schedule.due_units(inputs, settings) == []
    assert schedule.next_due(inputs, settings) == {}


def test_next_due_times() -> None:
    upcoming = schedule.next_due(Inputs(now=NOW, last=_all_fresh()), SETTINGS)

    assert upcoming[kinds.MARKET_REFRESH] == NOW - timedelta(minutes=1) + timedelta(minutes=15)
    assert upcoming[kinds.MARKET_HISTORIES] == SLOT + timedelta(days=1)
    assert upcoming[kinds.PROPHET_PARAMS] == SLOT + timedelta(minutes=30) + timedelta(days=7)
    assert upcoming[kinds.MARKET_FORECAST] == SLOT + timedelta(days=1)
