from datetime import UTC, datetime, timedelta

from redis import Redis

from evebs.core.jobs import control, journal, keys, kinds, state

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)


def test_process_state_stopped_without_lock(redis: Redis) -> None:
    state.register(redis, pid=1, host='h', now=NOW)

    assert state.process_state(redis, now=NOW) == state.Process.STOPPED
    assert not state.is_running(redis)


def test_process_state_running_with_fresh_heartbeat(redis: Redis) -> None:
    redis.set(keys.LOCK, 'token', ex=60)
    state.register(redis, pid=1, host='h', now=NOW)

    assert state.process_state(redis, now=NOW + timedelta(seconds=30)) == state.Process.RUNNING


def test_process_state_unreachable_with_stale_heartbeat(redis: Redis) -> None:
    redis.set(keys.LOCK, 'token', ex=60)
    state.register(redis, pid=1, host='h', now=NOW)

    assert state.process_state(redis, now=NOW + timedelta(minutes=5)) == state.Process.UNREACHABLE


def test_working_waiting_and_stopped(redis: Redis) -> None:
    state.register(redis, pid=42, host='box', now=NOW)
    state.working(redis, kinds.ASSETS_SYNC, 'demande n°3', request_id=3, now=NOW)

    current = state.read(redis)
    assert current.status == state.Status.WORKING
    assert current.pid == 42
    assert current.unit_kind == kinds.ASSETS_SYNC
    assert current.request_id == 3

    due = NOW + timedelta(minutes=15)
    state.waiting(redis, until=due, schedule={kinds.MARKET_REFRESH: due}, now=NOW)
    current = state.read(redis)
    assert current.status == state.Status.WAITING
    assert current.unit_kind == ''
    assert current.until == due
    assert current.schedule == {kinds.MARKET_REFRESH: due.isoformat()}

    state.stopped(redis, now=NOW)
    assert state.read(redis).status == state.Status.STOPPED


def test_journal_keeps_newest_first(redis: Redis) -> None:
    for n in range(3):
        journal.record(redis, journal.Entry(
            kind=kinds.MARKET_REFRESH, reason=f'run {n}', started=NOW,
            finished=NOW + timedelta(seconds=n), ok=True,
        ))

    entries = journal.recent(redis, 2)

    assert [e.reason for e in entries] == ['run 2', 'run 1']
    assert entries[0].seconds == 2


def test_force_pause_and_campaign(redis: Redis) -> None:
    control.force(redis, kinds.MARKET_REFRESH, 'all')
    control.pause(redis, kinds.MARKET_HISTORIES)
    control.save_campaign(redis, control.Campaign(
        kind=kinds.MARKET_FORECAST, started_at=NOW, after_id=12, done=3, counts={'ok': 3}))

    assert control.forced(redis) == {kinds.MARKET_REFRESH: 'all'}
    assert control.paused(redis) == frozenset({kinds.MARKET_HISTORIES})
    campaign = control.read_campaign(redis, kinds.MARKET_FORECAST)
    assert (campaign.after_id, campaign.done, campaign.counts) == (12, 3, {'ok': 3})

    control.clear_force(redis, kinds.MARKET_REFRESH)
    control.clear_campaign(redis, kinds.MARKET_FORECAST)
    assert control.forced(redis) == {}
    assert control.campaigns(redis) == {}
