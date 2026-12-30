import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker, declarative_base

from backend.hosting import hosted, on_platform

BASE_DIR = Path(__file__).resolve().parent


def resolve_url(env=os.environ):
    """
    Which database to use:
      DATABASE_URL       hosted Postgres (Neon, or Render's own)
      PAHADLINK_DB_PATH  another SQLite file (a copy, a test database)
      neither            backend/pahadlink.db, as always

    Error messages never include the URL, because it contains the password.
    """
    address, path = env.get("DATABASE_URL", "").strip(), env.get("PAHADLINK_DB_PATH")
    if address and path:
        raise RuntimeError("Set DATABASE_URL or PAHADLINK_DB_PATH, not both.")
    if not address:
        # Render and Vercel wipe local files, so SQLite there would silently lose data. Rehearsing the
        # hosted rules on this computer is allowed, but only with a file that was named on purpose.
        if on_platform(env) or (hosted(env) and not path):
            raise RuntimeError("DATABASE_URL is not set. Refusing to use a SQLite file on a hosted server.")
        return make_url(f"sqlite:///{path or BASE_DIR / 'pahadlink.db'}")
    try:
        url = make_url(address)
    except Exception:
        raise RuntimeError("DATABASE_URL is not a valid database URL.") from None
    if url.get_backend_name() not in ("postgresql", "postgres"):
        raise RuntimeError("DATABASE_URL must be a postgresql:// URL.")
    url = url.set(drivername="postgresql+psycopg")
    local = url.host in (None, "localhost", "127.0.0.1", "::1")
    if "sslmode" not in url.query and not local and not env.get("RENDER"):
        url = url.update_query_dict({"sslmode": "require"})      # crossing the public internet
    return url


def build_engine(url, env=os.environ):
    if url.get_backend_name() == "sqlite":
        return create_engine(url, connect_args={"check_same_thread": False})
    # pre_ping: a hosted database may drop idle connections or restart for maintenance.
    # hide_parameters: a failed INSERT would otherwise put someone's location in the log.
    options = {"pool_pre_ping": True, "pool_recycle": 1800, "hide_parameters": True}
    connect = {"connect_timeout": 15}       # a sleeping Neon database wakes during the first connection
    if env.get("VERCEL"):
        # Vercel may run several copies of the app, and each has its own pool: keep them small and
        # drop connections before Neon's 5-minute sleep closes them.
        options.update(pool_size=2, max_overflow=3, pool_timeout=15, pool_recycle=240)
    if "pooler" in (url.host or ""):
        # The server-side pooler hands each transaction to any connection, so statements prepared on
        # one of them may not exist on the next.
        connect["prepare_threshold"] = None
    return create_engine(url, connect_args=connect, **options)


SQLALCHEMY_DATABASE_URL = resolve_url()
engine = build_engine(SQLALCHEMY_DATABASE_URL)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def describe(url=None):
    """Where data is going, without user name, password or the server's private name."""
    url = SQLALCHEMY_DATABASE_URL if url is None else url
    if url.get_backend_name() == "sqlite":
        return f"SQLite {url.database}"
    host = url.host or "this computer"
    # ep-cool-name-123.ap-southeast-1.aws.neon.tech -> ***.ap-southeast-1.aws.neon.tech
    return f"Postgres {url.database} on {'***.' + host.split('.', 1)[1] if host.count('.') > 1 and not host[0].isdigit() else host}"


def provider(url=None):
    """'neon', 'other' or 'sqlite': enough to check a deployment, and safe to show."""
    url = SQLALCHEMY_DATABASE_URL if url is None else url
    if url.get_backend_name() == "sqlite":
        return "sqlite"
    return "neon" if (url.host or "").endswith(".neon.tech") else "other"


def require_local_database():
    """Called by every demo-data generator: invented rows must never reach a hosted database."""
    if engine.url.get_backend_name() != "sqlite":
        raise SystemExit(f"Refusing to write demo data to {describe()}. Unset DATABASE_URL first.")
