import contextvars
import logging
import re
import uuid
from typing import Callable

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id", default=None
)
endpoint_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "endpoint", default=None
)

SAFE_REQUEST_ID_REGEX = re.compile(r"^[A-Za-z0-9_\-\.]{1,128}$")


def validate_or_generate_request_id(incoming_id: str | None) -> str:
    """Validate incoming request ID (safe ASCII, max 128 chars); generate UUID if invalid/absent."""
    if incoming_id and SAFE_REQUEST_ID_REGEX.match(incoming_id):
        return incoming_id
    return str(uuid.uuid4())


def get_request_id() -> str | None:
    """Return the current request correlation ID from contextvars."""
    return request_id_var.get()


def get_endpoint() -> str | None:
    """Return the current request endpoint path from contextvars."""
    return endpoint_var.get()


class RequestIdFilter(logging.Filter):
    """Logging filter that injects the active request ID and endpoint into every LogRecord."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_request_id() or "-"
        record.endpoint = get_endpoint()
        return True


class CorrelationIdMiddleware:
    """ASGI middleware to capture, validate, and propagate correlation IDs."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        incoming_id = headers.get("x-request-id")
        request_id = validate_or_generate_request_id(incoming_id)
        endpoint = scope.get("path")

        # Store in scope state (accessible via request.state.request_id and request.state.endpoint)
        scope.setdefault("state", {})["request_id"] = request_id
        if endpoint:
            scope["state"]["endpoint"] = endpoint

        # Store in ContextVar
        token = request_id_var.set(request_id)
        token_ep = endpoint_var.set(endpoint)

        async def send_with_request_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                response_headers = MutableHeaders(scope=message)
                response_headers["X-Request-ID"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            request_id_var.reset(token)
            endpoint_var.reset(token_ep)
