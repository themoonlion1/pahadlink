#!/usr/bin/env python3
"""
Real-data imports. Run from the repository root:

    python -m scripts.ingest setup                 first run: migrate, then every automatic source
    python -m scripts.ingest refresh               every connected feed that changes daily (weather for now)
    python -m scripts.ingest <pipeline>            districts | places | roads | providers | weather |
                                                   weather_history | warnings | closures | matching
    python -m scripts.ingest roads --corridor almora-dwarahat
    python -m scripts.ingest csv bus_observations my_file.csv [--dry-run] [--skip-invalid]
    python -m scripts.ingest visit-list --district Almora --out data/field/visits.csv
                                                   provider ids for provider_observations
    python -m scripts.ingest templates             (re)write data/templates/*.csv
    python -m scripts.ingest status                last run of every pipeline
    python -m scripts.ingest coverage              rewrite docs/coverage_report.md

Every command is safe to repeat. Exit code: 0 ok, 1 something failed or was rejected.
NDMA warnings and PWD closures are switched off until their owners permit reuse: see
backend/ingestion/sources.py. Nothing printed here contains a database address or password.
"""
import argparse
import sys
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from backend.database import SessionLocal, describe, engine
from backend.hosting import DATABASE_DOWN
from backend.ingestion import closures, matching, osm, roads, warnings_feed, weather
from backend.ingestion.common import SourceError, safe_error
from backend.ingestion.corridors import DISTRICTS
from backend.ingestion.csv_import import KINDS, import_csv, visit_list, write_templates
from backend.ingestion.sources import FEEDS, SOURCES, connected
from backend.migrate_real_data import migrate, missing_schema
from backend.models import Route

PIPELINES = {
    "districts": lambda db, a: osm.import_districts(db),
    "places": lambda db, a: osm.import_places(db),
    "roads": lambda db, a: roads.import_roads(db, a.corridor),
    "providers": lambda db, a: osm.import_providers(db),
    "weather": lambda db, a: weather.import_weather(db),
    "weather_history": lambda db, a: weather.import_weather_history(db, a.days),
    "warnings": lambda db, a: warnings_feed.import_warnings(db),
    "closures": lambda db, a: closures.import_closures(db),
    "matching": lambda db, a: matching.rebuild(db),
}
SETUP = ["districts", "places", "roads", "providers", "weather", "weather_history", "warnings",
         "closures", "matching"]
REFRESH = ["weather", "warnings", "closures", "matching"]


def wanted(command):
    """The pipelines of a combined command, without feeds that are switched off."""
    names = {"setup": SETUP, "refresh": REFRESH}[command]
    for name in names:
        if not connected(name):
            print(f"  {name:<27}OFF      waiting for permission to reuse: {SOURCES[FEEDS[name]]['name']}")
    if command == "refresh" and not connected("closures"):
        names = [n for n in names if n != "matching"]      # only new closures change what it derives
    return [n for n in names if connected(n)]


RELINK = {"roads", "places", "closures"}     # these change what matching derives


def show(run):
    print(f"  {run.pipeline:<27}{run.status:<9}fetched {run.fetched}, new {run.inserted}, "
          f"updated {run.updated}, unchanged {run.unchanged}, rejected {run.rejected}")
    for line in (run.message or "").splitlines():
        print(f"      {line}")


def run_pipelines(db, names, args):
    """Run each pipeline; one source being down must not stop the others."""
    failed = []
    for name in names:
        try:
            show(PIPELINES[name](db, args))
        except SourceError as exc:
            failed.append(name)
            print(f"  {name:<27}FAILED   {exc}\n      Existing data was kept.")
        except DATABASE_DOWN:
            raise               # nothing else can work either
        except Exception as exc:
            # e.g. a field missing from the reply, or a value the database rejects. import_run has
            # already rolled back and recorded it.
            failed.append(name)
            print(f"  {name:<27}FAILED   unexpected data: {safe_error(exc)}\n      Existing data was kept.")
    return 1 if failed else 0


def run_csv(db, args):
    run, valid, errors = import_csv(db, args.kind, args.file, args.dry_run, args.skip_invalid)
    for error in errors:
        print(f"  {error}")
    if run is None:
        print(f"{valid} valid row(s), {len(errors)} problem(s). "
              + ("Dry run: nothing written." if args.dry_run else "Nothing imported; fix the file or use --skip-invalid."))
        return 1 if errors else 0
    show(run)
    if args.kind in ("road_closures", "landslides"):
        show(matching.rebuild(db))
    return 1 if errors else 0


def main(argv=None):
    try:
        return run(argv)
    except SQLAlchemyError as exc:
        print(f"ERROR: database problem ({type(exc).__name__}). Check that {describe()} is reachable.")
        return 1


def run(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ["setup", "refresh", *PIPELINES, "templates", "status", "coverage"]:
        p = sub.add_parser(name)
        p.add_argument("--corridor", help="roads only: import one corridor")
        p.add_argument("--days", type=int, default=30, help="weather_history only (default 30)")
    p = sub.add_parser("visit-list")
    p.add_argument("--district", choices=list(DISTRICTS))
    p.add_argument("--out", required=True)
    p = sub.add_parser("csv")
    p.add_argument("kind", choices=KINDS)
    p.add_argument("file")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--skip-invalid", action="store_true")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # Windows consoles

    if args.command == "templates":
        print(f"Templates written to {write_templates()}")
        return 0
    if engine.url.get_backend_name() != "sqlite":
        print(f"Database: {describe()}")
    if args.command == "setup":
        result = migrate()
        print(f"Migration: backup {result['backup'] or 'not needed'}, {len(result['tables'])} new tables, "
              f"{result['columns']} new columns, {result['labelled']} legacy rows labelled")
    elif any(missing_schema(engine)):
        print("The database has not been migrated. Run: python -m backend.migrate_real_data")
        return 1

    db = SessionLocal()
    try:
        if args.command == "csv":
            return run_csv(db, args)
        if args.command == "visit-list":
            path = Path(args.out)
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "x", encoding="utf-8-sig", newline="") as f:     # never overwrite field notes
                f.write(visit_list(db, args.district))
            print(f"Wrote {path}")
            return 0
        if args.command in ("status", "coverage"):
            from backend.ingestion import coverage
            if args.command == "coverage":
                print(f"Wrote {coverage.write_report(db)}")
            else:
                print(coverage.status_text(db))
            return 0
        if args.command == "refresh" and not db.query(Route.id).filter(Route.corridor_key.isnot(None)).first():
            # On a new hosted database the schedule can fire before the first import. Writing half
            # the data then would make scripts/copy_to_hosted.py refuse to run.
            print("No corridors imported yet, so nothing was refreshed or written. On a new hosted database "
                  "this is expected until the local data is copied: python -m scripts.copy_to_hosted")
            return 1
        names = wanted(args.command) if args.command in ("setup", "refresh") else [args.command]
        if args.command in RELINK:
            names = names + ["matching"]
        return run_pipelines(db, names, args)
    except (SourceError, OSError) as exc:
        print(f"ERROR: {exc}")
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
