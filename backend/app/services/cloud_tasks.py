"""Google Cloud Tasks enqueueing and OIDC token verification."""

import json
import logging
from uuid import UUID

from fastapi import Header, HTTPException, status

from app.core.config import settings

logger = logging.getLogger(__name__)

_GOOGLE_ISSUERS = {"https://accounts.google.com", "accounts.google.com"}


def enqueue_ingestion_task(
    *,
    source_id: UUID,
    user_id: UUID,
    request_id: str | None = None,
    client=None,
) -> str:
    """Enqueue a Cloud Task to process an uploaded PDF via the internal worker."""
    project_id = settings.GCP_PROJECT_ID.strip()
    queue_name = settings.CLOUD_TASKS_QUEUE.strip()
    region = settings.CLOUD_TASKS_REGION.strip()
    worker_url = settings.CLOUD_TASKS_WORKER_URL.strip()
    service_account = settings.CLOUD_TASKS_SERVICE_ACCOUNT_EMAIL.strip()
    audience = settings.CLOUD_TASKS_OIDC_AUDIENCE.strip() or worker_url

    if not all([project_id, queue_name, region, worker_url, service_account]):
        raise RuntimeError("Cloud Tasks configuration is incomplete.")

    if client is None:
        from google.cloud import tasks_v2

        client = tasks_v2.CloudTasksClient()

    parent = client.queue_path(project_id, region, queue_name)
    headers = {"Content-Type": "application/json"}
    if request_id:
        headers["X-Request-ID"] = request_id

    payload = {
        "source_id": str(source_id),
        "user_id": str(user_id),
        "request_id": request_id,
    }

    task = {
        "http_request": {
            "http_method": "POST",
            "url": worker_url,
            "headers": headers,
            "body": json.dumps(payload).encode("utf-8"),
            "oidc_token": {
                "service_account_email": service_account,
                "audience": audience,
            },
        }
    }

    response = client.create_task(request={"parent": parent, "task": task})
    return getattr(response, "name", "")


def verify_cloud_tasks_oidc(
    authorization: str | None = Header(default=None),
) -> dict:
    """Verify Google OIDC Bearer token and expected service-account identity."""
    expected_email = settings.CLOUD_TASKS_SERVICE_ACCOUNT_EMAIL.strip().lower()
    expected_audience = (
        settings.CLOUD_TASKS_OIDC_AUDIENCE.strip()
        or settings.CLOUD_TASKS_WORKER_URL.strip()
    )
    if not expected_email or not expected_audience:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Cloud Tasks OIDC verification is not configured.",
        )

    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Bearer token.",
        )

    token = authorization[len("Bearer ") :].strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer token.",
        )

    try:
        from google.auth.transport import requests as google_requests
        from google.oauth2 import id_token

        claims = id_token.verify_oauth2_token(
            token,
            google_requests.Request(),
            audience=expected_audience,
        )
    except Exception as exc:
        logger.warning("Cloud Tasks OIDC token verification failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid OIDC token.",
        ) from exc

    issuer = str(claims.get("iss") or "")
    email = str(claims.get("email") or "").strip().lower()
    email_verified = claims.get("email_verified") is True

    if issuer not in _GOOGLE_ISSUERS or not email_verified or email != expected_email:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unauthorized task caller.",
        )

    return claims
