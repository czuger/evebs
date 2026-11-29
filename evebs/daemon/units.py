"""What the daemon does for each kind of unit.

Every unit function takes a ``UnitContext`` and the ``Unit`` and returns an
``Outcome``. Exceptions are handled by ``Daemon.carry_out``. Tests pass their
own table instead of ``DEFAULT_UNITS``.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime

from redis import Redis

from evebs.core.db import db
from evebs.core.esi.download_market_histories import download_market_histories
from evebs.core.esi.download_my_assets import DownloadMyAssets
from evebs.core.esi.download_my_industry_jobs import DownloadMyIndustryJobs
from evebs.core.esi.download_my_orders import DownloadMyOrders
from evebs.core.esi.download_public_orders import download as download_public_orders
from evebs.core.esi.location import sync_location
from evebs.core.jobs import control, kinds
from evebs.core.market.compute_prophet_params import prophet_params_slice
from evebs.core.market.market_forecast import forecast_slice
from evebs.core.market.update_blueprints import refresh_blueprint_manufacturing_costs
from evebs.core.market.update_jita_min_prices import update_jita_min_prices
from evebs.core.market.update_price_forecasts import refresh_forecast_mvs
from evebs.core.models import User
from evebs.daemon.planner import Unit
from evebs.daemon.schedule import Settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class UnitContext:
    """What a unit may use besides the database session."""

    redis: Redis
    now: datetime
    settings: Settings
    progress: Callable[[str], None]


@dataclass(frozen=True)
class Outcome:
    """Result of one unit.

    ``finished`` is False for a slice of a longer job that has more to do: the
    job's ``LastUpdate`` is written only when it is True. ``marks`` lists extra
    ``LastUpdate`` keys to write on success.
    """

    ok: bool
    message: str = ''
    error: str = ''
    finished: bool = True
    marks: tuple[str, ...] = field(default_factory=tuple)


UnitFn = Callable[[UnitContext, Unit], Outcome]

NO_CREDENTIALS = 'Votre connexion ESI a expiré. Reconnectez-vous puis relancez la synchronisation.'
LOCKED = 'Votre personnage est verrouillé : la synchronisation est ignorée.'


def _character(unit: Unit) -> User | Outcome:
    """Load the unit's character, or explain why the sync cannot run."""
    user = db.session.get(User, unit.user_id) if unit.user_id is not None else None
    if user is None:
        return Outcome(False, 'Personnage introuvable.', error='unknown user')
    if user.locked:
        return Outcome(False, LOCKED, error='locked')
    if not (user.expires_on and user.token and user.renew_token):
        return Outcome(False, NO_CREDENTIALS, error='no credentials')
    return user


def _sync(update: Callable[[User], None], done_message: str) -> UnitFn:
    """Build a unit that refreshes one kind of character data from ESI."""
    def run(ctx: UnitContext, unit: Unit) -> Outcome:
        user = _character(unit)
        if isinstance(user, Outcome):
            return user
        update(user)
        return Outcome(True, done_message)
    return run


def location_sync(ctx: UnitContext, unit: Unit) -> Outcome:
    """Store the station the character is docked in."""
    user = _character(unit)
    if isinstance(user, Outcome):
        return user
    result = sync_location(user)
    return Outcome(result.ok, result.message, error='' if result.ok else 'location')


def market_refresh(ctx: UnitContext, unit: Unit) -> Outcome:
    """Download public orders, then rebuild Jita prices, blueprint costs and forecast views."""
    scope = unit.options.get('regions', 'hub')
    timings = []

    def step(label: str, fn: Callable[[], object]) -> object:
        ctx.progress(label)
        started = time.perf_counter()
        result = fn()
        timings.append(f'{label} {time.perf_counter() - started:.0f}s')
        return result

    stats = step('ordres', lambda: download_public_orders(regions=scope))
    step('prix Jita', update_jita_min_prices)
    step('coûts des plans', refresh_blueprint_manufacturing_costs)
    step('vues de prévision', refresh_forecast_mvs)
    if stats:
        logger.info('Market refresh (%s): +%d created ~%d updated -%d deleted, %d sales',
                    scope, stats['created'], stats['updated'], stats['deleted'], stats['sales_created'])
    marks = (kinds.MARKET_REFRESH_ALL,) if scope == 'all' else ()
    return Outcome(True, f'Régions : {scope} — ' + ', '.join(timings), marks=marks)


def market_histories(ctx: UnitContext, unit: Unit) -> Outcome:
    """Download The Forge's daily market history."""
    result = download_market_histories(forge_only=True)
    return Outcome(True, f'Historiques : {result}')


def _sliced(kind: str, size: Callable[[Settings], int],
            run_slice: Callable[[int, int], tuple[dict[str, int], int | None]]) -> UnitFn:
    """Build a unit that processes one slice of a long job and keeps its cursor in Redis."""
    def run(ctx: UnitContext, unit: Unit) -> Outcome:
        campaign = control.read_campaign(ctx.redis, kind) or control.new_campaign(kind, ctx.now)
        counts, last_id = run_slice(campaign.after_id, size(ctx.settings))
        if last_id is None:
            control.clear_campaign(ctx.redis, kind)
            return Outcome(True, f'Terminé : {campaign.done} objets — {campaign.counts}')
        merged = dict(campaign.counts)
        for key, value in counts.items():
            merged[key] = merged.get(key, 0) + value
        done = campaign.done + sum(counts.values())
        control.save_campaign(ctx.redis, replace(campaign, after_id=last_id, done=done, counts=merged))
        return Outcome(True, f'{done} objets traités (jusqu’à l’id {last_id})', finished=False)
    return run


prophet_params = _sliced(
    kinds.PROPHET_PARAMS, lambda settings: settings.prophet_params_slice,
    lambda after_id, size: prophet_params_slice(after_id, size),
)

market_forecast = _sliced(
    kinds.MARKET_FORECAST, lambda settings: settings.forecast_slice,
    lambda after_id, size: forecast_slice(after_id, size, logger=logger),
)


DEFAULT_UNITS: dict[str, UnitFn] = {
    kinds.ASSETS_SYNC: _sync(lambda user: DownloadMyAssets().update(user),
                             'Les biens ont été synchronisés.'),
    kinds.ORDERS_SYNC: _sync(lambda user: DownloadMyOrders().update(user),
                             'Les ordres ont été synchronisés.'),
    kinds.INDUSTRY_JOBS_SYNC: _sync(lambda user: DownloadMyIndustryJobs().update(user),
                                    'Les tâches industrielles ont été synchronisées.'),
    kinds.LOCATION_SYNC: location_sync,
    kinds.MARKET_REFRESH: market_refresh,
    kinds.MARKET_HISTORIES: market_histories,
    kinds.PROPHET_PARAMS: prophet_params,
    kinds.MARKET_FORECAST: market_forecast,
}
