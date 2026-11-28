import anyio
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.correlation import (
    CorrelationIdMiddleware,
    get_request_id,
    request_id_var,
    validate_or_generate_request_id,
)
from app.core.exceptions import global_exception_handler
from app.main import app
from app.services.ingestion_task import run_ingestion_task


@pytest.fixture(autouse=True)
def ensure_context_clean():
    """Ensure context variable is clear before and after each test."""
    assert get_request_id() is None
    yield
    assert get_request_id() is None


def test_validate_or_generate_request_id_valid():
    assert validate_or_generate_request_id("valid-id-123") == "valid-id-123"
    assert validate_or_generate_request_id("trace_id.v1") == "trace_id.v1"
    max_128 = "a" * 128
    assert validate_or_generate_request_id(max_128) == max_128


def test_validate_or_generate_request_id_invalid():
    # Over 128 chars
    too_long = "a" * 129
    res = validate_or_generate_request_id(too_long)
    assert res != too_long
    uuid.UUID(res)

    # Empty string or None
    assert uuid.UUID(validate_or_generate_request_id(""))
    assert uuid.UUID(validate_or_generate_request_id(None))

    # Spaces and control characters
    res_space = validate_or_generate_request_id("id with spaces")
    assert res_space != "id with spaces"
    uuid.UUID(res_space)

    # Non-ASCII / unsafe characters
    res_unsafe = validate_or_generate_request_id("id_with_@#$%")
    assert res_unsafe != "id_with_@#$%"
    uuid.UUID(res_unsafe)


def test_automatic_id_generation_on_success(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert "X-Request-ID" in response.headers
    req_id = response.headers["X-Request-ID"]
    assert uuid.UUID(req_id)


def test_preserve_valid_client_request_id(client):
    custom_id = "client-trace-12345"
    response = client.get(
        "/api/v1/health",
        headers={"X-Request-ID": custom_id},
    )
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == custom_id


def test_invalid_client_request_id_replaced(client):
    response = client.get(
        "/api/v1/health",
        headers={"X-Request-ID": "invalid id with spaces"},
    )
    assert response.status_code == 200
    req_id = response.headers["X-Request-ID"]
    assert req_id != "invalid id with spaces"
    assert uuid.UUID(req_id)


def test_id_on_4xx_responses(client):
    # 404 Not Found
    res_404 = client.get("/api/v1/nonexistent-endpoint")
    assert res_404.status_code == 404
    assert "X-Request-ID" in res_404.headers
    assert uuid.UUID(res_404.headers["X-Request-ID"])

    # 401 Unauthorized
    res_401 = client.get("/api/v1/notebooks")
    assert res_401.status_code == 401
    assert "X-Request-ID" in res_401.headers
    assert uuid.UUID(res_401.headers["X-Request-ID"])


def test_id_on_unexpected_500_response():
    # Use an isolated FastAPI app to avoid mutating shared global app routes
    test_app = FastAPI()
    test_app.add_exception_handler(Exception, global_exception_handler)
    test_app.add_middleware(CorrelationIdMiddleware)

    @test_app.get("/test-crash")
    def trigger_crash():
        raise RuntimeError("Simulated server failure")

    custom_id = "crash-correlation-id"
    error_client = TestClient(test_app, raise_server_exceptions=False)
    response = error_client.get(
        "/test-crash",
        headers={"X-Request-ID": custom_id},
    )
    assert response.status_code == 500
    assert response.headers["X-Request-ID"] == custom_id

    body = response.json()
    assert body["status_code"] == 500
    assert body["detail"] == "Internal server error"
    assert body["request_id"] == custom_id


def test_log_records_contain_request_id(caplog):
    # Use an isolated FastAPI app to avoid mutating shared global app routes
    test_app = FastAPI()
    test_app.add_middleware(CorrelationIdMiddleware)
    test_logger = logging.getLogger("test_logger")

    @test_app.get("/test-log")
    def trigger_log():
        test_logger.info("Test log statement inside request")
        return {"logged": True}

    custom_id = "log-trace-abc-123"
    test_client = TestClient(test_app)
    with caplog.at_level(logging.INFO):
        response = test_client.get(
            "/test-log",
            headers={"X-Request-ID": custom_id},
        )
        assert response.status_code == 200

    matching_records = [
        rec for rec in caplog.records if rec.message == "Test log statement inside request"
    ]
    assert len(matching_records) == 1
    assert getattr(matching_records[0], "request_id", None) == custom_id


def test_no_context_leakage_between_consecutive_requests(client):
    assert get_request_id() is None

    res1 = client.get(
        "/api/v1/health",
        headers={"X-Request-ID": "req-one-111"},
    )
    assert res1.headers["X-Request-ID"] == "req-one-111"
    assert get_request_id() is None

    res2 = client.get(
        "/api/v1/health",
        headers={"X-Request-ID": "req-two-222"},
    )
    assert res2.headers["X-Request-ID"] == "req-two-222"
    assert get_request_id() is None

    res3 = client.get("/api/v1/health")
    assert res3.headers["X-Request-ID"] not in ("req-one-111", "req-two-222")
    assert uuid.UUID(res3.headers["X-Request-ID"])
    assert get_request_id() is None


def test_cors_exposes_request_id(client):
    response = client.get(
        "/api/v1/health",
        headers={"Origin": "http://localhost:3000"},
    )
    assert response.status_code == 200
    expose_headers = response.headers.get("access-control-expose-headers", "")
    assert "x-request-id" in expose_headers.lower()


def test_background_task_request_id_propagation():
    task_request_id = "bg-task-correlated-id"
    observed_id_inside_task = None

    def fake_prepare(*args, **kwargs):
        nonlocal observed_id_inside_task
        observed_id_inside_task = get_request_id()

    with patch(
        "app.services.ingestion_task.SessionLocal",
        return_value=MagicMock(),
    ), patch(
        "app.services.ingestion_task.IngestionService"
    ) as mock_ingestion_class:
        mock_instance = MagicMock()
        mock_instance.prepare_chunks_from_source.side_effect = fake_prepare
        mock_ingestion_class.return_value = mock_instance

        run_ingestion_task(
            source_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            request_id=task_request_id,
        )

    assert observed_id_inside_task == task_request_id
    assert get_request_id() is None


def test_background_task_resets_contextvar_when_session_creation_fails():
    task_request_id = "bg-fail-session-id"

    with patch(
        "app.services.ingestion_task.SessionLocal",
        side_effect=RuntimeError("Database connection failed"),
    ):
        run_ingestion_task(
            source_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            request_id=task_request_id,
        )

    assert get_request_id() is None


def test_background_task_resets_contextvar_when_db_close_fails():
    task_request_id = "bg-fail-close-id"
    mock_db = MagicMock()
    mock_db.close.side_effect = RuntimeError("Close failed")

    with patch(
        "app.services.ingestion_task.SessionLocal",
        return_value=mock_db,
    ), patch(
        "app.services.ingestion_task.IngestionService"
    ) as mock_ingestion_class:
        mock_instance = MagicMock()
        mock_ingestion_class.return_value = mock_instance

        with pytest.raises(RuntimeError, match="Close failed"):
            run_ingestion_task(
                source_id=uuid.uuid4(),
                user_id=uuid.uuid4(),
                request_id=task_request_id,
            )

    assert get_request_id() is None


def test_concurrent_request_isolation():
    num_requests = 16

    def make_request(idx: int) -> tuple[str, str | None]:
        req_id = f"concurrent-req-{idx}"
        worker_client = TestClient(app)
        resp = worker_client.get(
            "/api/v1/health",
            headers={"X-Request-ID": req_id},
        )
        assert resp.status_code == 200
        return req_id, resp.headers.get("X-Request-ID")

    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(make_request, range(num_requests)))

    for sent_id, received_id in results:
        assert sent_id == received_id

    assert get_request_id() is None


def test_concurrent_interleaved_async_request_isolation():
    test_app = FastAPI()
    test_app.add_middleware(CorrelationIdMiddleware)

    @test_app.get("/interleaved")
    async def interleaved():
        before_sleep = get_request_id()
        await anyio.sleep(0.01)
        after_sleep = get_request_id()
        return {"before": before_sleep, "after": after_sleep}

    def worker(idx: int):
        worker_client = TestClient(test_app)
        custom_id = f"interleaved-req-{idx}"
        resp = worker_client.get(
            "/interleaved",
            headers={"X-Request-ID": custom_id},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["before"] == custom_id
        assert data["after"] == custom_id
        assert resp.headers["X-Request-ID"] == custom_id

    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(worker, range(8)))

    assert get_request_id() is None
