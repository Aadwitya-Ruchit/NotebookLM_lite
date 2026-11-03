import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.main import app
from app.core.config import settings
from app.core.database import Base, get_db

# Import models so SQLAlchemy registers the tables
from app.models.user import User
from app.models.notebooks import Notebook
from app.models.source import Source
from app.models.note import Note
from app.models.conversation import Conversation
from app.models.message import Message
from app.api.routes.sources import get_ingestion_task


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
    yield

    with test_engine.begin() as connection:
        connection.execute(
            text("TRUNCATE TABLE users CASCADE")
        )
