from collections.abc import Iterable
from datetime import UTC, datetime

from flask import Flask, request

from evebs.core.db import db
from evebs.core.models import EveItem, LastUpdate

_QUALITY_LABELS = {
    'Unknown': 'Inconnue',
    'Very Stable': 'Très stable',
    'Normal': 'Normale',
    'Uncertain': 'Incertaine',
    'Highly Volatile': 'Très volatile',
}


def register(app: Flask) -> None:
    """Expose formatting and navigation helpers to the templates.

    Args:
        app: Web application whose Jinja environment is initialized.
    """
    app.jinja_env.globals.update(
        current_page=_current_page,
        print_isk=print_isk,
        print_pcent=print_pcent,
        print_volume=print_volume,
        safe_multiply=safe_multiply,
        show_last_update=show_last_update,
        meta_title=meta_title,
        now=_database_utc_now,
        prediction_quality=prediction_quality,
        quality_label=quality_label,
        catalog_labels=catalog_labels,
        price_direction_tendency=price_direction_tendency,
    )
    app.jinja_env.filters['isk'] = print_isk
    app.jinja_env.filters['pcent'] = print_pcent
    app.jinja_env.filters['vol'] = print_volume


def catalog_labels(item_ids: Iterable[int]) -> dict[int, str]:
    """Fetch French labels for a page of rows backed by a SQL view.

    Args:
        item_ids: Catalog IDs represented on the current page.

    Returns:
        Labels keyed by type ID, for items with a translation.
    """
    ids = set(item_ids)
    if not ids:
        return {}
    rows = db.session.query(EveItem.id, EveItem.label_fr).filter(
        EveItem.id.in_(ids), EveItem.label_fr.is_not(None),
    )
    return {row.id: row.label_fr for row in rows}


def _database_utc_now() -> datetime:
    """Match the naive UTC timestamps stored in the industry job table."""
    return datetime.now(UTC).replace(tzinfo=None)


def prediction_quality(pct: float | None) -> str:
    """Classify a forecast by the relative spread of its price interval.

    Args:
        pct: Spread expressed as a fraction of the predicted price.

    Returns:
        The stable category key used by the forecast badges.
    """
    if pct is None:
        return 'Unknown'
    if pct < 0.10:
        return 'Very Stable'
    if pct < 0.30:
        return 'Normal'
    if pct < 0.50:
        return 'Uncertain'
    return 'Highly Volatile'


def quality_label(category: str) -> str:
    """Translate a forecast category for display.

    Args:
        category: Category key returned by the forecast classifier.

    Returns:
        French label, with a fallback for an unknown category.
    """
    return _QUALITY_LABELS.get(category, _QUALITY_LABELS['Unknown'])


_PRICE_DIRECTION_TENDENCY = {1: 'up', 2: 'slow_up', -1: 'down', -2: 'slow_down', 0: 'flat'}


def price_direction_tendency(code: int | None) -> str:
    """Select the forecast trend icon from an optional direction code.

    Args:
        code: Direction stored with a Prophet forecast.

    Returns:
        The trend icon key, or an empty string when the direction is unknown.
    """
    return _PRICE_DIRECTION_TENDENCY.get(code, '')


def _current_page(path: str) -> bool:
    """Determine whether the navigation entry is active.

    Args:
        path: Path of the navigation target.
    """
    return request.path == path


AMOUNTS = [
    (1e9, 'B'),
    (1e6, 'M'),
    (1e3, 'K'),
]


def _to_small_number(amount: int | float | None) -> str:
    """Abbreviate large values for dense price and volume tables.

    Args:
        amount: Numeric value or no data.

    Returns:
        A compact number using the K, M, or B unit at the appropriate scale.
    """
    if amount is None:
        return 'N/D'
    if amount == float('inf'):
        return 'N/D'
    for threshold, unit in AMOUNTS:
        if abs(amount) >= threshold:
            scaled = amount / threshold
            if abs(scaled) < 10:
                return f'{scaled:.2f}{unit}'
            elif abs(scaled) < 100:
                return f'{scaled:.1f}{unit}'
            else:
                return f'{scaled:.0f}{unit}'
    if abs(amount) < 10:
        return f'{amount:.2f}'
    elif abs(amount) < 100:
        return f'{amount:.1f}'
    return f'{amount:.0f}'


def print_isk(amount: int | float | None) -> str:
    """Format an amount of ISK for display in a table.

    Args:
        amount: Amount in ISK, if a price is available.
    """
    return _to_small_number(amount)


def print_pcent(amount: int | float | None, multiply: bool = True) -> str:
    """Format a percentage at two decimal places.

    Args:
        amount: Numeric input, if available.
        multiply: Convert a fraction to percentage points before formatting.
    """
    if amount is None:
        return 'N/D'
    val = amount * 100.0 if multiply else amount
    return f'{val:.2f} %'


def print_volume(amount: int | float | None) -> str:
    """Use compact display units for quantities and volumes.

    Args:
        amount: Number of units or volume, if available.
    """
    return _to_small_number(amount)


def safe_multiply(a: int | float | None, b: int | float | None) -> int | float:
    """Preserve unavailable prices when calculating projected totals.

    Args:
        a: First factor, typically the unit price.
        b: Second factor, typically the quantity.

    Returns:
        The product, or positive infinity for the missing-price formatter.
    """
    if a is None or b is None:
        return float('inf')
    return a * b


def show_last_update(update_type: str) -> str:
    """Describe how recently a background job recorded an update.

    Args:
        update_type: Identifier stored in the update heartbeat table.
    """
    record = LastUpdate.query.filter_by(update_type=str(update_type)).first()
    if not record:
        return ''
    last_update = record.updated_at
    now = datetime.now(UTC)
    today = now.date()
    diff_days = (today - last_update.date()).days
    if diff_days == 0:
        date_str = f'aujourd’hui à {last_update.hour} h'
    elif diff_days == 1:
        date_str = f'hier à {last_update.hour} h'
    else:
        date_str = f'il y a {diff_days} jours à {last_update.hour} h'
    return f'Dernière mise à jour : {date_str} UTC'


def meta_title(title: str | None = None) -> str:
    """Add the site context to the page title for browser tabs.

    Args:
        title: Optional title for the current route.
    """
    base = title or 'EveBusinessServer (Beta)'
    return f'{base} - Informations sur le marché d’EVE Online'
