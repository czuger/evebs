"""Redis key names shared by the web app and the daemon (all prefixed ``evebs:``)."""

PREFIX = 'evebs:'

REQUEST_SEQ = f'{PREFIX}req:seq'
WAITING = f'{PREFIX}req:waiting'
RUNNING = f'{PREFIX}req:running'
RECENT = f'{PREFIX}req:recent'

WAKE = f'{PREFIX}daemon:wake'
LOCK = f'{PREFIX}daemon:lock'
STATE = f'{PREFIX}daemon:state'
JOURNAL = f'{PREFIX}daemon:journal'

# Keys written by the cron-era scripts; the daemon deletes them at start-up.
LEGACY_PATTERNS = ('assets_sync:*', 'assets_sync_error:*', 'refresh_market_data:*')


def request(request_id: int) -> str:
    """Hash holding one request's fields.

    Args:
        request_id: Request number from ``REQUEST_SEQ``.
    """
    return f'{PREFIX}req:{request_id}'


def open_request(kind: str, user_id: int | None) -> str:
    """Pointer to the open request of a kind for a character (deduplication).

    Args:
        kind: Request kind.
        user_id: Character's database id, or None for a global request.
    """
    return f'{PREFIX}req:open:{kind}:{user_id if user_id is not None else "-"}'


def latest_request(kind: str, user_id: int | None) -> str:
    """Pointer to the newest request of a kind for a character (status display).

    Args:
        kind: Request kind.
        user_id: Character's database id, or None for a global request.
    """
    return f'{PREFIX}req:latest:{kind}:{user_id if user_id is not None else "-"}'


def notifications(user_id: int) -> str:
    """List of finished request ids whose message the character has not seen yet.

    Args:
        user_id: Character's database id.
    """
    return f'{PREFIX}notify:{user_id}'


def campaign(kind: str) -> str:
    """Hash holding the cursor of a scheduled job processed in slices.

    Args:
        kind: Scheduled job kind.
    """
    return f'{PREFIX}daemon:campaign:{kind}'


def backoff(kind: str) -> str:
    """Flag that pauses a scheduled job after it failed.

    Args:
        kind: Scheduled job kind.
    """
    return f'{PREFIX}daemon:backoff:{kind}'


def forced(kind: str) -> str:
    """Flag asking the daemon to run a scheduled job now (set from the admin page).

    Args:
        kind: Scheduled job kind.
    """
    return f'{PREFIX}daemon:force:{kind}'
