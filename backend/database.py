import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker, declarative_base

BASE_DIR = Path(__file__).resolve().parent


def resolve_url(env=os.environ):
    """
    Which database to use:
      DATABASE_URL       hosted Postgres (Render sets this)
      PAHADLINK_DB_PATH  another SQLite file (a copy, a test database)
      neither            backend/pahadlink.db, as always

    Error messages never include the URL, because it contains the password.
    """
    hosted, path = env.get("DATABASE_URL", "").strip(), env.get("PAHADLINK_DB_PATH")
    if hosted and path:
        raise RuntimeError("Set DATABASE_URL or PAHADLINK_DB_PATH, not both.")
    if not hosted:
        if env.get("RENDER"):
            # Render wipes local files on every deploy, so SQLite there would silently lose data.
            raise RuntimeError("DATABASE_URL is not set. Refusing to use a temporary SQLite file on Render.")
        return make_url(f"sqlite:///{path or BASE_DIR / 'pahadlink.db'}")
    try:
        url = make_url(hosted)
    except Exception:
        raise RuntimeError("DATABASE_URL is not a valid database URL.") from None
    if url.get_backend_name() not in ("postgresql", "postgres"):
        raise RuntimeError("DATABASE_URL must be a postgresql:// URL.")
    url = url.set(drivername="postgresql+psycopg")
    local = url.host in (None, "localhost", "127.0.0.1", "::1")
    if "sslmode" not in url.query and not local and not env.get("RENDER"):
        url = url.update_query_dict({"sslmode": "require"})      # crossing the public internet
    return url


def build_engine(url):
    if url.get_backend_name() == "sqlite":
        return create_engine(url, connect_args={"check_same_thread": False})
    # pre_ping: a hosted database may drop idle connections or restart for maintenance.
    # hide_parameters: a failed INSERT would otherwise put someone's location in the log.
    return create_engine(url, pool_pre_ping=True, pool_recycle=1800, hide_parameters=True,
                         connect_args={"connect_timeout": 10})


SQLALCHEMY_DATABASE_URL = resolve_url()
engine = build_engine(SQLALCHEMY_DATABASE_URL)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def describe(url=None):
    """Where data is going, without user name or password."""
    url = SQLALCHEMY_DATABASE_URL if url is None else url
    return (f"SQLite {url.database}" if url.get_backend_name() == "sqlite"
            else f"Postgres {url.database} on {url.host}")


def require_local_database():
    """Called by every demo-data generator: invented rows must never reach a hosted database."""
    if engine.url.get_backend_name() != "sqlite":
        raise SystemExit(f"Refusing to write demo data to {describe()}. Unset DATABASE_URL first.")
