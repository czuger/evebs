from evebs.core.esi.errors.esi_error import EsiError


class NotFound(EsiError):
    """The requested ESI resource does not exist."""
