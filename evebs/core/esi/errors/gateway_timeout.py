from evebs.core.esi.errors.esi_error import EsiError


class GatewayTimeout(EsiError):
    """ESI or its gateway did not respond in time."""

    retry_delay = 10
