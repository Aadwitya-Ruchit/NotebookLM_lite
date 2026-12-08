
from urllib.parse import urlparse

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
    TEST_DATABASE_URL: str = ""
    SECRET_KEY: str = ""
    QDRANT_URL: str = "http://localhost:6333"
    QDRANT_API_KEY: str = ""
    QDRANT_COLLECTION: str = "rag_notebook_chunks"
    UPLOAD_DIR: str = "uploads"
    # Calibrated noise floor for all-MiniLM-L6-v2 cosine search (0.30 preserves 100% recall on golden set; set None to disable)
    RETRIEVAL_SCORE_THRESHOLD: float | None = 0.30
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
