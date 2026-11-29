from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from flask_sqlalchemy import SQLAlchemy
from redis import Redis

from evebs.core.jobs import control, kinds
from evebs.core.models import LastUpdate, User
from evebs.daemon.planner import Unit
from evebs.daemon.schedule import Settings
from evebs.daemon.units import (
    DEFAULT_UNITS,
    LOCKED,
    NO_CREDENTIALS,
    UnitContext,
    _sliced,
    market_refresh,
)
from tests.factories import (
    make_universe_constellation,
    make_universe_region,
    make_universe_station,
    make_universe_system,
)

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)


def _ctx(redis: Redis, settings: Settings | None = None) -> tuple[UnitContext, list[str]]:
    progress: list[str] = []
    return UnitContext(redis=redis, now=NOW, settings=settings or Settings(), progress=progress.append), progress


def _unit(kind: str, user: User | None) -> Unit:
    return Unit(kind=kind, reason='test', request_id=1, user_id=user.id if user else None)


def test_sync_of_unknown_character_fails(db: SQLAlchemy, redis: Redis) -> None:
    ctx, _ = _ctx(redis)

    outcome = DEFAULT_UNITS[kinds.ASSETS_SYNC](ctx, Unit(kind=kinds.ASSETS_SYNC, reason='t', request_id=1, user_id=999))

    assert not outcome.ok
    assert outcome.message == 'Personnage introuvable.'


def test_sync_of_locked_character_is_refused(db: SQLAlchemy, redis: Redis, user: User) -> None:
    user.locked = True
    db.session.commit()
    ctx, _ = _ctx(redis)

    outcome = DEFAULT_UNITS[kinds.ORDERS_SYNC](ctx, _unit(kinds.ORDERS_SYNC, user))

    assert (outcome.ok, outcome.message) == (False, LOCKED)


def test_sync_without_credentials_asks_to_log_in_again(db: SQLAlchemy, redis: Redis, user: User) -> None:
    user.renew_token = None
    db.session.commit()
    ctx, _ = _ctx(redis)

    outcome = DEFAULT_UNITS[kinds.INDUSTRY_JOBS_SYNC](ctx, _unit(kinds.INDUSTRY_JOBS_SYNC, user))

    assert (outcome.ok, outcome.message) == (False, NO_CREDENTIALS)


def test_orders_sync_updates_the_character(db: SQLAlchemy, redis: Redis, user: User) -> None:
    ctx, _ = _ctx(redis)
    order = {'order_id': 1, 'type_id': 34, 'location_id': 60003760, 'price': 10.0,
             'volume_remain': 1, 'volume_total': 1, 'is_buy_order': False,
             'issued': '2026-11-29T10:00:00Z', 'region_id': 10000002, 'duration': 90}
    with patch('evebs.core.esi.client.EsiClient.get_all_pages', return_value=[order]), \
         patch('evebs.core.esi.client.EsiClient.set_auth_token', return_value=True):
        outcome = DEFAULT_UNITS[kinds.ORDERS_SYNC](ctx, _unit(kinds.ORDERS_SYNC, user))

    assert outcome.ok
    assert outcome.message == 'Les ordres ont été synchronisés.'
    assert db.session.get(User, user.id).last_orders_download is not None


def test_location_sync_stores_the_station(db: SQLAlchemy, redis: Redis, user: User) -> None:
    region = make_universe_region(db)
    system = make_universe_system(db, make_universe_constellation(db, region))
    station = make_universe_station(db, system)
    db.session.commit()
    ctx, _ = _ctx(redis)
    with patch('evebs.core.esi.client.EsiClient.get_page', return_value={'station_id': station.id}), \
         patch('evebs.core.esi.client.EsiClient.set_auth_token', return_value=True):
        outcome = DEFAULT_UNITS[kinds.LOCATION_SYNC](ctx, _unit(kinds.LOCATION_SYNC, user))

    assert outcome.ok
    assert db.session.get(User, user.id).current_location_station_id == station.id


def test_location_sync_when_not_docked(db: SQLAlchemy, redis: Redis, user: User) -> None:
    ctx, _ = _ctx(redis)
    with patch('evebs.core.esi.client.EsiClient.get_page', return_value={'solar_system_id': 1}), \
         patch('evebs.core.esi.client.EsiClient.set_auth_token', return_value=True):
        outcome = DEFAULT_UNITS[kinds.LOCATION_SYNC](ctx, _unit(kinds.LOCATION_SYNC, user))

    assert (outcome.ok, outcome.message) == (False, 'Votre personnage n’est pas amarré à une station.')


def test_sliced_unit_walks_the_cursor_then_finishes(redis: Redis) -> None:
    items = [3, 5, 8, 13, 21]
    calls = []

    def run_slice(after_id: int, size: int) -> tuple[dict[str, int], int | None]:
        calls.append(after_id)
        chunk = [i for i in items if i > after_id][:size]
        return ({'ok': len(chunk)} if chunk else {}), (chunk[-1] if chunk else None)

    unit_fn = _sliced(kinds.MARKET_FORECAST, lambda settings: 2, run_slice)
    ctx, _ = _ctx(redis)
    unit = Unit(kind=kinds.MARKET_FORECAST, reason='test')

    outcomes = [unit_fn(ctx, unit) for _ in range(4)]

    assert calls == [0, 5, 13, 21]
    assert [o.finished for o in outcomes] == [False, False, False, True]
    assert all(o.ok for o in outcomes)
    assert 'Terminé : 5 objets' in outcomes[-1].message
    assert control.read_campaign(redis, kinds.MARKET_FORECAST) is None


def test_market_refresh_runs_every_step_and_marks_all_regions(redis: Redis) -> None:
    ctx, progress = _ctx(redis)
    stats = {'created': 1, 'updated': 2, 'deleted': 0, 'sales_created': 3}
    with patch('evebs.daemon.units.download_public_orders', return_value=stats) as download, \
         patch('evebs.daemon.units.update_jita_min_prices') as jita, \
         patch('evebs.daemon.units.refresh_blueprint_manufacturing_costs') as costs, \
         patch('evebs.daemon.units.refresh_forecast_mvs') as views:
        outcome = market_refresh(ctx, Unit(kind=kinds.MARKET_REFRESH, reason='t', options={'regions': 'all'}))

    download.assert_called_once_with(regions='all')
    assert jita.called and costs.called and views.called
    assert outcome.ok
    assert outcome.marks == (kinds.MARKET_REFRESH_ALL,)
    assert progress == ['ordres', 'prix Jita', 'coûts des plans', 'vues de prévision']


def test_market_refresh_on_hubs_does_not_mark_all_regions(redis: Redis) -> None:
    ctx, _ = _ctx(redis)
    with patch('evebs.daemon.units.download_public_orders', return_value=None), \
         patch('evebs.daemon.units.update_jita_min_prices'), \
         patch('evebs.daemon.units.refresh_blueprint_manufacturing_costs'), \
         patch('evebs.daemon.units.refresh_forecast_mvs'):
        outcome = market_refresh(ctx, Unit(kind=kinds.MARKET_REFRESH, reason='t'))

    assert outcome.marks == ()


def test_naive_times_are_not_mixed(db: SQLAlchemy) -> None:
    """LastUpdate hands back aware UTC so the schedule can compare it with the clock."""

    LastUpdate.set(kinds.MARKET_REFRESH, at=NOW - timedelta(minutes=3))

    assert LastUpdate.times((kinds.MARKET_REFRESH,))[kinds.MARKET_REFRESH] == NOW - timedelta(minutes=3)
