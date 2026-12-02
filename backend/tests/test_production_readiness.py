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
        "QDRANT_URL": "http://qdrant:6333",
        "BACKEND_CORS_ORIGINS": ["https://notes.example.org"],
        "ALLOW_INSECURE_CORS_LOCALHOST": False,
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
