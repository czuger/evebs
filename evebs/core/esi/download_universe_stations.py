"""Fetch station names and details from ESI for all stations in the DB."""
import logging
import time

from evebs.core.db import db
from evebs.core.esi.client import EsiClient
from evebs.core.esi.errors import EsiError, NotFound
from evebs.core.models import UniverseStation

logger = logging.getLogger(__name__)


class DownloadUniverseStations:
    def download(self, empty_only: bool = True) -> None:
        """Fill station names and market details from ESI.

        Args:
            empty_only: Restrict the update to stations with missing names.
        """
        query = UniverseStation.query
        if empty_only:
            query = query.filter(UniverseStation.name == '')

        stations = query.all()
        logger.info('Fetching ESI data for %d stations (empty_only=%s)', len(stations), empty_only)

        updated = errors = 0
        for i, station in enumerate(stations, 1):
            client = EsiClient(f'universe/stations/{station.id}/')
            try:
                data = client.get_page()
            except NotFound:
                logger.warning('Station %s not found in ESI', station.id)
                errors += 1
                continue
            except EsiError as error:
                logger.warning('Failed to fetch station %s: %s', station.id, error)
                errors += 1
                continue

            if not data:
                errors += 1
                continue

            station.name = data.get('name', '') or ''
            station.office_rental_cost = data.get('office_rental_cost', 0.0) or 0.0
            station.security_status = data.get('system_security_status')

            updated += 1
            if i % 100 == 0:
                db.session.flush()
                logger.info('  %d / %d done', i, len(stations))

            time.sleep(0.05)

        db.session.commit()
        logger.info('Stations updated: %d, errors: %d', updated, errors)
