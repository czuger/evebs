from types import SimpleNamespace

from flask import Flask, render_template
from flask_sqlalchemy import SQLAlchemy

from evebs.core.models import User
from tests.factories import (
    make_universe_constellation,
    make_universe_region,
    make_universe_station,
    make_universe_system,
)


def _render(app: Flask, **ctx: object) -> str:
    """Render the view directly with an isolated Flask request context."""
    ctx.setdefault('stations', [])
    ctx.setdefault('known_structures', [])
    ctx.setdefault('unknown_structures', [])
    ctx.setdefault('selected_location_id', None)
    ctx.setdefault('locations', [])
    with app.test_request_context('/'):
        return render_template('my_assets/show.html', title='Mes biens', **ctx)


def _asset(quantity: int=5, station_id: int | None=None, structure_id: int | None=None,
           is_blueprint_copy: bool | None=None, location_flag: str | None=None, esi_item_id: int | None=None,
           parent_esi_item_id: int | None=None) -> SimpleNamespace:
    """Asset for the test fixture."""
    return SimpleNamespace(
        quantity=quantity,
        universe_station_id=station_id,
        universe_structure_id=structure_id,
        is_blueprint_copy=is_blueprint_copy,
        location_flag=location_flag,
        esi_item_id=esi_item_id,
        parent_esi_item_id=parent_esi_item_id,
    )


def _item(name: str='Tritanium') -> SimpleNamespace:
    """Item for the test fixture."""
    return SimpleNamespace(name=name, display_name=name)


def test_renders_empty_state(app: Flask, user: User) -> None:
    """The rendered view displays its empty-state message with no matching rows."""
    html = _render(app, user=user, locations=[])
    assert 'Aucun bien.' in html


def test_renders_location_header(app: Flask, user: User) -> None:
    """Render location header in the response."""
    locations = [{'label': 'Jita IV', 'groups': [
        {'container': None, 'rows': [(_asset(), _item('Tritanium Blueprint'))]}
    ]}]
    html = _render(app, user=user, locations=locations)
    assert 'Jita IV' in html
    assert 'Tritanium Blueprint' in html


def test_renders_bpc_type(app: Flask, user: User) -> None:
    """Render bpc type in the response."""
    locations = [{'label': 'Jita', 'groups': [
        {'container': None, 'rows': [(_asset(is_blueprint_copy=True), _item())]}
    ]}]
    html = _render(app, user=user, locations=locations)
    assert 'BPC' in html


def test_renders_bpo_type(app: Flask, user: User) -> None:
    """Render bpo type in the response."""
    locations = [{'label': 'Jita', 'groups': [
        {'container': None, 'rows': [(_asset(is_blueprint_copy=False), _item())]}
    ]}]
    html = _render(app, user=user, locations=locations)
    assert 'BPO' in html


def test_renders_unknown_type(app: Flask, user: User) -> None:
    """Render unknown type in the response."""
    locations = [{'label': 'Jita', 'groups': [
        {'container': None, 'rows': [(_asset(is_blueprint_copy=None), _item())]}
    ]}]
    html = _render(app, user=user, locations=locations)
    assert '—' in html


def test_renders_container_subheader(app: Flask, user: User) -> None:
    """Render container subheader in the response."""
    locations = [{'label': 'Jita', 'groups': [
        {'container': None, 'rows': [(_asset(), _item('Item A'))]},
        {'container': 'Giant Secure Can', 'rows': [(_asset(), _item('Item B'))]},
    ]}]
    html = _render(app, user=user, locations=locations)
    assert 'Giant Secure Can' in html
    assert 'Contenu de' in html
    assert 'Item A' in html
    assert 'Item B' in html


def test_renders_multiple_locations(app: Flask, user: User) -> None:
    """Render multiple locations in the response."""
    locations = [
        {'label': 'Jita IV', 'groups': [
            {'container': None, 'rows': [(_asset(), _item('Alpha'))]}
        ]},
        {'label': 'Amarr VIII', 'groups': [
            {'container': None, 'rows': [(_asset(), _item('Beta'))]}
        ]},
    ]
    html = _render(app, user=user, locations=locations)
    assert 'Jita IV' in html
    assert 'Amarr VIII' in html
    assert 'Alpha' in html
    assert 'Beta' in html


def test_renders_location_filter_dropdown(app: Flask, db: SQLAlchemy, user: User) -> None:
    """Render location filter dropdown in the response."""
    ur = make_universe_region(db, region_id=10000002)
    uc = make_universe_constellation(db, ur)
    us = make_universe_system(db, uc)
    st = make_universe_station(db, us)
    db.session.commit()
    html = _render(app, user=user, locations=[], stations=[st])
    assert st.name in html


def test_unknown_structure_shown_in_dropdown(app: Flask, user: User) -> None:
    """Cover unknown structure shown in dropdown."""
    unknown = SimpleNamespace(name='ZZ-999', id=1_000_000_000_003)
    html = _render(app, user=user, locations=[], unknown_structures=[unknown])
    assert 'ZZ-999' in html
