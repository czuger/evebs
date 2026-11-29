from evebs.core.esi.errors.esi_error import EsiError


class SocketError(EsiError):
    """A socket connection to ESI failed."""

    retry_delay = 5
