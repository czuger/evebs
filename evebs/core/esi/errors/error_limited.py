from evebs.core.esi.errors.esi_error import EsiError


class ErrorLimited(EsiError):
    """ESI throttled the request."""

    retry_delay = 60
