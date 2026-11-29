"""Public error types for the EVE API client."""

from evebs.core.esi.errors.bad_gateway import BadGateway
from evebs.core.esi.errors.bad_request import BadRequest
from evebs.core.esi.errors.dispatch import dispatch
from evebs.core.esi.errors.error_limited import ErrorLimited
from evebs.core.esi.errors.esi_error import EsiError
from evebs.core.esi.errors.forbidden import Forbidden
from evebs.core.esi.errors.gateway_timeout import GatewayTimeout
from evebs.core.esi.errors.not_found import NotFound
from evebs.core.esi.errors.open_timeout import OpenTimeout
from evebs.core.esi.errors.service_unavailable import ServiceUnavailable
from evebs.core.esi.errors.socket_error import SocketError
from evebs.core.esi.errors.unknown_error import UnknownError

__all__ = [
    'EsiError',
    'BadGateway',
    'BadRequest',
    'ErrorLimited',
    'Forbidden',
    'GatewayTimeout',
    'NotFound',
    'OpenTimeout',
    'ServiceUnavailable',
    'SocketError',
    'UnknownError',
    'dispatch',
]
