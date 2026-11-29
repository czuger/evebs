from flask import Flask, render_template
from flask_sqlalchemy import SQLAlchemy

from tests.factories import make_market_group


def _render(app: Flask, **ctx: object) -> str:
    """Render the view directly with an isolated Flask request context."""
    with app.test_request_context('/'):
        return render_template('market_groups/index.html', title='Groupes de marché', **ctx)


def test_renders_empty_list(app: Flask) -> None:
    """Render empty list in the response."""
    html = _render(app, groups=[])
    assert 'Groupes de marché' in html


def test_renders_group_links(app: Flask, db: SQLAlchemy) -> None:
    """Render group links in the response."""
    mg = make_market_group(db, group_id=1, name='Ammunition & Charges')
    db.session.commit()
    html = _render(app, groups=[mg])
    assert 'Ammunition &amp; Charges' in html
    assert f'/list_items?group_id={mg.id}' in html


def test_renders_multiple_groups(app: Flask, db: SQLAlchemy) -> None:
    """Render multiple groups in the response."""
    mg1 = make_market_group(db, group_id=2, name='Ships')
    mg2 = make_market_group(db, group_id=3, name='Modules')
    db.session.commit()
    html = _render(app, groups=[mg1, mg2])
    assert 'Ships' in html
    assert 'Modules' in html
