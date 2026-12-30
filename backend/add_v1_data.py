import random
import math
from backend.database import SessionLocal, engine, require_local_database
from backend.migrate_real_data import classify_legacy
from backend import models
from backend import pilot_corridor as pilot

# Approximate coordinates for some towns (same as map_service)
TOWN_COORDS = {
    "Almora": (29.5975, 79.6591),
    "Dwarahat": (29.7787, 79.4286),
    "Ranikhet": (29.6408, 79.4324),
    "Nainital": (29.3919, 79.4542),
    "Haldwani": (29.2183, 79.5130),
    "Bageshwar": (29.8377, 79.7706),
    "Pithoragarh": (29.5829, 80.2091),
    "Champawat": (29.3333, 80.1000),
    "Lohaghat": (29.4018, 80.0900),
    "Kausani": (29.8437, 79.6033),
    "Mukteshwar": (29.4725, 79.6483),
    "Bhimtal": (29.3472, 79.5636),
    "Ramgarh": (29.4500, 79.5500),
    "Jageshwar": (29.6510, 79.8540),
    "Sitlakhet": (29.6167, 79.6667),
    "Didihat": (29.8000, 80.2500),
    "Munsiyari": (30.0667, 80.2333),
    "Berinag": (29.8000, 80.0500),
    "Gangolihat": (29.6667, 80.0333),
    "Patal Bhuvaneshwar": (29.5833, 80.2000),
    "Karnaprayag": (30.2667, 79.2167),
    "Rudraprayag": (30.2833, 78.9833),
    "Ukhimath": (30.5167, 79.0833),
    "Chopta": (30.4833, 79.2000),
    "Gopeshwar": (30.4000, 79.3167),
    "Joshimath": (30.5667, 79.5667),
    "Badrinath": (30.7333, 79.4833),
    "Mana": (30.7667, 79.5000),
    "Auli": (30.5333, 79.5667),
    "Dehradun": (30.3165, 78.0322),
    "Rishikesh": (30.0869, 78.2676),
    "Haridwar": (29.9457, 78.1642),
    "Mussoorie": (30.4598, 78.0664),
    "Dhanaulti": (30.4500, 78.2500),
    "Chakrata": (30.7000, 77.8500),
    "Tehri": (30.3833, 78.4833),
    "Narendranagar": (30.1667, 78.3000),
    "Pauri": (30.1500, 78.7833),
    "Srinagar": (30.2167, 78.7833),
    "Devprayag": (30.1500, 78.6000),
}

SERVICE_TYPES = [
    "mechanic", "fuel", "puncture", "medical", "police",
    "food", "accommodation", "towing", "electric_charge", "general"
]

def generate_segments(db):
    routes = db.query(models.Route).filter(
        models.Route.dataset.is_distinct_from("pilot")).all()
    # PILOT corridor segments are REAL (see backend/define_real_segments.py);
    # never let the random generator touch them.
    pilot_ids = {
        r.id for r in db.query(models.Route).filter(
            ((models.Route.origin == pilot.PILOT_ORIGIN) &
             (models.Route.destination == pilot.PILOT_DESTINATION)) |
            ((models.Route.origin == pilot.PILOT_DESTINATION) &
             (models.Route.destination == pilot.PILOT_ORIGIN))
        ).all()
    }
    print(f"Adding synthetic segments for non-pilot routes "
          f"(pilot ids {sorted(pilot_ids)} skipped)...")
    for route in routes:
        if route.id in pilot_ids:
            continue
        # Skip if already has segments
        existing = db.query(models.RouteSegment).filter_by(route_id=route.id).first()
        if existing:
            continue

        # Number of segments based on distance
        num_segments = max(2, min(5, int(route.distance_km // 15)))  # 15 km per segment approx
        # Randomly choose terrain for each segment
        terrain_options = ["valley", "mountain", "steep_mountain", "high_altitude"]
        segments = []
        cumulative_dist = 0
        for i in range(num_segments):
            segment_dist = route.distance_km / num_segments
            cumulative_dist += segment_dist
            terrain = random.choice(terrain_options)
            base_hazard = random.randint(10, 90)
            # Simulate coordinates by interpolating between origin and destination
            origin_coords = TOWN_COORDS.get(route.origin)
            dest_coords = TOWN_COORDS.get(route.destination)
            if origin_coords and dest_coords and num_segments > 1:
                frac_start = i / num_segments
                frac_end = (i + 1) / num_segments
                start_lat = origin_coords[0] + (dest_coords[0] - origin_coords[0]) * frac_start
                start_lon = origin_coords[1] + (dest_coords[1] - origin_coords[1]) * frac_start
                end_lat = origin_coords[0] + (dest_coords[0] - origin_coords[0]) * frac_end
                end_lon = origin_coords[1] + (dest_coords[1] - origin_coords[1]) * frac_end
            else:
                start_lat = start_lon = end_lat = end_lon = None

            segment = models.RouteSegment(
                route_id=route.id,
                segment_index=i,
                start_lat=start_lat,
                start_lon=start_lon,
                end_lat=end_lat,
                end_lon=end_lon,
                distance_km=round(segment_dist, 2),
                terrain_type=terrain,
                elevation_m=random.uniform(500, 3000) if terrain != "valley" else random.uniform(300, 800),
                slope_degree=random.uniform(5, 30) if terrain in ["steep_mountain", "high_altitude"] else random.uniform(0, 10),
                base_hazard_score=base_hazard,
                current_risk_score=None,
                risk_level=None,
                source=pilot.SOURCE_SYNTHETIC,
            )
            db.add(segment)
            segments.append(segment)

        db.commit()
    print("Segments added.")

def generate_service_providers(db, count=50):
    print(f"Adding {count} service providers...")
    existing_count = db.query(models.ServiceProvider).filter(
        models.ServiceProvider.dataset.is_distinct_from("pilot")).count()
    if existing_count > 0:
        print(f"Already have {existing_count} providers, skipping.")
        return

    # Use all towns as potential locations
    towns = list(TOWN_COORDS.keys())
    for i in range(count):
        town = random.choice(towns)
        lat, lon = TOWN_COORDS[town]
        # Add small random offset
        lat += random.uniform(-0.02, 0.02)
        lon += random.uniform(-0.02, 0.02)
        service_type = random.choice(SERVICE_TYPES)
        is_verified = random.random() < 0.3
        trust_score = random.uniform(0.3, 1.0)
        availability = random.choice(["24x7", "daytime", "evening"])
        response_radius = random.uniform(5, 20)
        name = f"{town} {service_type.capitalize()} {i+1}"
        provider = models.ServiceProvider(
            name=name,
            service_type=service_type,
            latitude=lat,
            longitude=lon,
            phone=f"9{random.randint(100000000,999999999)}",
            is_verified=is_verified,
            trust_score=trust_score,
            availability=availability,
            response_radius_km=response_radius,
            description=f"Simulated {service_type} provider near {town}",
        )
        db.add(provider)
    db.commit()
    print("Service providers added.")

# Towns used in the demo walkthrough (must match generate_large_data.STORY_ROUTES).
# Guarantee critical service types exist nearby so a live "Get Help" demo doesn't
# come up empty purely due to random seed luck.
STORY_TOWNS = ["Almora", "Dwarahat", "Ranikhet"]
CRITICAL_SERVICE_TYPES = ["mechanic", "fuel", "puncture", "medical", "towing"]

def ensure_story_providers(db):
    """
    Guarantee at least one provider of each critical service type exists close to
    each demo-corridor town, regardless of what the random generator produced.
    """
    added = 0
    for town in STORY_TOWNS:
        if town not in TOWN_COORDS:
            continue
        lat, lon = TOWN_COORDS[town]
        for service_type in CRITICAL_SERVICE_TYPES:
            nearby_exists = db.query(models.ServiceProvider).filter_by(
                service_type=service_type
            ).filter(models.ServiceProvider.dataset.is_distinct_from("pilot")).all()
            close_enough = any(
                _haversine(lat, lon, p.latitude, p.longitude) <= 15.0
                for p in nearby_exists
            )
            if close_enough:
                continue
            offset_lat = lat + random.uniform(-0.01, 0.01)
            offset_lon = lon + random.uniform(-0.01, 0.01)
            provider = models.ServiceProvider(
                name=f"{town} {service_type.capitalize()} (Guaranteed)",
                service_type=service_type,
                latitude=offset_lat,
                longitude=offset_lon,
                phone=f"9{random.randint(100000000,999999999)}",
                is_verified=True,
                trust_score=round(random.uniform(0.6, 0.95), 2),
                availability="24x7",
                response_radius_km=15.0,
                description=f"Simulated {service_type} provider near {town} (guaranteed for demo coverage)",
            )
            db.add(provider)
            added += 1
    db.commit()
    print(f"Ensured story providers: {added} added for demo coverage.")


def _haversine(lat1, lon1, lat2, lon2):
    R = 6371.0
    lat1_rad = math.radians(lat1)
    lat2_rad = math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat/2)**2 + math.cos(lat1_rad)*math.cos(lat2_rad)*math.sin(dlon/2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))


def ensure_story_alternative_route(db):
    """
    Guarantee at least one real alternative route exists for the demo corridor.
    Without this, CoordinatorAgent._find_alternative_route() can never find anything,
    because it only works when two Route rows share the same origin/destination pair —
    and as of this check, zero such duplicate pairs exist anywhere in the seeded data.
    """
    origin, destination = "Almora", "Dwarahat"
    existing = db.query(models.Route).filter_by(origin=origin, destination=destination).filter(
        models.Route.dataset.is_distinct_from("pilot")).all()
    if len(existing) >= 2:
        return
    primary = existing[0] if existing else None
    if primary is None:
        return
    alt = models.Route(
        origin=origin,
        destination=destination,
        distance_km=round(primary.distance_km * 1.15, 2),  # a longer, safer detour
        terrain_type="valley",
        base_hazard_score=random.randint(10, 20),
    )
    db.add(alt)
    db.commit()
    print(f"Ensured alternative route: {origin} -> {destination} via valley (base hazard {alt.base_hazard_score})")


def main():
    require_local_database()
    db = SessionLocal()
    generate_segments(db)
    generate_service_providers(db)
    ensure_story_providers(db)
    ensure_story_alternative_route(db)
    classify_legacy(engine)   # label everything above as synthetic demo data
    print("V1 data generation complete.")
    print(f"Route segments: {db.query(models.RouteSegment).count()}")
    print(f"Service providers: {db.query(models.ServiceProvider).count()}")
    db.close()

if __name__ == "__main__":
    main()