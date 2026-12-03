"""Database engine, session factory, and FastAPI session dependency.

Key backend concepts demonstrated here:
1. Engine: Manages the underlying database connection pool.
2. SessionLocal: A factory that creates short-lived Session objects per HTTP request.
3. Dependency Injection (get_db): FastAPI calls get_db() for each request, yields
   the session to the route, and always closes it in the finally block.
"""

from collections.abc import Generator
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Base class inherited by all SQLAlchemy ORM models."""


def create_db_engine(database_url: str) -> Engine:
    """Create a configured SQLAlchemy engine for the given database URL.

    For SQLite:
    - check_same_thread=False allows FastAPI's threadpool to share a connection
      safely when each request uses its own Session.
    - PRAGMA foreign_keys=ON is enabled on every new connection because SQLite
      disables foreign-key enforcement (and ON DELETE CASCADE) by default.
    """
    connect_args: dict[str, Any] = {}
    if database_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False

    db_engine = create_engine(
        database_url,
        connect_args=connect_args,
        echo=False,
    )

    if database_url.startswith("sqlite"):
        @event.listens_for(db_engine, "connect")
        def _enable_sqlite_foreign_keys(dbapi_connection: Any, _record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return db_engine


settings = get_settings()
engine = create_db_engine(settings.database_url)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db(target_engine: Engine | None = None) -> None:
    """Create database tables if they do not already exist."""
    # Import models here so SQLAlchemy registers all tables on Base.metadata.
    from app.database import models  # noqa: F401

    Base.metadata.create_all(bind=target_engine or engine)


def get_db() -> Generator[Session, None, None]:
    """Yield a SQLAlchemy Session per request and ensure it is always closed."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
