"""
One-off migration: add the `source` column to route_segments.

RouteSegment historically had no `source` column, which meant there was no way
to tell a hand-mapped REAL segment apart from one produced by the random
generator in add_v1_data.py. Phase 1's done-criteria explicitly checks
`source IS NULL` on route_segments for the pilot corridor, so the column must
exist.

Safe to run repeatedly:
  * adds the column only if it is missing,
  * backfills every existing NULL to 'synthetic' (all pre-existing segments were
    produced by the random generator).

Run:  python -m backend.migrate_add_segment_source
"""
from sqlalchemy import inspect, text

from backend.database import engine
from backend import pilot_corridor as pilot


def _column_exists(table: str, column: str) -> bool:
    return any(c["name"] == column for c in inspect(engine).get_columns(table))


def main():
    if _column_exists("route_segments", "source"):
        print("route_segments.source already exists; skipping ALTER TABLE.")
    else:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE route_segments ADD COLUMN source VARCHAR"))
        print("Added column route_segments.source.")

    with engine.begin() as conn:
        res = conn.execute(text(
            "UPDATE route_segments SET source = :syn WHERE source IS NULL"
        ), {"syn": pilot.SOURCE_SYNTHETIC})
        print(f"Backfilled {res.rowcount} existing segment row(s) to source='{pilot.SOURCE_SYNTHETIC}'.")

    print("Migration complete.")


if __name__ == "__main__":
    main()
