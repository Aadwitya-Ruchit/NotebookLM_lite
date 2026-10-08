from pydantic_settings import BaseSettings, SettingsConfigDict 


class Settings(BaseSettings):
    PROJECT_NAME: str = "RAG Notebook"
    API_V1_STR: str = "/api/v1"

    BACKEND_CORS_ORIGINS: list[str] = [
        "http://localhost:3000"
    ]

    DATABASE_URL: str = ""
    TEST_DATABASE_URL: str = ""
    SECRET_KEY: str = ""
    QDRANT_URL: str = "http://localhost:6333"

    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=True,
    )


settings = Settings()