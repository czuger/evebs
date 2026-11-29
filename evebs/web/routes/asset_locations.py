"""Inventory locations shared by asset and industry screens."""

from evebs.core.models import (
    UniverseStation,
    UniverseStructure,
    UnknownStructure,
    UserAsset,
)


def user_asset_locations(user_id: int) -> tuple[list[UniverseStation], list[UniverseStructure], list[UnknownStructure]]:
    """The stations / known structures / unknown structures where a user holds assets.

    Args:
        user_id: Database ID of the character.

    Returns:
        Stations, known structures, and unresolved structures.
    """
    stations = (UniverseStation.query
                .join(UserAsset, UserAsset.universe_station_id == UniverseStation.id)
                .filter(UserAsset.user_id == user_id).distinct().all())
    known_structures = (UniverseStructure.query
                        .join(UserAsset, UserAsset.universe_structure_id == UniverseStructure.id)
                        .filter(UserAsset.user_id == user_id).distinct().all())
    unknown_structures = (UnknownStructure.query
                          .join(UserAsset, UserAsset.universe_structure_id == UnknownStructure.id)
                          .filter(UserAsset.user_id == user_id).distinct().all())
    return stations, known_structures, unknown_structures
