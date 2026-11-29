from types import SimpleNamespace

from flask import Flask, render_template

_DEFAULT_USER = SimpleNamespace(last_orders_download=None)


def _render(app: Flask, **ctx: object) -> str:
    """Render the view directly with an isolated Flask request context."""
    ctx.setdefault('user', _DEFAULT_USER)
    with app.test_request_context('/'):
        return render_template('user_sales_orders/show.html', title='Mes ordres de vente', **ctx)


def test_renders_empty_state(app: Flask) -> None:
    """The rendered view displays its empty-state message with no matching rows."""
    html = _render(app, orders=[])
    assert 'Aucun ordre.' in html


def test_renders_order_rows(app: Flask) -> None:
    """Render order rows in the response."""
    order = SimpleNamespace(
        trade_hub_name='Jita',
        eve_item_id=34,
        eve_item_name='Tritanium',
        my_price=1000.0,
        min_price=900.0,
        price_delta=100.0,
        min_price_margin_pcent=0.11,
    )
    html = _render(app, orders=[order])
    assert 'Jita' in html
    assert 'Tritanium' in html


def test_header_always_present(app: Flask) -> None:
    """Cover header always present."""
    html = _render(app, orders=[])
    assert 'Mes ordres de vente' in html
    assert 'Place de marché' in html
