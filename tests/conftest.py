import pytest
from unittest.mock import patch
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from crypto_agility.main import app
from crypto_agility.config import Settings
from crypto_agility.database import Base, get_db


@pytest.fixture
def test_settings():
    """Returns isolated test settings."""
    return Settings(
        ENVIRONMENT="testing",
        DATABASE_URL="sqlite+pysqlite:///:memory:",
        DB_ECHO=False,
    )


@pytest.fixture
def test_db_session():
    """Creates an in-memory SQLite database and test session."""
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client(test_db_session):
    """FastAPI TestClient with overridden DB dependency."""
    def override_get_db():
        try:
            yield test_db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
