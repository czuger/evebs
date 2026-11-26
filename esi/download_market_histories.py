import argparse
import os
import sys
import time
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from config import set_logger
from esi.client import EsiClient
from esi.errors import BadRequest, EsiError, NotFound
from esi.esi_client import JSONValue
from evebs import create_db_app
from evebs.extensions import db
from evebs.models import MarketHistory, UniverseRegion

# Dedicated, isolated debug log — logs/download_market_histories.log (does not propagate
# to the console or evebs.log).
logger = set_logger('download_market_histories')

FORGE_REGION_ID = 10000002   # The Forge (Jita) — same id reference_data.py uses
_INSERT_CHUNK = 1000



def _insert(rows: list[dict[str, int | float | date | None]], session: Session | None = None) -> None:
    """Insert MarketHistory rows, skipping any (region_id, type_id, date) already
    stored. Dialect-aware (Postgres prod / SQLite dev); chunked for the bind-param limit.

    Args:
        rows: Normalized ESI history rows ready for SQL insertion.
        session: Database session to use instead of the default Flask session.
    """
    session = session or db.session
    if not rows:
        return
    ins = pg_insert if session.get_bind().dialect.name == 'postgresql' else sqlite_insert
    for i in range(0, len(rows), _INSERT_CHUNK):
        stmt = ins(MarketHistory).on_conflict_do_nothing(
            index_elements=['region_id', 'type_id', 'date'])
        session.execute(stmt, rows[i:i + _INSERT_CHUNK])


def _history_rows(
    records: list[JSONValue], region_id: int, type_id: int,
) -> list[dict[str, int | float | date | None]]:
    """Normalize the daily ESI response for database insertion.

    Args:
        records: JSON rows returned by the history endpoint.
        region_id: Market region for every row in the response.
        type_id: Catalog type requested from the endpoint.

    Returns:
        Rows with valid dates in the market history table's format.
    """
    rows = []
    for record in records:
        if not isinstance(record, dict) or not isinstance(value := record.get('date'), str):
            continue
        try:
            day = date.fromisoformat(value)
        except ValueError:
            continue
        rows.append({
            'region_id': region_id,
            'type_id': type_id,
            'date': day,
            'average': record.get('average'),
            'highest': record.get('highest'),
            'lowest': record.get('lowest'),
            'order_count': record.get('order_count'),
            'volume': record.get('volume'),
        })
    return rows


def _download_type(region: UniverseRegion, type_id: int, session: Session) -> tuple[int, float, float]:
    """Fetch and commit one item's history, skipping types without observations.

    Args:
        region: Region serving the requested market history.
        type_id: Type to download.
        session: Session used to persist the observations.

    Returns:
        Record count, fetch seconds, and insert seconds.
    """
    start = time.perf_counter()
    try:
        records = EsiClient(
            f'markets/{region.id}/history/', params={'type_id': type_id},
        ).get_all_pages()
    except (NotFound, BadRequest):
        logger.debug('[market_history] %s: no history for type %s', region.name, type_id)
        return 0, 0.0, 0.0
    elapsed = time.perf_counter() - start
    rows = _history_rows(records, region.id, type_id)
    start = time.perf_counter()
    _insert(rows, session=session)
    session.commit()
    db_seconds = time.perf_counter() - start
    logger.debug('[market_history] %s: type %s has %s daily records', region.name, type_id, len(rows))
    time.sleep(0.2)
    return len(rows), elapsed, db_seconds


def _download_region(
    region: UniverseRegion, session: Session, index: int, total_regions: int,
) -> tuple[int, float, float, float]:
    """Download and record timing for every marketed type in one region.

    Args:
        region: Source of the type list and history.
        session: Session used to save the records.
        index: Region position in the current run.
        total_regions: Number of regions in the run.

    Returns:
        Row count and timings for type discovery, history fetches, and SQL.
    """
    start = time.perf_counter()
    logger.info('[market_history] [%s/%s] fetching type list for %s', index, total_regions, region.name)
    try:
        type_ids = EsiClient(f'markets/{region.id}/types/').get_all_pages()
    except EsiError as error:
        logger.warning('[market_history] [%s/%s] could not fetch types for %s: %s',
                       index, total_regions, region.name, error)
        return 0, 0.0, 0.0, 0.0

    type_seconds = time.perf_counter() - start
    logger.info('[market_history] [%s/%s] %s: %s types to download',
                index, total_regions, region.name, len(type_ids))
    count = 0
    history_seconds = db_seconds = 0.0
    for type_id in type_ids:
        if not isinstance(type_id, int):
            continue
        records, history_elapsed, db_elapsed = _download_type(region, type_id, session)
        count += records
        history_seconds += history_elapsed
        db_seconds += db_elapsed

    logger.info('[market_history] [%s/%s] %s done — %s types, %s records in %.1fs',
                index, total_regions, region.name, len(type_ids), count, time.perf_counter() - start)
    return count, type_seconds, history_seconds, db_seconds


def download_market_histories(forge_only: bool = False, session: Session | None = None) -> dict[str, int | float]:
    """Fetch missing daily observations for the selected regions.

    Args:
        forge_only: Restrict the download to the Forge region.
        session: Database session to use instead of the default Flask session.

    Returns:
        Counts and timings for the completed download.
    """
    session = session or db.session
    regions = session.query(UniverseRegion).all()
    if forge_only:
        regions = [r for r in regions if r.id == FORGE_REGION_ID]

    logger.info('[market_history] starting — %s region(s)%s',
                len(regions), ' (forge only)' if forge_only else '')

    run_start = time.perf_counter()
    esi_types_s = esi_history_s = db_s = 0.0

    total = 0
    for region_idx, region in enumerate(regions, 1):
        records, type_seconds, history_seconds, db_seconds = _download_region(
            region, session, region_idx, len(regions),
        )
        total += records
        esi_types_s += type_seconds
        esi_history_s += history_seconds
        db_s += db_seconds

    total_elapsed = time.perf_counter() - run_start
    other_s = total_elapsed - esi_types_s - esi_history_s - db_s
    logger.info('[market_history] finished — %s regions, %s records in %.1fs',
                len(regions), total, total_elapsed)
    logger.info('[market_history] timing summary — total %.1fs | ESI /types %.1fs | ESI /history %.1fs | '
                'DB insert+commit %.1fs | other %.1fs | %.0f records/s',
                total_elapsed, esi_types_s, esi_history_s, db_s, other_s,
                total / total_elapsed if total_elapsed else 0)
    return {
        'regions': len(regions), 'records': total, 'elapsed': total_elapsed,
        'esi_types_s': esi_types_s, 'esi_history_s': esi_history_s, 'db_s': db_s,
    }


def main() -> None:
    """Run the market-history importer using the configured database."""
    parser = argparse.ArgumentParser(
        description='Download exact per-region market history from ESI into market_histories.')
    parser.add_argument('-f', '--forge', action='store_true',
                        help='Download The Forge (Jita) region only.')
    args = parser.parse_args()

    with create_db_app().app_context():
        download_market_histories(forge_only=args.forge)


if __name__ == '__main__':
    main()
