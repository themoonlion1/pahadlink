#!/usr/bin/env python3
"""
Stdlib-only (sqlite3) mirror of the Phase-1 pipeline.

WHY THIS EXISTS
---------------
The canonical Phase-1 scripts (backend/apply_phase1.py and friends) use
SQLAlchemy and are what you run in your project venv. This mirror does the
EXACT same mutations using only the Python standard library, so Phase 1 can be
applied and verified in environments where SQLAlchemy is not installed (e.g. the
authoring sandbox). It reuses backend/pilot_corridor.py as the single source of
truth, so the real data it writes is identical to the SQLAlchemy path.

It performs, in order:
  1. migrate     - add route_segments.source if missing; backfill NULL -> 'synthetic'
  2. segments    - delete all corridor segments; insert the 5 REAL segments (source='real')
  3. timetable   - replace primary-route availability with the REAL timetable (source='real_schedule')
  4. cleanup     - purge synthetic/NULL weather, incidents, availability on the corridor
  5. community   - (optional) load the community sightings CSV (source='community_report')
  6. verify      - print the corridor source breakdown and PASS/FAIL

Run:  python scripts/apply_phase1_sqlite.py [--db backend/pahadlink.db] [--no-community]
Exit code 0 = Phase 1 PASS, 1 = FAIL.
"""
import argparse
import csv
import hashlib
import os
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from backend import pilot_corridor as pilot   # noqa: E402  (pure-stdlib module)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB = os.path.join(REPO_ROOT, "backend", "pahadlink.db")
COMMUNITY_CSV = os.path.join(REPO_ROOT, "data", "community_reports_almora_dwarahat.csv")
BAD_SOURCES = tuple(s for s in pilot.SYNTHETIC_SOURCES if s is not None)  # ('synthetic','simulated')


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def corridor_ids(cur):
    cur.execute(
        "SELECT id, origin, destination, distance_km, terrain_type FROM routes "
        "WHERE ((origin=? AND destination=?) OR (origin=? AND destination=?)) "
        # imported OSM routes share these names but belong to backend/ingestion
        + ("AND dataset IS NOT 'pilot' " if col_exists(cur, "routes", "dataset") else "") + "ORDER BY id",
        (pilot.PILOT_ORIGIN, pilot.PILOT_DESTINATION, pilot.PILOT_DESTINATION, pilot.PILOT_ORIGIN),
    )
    routes = cur.fetchall()
    return routes, [r[0] for r in routes]


def primary_id(routes):
    """Almora->Dwarahat 'mountain' road, else lowest id among forward routes."""
    fwd = [r for r in routes if r[1] == pilot.PILOT_ORIGIN and r[2] == pilot.PILOT_DESTINATION]
    pool = fwd or routes
    mtn = [r for r in pool if (r[4] or "") == "mountain"]
    return (mtn[0][0] if mtn else min(pool, key=lambda r: r[0])[0])


def col_exists(cur, table, col):
    cur.execute(f"PRAGMA table_info({table})")
    return any(r[1] == col for r in cur.fetchall())


# --------------------------------------------------------------------------- #
# steps
# --------------------------------------------------------------------------- #
def step_migrate(con):
    cur = con.cursor()
    if col_exists(cur, "route_segments", "source"):
        print("  route_segments.source already exists.")
    else:
        cur.execute("ALTER TABLE route_segments ADD COLUMN source VARCHAR")
        print("  added column route_segments.source")
    cur.execute("UPDATE route_segments SET source=? WHERE source IS NULL", (pilot.SOURCE_SYNTHETIC,))
    print(f"  backfilled {cur.rowcount} NULL segment source(s) -> '{pilot.SOURCE_SYNTHETIC}'")
    con.commit()


def step_segments(con, ids, pid):
    cur = con.cursor()
    ph = ",".join("?" * len(ids))
    cur.execute(f"DELETE FROM route_segments WHERE route_id IN ({ph})", ids)
    deleted = cur.rowcount
    now = datetime.utcnow().isoformat(sep=" ", timespec="seconds")
    for s in pilot.SEGMENTS:
        cur.execute(
            "INSERT INTO route_segments (route_id, segment_index, start_lat, start_lon, "
            "end_lat, end_lon, distance_km, terrain_type, elevation_m, slope_degree, "
            "base_hazard_score, current_risk_score, risk_level, source, last_updated) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, s["segment_index"], s["start_lat"], s["start_lon"], s["end_lat"], s["end_lon"],
             s["distance_km"], s["terrain_type"], s["elevation_m"], s["slope_degree"],
             s["base_hazard_score"], None, None, s["source"], now),
        )
    con.commit()
    print(f"  route {pid}: deleted {deleted} old segment(s); inserted {len(pilot.SEGMENTS)} REAL "
          f"segment(s) (total {pilot.CORRIDOR_LENGTH_KM} km, source='{pilot.SOURCE_REAL}')")


def step_timetable(con, pid):
    cur = con.cursor()
    counts, operators = pilot.load_timetable_counts()
    cur.execute("DELETE FROM vehicle_availability WHERE route_id=?", (pid,))
    deleted = cur.rowcount
    inserted = 0
    for (dow, hour), n in sorted(counts.items()):
        cur.execute(
            "INSERT INTO vehicle_availability (route_id, day_of_week, hour, available_vehicles, "
            "demand_level, confidence, source) VALUES (?,?,?,?,?,?,?)",
            (pid, dow, hour, n, pilot.demand_estimate(hour), 0.9, pilot.SOURCE_REAL_SCHEDULE),
        )
        inserted += 1
    con.commit()
    ops = sorted({op for v in operators.values() for op in v})
    print(f"  route {pid}: cleared {deleted} availability row(s); inserted {inserted} "
          f"'{pilot.SOURCE_REAL_SCHEDULE}' cell(s) = {sum(counts.values())} weekly departures")
    print(f"    operators: {', '.join(ops)}")


def step_cleanup(con, ids):
    cur = con.cursor()
    ph = ",".join("?" * len(ids))
    src_ph = ",".join("?" * len(BAD_SOURCES))
    result = {}
    for tbl in ("weather_observations", "incidents", "vehicle_availability"):
        cur.execute(
            f"DELETE FROM {tbl} WHERE route_id IN ({ph}) "
            f"AND (source IN ({src_ph}) OR source IS NULL)",
            (*ids, *BAD_SOURCES),
        )
        result[tbl] = cur.rowcount
    con.commit()
    print(f"  purged synthetic/NULL: weather={result['weather_observations']}, "
          f"incidents={result['incidents']}, availability={result['vehicle_availability']}")


# ---- community import (compact stdlib mirror of scripts/import_community_reports.py) ---- #
_REPORT_TYPE_RULES = [
    ("no_service", ("no bus", "no taxi", "nothing", "cancel", "didn't come", "did not come", "never came")),
    ("landslide", ("landslide", "slide", "boulder", "rockfall", "malba")),
    ("road_blocked", ("block", "closed", "shut", "barrier", "jam")),
    ("flooding", ("flood", "water", "washed", "overflow")),
    ("fog", ("fog", "mist", "visibility", "kohra")),
    ("snow", ("snow", "ice", "sleet")),
    ("bus_seen", ("bus", "roadways", "state transport")),
    ("taxi_seen", ("taxi", "shared", "sumo", "jeep", "max")),
]
_TS_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M",
               "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%m/%d/%Y", "%Y-%m-%d")


def _norm(s):
    return (s or "").strip().lower()


def _hdr(headers, *keys, exclude=()):
    for h in headers:
        if h in exclude:
            continue
        if any(k in _norm(h) for k in keys):
            return h
    return None


def _ts(text):
    for fmt in _TS_FORMATS:
        try:
            return datetime.strptime((text or "").strip(), fmt)
        except ValueError:
            continue
    return datetime.utcnow()


def _classify(blob):
    b = _norm(blob)
    for label, keys in _REPORT_TYPE_RULES:
        if any(k in b for k in keys):
            return label
    return "other"


def _anon(contact):
    contact = _norm(contact)
    if not contact:
        return None
    return int(hashlib.sha256(contact.encode()).hexdigest()[:8], 16) % 1_000_000


def _seg_for_location(cur, route_id, loc):
    loc = _norm(loc)
    anchor = None
    if "kosi" in loc:
        anchor = pilot.ANCHORS["Kosi"]
    elif "dwarahat" in loc or "dunagiri" in loc:
        anchor = pilot.ANCHORS["Dwarahat"]
    elif "almora" in loc:
        anchor = pilot.ANCHORS["Almora"]
    if anchor is None:
        return None
    cur.execute("SELECT id, start_lat, start_lon, end_lat, end_lon FROM route_segments WHERE route_id=?", (route_id,))
    segs = cur.fetchall()
    if not segs:
        return None
    best = min(segs, key=lambda s: pilot.haversine_km(
        anchor[0], anchor[1], (s[1] + s[3]) / 2, (s[2] + s[4]) / 2))
    return best[0]


def step_community(con, pid, csv_path):
    if not os.path.exists(csv_path):
        print(f"  (no community CSV at {os.path.relpath(csv_path, REPO_ROOT)}; skipping)")
        return
    cur = con.cursor()
    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        H = reader.fieldnames or []
        c_ts, c_obs = _hdr(H, "timestamp", "submitted"), _hdr(H, "observ", "spotted", "see", "what")
        c_loc = _hdr(H, "where", "stop", "landmark", "location")
        c_when = _hdr(H, "approx", "when", "time", exclude=(_hdr(H, "timestamp", "submitted"),))
        c_sev, c_desc = _hdr(H, "serious", "severity", "how bad"), _hdr(H, "detail", "note", "comment", "desc")
        c_who = _hdr(H, "contact", "phone", "name", "who")
        rows = list(reader)
    ins = skip = 0
    for row in rows:
        obs = (row.get(c_obs, "") if c_obs else "").strip()
        det = (row.get(c_desc, "") if c_desc else "").strip()
        loc = (row.get(c_loc, "") if c_loc else "").strip()
        when = (row.get(c_when, "") if c_when else "").strip()
        if not (obs or det):
            continue
        created = _ts(row.get(c_ts, "") if c_ts else "").isoformat(sep=" ", timespec="seconds")
        rtype = _classify(f"{obs} {det}")
        m = re.search(r"[1-5]", row.get(c_sev, "") if c_sev else "")
        sev = int(m.group()) if m else None
        uid = _anon(row.get(c_who, "") if c_who else "")
        seg = _seg_for_location(cur, pid, loc)
        parts = [p for p in (obs, f"at {loc}" if loc else "", f"~{when}" if when else "",
                             f"| {det}" if det else "") if p]
        desc = " ".join(parts).strip()
        cur.execute("SELECT 1 FROM community_reports WHERE source=? AND created_at=? AND description=? "
                    "AND ((user_id IS NULL AND ? IS NULL) OR user_id=?)",
                    (pilot.SOURCE_COMMUNITY, created, desc, uid, uid))
        if cur.fetchone():
            skip += 1
            continue
        cur.execute(
            "INSERT INTO community_reports (user_id, route_id, segment_id, report_type, description, "
            "severity, confidence, source, verified_count, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (uid, pid, seg, rtype, desc, sev, 0.5, pilot.SOURCE_COMMUNITY, 0, created, created),
        )
        ins += 1
    con.commit()
    print(f"  community: inserted {ins}, skipped {skip} duplicate(s) (source='{pilot.SOURCE_COMMUNITY}')")


# --------------------------------------------------------------------------- #
# verify
# --------------------------------------------------------------------------- #
def _breakdown(cur, table, ids):
    ph = ",".join("?" * len(ids))
    cur.execute(f"SELECT source, COUNT(*) FROM {table} WHERE route_id IN ({ph}) GROUP BY source", ids)
    return Counter({(r[0] if r[0] is not None else "NULL"): r[1] for r in cur.fetchall()})


def _check(name, counts):
    bad_null = counts.get("NULL", 0)
    bad_syn = sum(counts.get(s, 0) for s in BAD_SOURCES)
    ok = bad_null == 0 and bad_syn == 0
    detail = ", ".join(f"{k}={v}" for k, v in sorted(counts.items())) or "(no rows)"
    print(f"    [{'PASS' if ok else 'FAIL'}] {name:<20} total={sum(counts.values()):<5} {detail}")
    return ok


def step_verify(con):
    cur = con.cursor()
    routes, ids = corridor_ids(cur)
    print(f"  corridor: {pilot.PILOT_ORIGIN} <-> {pilot.PILOT_DESTINATION}  routes={[r[0] for r in routes]}")
    va = _breakdown(cur, "vehicle_availability", ids)
    wx = _breakdown(cur, "weather_observations", ids)
    seg = _breakdown(cur, "route_segments", ids)
    ok = all([_check("VehicleAvailability", va), _check("WeatherObservation", wx), _check("RouteSegment", seg)])
    inc = _breakdown(cur, "incidents", ids)
    ph = ",".join("?" * len(ids))
    cur.execute(f"SELECT COUNT(*) FROM community_reports WHERE route_id IN ({ph})", ids)
    comm = cur.fetchone()[0]
    print(f"    (info) Incident={dict(inc) or '(none)'}  CommunityReport={comm}")
    if wx.get("open_meteo", 0) == 0:
        print("    NOTE: weather is empty until scripts/poll_open_meteo.py runs (0 rows still PASSES).")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--no-community", action="store_true", help="skip loading the community CSV")
    args = ap.parse_args()
    if not os.path.exists(args.db):
        raise SystemExit(f"DB not found: {args.db}")

    con = sqlite3.connect(args.db)
    try:
        cur = con.cursor()
        routes, ids = corridor_ids(cur)
        if not ids:
            raise SystemExit("No Almora<->Dwarahat routes found; seed the DB first.")
        pid = primary_id(routes)
        print(f"DB: {args.db}\nprimary corridor route id: {pid}\n")
        print("[1/6] migrate route_segments.source"); step_migrate(con)
        print("[2/6] define REAL segments");           step_segments(con, ids, pid)
        print("[3/6] import REAL timetable");           step_timetable(con, pid)
        print("[4/6] cleanup synthetic corridor rows"); step_cleanup(con, ids)
        print("[5/6] import community reports")
        if args.no_community:
            print("  (skipped)")
        else:
            step_community(con, pid, COMMUNITY_CSV)
        print("[6/6] verify done-criteria")
        ok = step_verify(con)
        print("\n" + ("PHASE 1 PASS: corridor is fully real-sourced (no NULL, no synthetic)."
                       if ok else "PHASE 1 FAIL: see FAIL rows above."))
        sys.exit(0 if ok else 1)
    finally:
        con.close()


if __name__ == "__main__":
    main()
