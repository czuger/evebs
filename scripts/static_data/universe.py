"""Import regions, systems, stations, and trade hub settings."""


from flask_sqlalchemy import SQLAlchemy

from evebs.core.models import (
    UniverseConstellation,
    UniverseRegion,
    UniverseStation,
    UniverseSystem,
)
from scripts.static_data import source
from scripts.static_data.progress import (
    COMMIT_EVERY,
    PROGRESS_EVERY,
    _fmt,
    _progress,
    _step,
)
from scripts.static_data.source import _en

TRADE_HUBS = [
    ('Jita',      30000142, '10000002', False),  # The Forge
    ('Amarr',     30002187, '10000043', False),  # Domain
    ('Dodixie',   30002659, '10000032', False),  # Sinq Laison
    ('Hek',       30002053, '10000042', False),  # Metropolis
    ('Rens',      30002510, '10000030', False),  # Heimatar
    ('Perimeter', 30000144, '10000002', True),   # The Forge (inner – near Jita)
    ('Amamake',   30002537, '10000030', False),  # Heimatar (low-sec)
]


def seed_regions(db: SQLAlchemy, UniverseRegion: type[UniverseRegion]) -> None:
    """Import regional identifiers and names.

    Args:
        db: Application database extension used for the import.
        UniverseRegion: ORM model for the region table.
    """
    done = _step('Regions  (mapRegions.jsonl → UniverseRegion)')

    existing_ur = {ur.id: ur for ur in UniverseRegion.query.all()}
    print(f'    existing: {_fmt(len(existing_ur))} UniverseRegion')
    new_ur = upd_ur = 0

    for obj in source.read_records('mapRegions.jsonl'):
        region_id = obj['_key']
        name      = _en(obj)

        ur = existing_ur.get(region_id)
        if ur:
            ur.name = name
            upd_ur += 1
        else:
            ur = UniverseRegion(id=region_id, name=name)
            db.session.add(ur)
            existing_ur[region_id] = ur
            new_ur += 1

    db.session.commit()
    done(f'UniverseRegion: {_fmt(new_ur)} new, {_fmt(upd_ur)} updated')


def _seed_constellations(
    db: SQLAlchemy, UniverseConstellation: type[UniverseConstellation], UniverseRegion: type[UniverseRegion],
) -> None:
    """Add constellations only when their parent region exists.

    Args:
        db: Database extension used to persist the import.
        UniverseConstellation: Model receiving the constellation records.
        UniverseRegion: Model used to validate the source region IDs.
    """
    done_c = _step('Constellations  (mapConstellations.jsonl → UniverseConstellation)')
    region_ids = {ur.id for ur in UniverseRegion.query.all()}
    existing_c = {uc.id: uc for uc in UniverseConstellation.query.all()}
    print(f'    existing: {_fmt(len(existing_c))} UniverseConstellation  |  '
          f'region count: {_fmt(len(region_ids))}')
    new_c = upd_c = skip_c = 0

    for obj in source.read_records('mapConstellations.jsonl'):
        const_id  = obj['_key']
        name      = _en(obj)
        region_id = obj.get('regionID')
        if not region_id or region_id not in region_ids:
            skip_c += 1
            continue

        uc = existing_c.get(const_id)
        if uc:
            uc.name = name
            uc.universe_region_id = region_id
            upd_c += 1
        else:
            uc = UniverseConstellation(
                id=const_id,
                name=name,
                universe_region_id=region_id,
            )
            db.session.add(uc)
            existing_c[const_id] = uc
            new_c += 1

    db.session.commit()
    done_c(f'UniverseConstellation: {_fmt(new_c)} new, {_fmt(upd_c)} updated, '
           f'{_fmt(skip_c)} skipped (no region)')


def _seed_systems(
    db: SQLAlchemy, UniverseConstellation: type[UniverseConstellation], UniverseSystem: type[UniverseSystem],
) -> None:
    """Store systems with security attributes under known constellations.

    Args:
        db: Database extension used to persist the import.
        UniverseConstellation: Model used to validate the parent IDs.
        UniverseSystem: Model receiving the system records.
    """
    done_s = _step('Solar systems  (mapSolarSystems.jsonl → UniverseSystem)')
    const_ids  = {uc.id for uc in UniverseConstellation.query.all()}
    existing_s = {us.id: us for us in UniverseSystem.query.all()}
    print(f'    existing: {_fmt(len(existing_s))} UniverseSystem  |  '
          f'constellation count: {_fmt(len(const_ids))}')
    new_s = upd_s = skip_s = 0

    for obj in source.read_records('mapSolarSystems.jsonl'):
        system_id = obj['_key']
        name      = _en(obj)
        const_id  = obj.get('constellationID')
        if not const_id or const_id not in const_ids:
            skip_s += 1
            continue

        fields = {
            'name': name, 'security_status': obj.get('securityStatus', 0.0),
            'security_class': obj.get('securityClass'), 'star_id': obj.get('starID'),
            'universe_constellation_id': const_id,
        }
        system = existing_s.get(system_id)
        if system is None:
            system = UniverseSystem(id=system_id, **fields)
            db.session.add(system)
            existing_s[system_id] = system
            new_s += 1
        else:
            for field, value in fields.items():
                setattr(system, field, value)
            upd_s += 1

        processed = new_s + upd_s
        if processed % COMMIT_EVERY == 0:
            db.session.flush()
        if processed % PROGRESS_EVERY == 0:
            _progress(processed, 'solar systems')

    db.session.commit()
    done_s(f'UniverseSystem: {_fmt(new_s)} new, {_fmt(upd_s)} updated, '
           f'{_fmt(skip_s)} skipped  |  {_fmt(new_s + upd_s)} total processed')


def seed_universe(
    db: SQLAlchemy, UniverseConstellation: type[UniverseConstellation],
    UniverseSystem: type[UniverseSystem], UniverseRegion: type[UniverseRegion],
) -> None:
    """Load the constellation hierarchy before importing the solar systems.

    Args:
        db: Database extension used to persist the import.
        UniverseConstellation: ORM model for constellations.
        UniverseSystem: ORM model for solar systems.
        UniverseRegion: ORM model for regions.
    """
    _seed_constellations(db, UniverseConstellation, UniverseRegion)
    _seed_systems(db, UniverseConstellation, UniverseSystem)


def seed_stations(db: SQLAlchemy, UniverseStation: type[UniverseStation], UniverseSystem: type[UniverseSystem]) -> None:
    """Seed NPC station identifiers in known solar systems.

    Args:
        db: Application database extension used for the import.
        UniverseStation: ORM model for NPC stations.
        UniverseSystem: ORM model for solar systems.
    """
    done = _step('NPC stations  (npcStations.jsonl → UniverseStation)')
    system_ids = {us.id for us in UniverseSystem.query.all()}
    existing   = {st.id: st for st in UniverseStation.query.all()}
    print(f'    existing: {_fmt(len(existing))} UniverseStation  |  '
          f'system count: {_fmt(len(system_ids))}')
    new = updated = skipped = 0

    for obj in source.read_records('npcStations.jsonl'):
        station_id = obj['_key']
        system_id  = obj.get('solarSystemID')
        if not system_id or system_id not in system_ids:
            skipped += 1
            continue

        st = existing.get(station_id)
        if st:
            st.universe_system_id = system_id
            updated += 1
        else:
            st = UniverseStation(
                id=station_id,
                name='',
                office_rental_cost=0.0,
                universe_system_id=system_id,
            )
            db.session.add(st)
            existing[station_id] = st
            new += 1

    db.session.commit()
    done(f'UniverseStation: {_fmt(new)} new, {_fmt(updated)} updated, '
         f'{_fmt(skipped)} skipped (no system)')


def seed_trade_hubs(db: SQLAlchemy, UniverseSystem: type[UniverseSystem]) -> None:
    """Mark predefined trade centers and nearby systems.

    Args:
        db: Application database extension used for the import.
        UniverseSystem: ORM model for solar systems.
    """
    done = _step('Trade hubs  (hardcoded list → UniverseSystem.trade_hub)')
    existing = {us.id: us for us in UniverseSystem.query.all()}
    print(f'    existing: {_fmt(len(existing))} UniverseSystem rows  |  seeding {len(TRADE_HUBS)} trade hubs')
    updated = skipped = 0

    for name, system_id, region_id, inner in TRADE_HUBS:
        us = existing.get(system_id)
        if us is None:
            print(f'    WARNING: UniverseSystem id={system_id} ({name}) not found — run --universe first')
            skipped += 1
            continue
        us.trade_hub = True
        us.is_inner = inner
        updated += 1

    db.session.commit()
    done(f'UniverseSystem trade_hub: {_fmt(updated)} updated, {_fmt(skipped)} skipped')
