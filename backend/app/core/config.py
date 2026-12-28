
from urllib.parse import urlparse

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_PLACEHOLDER_MARKERS = (
    "replace_with",
    "changeme",
    "test-only",
    "your_production",
    "example",
)


class Settings(BaseSettings):
    PROJECT_NAME: str = "RAG Notebook"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"

    BACKEND_CORS_ORIGINS: list[str] = ["http://localhost:3000"]
    ALLOW_INSECURE_CORS_LOCALHOST: bool = False

    DATABASE_URL: str = ""
    DATABASE_URL_UNPOOLED: str = ""
    TEST_DATABASE_URL: str = ""
    SECRET_KEY: str = ""
    QDRANT_URL: str = "http://localhost:6333"
    QDRANT_API_KEY: str = ""
    QDRANT_COLLECTION: str = "rag_notebook_chunks"
    UPLOAD_DIR: str = "uploads"
    STORAGE_BACKEND: str = "local"
    R2_ENDPOINT_URL: str = ""
    R2_ACCESS_KEY_ID: str = ""
    R2_SECRET_ACCESS_KEY: str = ""
    R2_BUCKET_NAME: str = ""
    R2_REGION: str = "auto"

    # Background ingestion dispatch ("local" for dev, "cloud_tasks" for Cloud Run)
    TASK_DISPATCHER: str = "local"
    GCP_PROJECT_ID: str = ""
    CLOUD_TASKS_QUEUE: str = ""
    CLOUD_TASKS_REGION: str = ""
    CLOUD_TASKS_WORKER_URL: str = ""
    CLOUD_TASKS_SERVICE_ACCOUNT_EMAIL: str = ""
    CLOUD_TASKS_OIDC_AUDIENCE: str = ""
    CLOUD_TASKS_MAX_ATTEMPTS: int = 5
    # Calibrated noise floor for all-MiniLM-L6-v2 cosine search (set None to disable)
    RETRIEVAL_SCORE_THRESHOLD: float | None = 0.22
    RETRIEVAL_TOP_K: int = 12
    ADMIN_EMAIL: str = "admin@example.com"

    # Provider-independent LLM configuration
    LLM_PROVIDER: str = "aicredits"
    LLM_API_KEY: str = ""
    LLM_BASE_URL: str = "https://api.aicredits.in/v1"
    LLM_MODEL: str = ""
    LLM_TIMEOUT: float = 30.0
    LLM_MAX_TOKENS: int = 1000

    # Rate Limiting configuration
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_DEFAULT: str = "60/minute"
    RATE_LIMIT_AUTH_REGISTER: str = "5/minute"
    RATE_LIMIT_AUTH_LOGIN: str = "10/minute"
    RATE_LIMIT_UPLOADS: str = "10/minute"
    RATE_LIMIT_CHAT: str = "20/minute"
    RATE_LIMIT_NOTES_WRITE: str = "30/minute"
    TRUSTED_PROXIES: list[str] = ["127.0.0.1", "::1"]
    TRUSTED_PROXY_HOPS: int = Field(default=0, ge=0, le=5)

    # Security and resource bounds
    MAX_PDF_PAGES: int = 200
    MAX_EXTRACTED_TEXT_CHARS: int = 2_000_000
    PDF_PROCESSING_TIMEOUT_SECONDS: float = 30.0
    MAX_CONCURRENT_INGESTIONS: int = 2
    QDRANT_TIMEOUT: int = 10
    MAX_JSON_BODY_BYTES: int = 1_048_576

    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=True,
        extra="ignore",
    )


settings = Settings()


def validate_cors_origins(
    origins: list[str],
    *,
    environment: str,
    allow_insecure_localhost: bool = False,
) -> list[str]:
    """Validate explicit CORS origins and disallow wildcards or insecure production origins."""
    is_prod = environment.strip().lower() == "production"
    normalized: list[str] = []

    for raw in origins:
        origin = raw.strip().rstrip("/")
        if not origin:
            raise ValueError("CORS origins must not contain empty values.")
        if origin == "*":
            raise ValueError(
                "Wildcard '*' CORS origin is not allowed when credentials are enabled."
            )
        parsed = urlparse(origin)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError(f"Invalid CORS origin format: {raw!r}")
        if parsed.path or parsed.params or parsed.query or parsed.fragment:
            raise ValueError(f"CORS origin must not include path or query: {raw!r}")

        hostname = (parsed.hostname or "").lower()
        if is_prod and not allow_insecure_localhost:
            if parsed.scheme != "https":
                raise ValueError(
                    f"Production CORS origins must use HTTPS: {raw!r}"
                )
            if hostname in {"localhost", "127.0.0.1", "0.0.0.0"}:
                raise ValueError(
                    f"Localhost CORS origins are forbidden in production: {raw!r}"
                )

        normalized.append(f"{parsed.scheme}://{parsed.netloc}")

    if is_prod and not normalized:
        raise ValueError(
            "BACKEND_CORS_ORIGINS must specify at least one explicit origin in production."
        )

    return normalized


def validate_runtime_settings(cfg: Settings | None = None) -> None:
    """Validate security-critical configuration before accepting traffic."""
    target = cfg or settings
    validate_cors_origins(
        target.BACKEND_CORS_ORIGINS,
        environment=target.ENVIRONMENT,
        allow_insecure_localhost=target.ALLOW_INSECURE_CORS_LOCALHOST,
    )

    if target.ENVIRONMENT.strip().lower() != "production":
        return

    if target.DEBUG:
        raise ValueError("DEBUG must be False in production.")

    secret = (target.SECRET_KEY or "").strip()
    if len(secret) < 32 or any(m in secret.lower() for m in _PLACEHOLDER_MARKERS):
        raise ValueError(
            "Production SECRET_KEY must be at least 32 non-placeholder characters."
        )

    db_url = (target.DATABASE_URL or "").strip()
    if not db_url:
        raise ValueError("DATABASE_URL must be configured in production.")
    db_name = urlparse(db_url).path.lstrip("/").lower()
    if db_name in {"rag_notebook", "rag_notebook_test"}:
        raise ValueError(
            f"Production DATABASE_URL must not target development/test database {db_name!r}."
        )

    unpooled_url = (target.DATABASE_URL_UNPOOLED or "").strip()
    if not unpooled_url:
        raise ValueError("DATABASE_URL_UNPOOLED must be configured in production.")
    unpooled_parsed = urlparse(unpooled_url)
    unpooled_host = (unpooled_parsed.hostname or "").lower()
    if "-pooler" in unpooled_host:
        raise ValueError(
            "Production DATABASE_URL_UNPOOLED must not use a PgBouncer '-pooler' hostname."
        )
    unpooled_name = unpooled_parsed.path.lstrip("/").lower()
    if unpooled_name in {"rag_notebook", "rag_notebook_test"}:
        raise ValueError(
            f"Production DATABASE_URL_UNPOOLED must not target development/test database {unpooled_name!r}."
        )

    qdrant_url = (target.QDRANT_URL or "").strip()
    if not qdrant_url:
        raise ValueError("QDRANT_URL must be configured in production.")
    qdrant_host = (urlparse(qdrant_url).hostname or "").lower()
    if not target.ALLOW_INSECURE_CORS_LOCALHOST and qdrant_host in {
        "localhost",
        "127.0.0.1",
    }:
        raise ValueError(
            "Production QDRANT_URL must not target local development Qdrant on localhost."
        )

    for field_name in ("QDRANT_API_KEY", "LLM_API_KEY", "LLM_MODEL"):
        val = (getattr(target, field_name, "") or "").strip()
        if not val or any(m in val.lower() for m in _PLACEHOLDER_MARKERS):
            raise ValueError(
                f"{field_name} must be configured with a non-placeholder value in production."
            )

    storage_backend = (target.STORAGE_BACKEND or "local").strip().lower()
    if storage_backend not in {"r2", "s3"}:
        raise ValueError(
            "Production STORAGE_BACKEND must be 'r2' or 's3' (local filesystem storage is forbidden in production)."
        )

    endpoint = (target.R2_ENDPOINT_URL or "").strip()
    if not endpoint.startswith("https://"):
        raise ValueError("R2_ENDPOINT_URL must use HTTPS when STORAGE_BACKEND is r2/s3.")
    for field_name in ("R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET_NAME"):
        val = (getattr(target, field_name, "") or "").strip()
        if not val or any(m in val.lower() for m in _PLACEHOLDER_MARKERS):
            raise ValueError(
                f"{field_name} must be configured with a non-placeholder value when STORAGE_BACKEND is r2/s3."
            )

    task_dispatcher = (target.TASK_DISPATCHER or "local").strip().lower()
    if task_dispatcher != "cloud_tasks":
        raise ValueError(
            "Production TASK_DISPATCHER must be 'cloud_tasks' (local BackgroundTasks is forbidden in production)."
        )

    worker_url = (target.CLOUD_TASKS_WORKER_URL or "").strip()
    if not worker_url.startswith("https://"):
        raise ValueError(
            "CLOUD_TASKS_WORKER_URL must use HTTPS when TASK_DISPATCHER is cloud_tasks."
        )
    for field_name in (
        "GCP_PROJECT_ID",
        "CLOUD_TASKS_QUEUE",
        "CLOUD_TASKS_REGION",
        "CLOUD_TASKS_SERVICE_ACCOUNT_EMAIL",
    ):
        val = (getattr(target, field_name, "") or "").strip()
        if not val or any(m in val.lower() for m in _PLACEHOLDER_MARKERS):
            raise ValueError(
                f"{field_name} must be configured with a non-placeholder value when TASK_DISPATCHER is cloud_tasks."
            )
