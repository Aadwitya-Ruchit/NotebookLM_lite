
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "RAG Notebook"
    API_V1_STR: str = "/api/v1"

    BACKEND_CORS_ORIGINS: list[str] = ["http://localhost:3000"]

    DATABASE_URL: str = ""
    TEST_DATABASE_URL: str = ""
    SECRET_KEY: str = ""
    QDRANT_URL: str = "http://localhost:6333"
    QDRANT_COLLECTION: str = "rag_notebook_chunks"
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
