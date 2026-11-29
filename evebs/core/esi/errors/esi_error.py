import time
from typing import ClassVar


class EsiError(Exception):
    """Expected failure returned by the EVE API or its HTTP transport."""

    retry_delay: ClassVar[int | None] = None

    def should_retry(self) -> bool:
        """Indicate whether the client can recover by retrying."""
        return self.retry_delay is not None

    def pause(self) -> None:
        """Wait for the fallback retry delay when the server provides none."""
        if self.retry_delay is not None:
            time.sleep(self.retry_delay)
