"""The single place where the web app, the daemon and scripts build a Redis client."""

from redis import Redis

from evebs.core.config import Config


def connect(url: str | None = None) -> Redis:
    """Build a Redis client that returns text and fails fast when Redis is down.

    The connection pool is lazy: no network round-trip happens until the first
    command, so building the client at app start-up is safe.

    Args:
        url: Redis URL; defaults to the configured ``Config.REDIS_URL``.
    """
    return Redis.from_url(
        url or Config.REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=5,
        socket_timeout=10,
        health_check_interval=30,
    )
