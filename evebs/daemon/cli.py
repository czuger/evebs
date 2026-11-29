"""Command line of the daemon: ``python -m evebs.daemon``."""

import argparse
import logging
import os
import signal
import socket
import threading
from datetime import timedelta
from types import FrameType

from redis.exceptions import LockError, RedisError

from evebs.core.config import setup_process_logging
from evebs.core.db import create_db_app
from evebs.core.jobs import keys, kinds, state
from evebs.core.redis_client import connect
from evebs.daemon.daemon import Daemon
from evebs.daemon.heartbeat import Heartbeat
from evebs.daemon.planner import Unit
from evebs.daemon.schedule import Settings

logger = logging.getLogger('evebs.daemon')


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Read the daemon's switches.

    Args:
        argv: Arguments without the program name; defaults to ``sys.argv``.
    """
    parser = argparse.ArgumentParser(
        prog='python -m evebs.daemon',
        description='Run evebs background work: character syncs requested from the web app '
                    'and the scheduled market jobs.')
    parser.add_argument('-o', '--once', action='store_true',
                        help='Run everything that is due, then exit.')
    parser.add_argument('-q', '--requests-only', action='store_true',
                        help='With --once: only serve waiting requests.')
    parser.add_argument('-n', '--no-schedule', action='store_true',
                        help='Never run scheduled jobs (serve requests only).')
    parser.add_argument('-u', '--unit', choices=kinds.SCHEDULED_KINDS,
                        help='Run this scheduled job now (all its slices), then exit.')
    parser.add_argument('-r', '--regions', choices=('hub', 'all'), default='hub',
                        help='With --unit market_refresh: region scope (default: hub).')
    parser.add_argument('-i', '--market-interval', type=int, default=15, metavar='MINUTES',
                        help='Minutes between two market refreshes (default: 15).')
    parser.add_argument('-F', '--forecast-hour', type=int, default=3, choices=range(24), metavar='HOUR',
                        help='UTC hour of the nightly history/forecast slot (default: 3).')
    parser.add_argument('-v', '--verbose', action='store_true', help='Log at DEBUG level.')
    return parser.parse_args(argv)


def _stop_on_signals(stop: threading.Event) -> None:
    """First SIGTERM/SIGINT: finish the current unit then stop. Second: default (kill)."""
    def handler(signum: int, _frame: FrameType | None) -> None:
        logger.info('Signal %s received: stopping after the current unit.', signum)
        stop.set()
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        signal.signal(signal.SIGINT, signal.SIG_DFL)

    signal.signal(signal.SIGTERM, handler)
    signal.signal(signal.SIGINT, handler)


def _run_unit(daemon: Daemon, kind: str, regions: str) -> bool:
    """Run one scheduled job to completion (every slice).

    Returns:
        Whether every slice succeeded.
    """
    options = {'regions': regions} if kind == kinds.MARKET_REFRESH else {}
    unit = Unit(kind=kind, reason='lancé en ligne de commande', options=options)
    while not daemon.stop.is_set():
        outcome = daemon.execute(unit)
        if not outcome.ok:
            return False
        if outcome.finished:
            return True
    return False


def main(argv: list[str] | None = None) -> int:
    """Take the instance lock and run the daemon.

    Args:
        argv: Arguments without the program name; defaults to ``sys.argv``.

    Returns:
        Process exit code.
    """
    args = parse_args(argv)
    setup_process_logging('daemon', verbose=args.verbose)
    settings = Settings(
        market_interval=timedelta(minutes=args.market_interval),
        forecast_hour=args.forecast_hour,
        scheduled=not args.no_schedule,
    )

    redis = connect()
    lock = redis.lock(keys.LOCK, timeout=state.LOCK_TTL, thread_local=False)
    if not lock.acquire(blocking=False):
        logger.error('Another daemon holds the Redis lock (%s); exiting.', keys.LOCK)
        return 1

    daemon = Daemon(redis, settings=settings)
    heartbeat = Heartbeat(redis, lock, daemon.stop)
    heartbeat.start()
    _stop_on_signals(daemon.stop)
    code = 0
    try:
        with create_db_app().app_context():
            if args.unit:
                daemon.start(os.getpid(), socket.gethostname())
                code = 0 if _run_unit(daemon, args.unit, args.regions) else 1
            elif args.once:
                daemon.start(os.getpid(), socket.gethostname())
                count = daemon.run_until_idle(only_requests=args.requests_only)
                logger.info('Ran %d unit(s).', count)
            else:
                daemon.run(os.getpid(), socket.gethostname())
    finally:
        daemon.stop.set()
        heartbeat.join(timeout=5)
        try:
            state.stopped(redis)
        except RedisError:
            logger.warning('Could not record the stop in Redis.')
        try:
            lock.release()
        except LockError:
            logger.warning('The Redis lock was already lost.')
        redis.close()
    return code
