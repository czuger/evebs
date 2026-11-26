from esi.errors.esi_error import EsiError


class BadRequest(EsiError):
    """ESI rejected the request parameters."""
