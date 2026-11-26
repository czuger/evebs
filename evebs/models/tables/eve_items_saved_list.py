import json
from datetime import datetime

from evebs.extensions import db


class EveItemsSavedList(db.Model):
    __tablename__ = 'eve_items_saved_lists'

    id = db.Column(db.BigInteger, primary_key=True)
    user_id = db.Column(db.BigInteger, db.ForeignKey('users.id'), nullable=False)
    description = db.Column(db.String, nullable=False)
    saved_ids = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = db.relationship('User', back_populates='eve_items_saved_lists')

    def get_ids(self) -> list[int]:
        """Read the selected type IDs from the saved snapshot."""
        return json.loads(self.saved_ids)

    def set_ids(self, ids: list[int]) -> None:
        """Replace the saved selection using the persisted JSON format.

        Args:
            ids: Selected item type IDs.
        """
        self.saved_ids = json.dumps(ids)
