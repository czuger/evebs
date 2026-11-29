import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from flask_sqlalchemy import SQLAlchemy

from esi.esi_client import JSONValue
from evebs.models import EveItem, PublicTradeOrder, SalesFinal, UniverseSystem
from process.update_public_orders import run
from tests.factories import make_item, make_trade_hub, make_universe_system


def write_orders_file(tmp_path: Path, orders: list[dict[str, JSONValue]]) -> None:
    """Write orders file for the test fixture."""
    (tmp_path / 'data').mkdir(exist_ok=True)
    lines = '\n'.join(json.dumps(o) for o in orders)
    (tmp_path / 'data' / 'public_trades_orders.json_stream').write_text(lines + '\n')


def _base_order(**kwargs: object) -> dict[str, JSONValue]:
    """Build a valid public order and apply the fields needed by the test."""
    defaults = {
        'order_id': 1001,
        'system_id': 30000142,
        'type_id': 34,
        'is_buy_order': False,
        'price': 1000.0,
        'volume_remain': 100,
        'volume_total': 100,
        'min_volume': 1,
        'duration': 90,
        'range': 'station',
        'issued': datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'),
    }
    defaults.update(kwargs)
    return defaults


@pytest.fixture
def setup(db: SQLAlchemy) -> tuple[UniverseSystem, EveItem]:
    """Create the item and hub used by the order importer fixtures."""
    system = make_universe_system(db, system_id=30000142)
    hub = make_trade_hub(db, system)
    item = make_item(db, item_id=34)
    db.session.commit()
    return hub, item


def test_creates_new_order(db: SQLAlchemy, setup: tuple[UniverseSystem, EveItem], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover creates new order."""
    monkeypatch.chdir(tmp_path)
    hub, item = setup
    write_orders_file(tmp_path, [_base_order()])
    run()
    assert PublicTradeOrder.query.count() == 1
    order = PublicTradeOrder.query.one()
    assert order.price == pytest.approx(1000.0)
    assert order.volume_remain == 100


def test_skips_order_for_unknown_system(db: SQLAlchemy, setup: tuple[UniverseSystem, EveItem], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover skips order for unknown system."""
    monkeypatch.chdir(tmp_path)
    write_orders_file(tmp_path, [_base_order(system_id=99999999)])
    run()
    assert PublicTradeOrder.query.count() == 0


def test_skips_order_for_unknown_item(db: SQLAlchemy, setup: tuple[UniverseSystem, EveItem], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover skips order for unknown item."""
    monkeypatch.chdir(tmp_path)
    write_orders_file(tmp_path, [_base_order(type_id=99999999)])
    run()
    assert PublicTradeOrder.query.count() == 0


def test_skips_zero_volume_order(db: SQLAlchemy, setup: tuple[UniverseSystem, EveItem], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover skips zero volume order."""
    monkeypatch.chdir(tmp_path)
    write_orders_file(tmp_path, [_base_order(volume_remain=0)])
    run()
    assert PublicTradeOrder.query.count() == 0


def test_noop_when_no_file(db: SQLAlchemy, setup: tuple[UniverseSystem, EveItem], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover noop when no file."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'data').mkdir()
    run()  # must not raise


def test_volume_decrease_creates_sales_final(db: SQLAlchemy, setup: tuple[UniverseSystem, EveItem], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover volume decrease creates sales final."""
    monkeypatch.chdir(tmp_path)
    hub, item = setup
    write_orders_file(tmp_path, [_base_order(volume_remain=100)])
    run()
    write_orders_file(tmp_path, [_base_order(volume_remain=60)])
    run()
    sf = SalesFinal.query.one()
    assert sf.volume == 40
    assert sf.price == pytest.approx(1000.0)


def test_no_sale_created_on_price_only_change(db: SQLAlchemy, setup: tuple[UniverseSystem, EveItem], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover the case with no sale created on price only change."""
    monkeypatch.chdir(tmp_path)
    hub, item = setup
    write_orders_file(tmp_path, [_base_order(volume_remain=100, price=1000.0)])
    run()
    write_orders_file(tmp_path, [_base_order(volume_remain=100, price=1200.0)])
    run()
    assert SalesFinal.query.count() == 0


def test_expired_untouched_sell_order_is_deleted_no_sale(db: SQLAlchemy, setup: tuple[UniverseSystem, EveItem], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover expired untouched sell order is deleted no sale."""
    monkeypatch.chdir(tmp_path)
    hub, item = setup
    write_orders_file(tmp_path, [_base_order(volume_remain=50)])
    run()
    # Force end_time to the past — order expired, no sale should be recorded
    order = PublicTradeOrder.query.one()
    order.end_time = datetime.utcnow() - timedelta(days=1)
    db.session.commit()
    write_orders_file(tmp_path, [])
    run()
    assert PublicTradeOrder.query.count() == 0
    assert SalesFinal.query.count() == 0


def test_boughtout_untouched_sell_order_creates_sale(db: SQLAlchemy, setup: tuple[UniverseSystem, EveItem], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover boughtout untouched sell order creates sale."""
    monkeypatch.chdir(tmp_path)
    hub, item = setup
    write_orders_file(tmp_path, [_base_order(volume_remain=50)])
    run()
    # Run with empty file — order within end_time but not returned by ESI = bought out
    write_orders_file(tmp_path, [])
    run()
    assert PublicTradeOrder.query.count() == 0
    sf = SalesFinal.query.one()
    assert sf.volume == 50
