"""Public error types for the EVE API client."""

from esi.errors.bad_gateway import BadGateway
from esi.errors.bad_request import BadRequest
from esi.errors.dispatch import dispatch
from esi.errors.error_limited import ErrorLimited
from esi.errors.esi_error import EsiError
from esi.errors.forbidden import Forbidden
from esi.errors.gateway_timeout import GatewayTimeout
from esi.errors.not_found import NotFound
from esi.errors.open_timeout import OpenTimeout
from esi.errors.service_unavailable import ServiceUnavailable
from esi.errors.socket_error import SocketError
from esi.errors.unknown_error import UnknownError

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
