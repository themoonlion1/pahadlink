#!/usr/bin/env python3
"""
Copy the real (pilot) data from the local SQLite file into an empty hosted Postgres database.

    $env:DATABASE_URL = Read-Host "External Database URL"
    python -m scripts.copy_to_hosted --dry-run      what would be copied; writes nothing
    python -m scripts.copy_to_hosted                copy, compare row counts, then commit
    Remove-Item Env:DATABASE_URL

* The SQLite file is opened read-only and is never changed.
* Only rows with dataset = 'pilot' are copied. Demo data stays on this computer.
* Help requests, emergency events and messages stay here too: they hold people's locations.
* Everything happens in one transaction. If anything fails, the hosted database is unchanged.
* It refuses to run if the hosted database already has data, so it cannot overwrite the beta.
"""
import argparse
import sys
from pathlib import Path

from sqlalchemy import create_engine, func, insert, inspect, select, text

from backend import models  # noqa: F401  (registers every table)
from backend.database import BASE_DIR, Base, describe, engine as target_engine
from backend.migrate_real_data import migrate, missing_schema

DERIVED = {"import_runs", "segment_links", "route_places"}     # no dataset column, pilot only
BATCH = 1000


def tables():
    """Tables to copy, parents before children."""
    return [t for t in Base.metadata.sorted_tables if "dataset" in t.c or t.name in DERIVED]


def open_source(path):
    path = Path(path).resolve()
    if not path.exists():
        raise SystemExit(f"No database at {path}")
    source = create_engine(f"sqlite:///file:{path.as_posix()}?mode=ro&uri=true")
    if any(missing_schema(source)):
        raise SystemExit("The local database has not been migrated. Run: python -m scripts.ingest setup")
    return source


def pilot_rows(table):
    query = select(table)
    if "dataset" in table.c:
        query = query.where(table.c.dataset == "pilot")
    return query.order_by(table.c.id)


def copy_table(src, dst, table, copied):
    """Copies one table; returns (rows, references cleared because they pointed at demo rows)."""
    parents = {c.name: next(iter(c.foreign_keys)).column.table.name for c in table.c if c.foreign_keys}
    ids, cleared = set(), 0
    for chunk in src.execute(pilot_rows(table)).mappings().partitions(BATCH):
        rows = [dict(r) for r in chunk]
        for row in rows:
            ids.add(row["id"])
            for column, parent in parents.items():
                if row[column] is not None and row[column] not in copied[parent]:
                    row[column], cleared = None, cleared + 1
        dst.execute(insert(table), rows)
    copied[table.name] = ids
    return len(ids), cleared


def copy(source, target, report=print):
    with target.begin() as dst, source.connect() as src:
        occupied = [t.name for t in tables() if dst.execute(select(t.c.id).limit(1)).first()]
        if occupied:
            raise SystemExit(f"The target already has data ({', '.join(occupied[:4])} ...). Nothing was copied.")
        copied = {}
        for table in tables():
            count, cleared = copy_table(src, dst, table, copied)
            stored = dst.execute(select(func.count()).select_from(table)).scalar()
            if stored != count:
                raise RuntimeError(f"{table.name}: sent {count} rows but {stored} arrived; rolled back")
            if count:
                report(f"  {table.name:<24}{count:>8}" + (f"  ({cleared} links to demo rows cleared)" if cleared else ""))
            if count and target.dialect.name == "postgresql":
                # Explicit ids do not advance the sequence; without this the next insert would collide.
                dst.execute(text("SELECT setval(pg_get_serial_sequence(:t, 'id'), :top)"),
                            {"t": table.name, "top": max(copied[table.name])})
    return {name: len(ids) for name, ids in copied.items()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", default=BASE_DIR / "pahadlink.db", help="local SQLite file")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if target_engine.url.get_backend_name() != "postgresql":
        raise SystemExit("Set DATABASE_URL to the hosted Postgres database first.")
    source = open_source(args.source)
    print(f"From: SQLite {args.source} (read-only)\nTo:   {describe()}")
    if args.dry_run:
        with source.connect() as src:
            for table in tables():
                count = src.execute(select(func.count()).select_from(pilot_rows(table).subquery())).scalar()
                if count:
                    print(f"  {table.name:<24}{count:>8}")
        existing = [t.name for t in tables() if inspect(target_engine).has_table(t.name)]
        print(f"The target is reachable and has {len(existing)} of {len(tables())} tables. Dry run: nothing written.")
        return 0
    migrate(target_engine)
    total = sum(copy(source, target_engine).values())
    print(f"Copied {total} rows. Row counts match.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
