"""Time source of the daemon, replaced by a fake clock in tests."""

import time
from datetime import UTC, datetime


class Clock:
    """Real wall clock (aware UTC) and monotonic clock."""

    def now(self) -> datetime:
        """Current time, timezone-aware UTC."""
        return datetime.now(UTC)

    def monotonic(self) -> float:
        """Seconds from an arbitrary origin that never goes backwards."""
        return time.monotonic()
