"""Resolve a character's current station through ESI."""

from dataclasses import dataclass

from evebs.core.db import db
from evebs.core.esi.client import EsiClient
from evebs.core.models import UniverseStation, User


@dataclass(frozen=True)
class LocationResult:
    """Outcome of a location sync, with the French message for the character."""

    ok: bool
    message: str


def sync_location(user: User) -> LocationResult:
    """Store the station the character is docked in as its current location.

    Args:
        user: Character whose authenticated ESI location is read.
    """
    client = EsiClient(rest_url=f'characters/{user.uid}/location/')
    if not client.set_auth_token(user):
        return LocationResult(False, 'Votre connexion a expiré. Reconnectez-vous.')

    data = client.get_page()
    station_id = data.get('station_id') if data else None
    if not station_id:
        return LocationResult(False, 'Votre personnage n’est pas amarré à une station.')

    station = db.session.get(UniverseStation, station_id)
    if not station:
        return LocationResult(False, 'La station est introuvable.')

    if not station.name:
        info = EsiClient(rest_url=f'universe/stations/{station_id}/').get_page()
        if info and info.get('name'):
            station.name = info['name']

    user.current_location_station_id = station.id
    db.session.commit()
    return LocationResult(True, f'L’emplacement a été synchronisé avec {station.name or station.id}.')
