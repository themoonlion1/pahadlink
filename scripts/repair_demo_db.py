#!/usr/bin/env python3
"""
Repair the shipped demo database so the app has something honest to display.

Why this exists
---------------
Two problems in `backend/pahadlink.db` make a correctly-working app look broken:

1. **Every transit schedule claims to run only on Tuesdays.** `seed_transit_data.py`
   used to stamp `day_of_week=today.weekday()`, so all 26 rows carry the weekday the
   seeder happened to run on. A day-aware "next departure" lookup then finds no service
   on six days out of seven. These rows are meant to be a recurring daily timetable, so
   the fix is to set `day_of_week = NULL`, which the transit agent reads as "runs daily".

2. **The pilot corridor has no weather observations and no incidents at all.** Phase 1
   deliberately purged the synthetic rows from Almora->Dwarahat so that corridor would
   carry only real data, but the Open-Meteo poller has never been run. The hazard score
   therefore falls back to the route's base score with no explanation, and the weather
   card renders "No reading yet".

   The real fix is to run the poller:

       python scripts/poll_open_meteo.py --backfill 3

   That needs network access. When you just want a populated UI to look at, this script
   can insert clearly-labelled simulated readings instead. They are written with
   `source='simulated'`, which `/api/weather/latest` reports as
   `is_real_observation: false` so the interface can mark them as simulated rather than
   passing them off as measurements. Nothing here ever writes `source='real'`.

   Note the trade-off: `scripts/verify_phase1.py` requires the pilot corridor to contain
   *no* synthetic or simulated rows, so seeding demo weather will make that check fail by
   design. Run `--purge-demo-weather` before verifying Phase 1. The shipped database is
   left unseeded for exactly this reason — fix (1) is applied, fix (2) is yours to choose.

Usage
-----
    python scripts/repair_demo_db.py                      # report only, changes nothing
    python scripts/repair_demo_db.py --apply              # fix the schedule weekdays
    python scripts/repair_demo_db.py --apply --seed-demo-weather
    python scripts/repair_demo_db.py --apply --purge-demo-weather

Safe to re-run: every step is idempotent.
"""

import argparse
import math
import os
import random
import sqlite3
import sys
from datetime import datetime, timedelta

# Mirrors backend/pilot_corridor.py. Kept as plain strings so this script needs
# nothing but the standard library and can run before dependencies are installed.
CORRIDOR_ORIGIN = "Almora"
CORRIDOR_DESTINATION = "Dwarahat"

SIMULATED = "simulated"
DEFAULT_DB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend", "pahadlink.db"
)
WEEKDAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday",
                 "Friday", "Saturday", "Sunday"]


# --------------------------------------------------------------------------- helpers
def connect(path):
    if not os.path.exists(path):
        sys.exit(f"Database not found: {path}\nRun `python -m backend.init_db` first.")
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def corridor_route_ids(conn):
    rows = conn.execute(
        "SELECT id, terrain_type, distance_km FROM routes WHERE origin = ? AND destination = ?"
        + demo_only(conn, "routes") + " ORDER BY id",
        (CORRIDOR_ORIGIN, CORRIDOR_DESTINATION),
    ).fetchall()
    return rows


# ------------------------------------------------------------------ step 1: weekdays
def report_schedule_days(conn):
    rows = conn.execute(
        "SELECT day_of_week, COUNT(*) AS n FROM transit_schedules "
        "WHERE status = 'active' GROUP BY day_of_week ORDER BY day_of_week"
    ).fetchall()
    if not rows:
        print("  transit_schedules: no active rows")
        return rows
    for r in rows:
        dow = r["day_of_week"]
        label = "NULL (runs daily)" if dow is None else f"{dow} ({WEEKDAY_NAMES[int(dow)]} only)"
        print(f"  transit_schedules: {r['n']:>3} active row(s) -> day_of_week = {label}")
    return rows


def demo_only(conn, table):
    """SQL suffix excluding imported/collected rows (databases predating the column have none)."""
    columns = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
    return " AND dataset IS NOT 'pilot'" if "dataset" in columns else ""


def fix_schedule_days(conn, apply_changes):
    """
    Collapse a single-weekday timetable to NULL ("runs daily").

    Only acts when *every* active row shares one non-null weekday, which is the
    signature of the seeder bug. A genuinely Tuesday-only service mixed in with others
    is left alone, because then the weekday is real information.
    """
    rows = conn.execute(
        "SELECT DISTINCT day_of_week FROM transit_schedules WHERE status = 'active'" + demo_only(conn, "transit_schedules")
    ).fetchall()
    distinct = [r["day_of_week"] for r in rows]

    if not distinct:
        print("  -> nothing to do (no active schedules)")
        return 0
    if distinct == [None]:
        print("  -> already correct (all active schedules run daily)")
        return 0
    if len(distinct) > 1:
        print("  -> left alone: schedules span multiple weekdays, so the weekday looks "
              "intentional rather than a seeding artifact")
        return 0

    only = int(distinct[0])
    total = conn.execute(
        "SELECT COUNT(*) AS n FROM transit_schedules WHERE status = 'active'" + demo_only(conn, "transit_schedules")
    ).fetchone()["n"]
    print(f"  -> all {total} active schedules claim {WEEKDAY_NAMES[only]}-only; "
          f"this is the seeder artifact")
    if not apply_changes:
        print("     (dry run: pass --apply to set day_of_week = NULL)")
        return 0
    conn.execute(
        "UPDATE transit_schedules SET day_of_week = NULL WHERE status = 'active'" + demo_only(conn, "transit_schedules")
    )
    conn.commit()
    print(f"     applied: {total} row(s) now run daily")
    return total


# ------------------------------------------------------------- step 2: demo weather
def purge_demo_weather(conn, route_ids, apply_changes):
    marks = ",".join("?" * len(route_ids))
    n_w = conn.execute(
        f"SELECT COUNT(*) AS n FROM weather_observations "
        f"WHERE route_id IN ({marks}) AND source = ?", (*route_ids, SIMULATED)
    ).fetchone()["n"]
    n_i = conn.execute(
        f"SELECT COUNT(*) AS n FROM incidents "
        f"WHERE route_id IN ({marks}) AND source = ?", (*route_ids, SIMULATED)
    ).fetchone()["n"]
    print(f"  -> {n_w} simulated weather row(s), {n_i} simulated incident(s) on the corridor")
    if not apply_changes:
        print("     (dry run: pass --apply to delete them)")
        return 0
    conn.execute(
        f"DELETE FROM weather_observations WHERE route_id IN ({marks}) AND source = ?",
        (*route_ids, SIMULATED),
    )
    conn.execute(
        f"DELETE FROM incidents WHERE route_id IN ({marks}) AND source = ?",
        (*route_ids, SIMULATED),
    )
    conn.commit()
    print(f"     applied: removed {n_w} weather row(s) and {n_i} incident(s)")
    return n_w + n_i


def seed_demo_weather(conn, route_ids, apply_changes, hours=48, seed=42):
    """
    Insert `hours` of hourly simulated readings per corridor route, plus one modest
    incident, all tagged source='simulated'.

    Refuses to touch a route that already has real observations — real data always wins.
    """
    rng = random.Random(seed)
    now = datetime.now().replace(minute=0, second=0, microsecond=0)
    inserted = 0

    for route_id in route_ids:
        existing = conn.execute(
            "SELECT source, COUNT(*) AS n FROM weather_observations "
            "WHERE route_id = ? GROUP BY source", (route_id,)
        ).fetchall()
        by_source = {r["source"]: r["n"] for r in existing}
        real = {s: n for s, n in by_source.items() if s not in (SIMULATED, None)}
        if real:
            print(f"  -> route {route_id}: already has real observations {real}; skipped")
            continue
        if by_source.get(SIMULATED):
            print(f"  -> route {route_id}: already has {by_source[SIMULATED]} simulated "
                  f"row(s); skipped (use --purge-demo-weather to reset)")
            continue

        print(f"  -> route {route_id}: preparing {hours} hourly simulated reading(s)")
        if not apply_changes:
            continue

        rows = []
        for h in range(hours, 0, -1):
            ts = now - timedelta(hours=h)
            # A plausible late-August monsoon day: wet mornings, clearer afternoons.
            diurnal = math.sin((ts.hour - 6) / 24.0 * 2 * math.pi)
            rain = max(0.0, rng.gauss(3.5 - 2.0 * diurnal, 3.0))
            rain = round(min(rain, 28.0), 1)
            visibility = 10.0 - min(7.5, rain * 0.45) + rng.uniform(-1.0, 1.0)
            visibility = round(max(0.4, min(12.0, visibility)), 1)
            temperature = round(19.0 + 5.0 * diurnal + rng.uniform(-1.5, 1.5), 1)
            wind = round(max(0.0, rng.gauss(11.0, 6.0)), 1)
            rows.append((
                route_id, ts.strftime("%Y-%m-%d %H:%M:%S.%f"),
                rain, visibility, temperature, wind, 0, 0.6, SIMULATED,
            ))
        conn.executemany(
            "INSERT INTO weather_observations (route_id, timestamp, rainfall_mm, "
            "visibility_km, temperature_c, wind_speed_kmh, snow_flag, confidence, source) "
            "VALUES (?,?,?,?,?,?,?,?,?)", rows
        )
        inserted += len(rows)

        # One recent, moderate incident so the "recent incidents" explanation has
        # something to say. Severity 2 of 5 — deliberately not dramatic.
        conn.execute(
            "INSERT INTO incidents (route_id, timestamp, incident_type, severity, "
            "description, confidence, source) VALUES (?,?,?,?,?,?,?)",
            (route_id,
             (now - timedelta(hours=20)).strftime("%Y-%m-%d %H:%M:%S.%f"),
             "rockfall", 2,
             "Simulated demo incident: minor rockfall, single lane passable.",
             0.5, SIMULATED),
        )
        inserted += 1

    if apply_changes and inserted:
        conn.commit()
        print(f"     applied: inserted {inserted} row(s), all tagged source='{SIMULATED}'")
        print("     NOTE: scripts/verify_phase1.py requires the corridor to be free of")
        print("           simulated rows, so it will now report FAIL. Run this script with")
        print("           --apply --purge-demo-weather before verifying Phase 1.")
    elif not apply_changes:
        print("     (dry run: pass --apply to insert)")
    return inserted


# ---------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=DEFAULT_DB, help="path to pahadlink.db")
    ap.add_argument("--apply", action="store_true",
                    help="actually write changes (default is a dry run)")
    ap.add_argument("--seed-demo-weather", action="store_true",
                    help="insert simulated corridor weather + one incident, "
                         "clearly labelled source='simulated'")
    ap.add_argument("--purge-demo-weather", action="store_true",
                    help="remove previously inserted simulated corridor rows")
    ap.add_argument("--hours", type=int, default=48,
                    help="how many hourly readings to simulate (default 48)")
    args = ap.parse_args()

    conn = connect(args.db)
    print(f"Database: {args.db}")
    print(f"Mode:     {'APPLY (writing changes)' if args.apply else 'DRY RUN (no changes)'}")

    routes = corridor_route_ids(conn)
    if not routes:
        sys.exit(f"No route found for {CORRIDOR_ORIGIN} -> {CORRIDOR_DESTINATION}.")
    route_ids = [r["id"] for r in routes]
    print(f"\nPilot corridor {CORRIDOR_ORIGIN} -> {CORRIDOR_DESTINATION}: "
          f"{len(routes)} route variant(s)")
    for r in routes:
        print(f"  route {r['id']}: {r['terrain_type']}, {r['distance_km']} km")

    print("\n[1] Transit schedule weekdays")
    report_schedule_days(conn)
    fix_schedule_days(conn, args.apply)

    print("\n[2] Corridor weather + incidents")
    for r in routes:
        n_w = conn.execute(
            "SELECT COUNT(*) AS n FROM weather_observations WHERE route_id = ?", (r["id"],)
        ).fetchone()["n"]
        n_i = conn.execute(
            "SELECT COUNT(*) AS n FROM incidents WHERE route_id = ?", (r["id"],)
        ).fetchone()["n"]
        print(f"  route {r['id']}: {n_w} weather observation(s), {n_i} incident(s)")

    if args.purge_demo_weather:
        purge_demo_weather(conn, route_ids, args.apply)
    elif args.seed_demo_weather:
        seed_demo_weather(conn, route_ids, args.apply, hours=args.hours)
    else:
        print("  -> not touched. For real data run:")
        print("       python scripts/poll_open_meteo.py --backfill 3")
        print("     or, for labelled simulated data:")
        print("       python scripts/repair_demo_db.py --apply --seed-demo-weather")

    print("\n[3] Result")
    report_schedule_days(conn)
    for r in routes:
        counts = conn.execute(
            "SELECT source, COUNT(*) AS n FROM weather_observations "
            "WHERE route_id = ? GROUP BY source", (r["id"],)
        ).fetchall()
        summary = ", ".join(f"{c['source']}={c['n']}" for c in counts) or "none"
        print(f"  route {r['id']} weather by source: {summary}")

    conn.close()
    if not args.apply:
        print("\nDry run finished. Nothing was written. Re-run with --apply.")


if __name__ == "__main__":
    main()
