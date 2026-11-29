from __future__ import annotations

from datetime import datetime

from flask_sqlalchemy.query import Query

from evebs.extensions import db


class MarketGroup(db.Model):
    __tablename__ = 'market_groups'

    id = db.Column(db.Integer, primary_key=True, autoincrement=False)
    name = db.Column(db.String, nullable=False)
    parent_id = db.Column(db.Integer, db.ForeignKey('market_groups.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    parent = db.relationship('MarketGroup', remote_side=[id], backref='children')
    eve_items = db.relationship('EveItem', back_populates='market_group')

    @classmethod
    def roots(cls) -> Query[MarketGroup]:
        """Query top-level groups in display order."""
        return cls.query.filter_by(parent_id=None).order_by(cls.name)

    def is_leaf(self) -> bool:
        """Determine whether the group can display item checkboxes directly."""
        return len(self.children) == 0

    def ancestors(self) -> list[MarketGroup]:
        """Build the breadcrumb path from the root to this group’s parent."""
        result = []
        current = self.parent
        while current:
            result.insert(0, current)
            current = current.parent
        return result
