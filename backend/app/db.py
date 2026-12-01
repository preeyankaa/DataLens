"""
app/db.py

Database engine and session handling (SQLAlchemy 2).
PostgreSQL is the real database. SQLite is accepted so tests can run fast.
"""

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings


class Base(DeclarativeBase):
    pass


def _make_engine(url):
    if url.startswith("sqlite"):
        options = {"connect_args": {"check_same_thread": False}}
        if ":memory:" in url or url in ("sqlite://", "sqlite:///"):
            options["poolclass"] = StaticPool
        engine = create_engine(url, **options)

        @event.listens_for(engine, "connect")
        def _enable_foreign_keys(connection, _record):
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine

    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=10)


engine = _make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    """FastAPI dependency: one database session per request."""
    with SessionLocal() as session:
        yield session


def create_all_tables():
    """Development shortcut. Real deployments use `alembic upgrade head`."""
    from app import models  # noqa: F401  (registers the tables)

    Base.metadata.create_all(engine)


__all__ = ["Base", "engine", "SessionLocal", "Session", "get_db", "create_all_tables"]
