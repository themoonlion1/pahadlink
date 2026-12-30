"""
Orchestrate Phase 1 ("real data on the pilot corridor") in the correct order,
against your normal SQLAlchemy DB.

Steps:
  1. migrate_add_segment_source   -> ensure route_segments.source exists
  2. define_real_segments          -> corridor segments become source='real'
  3. import_real_timetable         -> corridor availability becomes source='real_schedule'
  4. cleanup                       -> delete synthetic weather/incidents on the corridor
                                      (real weather then arrives via the Open-Meteo poller)

After this, run the verifier:   python -m scripts.verify_phase1
And start collecting real data:
    python scripts/poll_open_meteo.py --backfill 14   # seed real weather history
    python scripts/poll_open_meteo.py                 # append current obs (cron every 3h)

Run:  python -m backend.apply_phase1
"""
from backend.database import SessionLocal, engine, require_local_database
from backend.migrate_real_data import classify_legacy
from backend import models
from backend import pilot_corridor as pilot
from backend import migrate_add_segment_source, define_real_segments, import_real_timetable


def _corridor_route_ids(db):
    routes = db.query(models.Route).filter(
        ((models.Route.origin == pilot.PILOT_ORIGIN) &
         (models.Route.destination == pilot.PILOT_DESTINATION)) |
        ((models.Route.origin == pilot.PILOT_DESTINATION) &
         (models.Route.destination == pilot.PILOT_ORIGIN))
    ).filter(models.Route.dataset.is_distinct_from("pilot")).all()
    return [r.id for r in routes]


def cleanup_synthetic_corridor_rows():
    """Delete random-generator rows on the corridor so nothing synthetic/NULL
    survives the Phase-1 done-check.

    Covers EVERY Almora<->Dwarahat route (there is a primary 'mountain' road and
    a 'valley' alternative route; both match the done-criteria query):
      * WeatherObservation - purged; REAL weather is (re)populated by the
        Open-Meteo poller, so it is simply empty until the poller runs.
      * Incident           - purged (no real incident feed yet).
      * VehicleAvailability- purge only the rows still tagged synthetic. The
        primary route's real_schedule rows (just written by import_real_timetable)
        are NOT synthetic and therefore survive; the alternative route's leftover
        simulated rows are removed (we have no real timetable for it yet)."""
    db = SessionLocal()
    try:
        ids = _corridor_route_ids(db)
        if not ids:
            print("No corridor routes; nothing to clean.")
            return
        synthetic = [s for s in pilot.SYNTHETIC_SOURCES if s is not None]  # ('synthetic','simulated')

        def purge(model):
            return db.query(model).filter(
                model.route_id.in_(ids),
                model.source.in_(synthetic) | model.source.is_(None),
            ).delete(synchronize_session=False)

        w = purge(models.WeatherObservation)
        i = purge(models.Incident)
        v = purge(models.VehicleAvailability)
        db.commit()
        print(f"Cleanup: deleted {w} synthetic weather row(s), {i} synthetic incident(s), "
              f"and {v} synthetic availability row(s) on the corridor.")
    finally:
        db.close()


def main():
    require_local_database()
    print("=== Phase 1 step 1/4: migrate route_segments.source ===")
    migrate_add_segment_source.main()
    print("\n=== Phase 1 step 2/4: define REAL corridor segments ===")
    define_real_segments.main()
    print("\n=== Phase 1 step 3/4: import REAL timetable -> VehicleAvailability ===")
    import_real_timetable.main()
    print("\n=== Phase 1 step 4/4: cleanup synthetic corridor weather/incidents ===")
    cleanup_synthetic_corridor_rows()
    classify_legacy(engine)   # these rows are estimates; keep them in the demo dataset
    print("\nPhase 1 data changes applied. Next:")
    print("  python -m scripts.verify_phase1                    # confirm done-criteria")
    print("  python scripts/poll_open_meteo.py --backfill 14    # real weather history")
    print("  python scripts/poll_open_meteo.py                  # append current (schedule every 3h)")
    print("  python scripts/import_community_reports.py          # load community sightings CSV")


if __name__ == "__main__":
    main()
