"""Background thread keeping the instance lock and the heartbeat fresh.

A unit can run for minutes, longer than the lock's TTL, so the renewal cannot
happen in the main loop. The thread touches Redis only, never the database.
"""

import logging
import threading

from redis import Redis
from redis.exceptions import LockError, RedisError
from redis.lock import Lock

from evebs.core.jobs import state
from evebs.daemon.clock import Clock

logger = logging.getLogger(__name__)


class Heartbeat(threading.Thread):
    """Renews the lock and writes the heartbeat every ``state.HEARTBEAT`` seconds."""

    def __init__(self, redis: Redis, lock: Lock, stop: threading.Event, clock: Clock | None = None,
                 interval: float = state.HEARTBEAT) -> None:
        """Prepare the thread.

        Args:
            redis: Redis client.
            lock: Instance lock held by the daemon.
            stop: Event shared with the daemon; set here if the lock is lost.
            clock: Time source.
            interval: Seconds between two beats.
        """
        super().__init__(name='heartbeat', daemon=True)
        self.redis = redis
        self.lock = lock
        self.stop = stop
        self.clock = clock or Clock()
        self.interval = interval

    def beat(self) -> None:
        """Renew the lock and write the heartbeat once."""
        try:
            self.lock.reacquire()
            state.beat(self.redis, now=self.clock.now())
        except LockError:
            logger.error('The daemon lost its Redis lock; stopping.')
            self.stop.set()
        except RedisError:
            logger.warning('Heartbeat failed (Redis unavailable).', exc_info=True)

    def run(self) -> None:
        """Beat until the daemon stops."""
        while not self.stop.wait(self.interval):
            self.beat()
