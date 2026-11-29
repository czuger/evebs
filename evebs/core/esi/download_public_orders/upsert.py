import logging
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import BigInteger, any_, literal, select, update
from sqlalchemy.dialects.postgresql import ARRAY, insert
from sqlalchemy.orm import Session

from evebs.core.db import db
from evebs.core.esi.download_public_orders.fetch import OrderRecord
from evebs.core.models import PublicTradeOrder, SalesFinal

logger = logging.getLogger(__name__)

_TOUCH_CHUNK = 10_000


type OrderValues = dict[str, int | float | str | date | datetime | bool | None]
type PendingOrder = dict[str, OrderRecord | int]


def load_snapshot_for(order_ids: set[int], session: Session | None = None) -> dict[int, OrderValues]:
    """Return {order_id: row} for the given order_ids only.

    Args:
        order_ids: ESI order IDs to include in the snapshot.
        session: Database session to use instead of the default Flask session.

    Returns:
        Existing records keyed by their ESI order ID.
    """
    session = session or db.session
    if not order_ids:
        return {}
    rows = session.execute(
        select(
            PublicTradeOrder.id,
            PublicTradeOrder.order_id,
            PublicTradeOrder.volume_remain,
            PublicTradeOrder.price,
            PublicTradeOrder.end_time,
            PublicTradeOrder.location_id,
        ).where(PublicTradeOrder.order_id == any_(literal(list(order_ids), ARRAY(BigInteger))))
    ).mappings()
    return {r['order_id']: dict(r) for r in rows}


def _new_order(order: OrderRecord, hub_id: int, item_id: int, end_time: datetime) -> OrderValues:
    """Normalize a new order into the bulk insert shape.

    Args:
        order: Raw ESI order.
        hub_id: Local trade system.
        item_id: Local catalog ID.
        end_time: Order expiration calculated from the issue time and duration.
    """
    return {
        'order_id': order['order_id'],
        'universe_system_id': hub_id,
        'eve_item_id': item_id,
        'is_buy_order': order.get('is_buy_order', False),
        'end_time': end_time,
        'price': order['price'],
        'range': order.get('range', 'station'),
        'volume_remain': order['volume_remain'],
        'volume_total': order.get('volume_total', order['volume_remain']),
        'min_volume': order.get('min_volume', 1),
        'location_id': order.get('location_id'),
        'touched': True,
    }


def _sale_from_update(
    entry: PendingOrder, previous: OrderValues, day: date,
) -> OrderValues | None:
    """Capture the sold units when a sell order's remaining volume decreases.

    Args:
        entry: New ESI order and its catalog and system IDs.
        previous: Stored order values before the update.
        day: Trading day assigned to the inferred sale.
    """
    order = entry['order_data']
    sold = previous['volume_remain'] - order['volume_remain']
    if order.get('is_buy_order') or sold <= 0:
        return None
    return {
        'day': day,
        'universe_system_id': entry['hub_id'],
        'eve_item_id': entry['item_id'],
        'volume': sold,
        'price': order['price'],
        'order_id': order['order_id'],
    }


def classify_orders(
    pending: list[PendingOrder],
    snapshot: dict[int, OrderValues],
) -> tuple[list[OrderValues], list[OrderValues], list[OrderValues], list[int], list[OrderValues]]:
    """Classify orders for bulk writes and detect completed sales.

    Args:
        pending: Orders matched with local items and hubs.
        snapshot: Current database values for those ESI order IDs.

    Returns:
        Inserts, full updates, location updates, touched IDs, and sale records.
    """
    to_insert      = []
    full_updates   = []
    loc_fills      = []
    touch_only_pks = []
    sales_finals   = []
    now_date       = datetime.now(UTC).date()

    for entry in pending:
        od       = entry['order_data']
        hub_id   = entry['hub_id']
        item_id  = entry['item_id']
        issued   = datetime.strptime(od['issued'][:19], '%Y-%m-%dT%H:%M:%S')
        end_time = issued + timedelta(days=od.get('duration', 0))
        order_id = od['order_id']
        vol      = od['volume_remain']
        price    = od['price']
        loc      = od.get('location_id')

        ex = snapshot.get(order_id)
        if ex is None:
            to_insert.append(_new_order(od, hub_id, item_id, end_time))
        else:
            changed = (ex['volume_remain'], ex['price'], ex['end_time']) != (vol, price, end_time)
            if changed:
                sale = _sale_from_update(entry, ex, now_date)
                if sale is not None:
                    sales_finals.append(sale)
                full_updates.append({
                    'id': ex['id'], 'volume_remain': vol, 'price': price, 'end_time': end_time,
                    'location_id': ex['location_id'] or loc, 'touched': True,
                })
            elif ex['location_id'] is None and loc is not None:
                loc_fills.append({'id': ex['id'], 'location_id': loc, 'touched': True})
            else:
                touch_only_pks.append(ex['id'])

    return to_insert, full_updates, loc_fills, touch_only_pks, sales_finals


def apply_batch(
    to_insert:      list[OrderValues],
    full_updates:   list[OrderValues],
    loc_fills:      list[OrderValues],
    touch_only_pks: list[int],
    sales_finals:   list[OrderValues],
    session: Session | None = None,
) -> None:
    """Execute all bulk DB operations for one classified batch.

    Args:
        to_insert: New public orders for bulk insertion.
        full_updates: Updates to quantities, pricing, and locations.
        loc_fills: Updates that populate a missing order location.
        touch_only_pks: Database IDs that only need a refreshed touched flag.
        sales_finals: Completed sales inferred from reduced order quantities.
        session: Database session to use instead of the default Flask session.
    """
    session = session or db.session
    if to_insert:
        session.execute(
            insert(PublicTradeOrder).on_conflict_do_nothing(index_elements=['order_id']),
            to_insert,
        )
    if full_updates:
        session.execute(update(PublicTradeOrder), full_updates)
    if loc_fills:
        session.execute(update(PublicTradeOrder), loc_fills)
    if touch_only_pks:
        for i in range(0, len(touch_only_pks), _TOUCH_CHUNK):
            session.execute(
                update(PublicTradeOrder)
                .where(PublicTradeOrder.id.in_(touch_only_pks[i:i + _TOUCH_CHUNK]))
                .values(touched=True)
            )
    if sales_finals:
        session.execute(insert(SalesFinal), sales_finals)


def record_sold_out_orders(now: datetime, session: Session | None = None) -> int:
    """Bulk-insert SalesFinal for untouched sell orders that vanished before expiry.

    Orders still within their end_time that ESI no longer returns were bought out.
    Orders past their end_time simply expired — no sale occurred.

    Args:
        now: Refresh timestamp used to decide which orders have expired.
        session: Database session to use instead of the default Flask session.

    Returns:
        Number of completed sales recorded.
    """
    session = session or db.session
    rows = session.execute(
        select(
            PublicTradeOrder.order_id,
            PublicTradeOrder.universe_system_id,
            PublicTradeOrder.eve_item_id,
            PublicTradeOrder.volume_remain,
            PublicTradeOrder.price,
        ).where(
            PublicTradeOrder.touched.is_(False),
            PublicTradeOrder.is_buy_order.is_(False),
            PublicTradeOrder.end_time >= now,
        )
    ).mappings().all()

    if rows:
        session.execute(insert(SalesFinal), [
            {
                'day':          now.date(),
                'universe_system_id': r['universe_system_id'],
                'eve_item_id':  r['eve_item_id'],
                'volume':       r['volume_remain'],
                'price':        r['price'],
                'order_id':     r['order_id'],
            }
            for r in rows
        ])

    logger.debug('%d sold-out orders → sales_finals', len(rows))
    return len(rows)
