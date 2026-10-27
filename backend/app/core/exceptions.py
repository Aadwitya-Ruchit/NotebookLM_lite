
from fastapi import Request
from fastapi.responses import JSONResponse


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

    return JSONResponse(
        status_code=status_code,
        content={
            "detail": detail,
            "status_code": status_code,
        },
    )