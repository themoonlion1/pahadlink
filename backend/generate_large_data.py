from datetime import datetime, timedelta
import random
from backend.database import SessionLocal, engine, require_local_database
from backend.migrate_real_data import classify_legacy
from backend import models
from backend import pilot_corridor as pilot

TOWNS = [
    "Almora", "Dwarahat", "Ranikhet", "Nainital", "Haldwani",
    "Bageshwar", "Pithoragarh", "Champawat", "Lohaghat", "Kausani",
    "Mukteshwar", "Bhimtal", "Ramgarh", "Jageshwar", "Sitlakhet",
    "Didihat", "Munsiyari", "Berinag", "Gangolihat", "Patal Bhuvaneshwar",
    "Karnaprayag", "Rudraprayag", "Ukhimath", "Chopta", "Gopeshwar",
    "Joshimath", "Badrinath", "Mana", "Auli", "Dehradun",
    "Rishikesh", "Haridwar", "Mussoorie", "Dhanaulti", "Chakrata",
    "Tehri", "Narendranagar", "Pauri", "Srinagar", "Devprayag"
]

TERRAIN_TYPES = {
    "valley": (10, 30),
    "mountain": (30, 60),
    "steep_mountain": (50, 80),
    "high_altitude": (60, 90),
}

def generate_routes(db, num_routes=60):
    routes = []
    existing = set()
    for _ in range(num_routes):
        while True:
            origin = random.choice(TOWNS)
            destination = random.choice(TOWNS)
            if origin == destination:
                continue
            pair = (origin, destination)
            if pair in existing or (destination, origin) in existing:
                continue
            # Never let the random generator (re)create the PILOT corridor pair;
            # Almora<->Dwarahat is owned by real data (Phase 1).
            if {origin, destination} == {pilot.PILOT_ORIGIN, pilot.PILOT_DESTINATION}:
                continue
            existing.add(pair)
            break

        distance = random.uniform(15, 120)
        if distance < 25:
            terrain = random.choice(["valley", "mountain"])
        elif distance < 60:
            terrain = random.choice(["mountain", "steep_mountain"])
        else:
            terrain = random.choice(["mountain", "steep_mountain", "high_altitude"])

        base_hazard = random.randint(*TERRAIN_TYPES[terrain])
        route = models.Route(
            origin=origin,
            destination=destination,
            distance_km=round(distance, 2),
            terrain_type=terrain,
            elevation_m=random.uniform(500, 3000) if terrain != "valley" else random.uniform(300, 800),
            slope_degree=random.uniform(5, 30) if terrain in ["steep_mountain", "high_altitude"] else random.uniform(0, 10),
            base_hazard_score=base_hazard
        )
        db.add(route)
        db.commit()
        db.refresh(route)
        routes.append(route)
        print(f"Created route: {origin} -> {destination} ({terrain}, base hazard {base_hazard})")
    return routes

# Routes used in the PahadLink demo walkthrough (README + product vision doc).
# These must survive regeneration even though route generation elsewhere is random.
STORY_ROUTES = [
    ("Almora", "Dwarahat", 32.0, "mountain", 35),
    ("Dwarahat", "Ranikhet", 25.5, "mountain", 40),
]

def ensure_story_routes(db):
    """
    Guarantee the routes used in the demo walkthrough exist after any regeneration,
    regardless of what the random generator happened to produce this run.
    Returns the list of story Route objects (existing or newly created).
    """
    ensured = []
    for origin, destination, distance, terrain, hazard in STORY_ROUTES:
        route = db.query(models.Route).filter_by(
            origin=origin, destination=destination
        ).filter(models.Route.dataset.is_distinct_from("pilot")).first()
        if route is None:
            route = models.Route(
                origin=origin,
                destination=destination,
                distance_km=distance,
                terrain_type=terrain,
                elevation_m=random.uniform(500, 3000) if terrain != "valley" else random.uniform(300, 800),
                slope_degree=random.uniform(5, 30) if terrain in ["steep_mountain", "high_altitude"] else random.uniform(0, 10),
                base_hazard_score=hazard,
            )
            db.add(route)
            db.commit()
            db.refresh(route)
            print(f"Ensured story route: {origin} -> {destination}")
        ensured.append(route)
    return ensured


def generate_weather_for_route(db, route, days=14):
    start = datetime.now() - timedelta(days=days)
    current = start
    while current < datetime.now():
        month = current.month
        if route.terrain_type == "high_altitude":
            temp = random.uniform(0, 15)
            snow_prob = 0.3 if month in [11, 12, 1, 2] else 0.05
        elif route.terrain_type == "steep_mountain":
            temp = random.uniform(5, 20)
            snow_prob = 0.15 if month in [11, 12, 1, 2] else 0.02
        elif route.terrain_type == "mountain":
            temp = random.uniform(10, 25)
            snow_prob = 0.05 if month in [11, 12, 1, 2] else 0.0
        else:
            temp = random.uniform(15, 30)
            snow_prob = 0.0

        if month in [7, 8, 9]:
            rainfall = random.uniform(0, 30)
        elif month in [6, 10]:
            rainfall = random.uniform(0, 20)
        else:
            rainfall = random.uniform(0, 5)

        visibility = max(0.2, 10 - rainfall * 0.2 - random.uniform(0, 2))
        wind = random.uniform(0, 45)
        snow = random.random() < snow_prob

        weather = models.WeatherObservation(
            route_id=route.id,
            timestamp=current,
            rainfall_mm=round(rainfall, 2),
            visibility_km=round(visibility, 2),   # renamed
            temperature_c=round(temp, 2),
            wind_speed_kmh=round(wind, 2),
            snow_flag=snow,
            confidence=round(random.uniform(0.6, 1.0), 2),
            source="simulated"
        )
        db.add(weather)
        current += timedelta(hours=3)

def generate_incidents_for_route(db, route, days=14):
    num_incidents = random.randint(0, 5)
    start = datetime.now() - timedelta(days=days)
    for _ in range(num_incidents):
        incident_time = start + timedelta(days=random.randint(0, days), hours=random.randint(0, 23))
        if route.terrain_type in ["steep_mountain", "high_altitude"]:
            itype = random.choice(["landslide", "rockfall", "flood", "accident", "snow_block"])
        else:
            itype = random.choice(["landslide", "rockfall", "flood", "accident"])
        severity = random.randint(1, 5)
        incident = models.Incident(
            route_id=route.id,
            timestamp=incident_time,
            incident_type=itype,
            severity=severity,
            description="Auto-generated incident",
            confidence=round(random.uniform(0.5, 1.0), 2),
            source="simulated"
        )
        db.add(incident)

def generate_vehicle_availability_for_route(db, route, days=7):
    for day in range(days):
        for hour in range(24):
            if (7 <= hour <= 10) or (17 <= hour <= 20):
                available = random.randint(5, 15)
                demand = random.randint(4, 8)
            else:
                available = random.randint(0, 5)
                demand = random.randint(1, 5)
            va = models.VehicleAvailability(
                route_id=route.id,
                day_of_week=(datetime.now() + timedelta(days=day)).weekday(),
                hour=hour,
                available_vehicles=available,
                demand_level=demand,
                confidence=round(random.uniform(0.7, 0.95), 2),
                source="simulated"
            )
            db.add(va)

def main():
    require_local_database()
    db = SessionLocal()

    # --- PILOT-CORRIDOR PROTECTION (Phase 1) -------------------------------
    # Almora<->Dwarahat is owned by REAL data. Never delete it or regenerate
    # synthetic rows on top of it. We keep its Route rows (so the ids that the
    # real segments/timetable reference stay valid) plus all real child rows,
    # and we skip it during generation below.
    pilot_routes = db.query(models.Route).filter(
        ((models.Route.origin == pilot.PILOT_ORIGIN) &
         (models.Route.destination == pilot.PILOT_DESTINATION)) |
        ((models.Route.origin == pilot.PILOT_DESTINATION) &
         (models.Route.destination == pilot.PILOT_ORIGIN))
    ).all()
    pilot_ids = [r.id for r in pilot_routes]
    pilot_id_set = set(pilot_ids)
    print(f"Protecting pilot corridor route ids from regeneration: {pilot_ids}")

    print("Deleting old synthetic data (pilot corridor is preserved)...")
    for model in (models.VehicleAvailability, models.Incident, models.WeatherObservation):
        # Never touch imported/collected rows: only the generators' own output is replaced.
        q = db.query(model).filter(model.dataset.is_distinct_from("pilot"))
        if pilot_ids:
            q = q.filter(~model.route_id.in_(pilot_ids))
        q.delete(synchronize_session=False)
    rq = db.query(models.Route).filter(models.Route.dataset.is_distinct_from("pilot"))
    if pilot_ids:
        rq = rq.filter(~models.Route.id.in_(pilot_ids))
    rq.delete(synchronize_session=False)
    db.commit()

    print("Generating routes...")
    routes = generate_routes(db, 60)

    print("Ensuring demo/story routes exist...")
    story_routes = ensure_story_routes(db)
    existing_ids = {r.id for r in routes}
    for r in story_routes:
        if r.id not in existing_ids:
            routes.append(r)

    print("Generating weather, incidents, and vehicle availability (pilot corridor skipped)...")
    for idx, route in enumerate(routes):
        if route.id in pilot_id_set:
            print(f"  Skipping pilot route id {route.id} ({route.origin}->{route.destination}); real data owns it.")
            continue
        generate_weather_for_route(db, route, days=14)
        generate_incidents_for_route(db, route, days=14)
        generate_vehicle_availability_for_route(db, route, days=7)
        if (idx + 1) % 10 == 0:
            db.commit()
            print(f"  Progress: {idx+1}/{len(routes)} routes processed")

    db.commit()
    classify_legacy(engine)   # label everything above as synthetic demo data
    print(f"Total routes: {db.query(models.Route).count()}")
    print(f"Total weather obs: {db.query(models.WeatherObservation).count()}")
    print(f"Total incidents: {db.query(models.Incident).count()}")
    print(f"Total vehicle avail rows: {db.query(models.VehicleAvailability).count()}")
    db.close()
    print("Large data generation complete.")

if __name__ == "__main__":
    main()