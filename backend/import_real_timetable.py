"""
One-off importer: load the digitised REAL timetable for the pilot corridor
(Almora -> Dwarahat) into VehicleAvailability with source='real_schedule'.

  data/real_timetable_almora_dwarahat.csv   (route, day_of_week, hour, scheduled, operator, ...)
        |  aggregate departures per (day_of_week, hour)
        v
  VehicleAvailability(route_id=<pilot>, day_of_week, hour,
                      available_vehicles = #departures that hour,
                      demand_level       = ESTIMATE (see note),
                      source='real_schedule')

HONESTY NOTE
------------
A published timetable is real information about *availability* (how many
services depart per hour). It says nothing about passenger *demand*.
VehicleAvailability.demand_level is required and MobilityAgent divides by it, so
we store a clearly-documented ESTIMATE (pilot_corridor.demand_estimate) and flag
it. Replace it with observed ridership once community reports accumulate
(roadmap Phase 5). The `available_vehicles` figure is the real part.

Idempotent: clears ALL VehicleAvailability rows for the pilot route first, then
re-loads from the CSV. Never touches other routes.

Run:  python -m backend.import_real_timetable [optional/path/to.csv]
"""
import sys

from backend.database import SessionLocal, require_local_database
from backend import models
from backend import pilot_corridor as pilot


def resolve_primary_pilot_route(db):
    """The primary Almora->Dwarahat route (the real 'mountain' road; else lowest id)."""
    routes = db.query(models.Route).filter_by(
        origin=pilot.PILOT_ORIGIN, destination=pilot.PILOT_DESTINATION
    ).filter(models.Route.dataset.is_distinct_from("pilot")).all()
    if not routes:
        raise SystemExit(
            f"No route {pilot.PILOT_ORIGIN} -> {pilot.PILOT_DESTINATION} found. "
            f"Seed the DB first (init_db + generate_large_data + add_v1_data)."
        )
    return (next((r for r in routes if (r.terrain_type or "") == "mountain"), None)
            or min(routes, key=lambda r: r.id))


def main(csv_path: str = None):
    require_local_database()
    db = SessionLocal()
    try:
        route = resolve_primary_pilot_route(db)
        counts, operators = pilot.load_timetable_counts(csv_path)

        deleted = db.query(models.VehicleAvailability).filter_by(
            route_id=route.id
        ).delete(synchronize_session=False)
        db.commit()

        inserted = 0
        for (dow, hour), n_departures in sorted(counts.items()):
            db.add(models.VehicleAvailability(
                route_id=route.id,
                day_of_week=dow,
                hour=hour,
                available_vehicles=n_departures,
                demand_level=pilot.demand_estimate(hour),   # ESTIMATE — see module docstring
                confidence=0.9,
                source=pilot.SOURCE_REAL_SCHEDULE,
            ))
            inserted += 1
        db.commit()

        total_departures = sum(counts.values())
        print(f"Pilot route id {route.id} ({route.origin} -> {route.destination}):")
        print(f"  cleared {deleted} old availability row(s)")
        print(f"  inserted {inserted} '{pilot.SOURCE_REAL_SCHEDULE}' cell(s) "
              f"covering {total_departures} weekly departures")
        ops = sorted({op for oplist in operators.values() for op in oplist})
        print(f"  operators: {', '.join(ops)}")
    finally:
        db.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
