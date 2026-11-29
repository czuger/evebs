"""Kinds of work the daemon knows how to do."""

# Requested by a character from the web app.
ASSETS_SYNC = 'assets_sync'
ORDERS_SYNC = 'orders_sync'
INDUSTRY_JOBS_SYNC = 'industry_jobs_sync'
LOCATION_SYNC = 'location_sync'

USER_KINDS = (ASSETS_SYNC, ORDERS_SYNC, INDUSTRY_JOBS_SYNC, LOCATION_SYNC)

# Run on the daemon's own schedule, in this priority order.
MARKET_REFRESH = 'market_refresh'
MARKET_HISTORIES = 'market_histories'
PROPHET_PARAMS = 'prophet_params'
MARKET_FORECAST = 'market_forecast'

SCHEDULED_KINDS = (MARKET_REFRESH, MARKET_HISTORIES, PROPHET_PARAMS, MARKET_FORECAST)

# Extra LastUpdate key: the last market refresh that covered every region.
MARKET_REFRESH_ALL = 'market_refresh_all'

LABELS = {
    ASSETS_SYNC: 'Synchronisation des biens',
    ORDERS_SYNC: 'Synchronisation des ordres',
    INDUSTRY_JOBS_SYNC: 'Synchronisation des tâches industrielles',
    LOCATION_SYNC: 'Synchronisation de l’emplacement',
    MARKET_REFRESH: 'Rafraîchissement du marché',
    MARKET_HISTORIES: 'Historiques de marché (The Forge)',
    PROPHET_PARAMS: 'Paramètres Prophet',
    MARKET_FORECAST: 'Prévisions Prophet',
}


def label(kind: str) -> str:
    """French label of a kind for pages and logs.

    Args:
        kind: Request or scheduled job kind.
    """
    return LABELS.get(kind, kind)
