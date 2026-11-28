import os
# Ensure test DB URL is available before any Settings are loaded
os.environ.setdefault("TEST_DATABASE_URL", "postgresql://rag_user:rag_password@localhost:5432/rag_notebook_test")



from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.main import app
from app.core.database import Base, get_db

# Import models so SQLAlchemy registers the tables
from app.models.user import User
from app.models.notebooks import Notebook
from app.models.source import Source
from app.models.note import Note
from app.models.conversation import Conversation
from app.models.message import Message
from app.api.routes.sources import get_ingestion_task
from app.core.rate_limit import default_rate_limiter

test_engine = create_engine(
    settings.TEST_DATABASE_URL
)

TestingSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=test_engine,
)


@pytest.fixture(scope="session", autouse=True)
def setup_test_database():
    Base.metadata.create_all(bind=test_engine)

    yield

    Base.metadata.drop_all(bind=test_engine)


@pytest.fixture
def db():
    session = TestingSessionLocal()

    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client(db):
    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_ingestion_task] = lambda: lambda **kwargs: None

    yield TestClient(app)

    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def clean_database():
    default_rate_limiter.reset()
    yield
    default_rate_limiter.reset()

    with test_engine.begin() as connection:
        connection.execute(
            text("TRUNCATE TABLE users CASCADE")
        )


@pytest.fixture(autouse=True)
def isolate_test_uploads(tmp_path_factory, monkeypatch):
    """Ensure test file uploads are directed to an isolated temp directory."""
    test_upload_dir = tmp_path_factory.mktemp("test_uploads")
    from app.services import source_service

    monkeypatch.setattr(source_service, "UPLOAD_DIR", test_upload_dir)
    return test_upload_dir


@pytest.fixture(autouse=True)
def isolate_test_qdrant(monkeypatch):
    """Ensure tests run against an ephemeral Qdrant collection instead of production."""
    test_coll = f"test_chunks_{uuid4().hex}"
    monkeypatch.setattr(settings, "QDRANT_COLLECTION", test_coll)
    yield test_coll
    try:
        client = QdrantClient(url=settings.QDRANT_URL)
        if client.collection_exists(test_coll):
            client.delete_collection(test_coll)
        client.close()
    except Exception:
        pass
