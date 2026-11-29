from datetime import UTC, datetime

from evebs.core.db import db


def _naive_utc(value: datetime | None = None) -> datetime:
    """Express a time as the naive UTC value stored in ``updated_at``."""
    value = value or datetime.now(UTC)
    if value.tzinfo is not None:
        value = value.astimezone(UTC).replace(tzinfo=None)
    return value


class LastUpdate(db.Model):
    __tablename__ = 'last_updates'

    id = db.Column(db.BigInteger, primary_key=True)
    update_type = db.Column(db.String, nullable=False)
    updated_at = db.Column(db.DateTime, nullable=False, default=lambda: _naive_utc())

    @classmethod
    def set(cls, update_type: str, at: datetime | None = None) -> None:
        """Commit the time a job last completed.

        Args:
            update_type: Job identifier used by the daemon schedule and the status UI.
            at: When the job ran; defaults to now. Aware or naive UTC.
        """
        stamp = _naive_utc(at)
        record = cls.query.filter_by(update_type=str(update_type)).first()
        if record:
            record.updated_at = stamp
        else:
            record = cls(update_type=str(update_type), updated_at=stamp)
            db.session.add(record)
        db.session.commit()

    @classmethod
    def times(cls, update_types: tuple[str, ...]) -> dict[str, datetime | None]:
        """Read several jobs' last completion times as aware UTC datetimes.

        Args:
            update_types: Job identifiers to look up.

        Returns:
            One entry per identifier; None when the job never completed.
        """
        rows = cls.query.filter(cls.update_type.in_(update_types)).all()
        found = {row.update_type: row.updated_at.replace(tzinfo=UTC) for row in rows}
        return {update_type: found.get(update_type) for update_type in update_types}
