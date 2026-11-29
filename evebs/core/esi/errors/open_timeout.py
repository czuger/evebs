from evebs.core.esi.errors.esi_error import EsiError


class OpenTimeout(EsiError):
    """An HTTP request to ESI timed out."""

    retry_delay = 5
