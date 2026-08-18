import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from backend.database import Base
from backend import models

@pytest.fixture(scope="function")
def db_session():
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
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSessionLocal()
    yield db
    db.close()

@pytest.fixture(scope="function")
def client(db_session):
    """
    A TestClient wired to the same in-memory db_session used by other tests, via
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