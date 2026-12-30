from backend.database import SessionLocal, engine, require_local_database
from backend.migrate_real_data import classify_legacy
from backend import models
import random

def add_alternatives():
    require_local_database()
    db = SessionLocal()
    high_risk_routes = db.query(models.Route).filter(
        models.Route.base_hazard_score > 70,
        models.Route.dataset.is_distinct_from("pilot"),   # never invent roads beside real ones
    ).all()
    added = 0
    for route in high_risk_routes:
        existing_alt = db.query(models.Route).filter_by(
            origin=route.origin, destination=route.destination,
            terrain_type="valley"
        ).first()
        if existing_alt:
            continue
        alt = models.Route(
            origin=route.origin,
            destination=route.destination,
            distance_km=route.distance_km + random.uniform(2, 10),
            terrain_type="valley",
            base_hazard_score=random.randint(10, 25)
        )
        db.add(alt)
        added += 1
        print(f"Added alternative for {route.origin} -> {route.destination}")
    db.commit()
    classify_legacy(engine)
    print(f"Total alternatives added: {added}")
    db.close()

if __name__ == "__main__":
    add_alternatives()