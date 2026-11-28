import logging
import uuid
from fastapi import Request
from fastapi.responses import JSONResponse

from app.core.correlation import get_request_id, request_id_var

logger = logging.getLogger(__name__)


class LLMTimeoutError(Exception):
    """Raised when an external LLM request times out."""


class LLMRateLimitError(Exception):
    """Raised when an external LLM provider rate-limits a request."""


async def global_exception_handler(request: Request, exc: Exception):
    if isinstance(exc, LLMTimeoutError):
        status_code = 504
        detail = "The AI service timed out. Please try again."

    elif isinstance(exc, LLMRateLimitError):
        status_code = 503
        detail = "The AI service is temporarily unavailable. Please try again shortly."

    else:
        status_code = 500
        detail = "Internal server error"

    request_id = (
        getattr(request.state, "request_id", None)
        or get_request_id()
        or str(uuid.uuid4())
    )

    token = None
    if get_request_id() != request_id:
        token = request_id_var.set(request_id)
    try:
        logger.error("Error processing request: %s", type(exc).__name__, exc_info=exc)
    finally:
        if token:
            request_id_var.reset(token)

    return JSONResponse(
        status_code=status_code,
        content={
            "detail": detail,
            "status_code": status_code,
            "request_id": request_id,
        },
        headers={"X-Request-ID": request_id},
    )
