from backend.database import SessionLocal
from backend import models
import random

def add_alternatives():
    db = SessionLocal()
    high_risk_routes = db.query(models.Route).filter(models.Route.base_hazard_score > 70).all()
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
    print(f"Total alternatives added: {added}")
    db.close()

if __name__ == "__main__":
    add_alternatives()