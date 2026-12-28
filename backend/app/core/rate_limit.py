import ipaddress
import json
import logging
import math
import re
import threading
import time
import uuid
from typing import Callable

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import settings
from app.core.correlation import get_request_id
from app.core.logger import log_event
from app.core.security import decode_access_token

logger = logging.getLogger(__name__)

# Precompiled endpoint matching regexes
SOURCES_UPLOAD_REGEX = re.compile(
    r"^" + re.escape(settings.API_V1_STR) + r"/notebooks/[0-9a-fA-F\-]{36}/sources/?$"
)
CHAT_REGEX = re.compile(
    r"^" + re.escape(settings.API_V1_STR) + r"/notebooks/[0-9a-fA-F\-]{36}/chat/?$"
)
NOTES_CREATE_REGEX = re.compile(
    r"^" + re.escape(settings.API_V1_STR) + r"/notebooks/[0-9a-fA-F\-]{36}/notes/?$"
)
NOTES_UPDATE_REGEX = re.compile(
    r"^" + re.escape(settings.API_V1_STR) + r"/(?:notebooks/[0-9a-fA-F\-]{36}/)?notes/[0-9a-fA-F\-]{36}/?$"
)
AUTH_REGISTER_PATH = f"{settings.API_V1_STR}/auth/register"
AUTH_LOGIN_PATH = f"{settings.API_V1_STR}/auth/login"


def parse_rate_limit(limit_str: str) -> tuple[int, int]:
    """Parse a rate limit string into (max_requests, window_seconds).

    Supports formats like '5/minute', '10/second', '100/hour', '1000/day', '5/60s'.
    Defaults to (60, 60) on parse error.
    """
    if not limit_str or "/" not in limit_str:
        return 60, 60

    parts = limit_str.strip().split("/", 1)
    try:
        max_requests = int(parts[0].strip())
    except (ValueError, TypeError):
        return 60, 60

    unit = parts[1].strip().lower()
    unit_map = {
        "s": 1,
        "sec": 1,
        "second": 1,
        "seconds": 1,
        "m": 60,
        "min": 60,
        "minute": 60,
        "minutes": 60,
        "h": 3600,
        "hr": 3600,
        "hour": 3600,
        "hours": 3600,
        "d": 86400,
        "day": 86400,
        "days": 86400,
    }

    if unit in unit_map:
        window_seconds = unit_map[unit]
    elif unit.endswith("s") and unit[:-1].isdigit():
        window_seconds = int(unit[:-1])
    else:
        window_seconds = 60

    return max(1, max_requests), max(1, window_seconds)


def normalize_ip(ip_str: str | None) -> str | None:
    """Normalize and validate an IP address string, stripping optional port and brackets."""
    if not ip_str:
        return None
    cleaned = ip_str.strip()
    # Strip brackets and trailing port for IPv6: [2001:db8::1]:8080 or [2001:db8::1]
    if cleaned.startswith("[") and "]" in cleaned:
        bracket_end = cleaned.index("]")
        cleaned = cleaned[1:bracket_end]
    elif ":" in cleaned and cleaned.count(":") == 1:
        # IPv4 with port: 192.168.1.1:8080
        cleaned = cleaned.split(":", 1)[0].strip()
    try:
        parsed = ipaddress.ip_address(cleaned)
        return str(parsed)
    except ValueError:
        return None


def extract_client_ip(
    scope: Scope,
    trusted_proxies: list[str],
    trusted_proxy_hops: int = 0,
) -> str:
    """Extract and validate the client IP, honoring X-Forwarded-For from trusted proxies or fixed proxy hops."""
    client = scope.get("client")
    direct_ip = client[0] if client and len(client) > 0 else "127.0.0.1"
    normalized_direct = normalize_ip(direct_ip) or "127.0.0.1"

    if trusted_proxy_hops <= 0:
        # Normalize trusted proxies list
        normalized_trusted = {normalize_ip(p) for p in trusted_proxies if normalize_ip(p)}
        if normalized_direct not in normalized_trusted:
            return normalized_direct
    else:
        normalized_trusted = set()

    headers = Headers(scope=scope)
    xff = headers.get("x-forwarded-for")
    if not xff:
        return normalized_direct

    # Parse X-Forwarded-For chain: client, proxy1, proxy2
    hops = [h.strip() for h in xff.split(",") if h.strip()]
    if not hops:
        return normalized_direct

    if trusted_proxy_hops > 0:
        # Managed proxy (e.g. Cloud Run GFE) where direct IP is dynamic:
        # walk right-to-left across the last `trusted_proxy_hops` hops, validating every traversed IP.
        if len(hops) < trusted_proxy_hops:
            return normalized_direct
        target_ip: str | None = None
        for hop in reversed(hops[-trusted_proxy_hops:]):
            valid_ip = normalize_ip(hop)
            if not valid_ip:
                return normalized_direct
            target_ip = valid_ip
        return target_ip or normalized_direct

    # Walk from right to left to find the first untrusted IP
    for hop in reversed(hops):
        valid_ip = normalize_ip(hop)
        if not valid_ip:
            # Corrupted, malformed, or hostile hop: abort and fall back to the direct connecting IP
            return normalized_direct
        if valid_ip not in normalized_trusted:
            return valid_ip

    # If all hops are trusted, use the leftmost hop if valid
    leftmost = normalize_ip(hops[0])
    return leftmost or normalized_direct


def extract_client_key(
    scope: Scope,
    category: str,
    trusted_proxies: list[str],
    trusted_proxy_hops: int = 0,
) -> str:
    """Derive rate-limit key using cryptographically verified user ID when available, else client IP."""
    headers = Headers(scope=scope)
    auth_header = headers.get("authorization")

    if auth_header and auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        try:
            subject = decode_access_token(token)
            if subject:
                # Cryptographically verified token; enforce strict UUID parsing to prevent bucket manipulation
                user_id = uuid.UUID(subject)
                return f"{category}:user:{str(user_id)}"
        except Exception:
            # Fall back to client IP if token signature is invalid, forged, expired, or subject is malformed
            pass

    client_ip = extract_client_ip(scope, trusted_proxies, trusted_proxy_hops)
    return f"{category}:ip:{client_ip}"


class InMemoryRateLimiter:
    """Thread-safe in-memory sliding window rate limiter.

    Note: In-memory limits are per process and will not synchronize across multiple
    production workers/instances. For distributed deployments, substitute with a Redis-backed engine.
    """

    def __init__(
        self,
        time_func: Callable[[], float] | None = None,
        max_keys: int = 10000,
    ) -> None:
        self._time_func = time_func or time.monotonic
        self._max_keys = max_keys
        self._lock = threading.Lock()
        self._storage: dict[str, list[float]] = {}
        self._cleanup_counter: int = 0

    def set_time_func(self, time_func: Callable[[], float]) -> None:
        """Inject a time provider for deterministic testing."""
        self._time_func = time_func

    def check_rate_limit(
        self,
        key: str,
        max_requests: int,
        window_seconds: int,
    ) -> tuple[bool, int]:
        """Check whether key is allowed under max_requests per window_seconds.

        Returns (is_allowed, retry_after_seconds).
        """
        with self._lock:
            now = self._time_func()
            threshold = now - window_seconds

            self._cleanup_counter += 1
            # Periodically prune expired keys or when capacity threshold is reached
            if self._cleanup_counter % 500 == 0 or len(self._storage) >= self._max_keys:
                self._prune_expired_locked(threshold)

            timestamps = self._storage.setdefault(key, [])

            # Discard timestamps outside the sliding window
            while timestamps and timestamps[0] <= threshold:
                timestamps.pop(0)

            if len(timestamps) >= max_requests:
                oldest = timestamps[0]
                retry_after = max(1, math.ceil(oldest + window_seconds - now))
                return False, retry_after

            timestamps.append(now)
            return True, 0

    def _prune_expired_locked(self, threshold: float) -> None:
        """Evict empty or completely expired keys to bound memory consumption."""
        to_delete = [
            k
            for k, ts in self._storage.items()
            if not ts or ts[-1] <= threshold
        ]
        for k in to_delete:
            del self._storage[k]

        # If still over capacity under adversarial keys attack, evict arbitrary oldest
        if len(self._storage) >= self._max_keys:
            overflow = len(self._storage) - (self._max_keys // 2)
            for k in list(self._storage.keys())[:overflow]:
                del self._storage[k]

    def reset(self) -> None:
        """Clear all limiter storage (used primarily for test cleanup)."""
        with self._lock:
            self._storage.clear()
            self._cleanup_counter = 0


# Global default in-memory rate limiter instance
default_rate_limiter = InMemoryRateLimiter()


class RateLimitMiddleware:
    """Pure ASGI middleware enforcing configurable rate limits on key endpoints."""

    def __init__(
        self,
        app: ASGIApp,
        limiter: InMemoryRateLimiter | None = None,
    ) -> None:
        self.app = app
        self.limiter = limiter or default_rate_limiter

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not settings.RATE_LIMIT_ENABLED:
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "").upper()
        path = scope.get("path", "")
        clean_path = path.rstrip("/") if path != "/" else path

        # Determine if path corresponds to a protected rate-limit category
        category: str | None = None
        limit_str: str = settings.RATE_LIMIT_DEFAULT

        if method == "POST":
            if clean_path == AUTH_REGISTER_PATH:
                category = "auth_register"
                limit_str = settings.RATE_LIMIT_AUTH_REGISTER
            elif clean_path == AUTH_LOGIN_PATH:
                category = "auth_login"
                limit_str = settings.RATE_LIMIT_AUTH_LOGIN
            elif SOURCES_UPLOAD_REGEX.match(path):
                category = "uploads"
                limit_str = settings.RATE_LIMIT_UPLOADS
            elif CHAT_REGEX.match(path):
                category = "chat"
                limit_str = settings.RATE_LIMIT_CHAT
            elif NOTES_CREATE_REGEX.match(path):
                category = "notes_write"
                limit_str = settings.RATE_LIMIT_NOTES_WRITE
        elif method == "PATCH" and NOTES_UPDATE_REGEX.match(path):
            category = "notes_write"
            limit_str = settings.RATE_LIMIT_NOTES_WRITE

        if category is None:
            # Endpoint is not in a rate-limited category (e.g. /health, read operations, etc.)
            await self.app(scope, receive, send)
            return

        max_requests, window_seconds = parse_rate_limit(limit_str)
        key = extract_client_key(
            scope,
            category,
            settings.TRUSTED_PROXIES,
            settings.TRUSTED_PROXY_HOPS,
        )

        allowed, retry_after = self.limiter.check_rate_limit(
            key=key,
            max_requests=max_requests,
            window_seconds=window_seconds,
        )

        if not allowed:
            req_id = (
                scope.get("state", {}).get("request_id")
                or get_request_id()
                or str(uuid.uuid4())
            )

            log_event(
                logger,
                event="rate_limit_exceeded",
                level=logging.WARNING,
                status="rejected",
                category=category,
                retry_after=retry_after,
            )

            error_body = json.dumps(
                {
                    "detail": "Rate limit exceeded. Please try again later.",
                    "request_id": req_id,
                }
            ).encode("utf-8")

            response_headers = [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(error_body)).encode("ascii")),
                (b"retry-after", str(retry_after).encode("ascii")),
                (b"x-request-id", req_id.encode("ascii")),
            ]

            await send(
                {
                    "type": "http.response.start",
                    "status": 429,
                    "headers": response_headers,
                }
            )
            await send(
                {
                    "type": "http.response.body",
                    "body": error_body,
                }
            )
            return

        await self.app(scope, receive, send)


class RequestBodySizeLimitMiddleware:
    """Reject oversized non-upload request bodies cleanly before JSON parsing."""

    def __init__(self, app: ASGIApp, max_bytes: int | None = None) -> None:
        self.app = app
        self.max_bytes = max_bytes

    @staticmethod
    async def _send_413(scope: Scope, send: Send, max_bytes: int) -> None:
        req_id = (
            scope.get("state", {}).get("request_id")
            or get_request_id()
            or str(uuid.uuid4())
        )
        error_body = json.dumps(
            {
                "detail": f"Request body exceeds maximum allowed size ({max_bytes} bytes).",
                "status_code": 413,
                "request_id": req_id,
            }
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(error_body)).encode("ascii")),
                    (b"x-request-id", req_id.encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": error_body})

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "").upper()
        path = scope.get("path", "")
        if method not in {"POST", "PUT", "PATCH"} or (
            method == "POST" and SOURCES_UPLOAD_REGEX.match(path)
        ):
            await self.app(scope, receive, send)
            return

        max_bytes = (
            self.max_bytes
            if self.max_bytes is not None
            else getattr(settings, "MAX_JSON_BODY_BYTES", 1_048_576)
        )
        if max_bytes <= 0:
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        content_length = headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > max_bytes:
                    await self._send_413(scope, send, max_bytes)
                    return
            except ValueError:
                pass

        chunks: list[Message] = []
        total_bytes = 0
        while True:
            message = await receive()
            if message.get("type") != "http.request":
                chunks.append(message)
                break
            body = message.get("body", b"")
            total_bytes += len(body)
            if total_bytes > max_bytes:
                await self._send_413(scope, send, max_bytes)
                return
            chunks.append(message)
            if not message.get("more_body", False):
                break

        chunk_iter = iter(chunks)

        async def replay_receive() -> Message:
            try:
                return next(chunk_iter)
            except StopIteration:
                return {"type": "http.disconnect"}

        await self.app(scope, replay_receive, send)
