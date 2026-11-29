from datetime import UTC, datetime

from evebs.core.jobs import kinds
from evebs.core.jobs.requests import WAITING, Request
from evebs.daemon import planner
from evebs.daemon.planner import Snapshot, Unit

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)


def _request(request_id: int, kind: str = kinds.ASSETS_SYNC) -> Request:
    return Request(id=request_id, kind=kind, user_id=7, status=WAITING, submitted_at=NOW)


def test_nothing_to_do() -> None:
    assert planner.choose(Snapshot()) is None


def test_requests_come_before_scheduled_jobs_oldest_first() -> None:
    due = (Unit(kind=kinds.MARKET_REFRESH, reason='échéance'),)
    snapshot = Snapshot(requests=(_request(5), _request(3, kinds.ORDERS_SYNC)), due=due)

    unit = planner.choose(snapshot)

    assert (unit.kind, unit.request_id, unit.user_id) == (kinds.ORDERS_SYNC, 3, 7)
    assert not unit.scheduled
    assert [u.request_id for u in planner.upcoming(snapshot)] == [3, 5, None]


def test_first_due_job_when_no_request() -> None:
    due = (Unit(kind=kinds.MARKET_REFRESH, reason='a'), Unit(kind=kinds.MARKET_FORECAST, reason='b'))

    unit = planner.choose(Snapshot(due=due))

    assert unit.kind == kinds.MARKET_REFRESH
    assert unit.scheduled
