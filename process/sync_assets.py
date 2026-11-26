#!/usr/bin/env python3
"""Synchronize one user's EVE assets in a background process."""

import argparse
import logging
import os
import sys

from redis import Redis, RedisError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import Config, set_logger
from esi.download_my_assets import DownloadMyAssets
from evebs import create_db_app
from evebs.extensions import db
from evebs.models import User

logger = logging.getLogger('assets_sync')


def sync_assets(user: User, redis: Redis) -> None:
    """Refresh a user's assets and report the outcome to the web app.

    Args:
        user: Character whose assets should be synchronized.
        redis: Redis client used for job status and browser notifications.
    """
    status_key = f'assets_sync:{user.id}'
    redis.set(status_key, 'running', ex=300)
    logger.info('Assets sync started for user %s (%s)', user.id, user.name)
    completed = False
    try:
        DownloadMyAssets().update(user)
        redis.set(status_key, 'done', ex=30)
        completed = True
    finally:
        if not completed:
            try:
                with redis.pipeline() as pipeline:
                    pipeline.set(status_key, 'error', ex=30)
                    pipeline.set(f'assets_sync_error:{user.id}', '1', ex=300)
                    pipeline.execute()
            except RedisError:
                logger.exception('Failed to record asset sync failure for user %s', user.id)
            logger.exception('Assets sync failed for user %s', user.id)
    logger.info('Assets sync done for user %s (%s)', user.id, user.name)


def main() -> int:
    """Parse the character ID and start the sync against the configured services.

    Returns:
        Zero on completion or one when the character is missing.
    """
    parser = argparse.ArgumentParser(description='Sync assets for a user in the background.')
    parser.add_argument('-u', '--user-id', type=int, required=True, help='Database ID of the user.')
    args = parser.parse_args()
    set_logger(logger.name)

    with create_db_app().app_context():
        user = db.session.get(User, args.user_id)
        if user is None:
            logger.error('User %s not found — aborting sync', args.user_id)
            return 1
        with Redis.from_url(Config.REDIS_URL) as redis:
            sync_assets(user, redis)
    return 0


if __name__ == '__main__':
    sys.exit(main())
