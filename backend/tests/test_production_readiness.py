"""Section E automated tests for production configuration, CORS, isolation, and readiness."""

from unittest.mock import Mock

import pytest

from app.core.config import Settings, validate_cors_origins, validate_runtime_settings


def _valid_prod_settings(**overrides) -> Settings:
    base = {
        "ENVIRONMENT": "production",
        "DEBUG": False,
        "SECRET_KEY": "A" * 48,
        "DATABASE_URL": "postgresql://rag_prod_user:pw@postgres:5432/rag_notebook_prod",
        "DATABASE_URL_UNPOOLED": "postgresql://rag_prod_user:pw@ep-direct.aws.neon.tech/rag_notebook_prod",
        "QDRANT_URL": "http://qdrant:6333",
        "QDRANT_API_KEY": "qdrant-prod-api-key",
        "LLM_API_KEY": "llm-prod-api-key",
        "LLM_MODEL": "gpt-4o-mini",
        "TRUSTED_PROXY_HOPS": 1,
        "BACKEND_CORS_ORIGINS": ["https://notes.example.org"],
        "ALLOW_INSECURE_CORS_LOCALHOST": False,
        "STORAGE_BACKEND": "r2",
        "R2_ENDPOINT_URL": "https://acct.r2.cloudflarestorage.com",
        "R2_ACCESS_KEY_ID": "r2-access-key",
        "R2_SECRET_ACCESS_KEY": "r2-secret-key",
        "R2_BUCKET_NAME": "rag-notebook-private",
        "TASK_DISPATCHER": "cloud_tasks",
        "GCP_PROJECT_ID": "rag-notebook-prod",
        "CLOUD_TASKS_QUEUE": "pdf-ingestion",
        "CLOUD_TASKS_REGION": "us-central1",
        "CLOUD_TASKS_WORKER_URL": "https://api.example.org/api/v1/internal/tasks/ingest",
        "CLOUD_TASKS_SERVICE_ACCOUNT_EMAIL": "tasks-invoker@rag-notebook-prod.iam.gserviceaccount.com",
    }
    base.update(overrides)
    return Settings(**base)


def test_cors_validation_rejects_wildcards_malformed_and_insecure_prod():
    with pytest.raises(ValueError, match="Wildcard"):
        validate_cors_origins(["*"], environment="development")

    with pytest.raises(ValueError, match="Wildcard"):
        validate_cors_origins(["*"], environment="production")

    with pytest.raises(ValueError, match="Invalid CORS origin"):
        validate_cors_origins(["not-a-url"], environment="production")

    with pytest.raises(ValueError, match="must not include path"):
        validate_cors_origins(["https://app.example.org/api"], environment="production")

    with pytest.raises(ValueError, match="must use HTTPS"):
        validate_cors_origins(["http://app.example.org"], environment="production")

    with pytest.raises(ValueError, match="must use HTTPS|Localhost CORS"):
        validate_cors_origins(["http://localhost:3000"], environment="production")

    with pytest.raises(ValueError, match="Localhost CORS"):
        validate_cors_origins(["https://localhost:3000"], environment="production")

    with pytest.raises(ValueError, match="at least one explicit origin"):
        validate_cors_origins([], environment="production")

    assert validate_cors_origins(
        ["https://app.example.org/"], environment="production"
    ) == ["https://app.example.org"]


def test_runtime_settings_fail_closed_in_production():
    # Valid configuration passes cleanly
    validate_runtime_settings(_valid_prod_settings())

    with pytest.raises(ValueError, match="DEBUG must be False"):
        validate_runtime_settings(_valid_prod_settings(DEBUG=True))

    with pytest.raises(ValueError, match="at least 32"):
        validate_runtime_settings(_valid_prod_settings(SECRET_KEY="short"))

    with pytest.raises(ValueError, match="non-placeholder"):
        validate_runtime_settings(
            _valid_prod_settings(SECRET_KEY="replace_with_a_very_long_placeholder_key_value")
        )

    with pytest.raises(ValueError, match="DATABASE_URL"):
        validate_runtime_settings(_valid_prod_settings(DATABASE_URL=""))

    with pytest.raises(ValueError, match="DATABASE_URL_UNPOOLED must be configured"):
        validate_runtime_settings(_valid_prod_settings(DATABASE_URL_UNPOOLED=""))

    with pytest.raises(ValueError, match="PgBouncer '-pooler'"):
        validate_runtime_settings(
            _valid_prod_settings(
                DATABASE_URL_UNPOOLED="postgresql://rag_prod_user:pw@ep-abc-pooler.aws.neon.tech/neondb"
            )
        )

    with pytest.raises(ValueError, match="development/test database"):
        validate_runtime_settings(
            _valid_prod_settings(
                DATABASE_URL_UNPOOLED="postgresql://rag_user:pw@localhost:5432/rag_notebook"
            )
        )

    # Dev/test DB isolation check
    with pytest.raises(ValueError, match="development/test database"):
        validate_runtime_settings(
            _valid_prod_settings(
                DATABASE_URL="postgresql://rag_user:pw@localhost:5432/rag_notebook"
            )
        )

    with pytest.raises(ValueError, match="development/test database"):
        validate_runtime_settings(
            _valid_prod_settings(
                DATABASE_URL="postgresql://rag_user:pw@localhost:5432/rag_notebook_test"
            )
        )

    # Local dev Qdrant localhost isolation check
    with pytest.raises(ValueError, match="local development Qdrant"):
        validate_runtime_settings(_valid_prod_settings(QDRANT_URL="http://localhost:6333"))

    # Qdrant API key and LLM settings must be non-empty and non-placeholder in production
    for field_name in ("QDRANT_API_KEY", "LLM_API_KEY", "LLM_MODEL"):
        with pytest.raises(ValueError, match=field_name):
            validate_runtime_settings(_valid_prod_settings(**{field_name: ""}))
        with pytest.raises(ValueError, match=field_name):
            validate_runtime_settings(_valid_prod_settings(**{field_name: "your-chosen-model-example"}))

    # Local storage and local BackgroundTasks are forbidden in production
    with pytest.raises(ValueError, match="Production STORAGE_BACKEND must be 'r2' or 's3'"):
        validate_runtime_settings(_valid_prod_settings(STORAGE_BACKEND="local"))

    with pytest.raises(ValueError, match="Production TASK_DISPATCHER must be 'cloud_tasks'"):
        validate_runtime_settings(_valid_prod_settings(TASK_DISPATCHER="local"))


def test_security_headers_attached(client):
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert resp.headers["referrer-policy"] == "strict-origin-when-cross-origin"


def test_readiness_endpoint_ok_and_degraded_without_leaking_secrets(
    client, monkeypatch
):
    from app.api.routes import health as health_route

    # Live PostgreSQL + Qdrant readiness integration check
    ready_resp = client.get("/api/v1/health/ready")
    assert ready_resp.status_code == 200
    assert ready_resp.json() == {
        "status": "ok",
        "checks": {"database": "ok", "qdrant": "ok"},
    }

    # Simulated Qdrant failure with secret string inside exception must return 503 with safe body
    class BrokenVectorStore:
        def __init__(self, url):
            self.client = Mock()
            self.client.get_collections.side_effect = RuntimeError(
                "Connection failed to https://secret_api_key@qdrant.internal:6333"
            )

        def close(self):
            pass

    monkeypatch.setattr(health_route, "VectorStore", BrokenVectorStore)
    degraded_resp = client.get("/api/v1/health/ready")
    assert degraded_resp.status_code == 503
    assert degraded_resp.json() == {
        "status": "degraded",
        "checks": {"database": "ok", "qdrant": "error"},
    }
    assert "secret_api_key" not in degraded_resp.text


def test_vector_store_forwards_optional_qdrant_api_key(monkeypatch):
    from app.rag import vector_store as vs_module

    captured = {}

    class DummyQdrantClient:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(vs_module, "QdrantClient", DummyQdrantClient)
    monkeypatch.setattr(vs_module.settings, "QDRANT_API_KEY", "cloud-qdrant-key")

    vs_module.VectorStore(url="https://cloud.qdrant.io:6333")
    assert captured["api_key"] == "cloud-qdrant-key"
    assert captured["timeout"] == vs_module.settings.QDRANT_TIMEOUT

    monkeypatch.setattr(vs_module.settings, "QDRANT_API_KEY", "")
    vs_module.VectorStore(url="http://localhost:6333")
    assert captured["api_key"] is None


def test_r2_storage_validation_in_production():
    valid_r2 = _valid_prod_settings(
        STORAGE_BACKEND="r2",
        R2_ENDPOINT_URL="https://acct.r2.cloudflarestorage.com",
        R2_ACCESS_KEY_ID="r2-access-key",
        R2_SECRET_ACCESS_KEY="r2-secret-key",
        R2_BUCKET_NAME="rag-notebook-private",
    )
    validate_runtime_settings(valid_r2)

    with pytest.raises(ValueError, match="R2_ENDPOINT_URL must use HTTPS"):
        validate_runtime_settings(
            _valid_prod_settings(
                STORAGE_BACKEND="r2",
                R2_ENDPOINT_URL="http://acct.r2.cloudflarestorage.com",
                R2_ACCESS_KEY_ID="r2-access-key",
                R2_SECRET_ACCESS_KEY="r2-secret-key",
                R2_BUCKET_NAME="rag-notebook-private",
            )
        )

    with pytest.raises(ValueError, match="R2_BUCKET_NAME"):
        validate_runtime_settings(
            _valid_prod_settings(
                STORAGE_BACKEND="r2",
                R2_ENDPOINT_URL="https://acct.r2.cloudflarestorage.com",
                R2_ACCESS_KEY_ID="r2-access-key",
                R2_SECRET_ACCESS_KEY="r2-secret-key",
                R2_BUCKET_NAME="",
            )
        )


def test_database_engine_pool_reliability():
    from app.core.database import engine

    assert engine.pool._pre_ping is True
    assert engine.pool._recycle == 300


def test_cloud_tasks_validation_in_production():
    valid_ct = _valid_prod_settings(
        TASK_DISPATCHER="cloud_tasks",
        GCP_PROJECT_ID="rag-notebook-prod",
        CLOUD_TASKS_QUEUE="pdf-ingestion",
        CLOUD_TASKS_REGION="us-central1",
        CLOUD_TASKS_WORKER_URL="https://api.example.org/api/v1/internal/tasks/ingest",
        CLOUD_TASKS_SERVICE_ACCOUNT_EMAIL="tasks-invoker@rag-notebook-prod.iam.gserviceaccount.com",
    )
    validate_runtime_settings(valid_ct)

    with pytest.raises(ValueError, match="CLOUD_TASKS_WORKER_URL must use HTTPS"):
        validate_runtime_settings(
            _valid_prod_settings(
                TASK_DISPATCHER="cloud_tasks",
                GCP_PROJECT_ID="rag-notebook-prod",
                CLOUD_TASKS_QUEUE="pdf-ingestion",
                CLOUD_TASKS_REGION="us-central1",
                CLOUD_TASKS_WORKER_URL="http://api.example.org/api/v1/internal/tasks/ingest",
                CLOUD_TASKS_SERVICE_ACCOUNT_EMAIL="tasks-invoker@rag-notebook-prod.iam.gserviceaccount.com",
            )
        )

    with pytest.raises(ValueError, match="CLOUD_TASKS_SERVICE_ACCOUNT_EMAIL"):
        validate_runtime_settings(
            _valid_prod_settings(
                TASK_DISPATCHER="cloud_tasks",
                GCP_PROJECT_ID="rag-notebook-prod",
                CLOUD_TASKS_QUEUE="pdf-ingestion",
                CLOUD_TASKS_REGION="us-central1",
                CLOUD_TASKS_WORKER_URL="https://api.example.org/api/v1/internal/tasks/ingest",
                CLOUD_TASKS_SERVICE_ACCOUNT_EMAIL="",
            )
        )


def test_alembic_prefers_unpooled_database_url(monkeypatch):
    import contextlib
    import importlib.util
    from pathlib import Path
    from types import SimpleNamespace
    import alembic

    fake_context = SimpleNamespace(
        config=SimpleNamespace(config_file_name=None),
        is_offline_mode=lambda: True,
        configure=lambda **_: None,
        begin_transaction=lambda: contextlib.nullcontext(),
        run_migrations=lambda: None,
    )
    monkeypatch.setattr(alembic, "context", fake_context, raising=False)

    env_path = Path(__file__).resolve().parents[1] / "alembic" / "env.py"
    spec = importlib.util.spec_from_file_location("test_alembic_env", env_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    monkeypatch.setattr(mod.settings, "DATABASE_URL", "postgresql://user:pw@ep-pooler.neon.tech/neondb")
    monkeypatch.setattr(mod.settings, "DATABASE_URL_UNPOOLED", "postgresql://user:pw@ep-direct.neon.tech/neondb")
    assert mod.get_migration_database_url() == "postgresql://user:pw@ep-direct.neon.tech/neondb"

    monkeypatch.setattr(mod.settings, "DATABASE_URL_UNPOOLED", "")
    assert mod.get_migration_database_url() == "postgresql://user:pw@ep-pooler.neon.tech/neondb"
