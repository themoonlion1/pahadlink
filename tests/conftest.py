import os

import pytest

if os.environ.get("DATABASE_URL"):
    pytest.exit("DATABASE_URL is set. Remove it first, so that no test can reach the hosted database.", 2)

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from backend.database import Base
from backend import models

# Optional: run the same suite against Postgres, which enforces foreign keys and types that
# SQLite ignores. Tests empty this database, so only a local one named *_test is accepted.
POSTGRES = os.environ.get("PAHADLINK_TEST_POSTGRES")


@pytest.fixture(scope="session")
def postgres_engine():
    url = make_url(POSTGRES)
    if url.host not in ("localhost", "127.0.0.1") or not url.database.endswith("_test"):
        pytest.exit("PAHADLINK_TEST_POSTGRES must be a local database whose name ends in _test", 2)
    engine = create_engine(url.set(drivername="postgresql+psycopg"))
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield engine
    engine.dispose()


@pytest.fixture(scope="function")
def db_engine(request):
    if POSTGRES:
        engine = request.getfixturevalue("postgres_engine")
        with engine.begin() as conn:
            names = ", ".join(t.name for t in Base.metadata.sorted_tables)
            conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
        yield engine
        return
    # StaticPool (not the default pool) is required here: FastAPI/Starlette runs
    # synchronous endpoints in a threadpool, and SQLite's :memory: database is
    # otherwise scoped per-connection — a different thread would silently get a
    # separate, table-less database, causing "no such table" errors under TestClient.
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    yield engine
    engine.dispose()


@pytest.fixture(scope="function")
def db_session(db_engine):
    db = sessionmaker(autocommit=False, autoflush=False, bind=db_engine)()
    yield db
    db.close()


@pytest.fixture
def feeds_permitted(monkeypatch):
    """As if NDMA and PWD had given permission: their importers stay tested while switched off."""
    from backend.ingestion.sources import FEEDS, SOURCES
    for key in FEEDS.values():
        monkeypatch.setitem(SOURCES[key], "status", "active")


@pytest.fixture(scope="function")
def client(db_session):
    """
    A TestClient wired to the same db_session used by other tests, via
    FastAPI's dependency override — so API tests don't touch the real pahadlink.db
    file and each test starts from a clean, empty database.
    """
    from fastapi.testclient import TestClient
    from backend.main import app, get_db

    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
