"""Tests for DownloadUniverseStations — ESI HTTP mocked, real DB."""
from unittest.mock import MagicMock, patch

from flask_sqlalchemy import SQLAlchemy

from evebs.core.esi.download_universe_stations import DownloadUniverseStations
from evebs.core.esi.esi_client import JSONValue
from tests.factories import (
    make_universe_constellation,
    make_universe_region,
    make_universe_station,
    make_universe_system,
)


def _mock_esi(station_data: dict[str, JSONValue]) -> MagicMock:
    """Mock esi for the test fixture."""
    mock = MagicMock()
    mock.ok = True
    mock.headers = {'x-pages': '1'}
    mock.json.return_value = station_data
    return mock


def _station_data(station_id: int=60003760, name: str='Jita IV - Moon 4 - Caldari Navy Assembly Plant',
                  office_rental_cost: float=10000.0, security: float=0.946) -> dict[str, JSONValue]:
    """Station data for the test fixture."""
    return {
        'station_id': station_id,
        'name': name,
        'office_rental_cost': office_rental_cost,
        'system_security_status': security,
        'solar_system_id': 30000142,
    }


def test_fills_empty_station_name(db: SQLAlchemy) -> None:
    """Cover fills empty station name."""
    ur = make_universe_region(db)
    uc = make_universe_constellation(db, ur)
    us = make_universe_system(db, uc, system_id=30000142)
    st = make_universe_station(db, us, station_id=60003760)
    st.name = ''
    db.session.commit()

    with patch('evebs.core.esi.client.requests.get', return_value=_mock_esi(_station_data())):
        DownloadUniverseStations().download()

    db.session.expire(st)
    assert st.name == 'Jita IV - Moon 4 - Caldari Navy Assembly Plant'
    assert st.office_rental_cost == 10000.0
    assert st.security_status == 0.946


def test_skips_station_with_existing_name_by_default(db: SQLAlchemy) -> None:
    """Cover skips station with existing name by default."""
    ur = make_universe_region(db)
    uc = make_universe_constellation(db, ur)
    us = make_universe_system(db, uc)
    st = make_universe_station(db, us, station_id=60003760)
    st.name = 'Already Named'
    db.session.commit()

    with patch('evebs.core.esi.client.requests.get') as mock_get:
        DownloadUniverseStations().download(empty_only=True)
        mock_get.assert_not_called()

    db.session.expire(st)
    assert st.name == 'Already Named'


def test_updates_all_when_empty_only_false(db: SQLAlchemy) -> None:
    """Cover updates all when empty only false."""
    ur = make_universe_region(db)
    uc = make_universe_constellation(db, ur)
    us = make_universe_system(db, uc, system_id=30000142)
    st = make_universe_station(db, us, station_id=60003760)
    st.name = 'Old Name'
    db.session.commit()

    with patch('evebs.core.esi.client.requests.get', return_value=_mock_esi(_station_data())):
        DownloadUniverseStations().download(empty_only=False)

    db.session.expire(st)
    assert st.name == 'Jita IV - Moon 4 - Caldari Navy Assembly Plant'


def test_handles_esi_not_found(db: SQLAlchemy) -> None:
    """Cover handles esi not found."""
    ur = make_universe_region(db)
    uc = make_universe_constellation(db, ur)
    us = make_universe_system(db, uc)
    st = make_universe_station(db, us, station_id=60003760)
    st.name = ''
    db.session.commit()

    with patch('evebs.core.esi.client.requests.get') as mock_get:
        mock_get.return_value.ok = False
        mock_get.return_value.status_code = 404
        mock_get.return_value.text = 'Not Found'
        mock_get.return_value.headers = {'x-pages': '1'}
        DownloadUniverseStations().download()

    db.session.expire(st)
    assert st.name == ''
