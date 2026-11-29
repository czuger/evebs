from evebs.core.esi.errors.esi_error import EsiError


class ServiceUnavailable(EsiError):
    """ESI is temporarily unavailable."""

    retry_delay = 30
