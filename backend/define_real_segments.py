"""
Replace the random RouteSegment rows on the pilot corridor (Almora -> Dwarahat)
with hand-mapped REAL segments (source='real').

This is the concrete replacement for the
    terrain = random.choice(terrain_options)
    base_hazard = random.randint(10, 90)
block in add_v1_data.generate_segments(), but ONLY for the pilot corridor.
(add_v1_data.py now skips the pilot corridor and tags every other route's
segments source='synthetic'.)

The real segment definitions live in backend/pilot_corridor.py (single source of
truth). They trace Almora -> the Kosi river junction -> Dwarahat and carry real
terrain classes plus estimated slope/elevation (see the honesty note there).

Idempotent: deletes every existing segment on the corridor (either direction)
and re-inserts the real ones onto the primary route.

Run:  python -m backend.define_real_segments
"""
from backend.database import SessionLocal, require_local_database
from backend import models
from backend import pilot_corridor as pilot


def corridor_routes(db):
    return db.query(models.Route).filter(
        ((models.Route.origin == pilot.PILOT_ORIGIN) &
         (models.Route.destination == pilot.PILOT_DESTINATION)) |
        ((models.Route.origin == pilot.PILOT_DESTINATION) &
         (models.Route.destination == pilot.PILOT_ORIGIN))
    # Imported OSM corridors share these place names but are owned by backend/ingestion.
    ).filter(models.Route.dataset.is_distinct_from("pilot")).all()


def main():
    require_local_database()
    db = SessionLocal()
    try:
        routes = corridor_routes(db)
        if not routes:
            raise SystemExit(
                f"No {pilot.PILOT_ORIGIN} <-> {pilot.PILOT_DESTINATION} route found; seed the DB first."
            )
        primary = (next((r for r in routes if (r.terrain_type or "") == "mountain"), None)
                   or min(routes, key=lambda r: r.id))
        route_ids = [r.id for r in routes]

        deleted = db.query(models.RouteSegment).filter(
            models.RouteSegment.route_id.in_(route_ids)
        ).delete(synchronize_session=False)
        db.commit()

        for seg in pilot.SEGMENTS:
            db.add(models.RouteSegment(
                route_id=primary.id,
                segment_index=seg["segment_index"],
                start_lat=seg["start_lat"],
                start_lon=seg["start_lon"],
                end_lat=seg["end_lat"],
                end_lon=seg["end_lon"],
                distance_km=seg["distance_km"],
                terrain_type=seg["terrain_type"],
                elevation_m=seg["elevation_m"],
                slope_degree=seg["slope_degree"],
                base_hazard_score=seg["base_hazard_score"],
                current_risk_score=None,
                risk_level=None,
                source=seg["source"],   # 'real'
            ))
        db.commit()

        print(f"Corridor primary route id {primary.id} ({primary.origin} -> {primary.destination}):")
        print(f"  deleted {deleted} old segment(s); inserted {len(pilot.SEGMENTS)} REAL segment(s) "
              f"(total {pilot.CORRIDOR_LENGTH_KM} km)")
        for s in pilot.SEGMENTS:
            print(f"    [{s['segment_index']}] {s['terrain_type']:<14} {s['distance_km']:>5} km  "
                  f"~{s['elevation_m']:.0f} m  slope~{s['slope_degree']}deg  "
                  f"base_hazard {s['base_hazard_score']}  src={s['source']}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
