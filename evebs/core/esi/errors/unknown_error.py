from evebs.core.esi.errors.esi_error import EsiError


class UnknownError(EsiError):
    """ESI reported an unspecified upstream error."""

    retry_delay = 30
