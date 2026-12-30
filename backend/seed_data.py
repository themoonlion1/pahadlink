from datetime import datetime, timedelta
import random

from .database import SessionLocal, engine, require_local_database
from . import models
from .migrate_real_data import classify_legacy


def get_or_create_route(
    db,
    origin,
    destination,
    distance,
    terrain,
    base_hazard
):
    route = (
        db.query(models.Route)
        .filter(
            models.Route.origin == origin,
            models.Route.destination == destination,
            models.Route.dataset.is_distinct_from("pilot")    # never attach random rows to a real road
        )
        .first()
    )

    if route is None:
        route = models.Route(
            origin=origin,
            destination=destination,
            distance_km=distance,
            terrain_type=terrain,
            base_hazard_score=base_hazard
        )

        db.add(route)
        db.flush()

    return route


def seed_database():
    require_local_database()

    db = SessionLocal()

    try:

        # --------------------------------------------------
        # ROUTES
        # --------------------------------------------------

        route_data = [
            ("Almora", "Dwarahat", 32.0, "mountain", 35),
            ("Dwarahat", "Ranikhet", 25.5, "mountain", 40),
            ("Ranikhet", "Nainital", 60.0, "mountain", 30),
            ("Almora", "Ranikhet", 55.0, "mountain", 45),
            ("Haldwani", "Nainital", 40.0, "valley", 20),
        ]

        routes = []

        for origin, destination, distance, terrain, hazard in route_data:

            route = get_or_create_route(
                db,
                origin,
                destination,
                distance,
                terrain,
                hazard
            )

            routes.append(route)

        # --------------------------------------------------
        # WEATHER OBSERVATIONS
        # Past 7 days, every 3 hours
        # --------------------------------------------------

        now = datetime.now()
        start_time = now - timedelta(days=7)

        for route in routes:

            current = start_time

            while current < now:

                weather = models.WeatherObservation(
                    route_id=route.id,
                    timestamp=current,
                    rainfall_mm=round(
                        random.uniform(0, 20),
                        2
                    ),
                    visibility_m=round(
                        random.uniform(500, 10000),
                        2
                    ),
                    temperature_c=round(
                        random.uniform(5, 25),
                        2
                    ),
                    snow_flag=(
                        bool(random.getrandbits(1))
                        if route.base_hazard_score > 40
                        else False
                    )
                )

                db.add(weather)

                current += timedelta(hours=3)

        # --------------------------------------------------
        # INCIDENTS
        # --------------------------------------------------

        incident_types = [
            "landslide",
            "rockfall",
            "flood",
            "accident"
        ]

        for route in routes:

            for _ in range(random.randint(0, 3)):

                incident = models.Incident(
                    route_id=route.id,
                    timestamp=start_time + timedelta(
                        days=random.randint(0, 6),
                        hours=random.randint(0, 23)
                    ),
                    incident_type=random.choice(
                        incident_types
                    ),
                    severity=random.randint(1, 5),
                    description="Auto-generated incident"
                )

                db.add(incident)

        # --------------------------------------------------
        # VEHICLE AVAILABILITY
        # Next 7 days
        # --------------------------------------------------

        for route in routes:

            for day in range(7):

                for hour in range(24):

                    # Morning and evening peak
                    if 7 <= hour <= 10 or 17 <= hour <= 20:

                        available = random.randint(5, 15)
                        demand = random.randint(4, 8)

                    else:

                        available = random.randint(0, 5)
                        demand = random.randint(1, 5)

                    vehicle = models.VehicleAvailability(
                        route_id=route.id,
                        day_of_week=day,
                        hour=hour,
                        available_vehicles=available,
                        demand_level=demand
                    )

                    db.add(vehicle)

        # --------------------------------------------------
        # COMMIT
        # --------------------------------------------------

        db.commit()
        classify_legacy(engine)   # label everything above as synthetic demo data

        print("Sample data inserted successfully.")

    except Exception as e:

        db.rollback()

        print(f"Error while inserting sample data: {e}")

        raise

    finally:

        db.close()


if __name__ == "__main__":
    seed_database()