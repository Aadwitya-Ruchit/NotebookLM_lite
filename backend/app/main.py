from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.v1.api import api_router
from app.core.config import settings, validate_cors_origins, validate_runtime_settings
from app.core.correlation import CorrelationIdMiddleware
from app.core.rate_limit import RateLimitMiddleware, RequestBodySizeLimitMiddleware
from app.core.logger import setup_logging
from app.core.exceptions import global_exception_handler

setup_logging()

logger = logging.getLogger(__name__)


class SecurityHeadersMiddleware:
    """Attach baseline defensive HTTP security headers to all responses."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_security_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                existing = {k.lower() for k, _ in headers}
                for key, val in (
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"strict-origin-when-cross-origin"),
                ):
                    if key not in existing:
                        headers.append((key, val))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_security_headers)


@asynccontextmanager
async def lifespan(_: FastAPI):
    validate_runtime_settings(settings)
    yield


app = FastAPI(
    title=settings.PROJECT_NAME,
    version="1.0.0",
    lifespan=lifespan,
)


app.add_exception_handler(
    Exception,
    global_exception_handler,
)


cors_origins = validate_cors_origins(
    settings.BACKEND_CORS_ORIGINS,
    environment=settings.ENVIRONMENT,
    allow_insecure_localhost=settings.ALLOW_INSECURE_CORS_LOCALHOST,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    expose_headers=["X-Request-ID", "Retry-After"],
)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(RequestBodySizeLimitMiddleware)
app.add_middleware(CorrelationIdMiddleware)


app.include_router(
    api_router,
    prefix=settings.API_V1_STR,
)
