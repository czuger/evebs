import logging
from datetime import UTC, datetime

from evebs.core.db import db
from evebs.core.esi.client import EsiClient
from evebs.core.esi.esi_client import JSONValue
from evebs.core.models import (
    EveItem,
    ProductionList,
    UniverseStation,
    UniverseSystem,
    User,
    UserSaleOrder,
)

logger = logging.getLogger(__name__)




class DownloadMyOrders:
    def update(self, user: User) -> None:
        """Synchronize the character's active sale orders and preserve their local metadata.

        Args:
            user: Character whose authenticated ESI data is refreshed.
        """
        if user.locked:
            logger.debug('%s is locked. Skipping.', user.name)
            return

        client = EsiClient(f'characters/{user.uid}/orders/')
        if not client.set_auth_token(user):
            return

        pages = client.get_all_pages()
        if not pages:
            user.locked = True
            db.session.commit()
            return

        current_order_ids = {order.id for order in UserSaleOrder.query.filter_by(user_id=user.id)}
        for page in pages:
            self._update_order(user, page, current_order_ids)

        UserSaleOrder.query.filter(UserSaleOrder.id.in_(current_order_ids)).delete(
            synchronize_session=False
        )
        user.download_orders_running = False
        user.last_orders_download = datetime.now(UTC).replace(tzinfo=None)
        db.session.commit()


    def _update_order(
        self, user: User, page: dict[str, JSONValue], current_order_ids: set[int],
    ) -> None:
        """Save the order price and skip listings outside known stations.

        Args:
            user: Character whose listings are being refreshed.
            page: ESI record for one active listing.
            current_order_ids: Existing orders still awaiting an ESI record.
        """
        eve_item_id = EveItem.to_eve_item_id(page['type_id'])
        station = db.session.get(UniverseStation, page['location_id'])
        if station:
            system = (UniverseSystem.query
                      .filter_by(id=station.universe_system_id)
                      .first())
            universe_system_id = system.id if system else None
        else:
            universe_system_id = None

        if not universe_system_id:
            return

        order = UserSaleOrder.query.filter_by(
            user_id=user.id, eve_item_id=eve_item_id, universe_system_id=universe_system_id
        ).first()
        if not order:
            order = UserSaleOrder(user_id=user.id, eve_item_id=eve_item_id,
                                  universe_system_id=universe_system_id, price=page['price'])
            db.session.add(order)
            db.session.flush()
        else:
            order.price = page['price']
            current_order_ids.discard(order.id)

        if user.remove_occuped_places:
            ProductionList.query.filter_by(
                user_id=user.id, eve_item_id=eve_item_id, universe_system_id=universe_system_id
            ).delete()
