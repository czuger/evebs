"""The daemon loop: one thread, one unit at a time.

Each turn reads the waiting requests and the schedule, runs the most urgent
unit, records the outcome (request status, journal, ``LastUpdate``) and, when
idle, waits until the next scheduled unit or until a request rings the bell.

Must run inside a Flask app context (``create_db_app``) for ``db.session``.
"""

import logging
import threading
from collections.abc import Callable
from datetime import datetime, timedelta

from redis import Redis
from redis.exceptions import RedisError
from requests import RequestException
from sqlalchemy.exc import SQLAlchemyError

from evebs.core.db import db
from evebs.core.esi.errors import EsiError
from evebs.core.jobs import control, journal, keys, kinds, state
from evebs.core.jobs import requests as req
from evebs.core.models import LastUpdate
from evebs.daemon import planner, schedule
from evebs.daemon.clock import Clock
from evebs.daemon.planner import Snapshot, Unit
from evebs.daemon.schedule import Settings
from evebs.daemon.units import DEFAULT_UNITS, Outcome, UnitContext, UnitFn

logger = logging.getLogger(__name__)

POLL = 2.0                  # seconds between two checks for a stop while idle
IDLE_WAIT = 300.0           # longest idle wait when nothing is scheduled
REDIS_RETRY = (10.0, 60.0)  # first and longest wait after Redis errors

# Failures a unit may raise without stopping the daemon. Anything else is a bug:
# the process exits, Docker restarts it and ``recover_running`` retries the request once.
UNIT_ERRORS = (EsiError, RequestException, SQLAlchemyError, ValueError, KeyError, RuntimeError, OSError)

FAILED_MESSAGES = {
    kinds.ASSETS_SYNC: 'La synchronisation des biens a échoué.',
    kinds.ORDERS_SYNC: 'La synchronisation des ordres a échoué.',
    kinds.INDUSTRY_JOBS_SYNC: 'La synchronisation des tâches industrielles a échoué.',
    kinds.LOCATION_SYNC: 'La synchronisation de l’emplacement a échoué.',
}


class Daemon:
    """Runs requests and scheduled jobs until ``stop`` is set."""

    def __init__(
        self, redis: Redis, units: dict[str, UnitFn] | None = None, clock: Clock | None = None,
        settings: Settings | None = None, wake: Callable[[float], bool] | None = None,
    ) -> None:
        """Prepare a daemon; nothing runs until ``run`` or ``run_until_idle``.

        Args:
            redis: Redis client shared with the heartbeat thread.
            units: Function per unit kind; defaults to ``DEFAULT_UNITS``.
            clock: Time source; defaults to the real clock.
            settings: Schedule settings.
            wake: Blocks up to N seconds and returns True when a request arrives;
                defaults to a BLPOP on the wake-up list.
        """
        self.redis = redis
        self.units = units if units is not None else DEFAULT_UNITS
        self.clock = clock or Clock()
        self.settings = settings or Settings()
        self.wake = wake or (lambda timeout: req.wait_for_wake(redis, timeout))
        self.stop = threading.Event()

    # Life cycle ---------------------------------------------------------------

    def start(self, pid: int, host: str) -> None:
        """Publish the status and recover requests left running by a crash.

        Args:
            pid: Process id shown on the admin page.
            host: Host or container name shown on the admin page.
        """
        now = self.clock.now()
        state.register(self.redis, pid, host, now=now)
        requeued, failed = req.recover_running(self.redis, now=now)
        if requeued or failed:
            logger.warning('Interrupted requests: requeued %s, failed %s', requeued, failed)
        for pattern in keys.LEGACY_PATTERNS:
            for key in self.redis.scan_iter(match=pattern):
                self.redis.delete(key)

    def run(self, pid: int, host: str) -> None:
        """Loop until ``stop`` is set, surviving Redis outages.

        Args:
            pid: Process id shown on the admin page.
            host: Host or container name shown on the admin page.
        """
        logger.info('Daemon started (pid %s on %s)', pid, host)
        self.start(pid, host)
        retry = REDIS_RETRY[0]
        try:
            while not self.stop.is_set():
                try:
                    self.wait(self.step())
                    retry = REDIS_RETRY[0]
                except RedisError:
                    logger.exception('Redis error; retrying in %.0fs', retry)
                    db.session.rollback()
                    self.stop.wait(retry)
                    retry = min(retry * 2, REDIS_RETRY[1])
        finally:
            try:
                state.stopped(self.redis, now=self.clock.now())
            except RedisError:
                logger.warning('Could not record the stop in Redis.')
            logger.info('Daemon stopped')

    def run_until_idle(self, max_units: int = 1000, only_requests: bool = False) -> int:
        """Run units back to back until none is left, without waiting.

        Args:
            max_units: Safety cap on the number of units.
            only_requests: Ignore the schedule and only serve requests.

        Returns:
            Number of units run.
        """
        count = 0
        while count < max_units and not self.stop.is_set():
            snapshot = self.snapshot()
            if only_requests:
                snapshot = Snapshot(requests=snapshot.requests)
            unit = planner.choose(snapshot)
            if unit is None:
                break
            self.execute(unit)
            count += 1
        return count

    # One turn -----------------------------------------------------------------

    def _inputs(self) -> schedule.Inputs:
        """Read what the schedule depends on."""
        last = LastUpdate.times(schedule.LAST_UPDATE_KEYS)
        db.session.commit()   # end the read transaction; the loop may then idle for minutes
        return schedule.Inputs(
            now=self.clock.now(),
            last=last,
            campaigns=frozenset(control.campaigns(self.redis)),
            paused=control.paused(self.redis),
            forced=control.forced(self.redis),
        )

    def snapshot(self) -> Snapshot:
        """Waiting requests and due scheduled units."""
        inputs = self._inputs()
        return Snapshot(
            requests=tuple(req.waiting(self.redis)),
            due=tuple(schedule.due_units(inputs, self.settings)),
        )

    def step(self) -> float:
        """Run the most urgent unit, if any.

        Returns:
            Seconds to wait before the next turn (0 after running a unit).
        """
        unit = planner.choose(self.snapshot())
        if unit is not None:
            self.execute(unit)
            return 0.0
        return self.idle_wait()

    def idle_wait(self) -> float:
        """Publish the schedule and return the seconds until the next due unit."""
        inputs = self._inputs()
        upcoming = schedule.next_due(inputs, self.settings)
        now = inputs.now
        until = min(upcoming.values(), default=now + timedelta(seconds=IDLE_WAIT))
        until = min(until, now + timedelta(seconds=IDLE_WAIT))
        state.waiting(self.redis, until=until, schedule=upcoming, now=now)
        return max((until - now).total_seconds(), 1.0)

    def wait(self, seconds: float) -> None:
        """Sleep up to ``seconds``, waking early on a request or a stop.

        Args:
            seconds: Longest wait.
        """
        if seconds <= 0:
            return
        deadline = self.clock.monotonic() + seconds
        while not self.stop.is_set():
            left = deadline - self.clock.monotonic()
            if left <= 0 or self.wake(min(POLL, left)):
                return

    # Running a unit -----------------------------------------------------------

    def execute(self, unit: Unit) -> Outcome:
        """Run a unit and record its outcome everywhere it is shown.

        Args:
            unit: Unit chosen by the planner.
        """
        started = self.clock.now()
        if unit.request_id is not None:
            req.start(self.redis, unit.request_id, now=started)
        if unit.scheduled:
            # Consume a forced run, and pause the job until it succeeds: if it
            # crashes the process, the restarted daemon will not rerun it at once.
            control.clear_force(self.redis, unit.kind)
            control.pause(self.redis, unit.kind)
        state.working(self.redis, unit.kind, unit.reason, unit.request_id, now=started)
        logger.info('Start %s (%s)', unit.kind, unit.reason)

        outcome = self.carry_out(unit, started)
        finished = self.clock.now()

        if unit.scheduled and outcome.ok:
            control.resume(self.redis, unit.kind)
            if outcome.finished:
                for mark in (unit.kind, *outcome.marks):
                    LastUpdate.set(mark, at=started)
        if unit.request_id is not None:
            if outcome.ok:
                req.finish(self.redis, unit.request_id, outcome.message, now=finished)
            else:
                req.fail(self.redis, unit.request_id, outcome.message, outcome.error, now=finished)
        journal.record(self.redis, journal.Entry(
            kind=unit.kind, reason=unit.reason, started=started, finished=finished,
            ok=outcome.ok, message=outcome.message or outcome.error,
            request_id=unit.request_id, user_id=unit.user_id,
        ))
        logger.info('End %s: %s in %.1fs — %s', unit.kind, 'ok' if outcome.ok else 'FAILED',
                    (finished - started).total_seconds(), outcome.message or outcome.error)
        db.session.remove()
        return outcome

    def carry_out(self, unit: Unit, started: datetime) -> Outcome:
        """Call the unit function, turning expected failures into a failed outcome.

        Args:
            unit: Unit to run.
            started: Start time handed to the unit.
        """
        fn = self.units.get(unit.kind)
        if fn is None:
            return Outcome(False, 'Type de tâche inconnu.', error=f'unknown kind {unit.kind}')

        def progress(text: str) -> None:
            if unit.request_id is not None:
                req.set_progress(self.redis, unit.request_id, text)

        ctx = UnitContext(redis=self.redis, now=started, settings=self.settings, progress=progress)
        try:
            return fn(ctx, unit)
        except UNIT_ERRORS as exc:
            db.session.rollback()
            logger.exception('Unit %s failed', unit.kind)
            message = FAILED_MESSAGES.get(unit.kind, 'La tâche a échoué.')
            return Outcome(False, message, error=f'{type(exc).__name__}: {exc}')
