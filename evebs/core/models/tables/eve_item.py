from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy.dialects.postgresql import JSONB

from evebs.core.db import db
from evebs.core.models.tables.associations import eve_items_users


class EveItem(db.Model):
    __tablename__ = 'eve_items'

    id = db.Column(db.BigInteger, primary_key=True, autoincrement=False)
    name = db.Column(db.String, nullable=False)
    label_fr = db.Column(db.String)
    market_group_id = db.Column(db.Integer, db.ForeignKey('market_groups.id'))
    blueprint_id = db.Column(db.Integer, db.ForeignKey('blueprints.id'))
    volume = db.Column(db.Float)
    production_level = db.Column(db.Integer)
    base_item = db.Column(db.Boolean, default=False, nullable=False)
    description = db.Column(db.Text)
    description_fr = db.Column(db.Text)
    _market_group_path = db.Column('market_group_path', db.Text, default='[]', nullable=False)
    mass = db.Column(db.Float)
    packaged_volume = db.Column(db.Float)
    faction = db.Column(db.Boolean, default=False, nullable=False)
    slug = db.Column(db.String, unique=True)
    # Precomputed fit options are stored only for items with enough Forge history.
    prophet_parameters = db.Column(JSONB)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    users = db.relationship('User', secondary=eve_items_users, back_populates='eve_items')
    market_group = db.relationship('MarketGroup', back_populates='eve_items')
    blueprint = db.relationship('Blueprint', back_populates='eve_item')
    sales_finals = db.relationship('SalesFinal', back_populates='eve_item', cascade='all, delete-orphan')
    public_trade_orders = db.relationship('PublicTradeOrder', back_populates='eve_item', cascade='all, delete-orphan')

    @property
    def display_name(self) -> str:
        """Prefer the French catalog label when the static data provides one."""
        return self.label_fr or self.name

    @property
    def display_description(self) -> str | None:
        """Prefer the French catalog description when available."""
        return self.description_fr or self.description

    @property
    def prophet_ready(self) -> bool:
        """True when prophet_parameters were computed successfully (status == 'ok')."""
        return (self.prophet_parameters or {}).get('status') == 'ok'

    @property
    def prophet_params(self) -> dict[str, bool | int | float | str]:
        """The Prophet hyper-parameters dict (empty when not computed)."""
        return (self.prophet_parameters or {}).get('prophet_params', {})

    @property
    def prophet_runtime(self) -> dict[str, bool | int]:
        """The runtime_config dict (log_transform / forecast_days)."""
        return (self.prophet_parameters or {}).get('runtime_config', {})

    @property
    def prophet_reliability(self) -> float | None:
        """The 0-100 reliability_score, or None when not computed."""
        return (self.prophet_parameters or {}).get('data_summary', {}).get('reliability_score')

    @property
    def market_group_path(self) -> list[int]:
        """Return the ancestor market group IDs recorded for this item."""
        return json.loads(self._market_group_path or '[]')

    @market_group_path.setter
    def market_group_path(self, value: list[int]) -> None:
        """Serialize the group hierarchy to the legacy JSON text column.

        Args:
            value: Ancestor IDs in catalog order.
        """
        self._market_group_path = json.dumps(value)

    @classmethod
    def find_by_slug(cls, slug: str | int | None) -> EveItem | None:
        """Find an item by its slug or numeric type ID.

        Args:
            slug: Slug or numeric type ID from the item URL.

        Returns:
            The matching item, if one exists.
        """
        item = cls.query.filter_by(slug=slug).first()
        if item is not None or slug is None:
            return item
        try:
            type_id = int(slug)
        except ValueError:
            return None
        return cls.query.get(type_id)

    @classmethod
    def to_eve_item_id(cls, type_id: int) -> int | None:
        """Resolve an ESI ID only when the type is in the local catalog.

        Args:
            type_id: Item ID from an ESI record.
        """
        item = cls.query.get(type_id)
        return item.id if item else None
