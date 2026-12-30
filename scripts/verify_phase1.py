#!/usr/bin/env python3
"""
Verify the Phase 1 done-criteria for the PILOT CORRIDOR (Almora <-> Dwarahat).

DONE-CRITERIA (from the roadmap)
--------------------------------
Querying VehicleAvailability, WeatherObservation and RouteSegment filtered to the
Almora <-> Dwarahat corridor returns:
    * ZERO rows with source IS NULL, and
    * ZERO rows written by the random generators (source in 'synthetic'/'simulated').

Everything shown for the corridor must therefore carry an honest real source
tag: 'real_schedule' (timetable), 'open_meteo' (weather), 'real' (segments),
'community_report' (sightings).

This script only READS. Exit code 0 = PASS, 1 = FAIL.

Run:  python -m scripts.verify_phase1
"""
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.database import SessionLocal          # noqa: E402
from backend import models                          # noqa: E402
from backend import pilot_corridor as pilot         # noqa: E402

BAD_SOURCES = set(s for s in pilot.SYNTHETIC_SOURCES if s is not None)  # {'synthetic','simulated'}


def corridor_route_ids(db):
    routes = db.query(models.Route).filter(
        ((models.Route.origin == pilot.PILOT_ORIGIN) &
         (models.Route.destination == pilot.PILOT_DESTINATION)) |
        ((models.Route.origin == pilot.PILOT_DESTINATION) &
         (models.Route.destination == pilot.PILOT_ORIGIN))
    ).all()
    return routes, [r.id for r in routes]


def source_breakdown(db, model, route_ids):
    rows = db.query(model.source).filter(model.route_id.in_(route_ids)).all()
    return Counter((r[0] if r[0] is not None else "NULL") for r in rows)


def check_table(name, counts):
    """A table passes if it has no NULL and no synthetic/simulated rows."""
    bad_null = counts.get("NULL", 0)
    bad_syn = sum(counts.get(s, 0) for s in BAD_SOURCES)
    total = sum(counts.values())
    ok = (bad_null == 0 and bad_syn == 0)
    flag = "PASS" if ok else "FAIL"
    detail = ", ".join(f"{k}={v}" for k, v in sorted(counts.items())) or "(no rows)"
    print(f"  [{flag}] {name:<22} total={total:<5} {detail}")
    if not ok:
        print(f"         -> {bad_null} NULL, {bad_syn} synthetic/simulated row(s) must be removed.")
    return ok


def main():
    db = SessionLocal()
    try:
        routes, ids = corridor_route_ids(db)
        print(f"Pilot corridor: {pilot.PILOT_ORIGIN} <-> {pilot.PILOT_DESTINATION}")
        if not ids:
            print("FAIL: no corridor routes found in the DB.")
            sys.exit(1)
        for r in routes:
            print(f"  route id {r.id}: {r.origin} -> {r.destination} "
                  f"({r.distance_km} km, {r.terrain_type})")
        print()

        va = source_breakdown(db, models.VehicleAvailability, ids)
        wx = source_breakdown(db, models.WeatherObservation, ids)
        seg = source_breakdown(db, models.RouteSegment, ids)

        print("Done-criteria tables (must be free of NULL and synthetic/simulated):")
        ok_va = check_table("VehicleAvailability", va)
        ok_wx = check_table("WeatherObservation", wx)
        ok_seg = check_table("RouteSegment", seg)

        # Informational (not part of the strict criteria)
        inc = source_breakdown(db, models.Incident, ids)
        comm = db.query(models.CommunityReport).filter(
            models.CommunityReport.route_id.in_(ids)).count()
        print("\nInformational:")
        print(f"        Incident (corridor)   {dict(inc) or '(none)'}")
        print(f"        CommunityReport rows  {comm}")
        if wx.get("open_meteo", 0) == 0:
            print("        NOTE: no open_meteo weather yet — run scripts/poll_open_meteo.py "
                  "--backfill 14 to populate REAL weather (0 rows still passes the no-synthetic check).")

        all_ok = ok_va and ok_wx and ok_seg
        print("\n" + ("PHASE 1 PASS: no untagged and no generator-made rows on the corridor.\n"
                      "This checks tags only: the 'real_schedule' timetable cites no document, so the app "
                      "treats it as demo data."
                       if all_ok else
                       "PHASE 1 FAIL: see the FAIL rows above."))
        sys.exit(0 if all_ok else 1)
    finally:
        db.close()


if __name__ == "__main__":
    main()
