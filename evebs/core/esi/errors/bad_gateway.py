from evebs.core.esi.errors.esi_error import EsiError


class BadGateway(EsiError):
    """ESI returned a gateway error."""

    retry_delay = 5
