from fastapi import FastAPI, Request
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from starlette.responses import Response

limiter = Limiter(key_func=get_remote_address)


def rate_limit_exceeds_handler(request: Request, exc: Exception) -> Response:
    """Adapt SlowAPI's handler to Starlette's exception-handler type."""
    if not isinstance(exc, RateLimitExceeded):
        raise exc
    return _rate_limit_exceeded_handler(request, exc)


def setup_rate_limiting(app: FastAPI) -> None:
    """Attach rate limiting to the application."""
    app.state.limiter = limiter
    app.add_exception_handler(
        exc_class_or_status_code=RateLimitExceeded, handler=rate_limit_exceeds_handler
    )
