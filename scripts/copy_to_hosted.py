#!/usr/bin/env python3
"""
Copy the real (pilot) data from the local SQLite file into an empty hosted Postgres database.
How to set DATABASE_URL safely: docs/DEPLOYMENT.md, step 3.

    python -m scripts.copy_to_hosted --dry-run      what would be copied or skipped; writes nothing
    python -m scripts.copy_to_hosted                copy, compare row counts, then commit

* The SQLite file is opened read-only and is never changed.
* Only rows with dataset = 'pilot' are copied, and never rows labelled synthetic or simulated.
* Rows from sources waiting for reuse permission (NDMA, PWD) are not copied either.
* A row whose parent is not copied is skipped, so nothing points at missing or demo data. Only
  the links in OPTIONAL_LINKS are cleared instead, because those rows still make sense alone.
* Tables without a dataset label are not copied unless listed in UNLABELLED. Help requests,
  emergency events and messages stay on this computer: they hold people's locations.
* Two transactions, in this order: the schema migration, then the rows. All rows share one, so if
  anything fails while copying, none are added. The migration is not undone: its new tables or
  columns can remain, and running the copy again is safe.
* It refuses to run if any PahadLink table on the hosted database has a row, including the private
  ones above, so it cannot mix with a beta that is already in use.
"""
import argparse
import sys
from collections import Counter
from graphlib import TopologicalSorter
from pathlib import Path
from urllib.parse import quote

from sqlalchemy import create_engine, func, insert, inspect, literal, select, text
from sqlalchemy.exc import SQLAlchemyError

from backend import models  # noqa: F401  (registers every table)
from backend.database import BASE_DIR, Base, describe, engine as target_engine
from backend.ingestion.sources import awaiting_permission
from backend.migrate_real_data import migrate, missing_schema
from backend.provenance import PILOT, SIMULATED, SYNTHETIC
from scripts.ingest import PIPELINES        # these only ever write pilot data

# Tables with no dataset column. Each is judged by what it refers to, or by import_run_problem().
UNLABELLED = {"import_runs", "segment_links", "route_places"}

# References the schema does not declare as foreign keys, so no database checks them. Left alone,
# a demo route's id would dangle until a new hosted route was given the same number.
SOFT_LINKS = {
    "weather_observations": {"route_id": "routes"},
    "incidents": {"route_id": "routes"},
    "vehicle_availability": {"route_id": "routes"},
}
LINKED_RECORD = {"closure": "road_closures", "landslide": "landslide_events"}   # segment_links.kind

# Normally empty. If filled in, the parent must be copied: a bus seen at a stop that is left behind
# must not turn into one seen at the end of its route.
MAY_BE_EMPTY = {("transit_observations", "stop_id"), ("weather_observations", "route_id")}

# The row is still true without these. Every other link is required, including any added later.
OPTIONAL_LINKS = {
    ("community_reports", "route_id"), ("community_reports", "segment_id"),
    ("transit_schedules", "vehicle_id"), ("transit_trips", "vehicle_id"),
}

BATCH = 1000


def links(table):
    """{column name: parent table name}, declared foreign keys and SOFT_LINKS together."""
    declared = {c.name: next(iter(c.foreign_keys)).column.table.name for c in table.c if c.foreign_keys}
    return {**declared, **SOFT_LINKS.get(table.name, {})}


def tables():
    """Tables to copy, parents before children."""
    chosen = {t.name: t for t in Base.metadata.sorted_tables if "dataset" in t.c or t.name in UNLABELLED}
    needs = {name: sorted(set(links(t).values()) & set(chosen)) for name, t in chosen.items()}
    needs["segment_links"] += LINKED_RECORD.values()
    return [chosen[name] for name in TopologicalSorter(needs).static_order()]


def open_source(path):
    path = Path(path).resolve()
    if not path.exists():
        raise SystemExit(f"No database at {path}")
    source = create_engine(f"sqlite:///file:{quote(path.as_posix(), safe='/:')}?mode=ro&uri=true")
    if any(missing_schema(source)):
        raise SystemExit("The local database has not been migrated. Run: python -m backend.migrate_real_data")
    return source


def import_run_problem(row):
    if row["status"] not in ("success", "partial"):
        return "failed import"
    if row["pipeline"] not in PIPELINES and not (row["pipeline"] or "").startswith("csv:"):
        return "import from an unknown pipeline"
    return None


def prepare(table, row, kept):
    """(row to insert or None, reason it was skipped or None, how many optional links were cleared)."""
    if row.get("data_class") in (SYNTHETIC, SIMULATED):
        return None, "labelled synthetic or simulated", 0
    if row.get("source") in awaiting_permission():
        return None, "source is waiting for reuse permission", 0
    if table.name == "community_reports" and row["source"] == "app_user":
        return None, "typed into the app on this computer", 0
    if table.name == "import_runs":
        if problem := import_run_problem(row):
            return None, problem, 0
        # File names and rejected values from field sheets can identify people.
        return ({**row, "source_ref": None, "message": None}
                if row["pipeline"].startswith("csv:") else row), None, 0
    if table.name == "segment_links":
        record_table = LINKED_RECORD.get(row["kind"])
        if record_table is None or row["record_id"] not in kept[record_table]:
            return None, "its closure or landslide is not copied", 0

    cleared = 0
    for column, parent in links(table).items():
        link = (table.name, column)
        if row[column] in kept.get(parent, ()):
            continue
        if row[column] is None and link in OPTIONAL_LINKS | MAY_BE_EMPTY:
            continue
        if link in OPTIONAL_LINKS and table.c[column].nullable:
            row, cleared = {**row, column: None}, cleared + 1
            continue
        return None, f"no copied {parent} row for {column}", 0
    return row, None, cleared


def transfer(src, dst, report):
    """Walks every table once. With dst=None nothing is written: that is the dry run."""
    kept = {}
    for table in tables():
        query = select(table).order_by(table.c.id)
        if "dataset" in table.c:
            query = query.where(table.c.dataset == PILOT)
        ids, skipped, cleared = set(), Counter(), 0
        for chunk in src.execute(query).mappings().partitions(BATCH):
            rows = []
            for original in chunk:
                row, problem, links_cleared = prepare(table, dict(original), kept)
                if problem:
                    skipped[problem] += 1
                    continue
                cleared += links_cleared
                ids.add(row["id"])
                rows.append(row)
            if rows and dst is not None:
                dst.execute(insert(table), rows)
        kept[table.name] = ids
        if dst is not None and ids:
            check_and_number(dst, table, ids)
        if ids or skipped:
            report(f"  {table.name:<24}{len(ids):>8}" + (f"  ({cleared} optional links cleared)" if cleared else ""))
        for problem, count in sorted(skipped.items()):
            report(f"      skipped {count}: {problem}")
    return {name: len(ids) for name, ids in kept.items()}


def check_and_number(dst, table, ids):
    stored = dst.execute(select(func.count()).select_from(table)).scalar()
    if stored != len(ids):
        raise RuntimeError(f"{table.name}: sent {len(ids)} rows but {stored} arrived; rolled back")
    if dst.dialect.name == "postgresql":
        # Explicit ids do not advance the sequence; without this the next insert would collide.
        dst.execute(text("SELECT setval(pg_get_serial_sequence(:t, 'id'), :top)"),
                    {"t": table.name, "top": max(ids)})


def occupied(connection):
    """Names of PahadLink tables that already hold rows on the target, whether or not they are copied."""
    present = set(inspect(connection).get_table_names())
    return [t.name for t in Base.metadata.sorted_tables
            if t.name in present and connection.execute(select(literal(1)).select_from(t).limit(1)).first()]


def refuse_if_occupied(connection):
    if names := occupied(connection):
        raise SystemExit(f"The target already has data ({', '.join(names[:4])}). Nothing was copied.")


def has_pilot_data(counts):
    """Import history alone does not count: it would tell testers that data was checked when there is none."""
    return any(counts[t.name] for t in tables() if "dataset" in t.c)


def read(source):
    """A connection holding one snapshot, so an import running meanwhile cannot mix two states."""
    connection = source.connect()
    connection.exec_driver_sql("BEGIN")
    return connection


def copy(source, target, report=print):
    with target.begin() as dst, read(source) as src:
        refuse_if_occupied(dst)
        counts = transfer(src, dst, report)
        if not has_pilot_data(counts):
            raise SystemExit("The local database has no pilot data to copy. Nothing was copied.")
    return counts


def dry_run(source, target, report=print):
    with read(source) as src:
        counts = transfer(src, None, report)
    with target.connect() as dst:
        names = occupied(dst)
    report(f"Would copy {sum(counts.values())} rows. Dry run: nothing was written.")
    if names:
        report(f"But the target already has data ({', '.join(names[:4])}), so a real copy would refuse to run.")
    if not has_pilot_data(counts):
        report("But there is no pilot data to copy, so a real copy would refuse to run.")
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", default=BASE_DIR / "pahadlink.db", help="local SQLite file")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if target_engine.url.get_backend_name() != "postgresql":
        raise SystemExit("Set DATABASE_URL to the hosted Postgres database first.")
    source = open_source(args.source)
    print(f"From: SQLite {args.source} (read-only)\nTo:   {describe()}")
    try:
        if args.dry_run:
            dry_run(source, target_engine)
            return 0
        with target_engine.connect() as connection:
            refuse_if_occupied(connection)       # before migrate(), so a live beta is not touched at all
        migrate(target_engine)
        total = sum(copy(source, target_engine).values())
    except SQLAlchemyError as exc:
        # The driver's own text can quote rows and connection details, so only the kind is shown.
        raise SystemExit(f"Database error ({type(exc).__name__}). No rows were copied. If it could not "
                         "connect, check the URL and that your IP address is allowed.") from None
    print(f"Copied {total} rows. Row counts match.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
