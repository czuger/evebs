import threading
from datetime import timedelta

from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from redis import Redis
from sqlalchemy.exc import SQLAlchemyError

from evebs.core.esi.errors import EsiError
from evebs.core.jobs import control, journal, keys, kinds, state
from evebs.core.jobs import requests as req
from evebs.core.models import LastUpdate
from evebs.daemon.daemon import Daemon
from evebs.daemon.planner import Unit
from evebs.daemon.schedule import LAST_UPDATE_KEYS, Settings
from evebs.daemon.units import Outcome, UnitContext
from tests.daemon.fakes import START, FakeClock, Recorder

REQUESTS_ONLY = Settings(scheduled=False)


def _daemon(redis: Redis, units: dict, settings: Settings = REQUESTS_ONLY, clock: FakeClock | None = None,
            wake=None) -> Daemon:
    return Daemon(redis, units=units, clock=clock or FakeClock(), settings=settings,
                  wake=wake or (lambda timeout: False))


def _fresh_schedule(clock: FakeClock) -> None:
    """Mark every scheduled job as just done so only what a test sets up is due."""
    for key in LAST_UPDATE_KEYS:
        LastUpdate.set(key, at=clock.now())


def test_runs_a_request_and_notifies(db: SQLAlchemy, redis: Redis) -> None:
    rec = Recorder()
    request_id = req.submit(redis, kinds.ASSETS_SYNC, user_id=7).request.id
    daemon = _daemon(redis, {kinds.ASSETS_SYNC: rec.ok('Les biens ont été synchronisés.')})

    assert daemon.run_until_idle() == 1

    assert rec.calls[0].request_id == request_id
    done = req.get(redis, request_id)
    assert done.status == req.DONE
    assert done.message == 'Les biens ont été synchronisés.'
    assert [r.id for r in req.pop_notifications(redis, 7)] == [request_id]
    entry = journal.recent(redis, 1)[0]
    assert (entry.kind, entry.ok, entry.request_id) == (kinds.ASSETS_SYNC, True, request_id)


def test_request_runs_before_due_market_refresh(db: SQLAlchemy, redis: Redis) -> None:
    clock = FakeClock()
    _fresh_schedule(clock)
    LastUpdate.set(kinds.MARKET_REFRESH, at=clock.now() - timedelta(hours=1))
    rec = Recorder()
    req.submit(redis, kinds.ORDERS_SYNC, user_id=7)
    daemon = _daemon(redis, {kinds.ORDERS_SYNC: rec.ok(), kinds.MARKET_REFRESH: rec.ok()},
                     settings=Settings(), clock=clock)

    daemon.run_until_idle()

    assert rec.kinds == [kinds.ORDERS_SYNC, kinds.MARKET_REFRESH]


def test_failing_unit_marks_request_failed_and_loop_goes_on(db: SQLAlchemy, redis: Redis) -> None:
    rec = Recorder()
    first = req.submit(redis, kinds.ASSETS_SYNC, user_id=7).request.id
    second = req.submit(redis, kinds.ORDERS_SYNC, user_id=7).request.id
    daemon = _daemon(redis, {kinds.ASSETS_SYNC: rec.raises(EsiError('boom')), kinds.ORDERS_SYNC: rec.ok()})

    assert daemon.run_until_idle() == 2

    failed = req.get(redis, first)
    assert failed.status == req.FAILED
    assert failed.message == 'La synchronisation des biens a échoué.'
    assert 'boom' in failed.error
    assert req.get(redis, second).status == req.DONE
    assert [e.ok for e in journal.recent(redis)] == [True, False]


def test_database_error_is_rolled_back(db: SQLAlchemy, redis: Redis) -> None:
    rec = Recorder()
    request_id = req.submit(redis, kinds.ASSETS_SYNC, user_id=7).request.id
    daemon = _daemon(redis, {kinds.ASSETS_SYNC: rec.raises(SQLAlchemyError('db down'))})

    daemon.run_until_idle()

    assert req.get(redis, request_id).status == req.FAILED


def test_unknown_kind_fails_the_request(db: SQLAlchemy, redis: Redis) -> None:
    request_id = req.submit(redis, 'mystery', user_id=7).request.id

    _daemon(redis, {}).run_until_idle()

    assert req.get(redis, request_id).status == req.FAILED


def test_progress_is_visible_on_the_request(db: SQLAlchemy, redis: Redis) -> None:
    seen = []

    def unit(ctx: UnitContext, u: Unit) -> Outcome:
        ctx.progress('2/4')
        seen.append(req.get(redis, u.request_id).progress)
        return Outcome(True)

    req.submit(redis, kinds.ASSETS_SYNC, user_id=7)
    _daemon(redis, {kinds.ASSETS_SYNC: unit}).run_until_idle()

    assert seen == ['2/4']


def test_scheduled_success_writes_last_update_and_marks(db: SQLAlchemy, redis: Redis) -> None:
    clock = FakeClock()
    _fresh_schedule(clock)
    LastUpdate.set(kinds.MARKET_REFRESH, at=clock.now() - timedelta(hours=2))
    clock.advance(60)
    rec = Recorder()
    daemon = _daemon(redis, {kinds.MARKET_REFRESH: rec.ok(marks=(kinds.MARKET_REFRESH_ALL,))},
                     settings=Settings(), clock=clock)

    daemon.run_until_idle()

    times = LastUpdate.times((kinds.MARKET_REFRESH, kinds.MARKET_REFRESH_ALL))
    assert times[kinds.MARKET_REFRESH] == clock.now()
    assert times[kinds.MARKET_REFRESH_ALL] == clock.now()
    assert control.paused(redis) == frozenset()


def test_scheduled_failure_pauses_the_job(db: SQLAlchemy, redis: Redis) -> None:
    clock = FakeClock()
    _fresh_schedule(clock)
    before = clock.now() - timedelta(hours=2)
    LastUpdate.set(kinds.MARKET_REFRESH, at=before)
    rec = Recorder()
    daemon = _daemon(redis, {kinds.MARKET_REFRESH: rec.raises(ValueError('bad'))},
                     settings=Settings(), clock=clock)

    assert daemon.run_until_idle() == 1   # paused, so not retried in the same pass

    assert LastUpdate.times((kinds.MARKET_REFRESH,))[kinds.MARKET_REFRESH] == before
    assert control.paused(redis) == frozenset({kinds.MARKET_REFRESH})


def test_unfinished_slice_does_not_write_last_update(db: SQLAlchemy, redis: Redis) -> None:
    clock = FakeClock()
    _fresh_schedule(clock)
    control.save_campaign(redis, control.new_campaign(kinds.MARKET_FORECAST, clock.now()))
    rec = Recorder()
    slices = iter([Outcome(True, finished=False), Outcome(True, finished=False), Outcome(True)])

    def unit(ctx: UnitContext, u: Unit) -> Outcome:
        outcome = next(slices)
        if outcome.finished:
            control.clear_campaign(ctx.redis, kinds.MARKET_FORECAST)
        clock.advance(10)
        return outcome

    start = clock.now()
    daemon = _daemon(redis, {kinds.MARKET_FORECAST: rec.call(unit)}, settings=Settings(), clock=clock)

    assert daemon.run_until_idle() == 3
    assert LastUpdate.times((kinds.MARKET_FORECAST,))[kinds.MARKET_FORECAST] == start + timedelta(seconds=20)


def test_forced_run_is_consumed(db: SQLAlchemy, redis: Redis) -> None:
    clock = FakeClock()
    _fresh_schedule(clock)
    control.force(redis, kinds.MARKET_REFRESH, 'all')
    rec = Recorder()

    _daemon(redis, {kinds.MARKET_REFRESH: rec.ok()}, settings=Settings(), clock=clock).run_until_idle()

    assert [u.options for u in rec.calls] == [{'regions': 'all'}]
    assert control.forced(redis) == {}


def test_start_recovers_running_requests_and_drops_legacy_keys(db: SQLAlchemy, redis: Redis) -> None:
    request_id = req.submit(redis, kinds.ASSETS_SYNC, user_id=7).request.id
    req.start(redis, request_id)
    redis.set('assets_sync:7', 'running')
    redis.set('refresh_market_data:run_count', 3)

    _daemon(redis, {}).start(pid=1, host='test')

    assert req.get(redis, request_id).status == req.WAITING
    assert not redis.exists('assets_sync:7', 'refresh_market_data:run_count')
    assert state.read(redis).pid == 1


def test_idle_wait_publishes_schedule(db: SQLAlchemy, redis: Redis) -> None:
    clock = FakeClock()
    _fresh_schedule(clock)
    daemon = _daemon(redis, {}, settings=Settings(), clock=clock)

    seconds = daemon.step()

    assert seconds == 300   # never idle longer than IDLE_WAIT, even if nothing is due sooner
    current = state.read(redis)
    assert current.status == state.Status.WAITING
    assert current.until == START + timedelta(minutes=5)
    assert current.schedule[kinds.MARKET_REFRESH] == (START + timedelta(minutes=15)).isoformat()


def test_wait_returns_when_a_request_rings(db: SQLAlchemy, redis: Redis) -> None:
    clock = FakeClock()
    calls = []

    def wake(timeout: float) -> bool:
        calls.append(timeout)
        clock.advance(timeout)
        return len(calls) == 3

    _daemon(redis, {}, clock=clock, wake=wake).wait(60)

    assert calls == [2.0, 2.0, 2.0]


def test_wait_gives_up_at_the_deadline(db: SQLAlchemy, redis: Redis) -> None:
    clock = FakeClock()

    def wake(timeout: float) -> bool:
        clock.advance(timeout)
        return False

    _daemon(redis, {}, clock=clock, wake=wake).wait(5)

    assert clock.monotonic() == 5


def test_run_stops_on_stop_event(app: Flask, db: SQLAlchemy, redis: Redis) -> None:
    rec = Recorder()
    req.submit(redis, kinds.ASSETS_SYNC, user_id=7)
    daemon = _daemon(redis, {kinds.ASSETS_SYNC: rec.ok()})
    daemon.wake = lambda timeout: daemon.stop.set() or False

    def run() -> None:
        with app.app_context():
            daemon.run(1, 'test')

    thread = threading.Thread(target=run)
    thread.start()
    thread.join(timeout=10)

    assert not thread.is_alive()
    assert rec.kinds == [kinds.ASSETS_SYNC]
    assert state.read(redis).status == state.Status.STOPPED


def test_wake_up_on_real_redis_submit(db: SQLAlchemy, redis: Redis) -> None:
    daemon = Daemon(redis, units={}, settings=REQUESTS_ONLY)
    req.submit(redis, kinds.ASSETS_SYNC, user_id=7)

    clock = FakeClock()
    daemon.clock = clock
    daemon.wait(30)   # returns at once: the submit rang the bell

    assert not redis.exists(keys.WAKE)
