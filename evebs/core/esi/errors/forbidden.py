from evebs.core.esi.errors.esi_error import EsiError


class Forbidden(EsiError):
    """The character lacks access to the resource."""
