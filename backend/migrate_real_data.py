"""
Migration: provenance columns + real-data tables, on an existing database.

What it does, in order:
  1. Backs the database file up to backend/backups/ (SQLite online-backup API, so the copy
     is consistent even if the API server is running). Nothing is changed if this fails.
  2. Creates tables that do not exist yet and adds columns that do not exist yet.
     No column is dropped or renamed and no row is deleted.
  3. Labels rows that have no ``dataset`` (everything that predates this migration) as
     demo data, with an honest data_class. The original ``source`` tag is left untouched.

Steps 2 and 3 are one transaction: if any statement fails, the database is as it was before.
Safe to re-run: with nothing to do it makes no backup and changes nothing.

Render runs this before each deploy (render.yaml). There it only creates or extends tables, and
a failure stops the deploy. Hosted backups are the provider's job: see docs/DEPLOYMENT.md.

Run:  python -m backend.migrate_real_data
"""
import sqlite3
from pathlib import Path

from sqlalchemy import inspect, text

from backend import models  # noqa: F401  (registers every table on Base.metadata)
from backend.database import Base, describe, engine as default_engine
from backend.provenance import now_ist

# (table, extra SQL condition, data_class, verification_status). First match wins,
# because each statement only touches rows whose dataset is still NULL.
#
# Two labels that look like real data but are not:
#  * vehicle_availability 'real_schedule': the CSV says its times were "digitised from the
#    typical published operating pattern" and cites no document, so it is an estimate.
#  * community_reports 'community_report': data/README_real_data.md calls the CSV these came
#    from a *sample* form export.
#  * transit_observations 'driver': written by seed_transit_data.py using random.randint().
LEGACY_RULES = [
    ("community_reports", "source = 'app_user'", "reported", "unverified", "pilot"),
    ("community_reports", "1=1", "simulated", "unverified", "demo"),
    ("vehicle_availability", "source = 'real_schedule'", "estimated", "unverified", "demo"),
    ("route_segments", "source = 'real'", "estimated", "unverified", "demo"),
    ("weather_observations", "source = 'open_meteo'", "estimated", "unverified", "demo"),
    ("weather_observations", "1=1", "simulated", "unverified", "demo"),
    ("incidents", "1=1", "simulated", "unverified", "demo"),
] + [
    (t, "1=1", "synthetic", "unverified", "demo") for t in (
        "vehicle_availability", "route_segments", "routes", "service_providers",
        "transit_operators", "transit_routes", "transit_stops", "transit_vehicles",
        "transit_schedules", "transit_trips", "transit_observations",
    )
]


def missing_schema(bind):
    """(names of missing tables, [(table, missing column)]) for an engine or a connection."""
    insp = inspect(bind)
    tables = set(insp.get_table_names())
    new_tables = [t.name for t in Base.metadata.sorted_tables if t.name not in tables]
    new_columns = []
    for table in Base.metadata.sorted_tables:
        if table.name in tables:
            have = {c["name"] for c in insp.get_columns(table.name)}
            new_columns += [(table, c) for c in table.columns if c.name not in have]
    return new_tables, new_columns


def backup(engine):
    """Copy the SQLite file; returns the backup path, or None for Postgres or an in-memory database."""
    db_file = engine.url.database
    if engine.url.get_backend_name() != "sqlite":
        return None         # the provider keeps restore points; see docs/DEPLOYMENT.md
    if not db_file or db_file == ":memory:" or not Path(db_file).exists():
        return None
    folder = Path(db_file).parent / "backups"
    folder.mkdir(exist_ok=True)
    target = folder / f"{Path(db_file).stem}_{now_ist():%Y%m%d_%H%M%S}.db"
    src, dst = sqlite3.connect(db_file), sqlite3.connect(target)
    try:
        src.backup(dst)
        if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError(f"Backup {target} failed its integrity check; migration aborted.")
    finally:
        src.close()
        dst.close()
    return target


def classify_legacy(engine) -> int:
    """Label rows with no dataset. Also called by the demo generators after they run."""
    with engine.begin() as conn:
        return _classify(conn)


def _classify(conn) -> int:
    changed = 0
    for table, condition, data_class, verification, dataset in LEGACY_RULES:
        changed += conn.execute(text(
            f"UPDATE {table} SET dataset = :ds, data_class = :dc, "
            f"verification_status = :vs WHERE dataset IS NULL AND ({condition})"
        ), {"ds": dataset, "dc": data_class, "vs": verification}).rowcount
    return changed


def _unlabelled(engine) -> bool:
    with engine.connect() as conn:
        return any(conn.execute(text(
            f"SELECT 1 FROM {t} WHERE dataset IS NULL LIMIT 1")).first()
            for t in {r[0] for r in LEGACY_RULES})


def migrate(engine=None, make_backup=True) -> dict:
    engine = engine or default_engine
    new_tables, new_columns = missing_schema(engine)
    if not new_tables and not new_columns and not _unlabelled(engine):
        return {"backup": None, "tables": [], "columns": 0, "labelled": 0}

    saved = backup(engine) if make_backup else None
    with engine.begin() as conn:
        if engine.dialect.name == "sqlite":
            conn.exec_driver_sql("BEGIN IMMEDIATE")  # Python's driver would commit each ALTER by itself
        for table, column in new_columns:
            conn.execute(text(
                f"ALTER TABLE {table.name} ADD COLUMN {column.name} "
                f"{column.type.compile(engine.dialect)}"))
        Base.metadata.create_all(bind=conn)          # new tables (with their indexes)
        for table in Base.metadata.sorted_tables:    # new indexes on pre-existing tables
            for index in table.indexes:
                index.create(bind=conn, checkfirst=True)
        labelled = _classify(conn)
    return {"backup": saved, "tables": new_tables, "columns": len(new_columns), "labelled": labelled}


def main():
    print(f"Database: {describe()}")
    result = migrate()
    if result["backup"]:
        print(f"Backup:  {result['backup']}")
    print(f"Tables created: {', '.join(result['tables']) or 'none'}")
    print(f"Columns added:  {result['columns']}")
    print(f"Legacy rows labelled: {result['labelled']}")


if __name__ == "__main__":
    main()
