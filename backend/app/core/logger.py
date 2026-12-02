import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

from app.core.correlation import RequestIdFilter, get_endpoint, get_request_id

_SECRET_PATTERNS = (
    (re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"://([^:\s/@]+):([^@\s/]+)@"), r"://\1:[REDACTED]@"),
    (re.compile(r"\b(?:sk|pk|api)[_-]?[A-Za-z0-9]{16,}\b"), "[REDACTED]"),
    (re.compile(r"((?:api[_-]?key|password|secret|token|authorization)\s*[=:]\s*)([^\s,;\"']+)", re.IGNORECASE), r"\1[REDACTED]"),
)
_SENSITIVE_KEY_NAMES = {"password", "hashed_password", "api_key", "secret", "secret_key", "authorization", "token", "access_token"}


def redact_secrets(value: Any) -> Any:
    """Recursively mask credentials, Bearer tokens, and DB passwords in log values."""
    if isinstance(value, str):
        redacted = value
        for pattern, replacement in _SECRET_PATTERNS:
            redacted = pattern.sub(replacement, redacted)
        return redacted
    if isinstance(value, dict):
        return {
            k: ("[REDACTED]" if str(k).lower() in _SENSITIVE_KEY_NAMES else redact_secrets(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact_secrets(v) for v in value]
    return value

RESERVED_FIELDS = {
    # Core event and structured logging fields
    "timestamp",
    "level",
    "event",
    "event_name",
    "request_id",
    "notebook_id",
    "status",
    "duration_ms",
    # Context, logging, and error fields
    "endpoint",
    "logger",
    "message",
    "metadata",
    "error_type",
    "status_code",
    # Standard Python LogRecord attributes that must not be passed through logging.extra
    "name",
    "msg",
    "args",
    "levelname",
    "levelno",
    "pathname",
    "filename",
    "module",
    "exc_info",
    "exc_text",
    "stack_info",
    "lineno",
    "funcName",
    "created",
    "msecs",
    "relativeCreated",
    "thread",
    "threadName",
    "process",
    "processName",
    # Additional LogRecord internals / co_varnames
    "asctime",
    "func",
    "sinfo",
    "taskName",
}


class JSONFormatter(logging.Formatter):
    """Format log records as structured, machine-readable JSON strings."""

    def format(self, record: logging.LogRecord) -> str:
        msg = record.getMessage()

        # If msg is already a JSON string from log_event, parse it
        parsed_payload: dict[str, Any] | None = None
        if isinstance(msg, str) and msg.startswith("{") and msg.endswith("}"):
            try:
                parsed_payload = json.loads(msg)
            except (ValueError, TypeError):
                parsed_payload = None

        req_id = getattr(record, "request_id", None) or get_request_id() or "-"
        actual_endpoint = getattr(record, "endpoint", None) or get_endpoint()

        if parsed_payload is not None:
            if "timestamp" not in parsed_payload:
                parsed_payload["timestamp"] = datetime.fromtimestamp(
                    record.created, tz=timezone.utc
                ).isoformat()
            if "level" not in parsed_payload:
                parsed_payload["level"] = record.levelname
            if "logger" not in parsed_payload:
                parsed_payload["logger"] = record.name
            if parsed_payload.get("request_id") in (None, "-"):
                parsed_payload["request_id"] = req_id

            # Ensure endpoint reflects the actual request endpoint, preventing caller spoofing
            if actual_endpoint:
                parsed_payload["endpoint"] = actual_endpoint
            elif "endpoint" in parsed_payload:
                del parsed_payload["endpoint"]

            # Safe exception diagnostic: never serialize raw exception messages or tracebacks
            if record.exc_info:
                exc_type = record.exc_info[0]
                if exc_type and "error_type" not in parsed_payload:
                    parsed_payload["error_type"] = exc_type.__name__
                exc_val = record.exc_info[1]
                status_code = getattr(exc_val, "status_code", None)
                if isinstance(status_code, int) and "status_code" not in parsed_payload:
                    parsed_payload["status_code"] = status_code

            return json.dumps(redact_secrets(parsed_payload), default=str)

        log_entry: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_secrets(msg),
            "request_id": req_id,
        }
        if actual_endpoint:
            log_entry["endpoint"] = actual_endpoint

        event = getattr(record, "event", None) or getattr(record, "event_name", None)
        if event is not None:
            log_entry["event"] = str(event)
            log_entry["event_name"] = str(event)

        status = getattr(record, "status", None)
        if status is not None:
            log_entry["status"] = str(status)

        duration_ms = getattr(record, "duration_ms", None)
        if duration_ms is not None:
            log_entry["duration_ms"] = duration_ms

        notebook_id = getattr(record, "notebook_id", None)
        if notebook_id is not None:
            log_entry["notebook_id"] = str(notebook_id)

        extra_meta = getattr(record, "metadata", None)
        if isinstance(extra_meta, dict):
            extra_meta = redact_secrets(extra_meta)
            for k, v in extra_meta.items():
                if k not in RESERVED_FIELDS and k not in log_entry:
                    log_entry[k] = v
            log_entry["metadata"] = extra_meta

        # Safe exception diagnostic: never serialize raw exception messages or tracebacks
        if record.exc_info:
            exc_type = record.exc_info[0]
            if exc_type:
                log_entry["error_type"] = exc_type.__name__
            exc_val = record.exc_info[1]
            status_code = getattr(exc_val, "status_code", None)
            if isinstance(status_code, int):
                log_entry["status_code"] = status_code

        return json.dumps(log_entry, default=str)


def log_event(
    logger: logging.Logger,
    event: str,
    *,
    level: int = logging.INFO,
    status: str = "completed",
    duration_ms: float | None = None,
    notebook_id: Any | None = None,
    metadata: dict[str, Any] | None = None,
    **kwargs: Any,
) -> None:
    """Emit a structured event log."""
    combined_meta = dict(metadata or {})
    combined_meta.update(kwargs)
    combined_meta = redact_secrets(combined_meta)

    req_id = get_request_id() or "-"
    nb_id = str(notebook_id) if notebook_id is not None else None
    actual_endpoint = get_endpoint()

    # Filter out reserved fields so caller-provided metadata cannot overwrite them or collide in LogRecord
    safe_top_level = {k: v for k, v in combined_meta.items() if k not in RESERVED_FIELDS}

    payload: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": logging.getLevelName(level),
        "logger": logger.name,
        "event": event,
        "event_name": event,
        "request_id": req_id,
        "notebook_id": nb_id,
        "duration_ms": duration_ms,
        "status": status,
        **safe_top_level,
        "metadata": combined_meta,
    }
    # Only the actual verified request endpoint can be set; caller metadata cannot spoof it
    if actual_endpoint:
        payload["endpoint"] = actual_endpoint

    extra = {
        "request_id": req_id,
        "event": event,
        "event_name": event,
        "status": status,
        "duration_ms": duration_ms,
        "notebook_id": nb_id,
        "metadata": combined_meta,
        **safe_top_level,
    }
    if actual_endpoint:
        extra["endpoint"] = actual_endpoint

    try:
        logger.log(level, json.dumps(payload, default=str), extra=extra)
    except KeyError:
        # Fallback without custom extra keys if an unexpected LogRecord collision occurs
        logger.log(
            level,
            json.dumps(payload, default=str),
            extra={
                "request_id": req_id,
                "event": event,
                "metadata": combined_meta,
            },
        )


def setup_logging():
    from app.core.config import settings

    log_level = getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)
    logging.basicConfig(level=log_level)
    json_formatter = JSONFormatter()
    correlation_filter = RequestIdFilter()
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)
    root_logger.addFilter(correlation_filter)
    for handler in root_logger.handlers:
        handler.setFormatter(json_formatter)
        handler.addFilter(correlation_filter)
