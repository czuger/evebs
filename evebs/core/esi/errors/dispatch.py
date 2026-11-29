"""Translate ESI HTTP statuses to client exceptions."""

from evebs.core.esi.errors.bad_gateway import BadGateway
from evebs.core.esi.errors.bad_request import BadRequest
from evebs.core.esi.errors.error_limited import ErrorLimited
from evebs.core.esi.errors.esi_error import EsiError
from evebs.core.esi.errors.forbidden import Forbidden
from evebs.core.esi.errors.gateway_timeout import GatewayTimeout
from evebs.core.esi.errors.not_found import NotFound
from evebs.core.esi.errors.service_unavailable import ServiceUnavailable
from evebs.core.esi.errors.unknown_error import UnknownError


def dispatch(status_code: int, message: str = '') -> EsiError:
    """Classify a failed response so callers can decide whether to retry.

    Args:
        status_code: HTTP status returned by ESI.
        message: Response body to include in the exception.

    Returns:
        An exception describing the failed request.

    Raises:
        RuntimeError: The status has no defined ESI error mapping.
    """
    mapping = {
        400: BadRequest,
        500: GatewayTimeout,
        504: GatewayTimeout,
        502: BadGateway,
        403: Forbidden,
        420: ErrorLimited,
        429: ErrorLimited,
        404: NotFound,
        503: ServiceUnavailable,
        520: UnknownError,
    }
    cls = mapping.get(status_code)
    if cls:
        return cls(f'HTTP {status_code}: {message}')
    raise RuntimeError(f'Unhandled ESI error {status_code}: {message}')
