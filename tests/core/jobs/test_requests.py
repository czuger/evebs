from datetime import UTC, datetime, timedelta

from redis import Redis

from evebs.core.jobs import keys, kinds
from evebs.core.jobs import requests as req

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)


def test_submit_queues_a_waiting_request(redis: Redis) -> None:
    submitted = req.submit(redis, kinds.ASSETS_SYNC, user_id=7, now=NOW)

    assert submitted.created
    stored = req.get(redis, submitted.request.id)
    assert stored is not None
    assert stored.status == req.WAITING
    assert stored.kind == kinds.ASSETS_SYNC
    assert stored.user_id == 7
    assert stored.submitted_at == NOW
    assert [r.id for r in req.waiting(redis)] == [stored.id]
    assert req.has_waiting(redis)
    assert req.latest(redis, kinds.ASSETS_SYNC, 7).id == stored.id


def test_submit_twice_returns_the_open_request(redis: Redis) -> None:
    first = req.submit(redis, kinds.ASSETS_SYNC, user_id=7)
    second = req.submit(redis, kinds.ASSETS_SYNC, user_id=7)

    assert not second.created
    assert second.request.id == first.request.id
    assert len(req.waiting(redis)) == 1


def test_submit_dedupes_per_character_and_kind(redis: Redis) -> None:
    req.submit(redis, kinds.ASSETS_SYNC, user_id=7)
    other_user = req.submit(redis, kinds.ASSETS_SYNC, user_id=8)
    other_kind = req.submit(redis, kinds.ORDERS_SYNC, user_id=7)

    assert other_user.created
    assert other_kind.created
    assert len(req.waiting(redis)) == 3


def test_submit_after_finish_creates_a_new_request(redis: Redis) -> None:
    first = req.submit(redis, kinds.ASSETS_SYNC, user_id=7)
    req.start(redis, first.request.id)
    req.finish(redis, first.request.id, 'OK')

    second = req.submit(redis, kinds.ASSETS_SYNC, user_id=7)

    assert second.created
    assert second.request.id != first.request.id


def test_stale_open_pointer_is_replaced(redis: Redis) -> None:
    redis.set(keys.open_request(kinds.ASSETS_SYNC, 7), 999)

    submitted = req.submit(redis, kinds.ASSETS_SYNC, user_id=7)

    assert submitted.created
    assert redis.get(keys.open_request(kinds.ASSETS_SYNC, 7)) == str(submitted.request.id)


def test_start_and_finish_lifecycle(redis: Redis) -> None:
    request_id = req.submit(redis, kinds.ORDERS_SYNC, user_id=7).request.id

    req.start(redis, request_id, now=NOW)
    req.set_progress(redis, request_id, '1/2')
    running = req.get(redis, request_id)
    assert running.status == req.RUNNING
    assert running.started_at == NOW
    assert running.attempts == 1
    assert running.progress == '1/2'
    assert not req.has_waiting(redis)
    assert [r.id for r in req.running(redis)] == [request_id]

    req.finish(redis, request_id, 'Les ordres ont été synchronisés.', now=NOW + timedelta(seconds=3))
    done = req.get(redis, request_id)
    assert done.status == req.DONE
    assert not done.open
    assert done.message == 'Les ordres ont été synchronisés.'
    assert done.finished_at == NOW + timedelta(seconds=3)
    assert req.running(redis) == []
    assert 0 < redis.ttl(keys.request(request_id)) <= req.FINISHED_TTL
    assert not redis.exists(keys.open_request(kinds.ORDERS_SYNC, 7))


def test_fail_records_message_and_error(redis: Redis) -> None:
    request_id = req.submit(redis, kinds.ORDERS_SYNC, user_id=7).request.id
    req.start(redis, request_id)

    req.fail(redis, request_id, 'La synchronisation a échoué.', error='EsiError: boom')

    failed = req.get(redis, request_id)
    assert failed.status == req.FAILED
    assert failed.message == 'La synchronisation a échoué.'
    assert failed.error == 'EsiError: boom'


def test_notifications_are_popped_once(redis: Redis) -> None:
    request_id = req.submit(redis, kinds.ORDERS_SYNC, user_id=7).request.id
    req.start(redis, request_id)
    req.finish(redis, request_id, 'OK')

    first = req.pop_notifications(redis, 7)
    second = req.pop_notifications(redis, 7)

    assert [r.id for r in first] == [request_id]
    assert second == []


def test_recover_running_requeues_then_fails(redis: Redis) -> None:
    request_id = req.submit(redis, kinds.ASSETS_SYNC, user_id=7).request.id
    req.start(redis, request_id)

    requeued, failed = req.recover_running(redis, max_attempts=2)
    assert (requeued, failed) == ([request_id], [])
    assert req.get(redis, request_id).status == req.WAITING
    assert [r.id for r in req.waiting(redis)] == [request_id]

    req.start(redis, request_id)
    requeued, failed = req.recover_running(redis, max_attempts=2)
    assert (requeued, failed) == ([], [request_id])
    assert req.get(redis, request_id).status == req.FAILED
    assert req.waiting(redis) == []


def test_recent_lists_newest_first(redis: Redis) -> None:
    ids = [req.submit(redis, kinds.ASSETS_SYNC, user_id=u).request.id for u in (1, 2, 3)]

    assert [r.id for r in req.recent(redis)] == list(reversed(ids))


def test_wait_for_wake(redis: Redis) -> None:
    assert not req.wait_for_wake(redis, 0.05)

    req.submit(redis, kinds.ASSETS_SYNC, user_id=7)

    assert req.wait_for_wake(redis, 1)
    assert not redis.exists(keys.WAKE)
