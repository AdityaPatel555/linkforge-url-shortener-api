"""Pytest fixtures providing an isolated temporary SQLite database per test."""

from collections.abc import Generator
import os
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

# Ensure importing app.database.connection during test collection never touches
# a real development database file.
os.environ.setdefault("LINKFORGE_DATABASE_URL", "sqlite:///:memory:")

from app.core.config import get_settings
from app.database.connection import Base, create_db_engine, get_db
from app.main import create_application


@pytest.fixture()
def db_session(tmp_path: Path) -> Generator[Session, None, None]:
    """Create a fresh temporary SQLite database and Session for each test."""
    test_db_path = tmp_path / "test_linkforge.db"
    test_engine = create_db_engine(f"sqlite:///{test_db_path}")

    # Import models so all tables are registered before create_all.
    from app.database import models  # noqa: F401

    Base.metadata.create_all(bind=test_engine)
    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=test_engine,
    )

    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=test_engine)
        test_engine.dispose()


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """Return a FastAPI TestClient wired to the isolated temporary test database."""
    get_settings.cache_clear()
    test_app = create_application()

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    test_app.dependency_overrides[get_db] = _override_get_db

    with TestClient(test_app) as test_client:
        yield test_client

    test_app.dependency_overrides.clear()
