"""Tests for Cloud Tasks enqueueing, OIDC verification, worker idempotency, and failure handling."""

import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from google.oauth2 import id_token

from app.api.routes import internal_tasks as internal_tasks_route
from app.api.routes import sources as sources_route
from app.core.config import settings
from app.main import app
from app.models.notebooks import Notebook
from app.models.source import Source
from app.models.user import User
from app.rag.document_processor import DocumentProcessingError
from app.services.cloud_tasks import enqueue_ingestion_task


def _register_and_login(client, email: str) -> tuple[dict[str, str], str]:
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!"},
    )
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPassword123!"},
    )
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, email


def _create_notebook(client, headers: dict[str, str], title: str = "Tasks NB") -> str:
    resp = client.post("/api/v1/notebooks", json={"title": title}, headers=headers)
    assert resp.status_code == 201
    return resp.json()["id"]


def test_enqueue_ingestion_task_builds_oidc_http_request(monkeypatch):
    monkeypatch.setattr(settings, "GCP_PROJECT_ID", "proj-123")
    monkeypatch.setattr(settings, "CLOUD_TASKS_QUEUE", "ingest-queue")
    monkeypatch.setattr(settings, "CLOUD_TASKS_REGION", "asia-south1")
    monkeypatch.setattr(
        settings,
        "CLOUD_TASKS_WORKER_URL",
        "https://backend.run.app/api/v1/internal/tasks/ingest",
    )
    monkeypatch.setattr(
        settings,
        "CLOUD_TASKS_SERVICE_ACCOUNT_EMAIL",
        "invoker@proj-123.iam.gserviceaccount.com",
    )
    monkeypatch.setattr(settings, "CLOUD_TASKS_OIDC_AUDIENCE", "")

    captured = {}

    class _FakeTasksClient:
        def queue_path(self, project: str, region: str, queue: str) -> str:
            return f"projects/{project}/locations/{region}/queues/{queue}"

        def create_task(self, *, request: dict):
            captured.update(request)
            return SimpleNamespace(name=f"{request['parent']}/tasks/task-1")

    sid = uuid4()
    uid = uuid4()
    task_name = enqueue_ingestion_task(
        source_id=sid,
        user_id=uid,
        request_id="req-abc",
        client=_FakeTasksClient(),
    )

    assert task_name.endswith("/tasks/task-1")
    assert captured["parent"] == "projects/proj-123/locations/asia-south1/queues/ingest-queue"
    http_req = captured["task"]["http_request"]
    assert http_req["url"] == "https://backend.run.app/api/v1/internal/tasks/ingest"
    assert http_req["headers"]["X-Request-ID"] == "req-abc"
    assert http_req["oidc_token"] == {
        "service_account_email": "invoker@proj-123.iam.gserviceaccount.com",
        "audience": "https://backend.run.app/api/v1/internal/tasks/ingest",
    }
    body = json.loads(http_req["body"].decode("utf-8"))
    assert body == {"source_id": str(sid), "user_id": str(uid), "request_id": "req-abc"}


def test_worker_rejects_missing_invalid_and_wrong_service_account_oidc(client, monkeypatch):
    monkeypatch.setattr(
        settings,
        "CLOUD_TASKS_SERVICE_ACCOUNT_EMAIL",
        "invoker@proj-123.iam.gserviceaccount.com",
    )
    monkeypatch.setattr(
        settings,
        "CLOUD_TASKS_WORKER_URL",
        "https://backend.run.app/api/v1/internal/tasks/ingest",
    )

    payload = {"source_id": str(uuid4()), "user_id": str(uuid4())}

    # Missing Authorization header
    r1 = client.post("/api/v1/internal/tasks/ingest", json=payload)
    assert r1.status_code == 401

    # Invalid token rejected by Google verifier
    monkeypatch.setattr(
        id_token,
        "verify_oauth2_token",
        lambda *args, **kwargs: (_ for _ in ()).throw(ValueError("bad token")),
    )
    r2 = client.post(
        "/api/v1/internal/tasks/ingest",
        json=payload,
        headers={"Authorization": "Bearer bad-token"},
    )
    assert r2.status_code == 401

    # Valid signature but wrong service account email
    monkeypatch.setattr(
        id_token,
        "verify_oauth2_token",
        lambda *args, **kwargs: {
            "iss": "https://accounts.google.com",
            "email": "attacker@other.iam.gserviceaccount.com",
            "email_verified": True,
        },
    )
    r3 = client.post(
        "/api/v1/internal/tasks/ingest",
        json=payload,
        headers={"Authorization": "Bearer valid-other"},
    )
    assert r3.status_code == 403


def test_worker_processes_idempotently_and_enforces_tenant_isolation(
    client, db, tmp_path, monkeypatch
):
    monkeypatch.setattr(
        settings,
        "CLOUD_TASKS_SERVICE_ACCOUNT_EMAIL",
        "invoker@proj-123.iam.gserviceaccount.com",
    )
    monkeypatch.setattr(
        settings,
        "CLOUD_TASKS_WORKER_URL",
        "https://backend.run.app/api/v1/internal/tasks/ingest",
    )
    monkeypatch.setattr(
        id_token,
        "verify_oauth2_token",
        lambda *args, **kwargs: {
            "iss": "https://accounts.google.com",
            "email": "invoker@proj-123.iam.gserviceaccount.com",
            "email_verified": True,
        },
    )

    headers_a, email_a = _register_and_login(client, "worker_a@example.com")
    headers_b, _ = _register_and_login(client, "worker_b@example.com")
    nb_a = _create_notebook(client, headers_a)
    user_a = db.query(User).filter(User.email == email_a).first()
    user_b = db.query(User).filter(User.email == "worker_b@example.com").first()

    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\nhello")
    source = Source(
        id=uuid4(),
        notebook_id=nb_a,
        user_id=user_a.id,
        filename="sample.pdf",
        file_path=str(pdf_path),
        file_size=15,
        file_type="pdf",
        status="PROCESSING",
    )
    db.add(source)
    db.commit()

    calls = {"count": 0}

    class _FakeIngestService:
        def prepare_chunks_from_source(self, *, db, source_id, user_id, allow_processing=False):
            calls["count"] += 1
            assert allow_processing is True
            src = db.query(Source).filter(Source.id == source_id, Source.user_id == user_id).first()
            src.status = "COMPLETED"
            db.commit()
            return []

    app.dependency_overrides[internal_tasks_route.get_ingestion_service] = lambda: _FakeIngestService()
    try:
        # Wrong user_id must not process User A's source
        wrong_user = client.post(
            "/api/v1/internal/tasks/ingest",
            json={"source_id": str(source.id), "user_id": str(user_b.id)},
            headers={"Authorization": "Bearer good"},
        )
        assert wrong_user.status_code == 200
        assert wrong_user.json()["status"] == "ignored"
        assert calls["count"] == 0

        # First valid delivery processes source
        first = client.post(
            "/api/v1/internal/tasks/ingest",
            json={"source_id": str(source.id), "user_id": str(user_a.id)},
            headers={"Authorization": "Bearer good"},
        )
        assert first.status_code == 200
        assert first.json()["status"] == "completed"
        assert calls["count"] == 1

        # Duplicate delivery when already COMPLETED is a safe no-op
        dup = client.post(
            "/api/v1/internal/tasks/ingest",
            json={"source_id": str(source.id), "user_id": str(user_a.id)},
            headers={"Authorization": "Bearer good"},
        )
        assert dup.status_code == 200
        assert dup.json()["status"] == "already_completed"
        assert calls["count"] == 1
    finally:
        app.dependency_overrides.pop(internal_tasks_route.get_ingestion_service, None)


def test_worker_retries_transient_errors_and_marks_terminal_failed(
    client, db, tmp_path, monkeypatch
):
    monkeypatch.setattr(
        settings,
        "CLOUD_TASKS_SERVICE_ACCOUNT_EMAIL",
        "invoker@proj-123.iam.gserviceaccount.com",
    )
    monkeypatch.setattr(
        settings,
        "CLOUD_TASKS_WORKER_URL",
        "https://backend.run.app/api/v1/internal/tasks/ingest",
    )
    monkeypatch.setattr(settings, "CLOUD_TASKS_MAX_ATTEMPTS", 3)
    monkeypatch.setattr(
        id_token,
        "verify_oauth2_token",
        lambda *args, **kwargs: {
            "iss": "https://accounts.google.com",
            "email": "invoker@proj-123.iam.gserviceaccount.com",
            "email_verified": True,
        },
    )

    headers, email = _register_and_login(client, "retry_user@example.com")
    nb_id = _create_notebook(client, headers)
    user = db.query(User).filter(User.email == email).first()

    pdf_path = tmp_path / "retry.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\nretry")
    source = Source(
        id=uuid4(),
        notebook_id=nb_id,
        user_id=user.id,
        filename="retry.pdf",
        file_path=str(pdf_path),
        file_size=15,
        file_type="pdf",
        status="PROCESSING",
    )
    db.add(source)
    db.commit()

    class _TransientFailService:
        def prepare_chunks_from_source(self, *, db, source_id, user_id, allow_processing=False):
            src = db.query(Source).filter(Source.id == source_id, Source.user_id == user_id).first()
            src.status = "FAILED"
            src.error_message = "Ingestion failed: RuntimeError"
            db.commit()
            raise RuntimeError("transient qdrant timeout")

    app.dependency_overrides[internal_tasks_route.get_ingestion_service] = lambda: _TransientFailService()
    try:
        # Attempt 1 (retry_count=0 < 2): returns 500 to trigger Cloud Tasks retry, Source is FAILED (not stuck PROCESSING)
        r_retry = client.post(
            "/api/v1/internal/tasks/ingest",
            json={"source_id": str(source.id), "user_id": str(user.id)},
            headers={"Authorization": "Bearer good", "X-CloudTasks-TaskRetryCount": "0"},
        )
        assert r_retry.status_code == 500
        db.refresh(source)
        assert source.status == "FAILED"

        # Terminal attempt (retry_count=2, 3rd attempt == max_attempts): returns 200 to stop retries
        r_terminal = client.post(
            "/api/v1/internal/tasks/ingest",
            json={"source_id": str(source.id), "user_id": str(user.id)},
            headers={"Authorization": "Bearer good", "X-CloudTasks-TaskRetryCount": "2"},
        )
        assert r_terminal.status_code == 200
        assert r_terminal.json()["status"] == "failed_terminal"
        db.refresh(source)
        assert source.status == "FAILED"
    finally:
        app.dependency_overrides.pop(internal_tasks_route.get_ingestion_service, None)


def test_upload_enqueues_cloud_task_and_handles_enqueue_failure(client, db, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "TASK_DISPATCHER", "cloud_tasks")
    headers, _ = _register_and_login(client, "uploader_ct@example.com")
    nb_id = _create_notebook(client, headers)

    enqueued = []
    app.dependency_overrides[sources_route.get_task_enqueuer] = lambda: (
        lambda **kwargs: enqueued.append(kwargs) or "task-ok"
    )
    try:
        resp = client.post(
            f"/api/v1/notebooks/{nb_id}/sources",
            files={"file": ("notes.pdf", b"%PDF-1.4\ncontent", "application/pdf")},
            headers=headers,
        )
        assert resp.status_code == 202
        body = resp.json()
        assert body["status"] == "PROCESSING"
        assert len(enqueued) == 1
        assert str(enqueued[0]["source_id"]) == body["id"]
    finally:
        app.dependency_overrides.pop(sources_route.get_task_enqueuer, None)

    # Enqueue failure must mark Source FAILED and return 503 (never stuck in PROCESSING)
    app.dependency_overrides[sources_route.get_task_enqueuer] = lambda: (
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("cloud tasks down"))
    )
    try:
        fail_resp = client.post(
            f"/api/v1/notebooks/{nb_id}/sources",
            files={"file": ("fail.pdf", b"%PDF-1.4\ncontent", "application/pdf")},
            headers=headers,
        )
        assert fail_resp.status_code == 503
        listed = client.get(f"/api/v1/notebooks/{nb_id}/sources", headers=headers).json()
        failed_src = next(s for s in listed if s["filename"] == "fail.pdf")
        assert failed_src["status"] == "FAILED"
    finally:
        app.dependency_overrides.pop(sources_route.get_task_enqueuer, None)


def test_worker_advisory_lock_contention_release_and_independent_sources(
    client, db, tmp_path, monkeypatch
):
    from sqlalchemy import text

    monkeypatch.setattr(
        settings,
        "CLOUD_TASKS_SERVICE_ACCOUNT_EMAIL",
        "invoker@proj-123.iam.gserviceaccount.com",
    )
    monkeypatch.setattr(
        settings,
        "CLOUD_TASKS_WORKER_URL",
        "https://backend.run.app/api/v1/internal/tasks/ingest",
    )
    monkeypatch.setattr(settings, "CLOUD_TASKS_MAX_ATTEMPTS", 5)
    # Keep worker advisory lock on db.get_bind() so it shares the test DB with holder.
    monkeypatch.setattr(settings, "DATABASE_URL_UNPOOLED", "")
    monkeypatch.setattr(
        id_token,
        "verify_oauth2_token",
        lambda *args, **kwargs: {
            "iss": "https://accounts.google.com",
            "email": "invoker@proj-123.iam.gserviceaccount.com",
            "email_verified": True,
        },
    )

    headers, email = _register_and_login(client, "lock_user@example.com")
    nb_id = _create_notebook(client, headers)
    user = db.query(User).filter(User.email == email).first()

    pdf_1 = tmp_path / "doc1.pdf"
    pdf_2 = tmp_path / "doc2.pdf"
    pdf_1.write_bytes(b"%PDF-1.4\n1")
    pdf_2.write_bytes(b"%PDF-1.4\n2")

    src_1 = Source(
        id=uuid4(),
        notebook_id=nb_id,
        user_id=user.id,
        filename="doc1.pdf",
        file_path=str(pdf_1),
        file_size=11,
        file_type="pdf",
        status="PROCESSING",
    )
    src_2 = Source(
        id=uuid4(),
        notebook_id=nb_id,
        user_id=user.id,
        filename="doc2.pdf",
        file_path=str(pdf_2),
        file_size=11,
        file_type="pdf",
        status="PROCESSING",
    )
    db.add_all([src_1, src_2])
    db.commit()

    calls: list[str] = []

    class _SelectiveIngestService:
        def prepare_chunks_from_source(self, *, db, source_id, user_id, allow_processing=False):
            calls.append(str(source_id))
            if source_id == src_1.id:
                raise RuntimeError("boom during ingestion")
            src = db.query(Source).filter(Source.id == source_id, Source.user_id == user_id).first()
            src.status = "COMPLETED"
            db.commit()
            return []

    app.dependency_overrides[internal_tasks_route.get_ingestion_service] = lambda: _SelectiveIngestService()
    try:
        # 1. Hold advisory lock for src_1 on a separate connection -> simulates concurrent worker
        with db.get_bind().connect().execution_options(isolation_level="AUTOCOMMIT") as holder:
            assert holder.execute(
                text("SELECT pg_try_advisory_lock(hashtext(:k))"),
                {"k": str(src_1.id)},
            ).scalar() is True

            try:
                # Contended delivery for src_1 must return 500 without running ingestion
                contended = client.post(
                    "/api/v1/internal/tasks/ingest",
                    json={"source_id": str(src_1.id), "user_id": str(user.id)},
                    headers={"Authorization": "Bearer good"},
                )
                assert contended.status_code == 500
                assert contended.json()["reason"] == "ingestion_locked"
                assert calls == []

                # Independent src_2 must still ingest concurrently while src_1 is locked
                indep = client.post(
                    "/api/v1/internal/tasks/ingest",
                    json={"source_id": str(src_2.id), "user_id": str(user.id)},
                    headers={"Authorization": "Bearer good"},
                )
                assert indep.status_code == 200
                assert indep.json()["status"] == "completed"
                assert calls == [str(src_2.id)]
            finally:
                holder.execute(
                    text("SELECT pg_advisory_unlock(hashtext(:k))"),
                    {"k": str(src_1.id)},
                )

        # 2. Exception during src_1 ingestion must release the advisory lock cleanly
        err_resp = client.post(
            "/api/v1/internal/tasks/ingest",
            json={"source_id": str(src_1.id), "user_id": str(user.id)},
            headers={"Authorization": "Bearer good", "X-CloudTasks-TaskRetryCount": "0"},
        )
        assert err_resp.status_code == 500

        with db.get_bind().connect().execution_options(isolation_level="AUTOCOMMIT") as checker:
            reacquired = checker.execute(
                text("SELECT pg_try_advisory_lock(hashtext(:k))"),
                {"k": str(src_1.id)},
            ).scalar()
            assert reacquired is True
            checker.execute(
                text("SELECT pg_advisory_unlock(hashtext(:k))"),
                {"k": str(src_1.id)},
            )

        # 3. Completed source after lock acquisition returns 200 already_completed without re-ingesting
        calls_before = len(calls)
        dup_resp = client.post(
            "/api/v1/internal/tasks/ingest",
            json={"source_id": str(src_2.id), "user_id": str(user.id)},
            headers={"Authorization": "Bearer good"},
        )
        assert dup_resp.status_code == 200
        assert dup_resp.json()["status"] == "already_completed"
        assert len(calls) == calls_before
    finally:
        app.dependency_overrides.pop(internal_tasks_route.get_ingestion_service, None)


def test_worker_uses_unpooled_nullpool_engine_for_advisory_locks_and_disposes_on_exception(
    client, db, tmp_path, monkeypatch
):
    from sqlalchemy import create_engine as real_create_engine, pool, text

    monkeypatch.setattr(settings, "DATABASE_URL_UNPOOLED", settings.TEST_DATABASE_URL)
    monkeypatch.setattr(
        settings,
        "CLOUD_TASKS_SERVICE_ACCOUNT_EMAIL",
        "invoker@proj-123.iam.gserviceaccount.com",
    )
    monkeypatch.setattr(
        settings,
        "CLOUD_TASKS_WORKER_URL",
        "https://backend.run.app/api/v1/internal/tasks/ingest",
    )
    monkeypatch.setattr(settings, "CLOUD_TASKS_MAX_ATTEMPTS", 5)
    monkeypatch.setattr(
        id_token,
        "verify_oauth2_token",
        lambda *args, **kwargs: {
            "iss": "https://accounts.google.com",
            "email": "invoker@proj-123.iam.gserviceaccount.com",
            "email_verified": True,
        },
    )

    headers, email = _register_and_login(client, "unpooled_lock@example.com")
    nb_id = _create_notebook(client, headers)
    user = db.query(User).filter(User.email == email).first()

    pdf_path = tmp_path / "unpooled.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\nunpooled")
    src = Source(
        id=uuid4(),
        notebook_id=nb_id,
        user_id=user.id,
        filename="unpooled.pdf",
        file_path=str(pdf_path),
        file_size=18,
        file_type="pdf",
        status="PROCESSING",
    )
    db.add(src)
    db.commit()

    created_engines: list[dict] = []

    def _spy_create_engine(url, **kwargs):
        eng = real_create_engine(url, **kwargs)
        orig_dispose = eng.dispose
        record = {"url": url, "poolclass": kwargs.get("poolclass"), "disposed": False}

        def _wrapped_dispose():
            record["disposed"] = True
            return orig_dispose()

        eng.dispose = _wrapped_dispose
        created_engines.append(record)
        return eng

    monkeypatch.setattr(internal_tasks_route, "create_engine", _spy_create_engine)

    class _BoomService:
        def prepare_chunks_from_source(self, *, db, source_id, user_id, allow_processing=False):
            raise RuntimeError("unpooled boom")

    app.dependency_overrides[internal_tasks_route.get_ingestion_service] = lambda: _BoomService()
    try:
        resp = client.post(
            "/api/v1/internal/tasks/ingest",
            json={"source_id": str(src.id), "user_id": str(user.id)},
            headers={"Authorization": "Bearer good", "X-CloudTasks-TaskRetryCount": "0"},
        )
        assert resp.status_code == 500
        assert len(created_engines) == 1
        assert created_engines[0]["url"] == settings.TEST_DATABASE_URL
        assert created_engines[0]["poolclass"] is pool.NullPool
        assert created_engines[0]["disposed"] is True

        # Lock must be released cleanly so another connection can acquire it immediately
        with db.get_bind().connect().execution_options(isolation_level="AUTOCOMMIT") as checker:
            assert checker.execute(
                text("SELECT pg_try_advisory_lock(hashtext(:k))"),
                {"k": str(src.id)},
            ).scalar() is True
            checker.execute(
                text("SELECT pg_advisory_unlock(hashtext(:k))"),
                {"k": str(src.id)},
            )
    finally:
        app.dependency_overrides.pop(internal_tasks_route.get_ingestion_service, None)
