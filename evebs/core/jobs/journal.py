"""Log of the units the daemon ran, newest first (kept in a capped Redis list)."""

import json
from dataclasses import asdict, dataclass
from datetime import datetime

from redis import Redis

from evebs.core.jobs import keys

KEPT = 200


@dataclass(frozen=True)
class Entry:
    """One unit run by the daemon."""

    kind: str
    reason: str
    started: datetime
    finished: datetime
    ok: bool
    message: str = ''
    request_id: int | None = None
    user_id: int | None = None

    @property
    def seconds(self) -> float:
        """How long the unit ran."""
        return (self.finished - self.started).total_seconds()


def record(r: Redis, entry: Entry) -> None:
    """Add an entry and drop the oldest beyond ``KEPT``.

    Args:
        r: Redis client.
        entry: Unit that just finished.
    """
    data = asdict(entry)
    data['started'] = entry.started.isoformat()
    data['finished'] = entry.finished.isoformat()
    with r.pipeline() as pipe:
        pipe.lpush(keys.JOURNAL, json.dumps(data))
        pipe.ltrim(keys.JOURNAL, 0, KEPT - 1)
        pipe.execute()


def recent(r: Redis, count: int = 50) -> list[Entry]:
    """Newest entries first.

    Args:
        r: Redis client.
        count: Maximum number of entries.
    """
    entries = []
    for raw in r.lrange(keys.JOURNAL, 0, count - 1):
        data = json.loads(raw)
        data['started'] = datetime.fromisoformat(data['started'])
        data['finished'] = datetime.fromisoformat(data['finished'])
        entries.append(Entry(**data))
    return entries
