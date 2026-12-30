import random
from datetime import datetime, timedelta, time
from backend.database import SessionLocal, engine, require_local_database
from backend.migrate_real_data import classify_legacy
from backend import models

# Reuse coordinates for key towns (subset)
TOWN_COORDS = {
    "Almora": (29.5975, 79.6591),
    "Dwarahat": (29.7787, 79.4286),
    "Kosi": (29.6682, 79.5897),
    "Majkhali": (29.6100, 79.6730),
}

def clear_transit_data(db):
    for table in [models.TransitObservation, models.TransitPrediction, models.TransitTrip,
                  models.TransitSchedule, models.TransitVehicle, models.TransitStop,
                  models.TransitRoute, models.TransitOperator]:
        # Only this seeder's own output: imported timetables and field observations survive.
        db.query(table).filter(table.dataset.is_distinct_from("pilot")).delete()
    db.commit()

def seed_operators(db):
    ops = [
        models.TransitOperator(
            name="Uttarakhand State Transport",
            operator_type="government_bus",
            contact_info="+91-1234567890",
            reliability_score=0.85,
            is_verified=True,
        ),
        models.TransitOperator(
            name="Almora Shared Taxi Union",
            operator_type="shared_taxi",
            contact_info="+91-9876543210",
            reliability_score=0.72,
            is_verified=True,
        ),
        models.TransitOperator(
            name="Local Taxi Operators",
            operator_type="local_taxi",
            contact_info=None,
            reliability_score=0.65,
            is_verified=False,
        ),
    ]
    db.add_all(ops)
    db.commit()
    for op in ops:
        db.refresh(op)
    return ops

def seed_routes(db, operators):
    # Bus route (scheduled)
    bus_route = models.TransitRoute(
        operator_id=operators[0].id,
        name="Almora-Dwarahat Bus 402",
        origin="Almora",
        destination="Dwarahat",
        route_type="scheduled",
        distance_km=32.0,
        terrain_type="mountain",
        base_hazard_score=35,
    )
    # Shared taxi route (semi-scheduled)
    taxi_route = models.TransitRoute(
        operator_id=operators[1].id,
        name="Almora-Dwarahat Shared Taxi",
        origin="Almora",
        destination="Dwarahat",
        route_type="semi_scheduled",
        distance_km=32.0,
        terrain_type="mountain",
        base_hazard_score=35,
    )
    db.add_all([bus_route, taxi_route])
    db.commit()
    db.refresh(bus_route)
    db.refresh(taxi_route)
    return bus_route, taxi_route

def seed_stops(db, route):
    stops_data = [
        ("Almora Bus Stand", TOWN_COORDS["Almora"][0], TOWN_COORDS["Almora"][1], 0, True),
        ("Kosi", TOWN_COORDS["Kosi"][0], TOWN_COORDS["Kosi"][1], 1, False),
        ("Majkhali", TOWN_COORDS["Majkhali"][0], TOWN_COORDS["Majkhali"][1], 2, False),
        ("Dwarahat", TOWN_COORDS["Dwarahat"][0], TOWN_COORDS["Dwarahat"][1], 3, True),
    ]
    stops = []
    for name, lat, lon, seq, major in stops_data:
        stop = models.TransitStop(
            route_id=route.id,
            stop_name=name,
            latitude=lat,
            longitude=lon,
            sequence=seq,
            is_major=major,
        )
        db.add(stop)
        stops.append(stop)
    db.commit()
    return stops

def seed_vehicles(db, operators):
    vehicles = [
        models.TransitVehicle(
            operator_id=operators[0].id,
            vehicle_number="UK-07-AB-1234",
            vehicle_type="bus",
            capacity=40,
            gps_enabled=True,
        ),
        models.TransitVehicle(
            operator_id=operators[0].id,
            vehicle_number="UK-07-AB-5678",
            vehicle_type="bus",
            capacity=40,
            gps_enabled=False,
        ),
        models.TransitVehicle(
            operator_id=operators[1].id,
            vehicle_number="UK-07-TAXI-01",
            vehicle_type="shared_taxi",
            capacity=8,
            gps_enabled=False,
        ),
    ]
    db.add_all(vehicles)
    db.commit()
    for v in vehicles:
        db.refresh(v)
    return vehicles

def seed_schedules(db, bus_route, taxi_route, vehicles):
    today = datetime.now().date()
    # Bus schedules: 4 departures per day
    bus_times = [time(7,0), time(8,0), time(11,30), time(15,0)]
    schedules = []
    for idx, t in enumerate(bus_times):
        departure_datetime = datetime.combine(today, t)
        sched = models.TransitSchedule(
            route_id=bus_route.id,
            vehicle_id=vehicles[0].id if idx % 2 == 0 else vehicles[1].id,
            # BUGFIX: this used to be `today.weekday()`, which stamped whichever day
            # the seeder happened to run on — the shipped rows all say day_of_week=1
            # (Tuesday), so a day-aware lookup finds no service on any other day.
            # These are meant to be a recurring daily timetable; NULL means "runs daily".
            day_of_week=None,
            scheduled_departure_time=departure_datetime,
            frequency_minutes=None,
            status="active",
        )
        db.add(sched)
        schedules.append(sched)

    # Shared taxi schedule: semi-scheduled, every ~30 min between 7am and 6pm
    current_time = datetime.combine(today, time(7, 0))
    end_time = datetime.combine(today, time(18, 0))
    while current_time < end_time:
        sched = models.TransitSchedule(
            route_id=taxi_route.id,
            vehicle_id=vehicles[2].id,
            # BUGFIX: this used to be `today.weekday()`, which stamped whichever day
            # the seeder happened to run on — the shipped rows all say day_of_week=1
            # (Tuesday), so a day-aware lookup finds no service on any other day.
            # These are meant to be a recurring daily timetable; NULL means "runs daily".
            day_of_week=None,
            scheduled_departure_time=current_time,
            frequency_minutes=30,
            status="active",
        )
        db.add(sched)
        schedules.append(sched)
        current_time = current_time + timedelta(minutes=30)

    db.commit()
    return schedules

def seed_trips_and_observations(db, schedules, bus_route, taxi_route):
    today = datetime.now().date()
    # Generate trips for the past 7 days for historical data
    for day_offset in range(7, 0, -1):
        day = today - timedelta(days=day_offset)
        for sched in schedules:
            if sched.route_id == bus_route.id:
                # Create a completed trip with simulated delays
                scheduled_dep = datetime.combine(day, sched.scheduled_departure_time.time())
                scheduled_arr = scheduled_dep + timedelta(minutes=60)  # approx travel time
                delay = random.randint(5, 25)
                actual_dep = scheduled_dep + timedelta(minutes=delay)
                actual_arr = scheduled_arr + timedelta(minutes=delay + random.randint(-5, 5))
                trip = models.TransitTrip(
                    schedule_id=sched.id,
                    vehicle_id=sched.vehicle_id,
                    scheduled_departure_datetime=scheduled_dep,
                    actual_departure_datetime=actual_dep,
                    scheduled_arrival_datetime=scheduled_arr,
                    actual_arrival_datetime=actual_arr,
                    status="completed",
                )
                db.add(trip)
                db.flush()
                # Create a couple of observations for this trip
                obs1 = models.TransitObservation(
                    trip_id=trip.id,
                    route_id=bus_route.id,
                    stop_id=None,
                    observed_time=actual_dep,
                    source="driver",
                    observation_type="departure",
                    latitude=TOWN_COORDS["Almora"][0],
                    longitude=TOWN_COORDS["Almora"][1],
                    note="Bus departed Almora",
                    confidence=0.95,
                )
                obs2 = models.TransitObservation(
                    trip_id=trip.id,
                    route_id=bus_route.id,
                    stop_id=None,
                    observed_time=actual_arr,
                    source="driver",
                    observation_type="arrival",
                    latitude=TOWN_COORDS["Dwarahat"][0],
                    longitude=TOWN_COORDS["Dwarahat"][1],
                    note="Bus arrived Dwarahat",
                    confidence=0.95,
                )
                db.add_all([obs1, obs2])

        # For shared taxi, generate a few observations (not tied to specific schedule)
        # Instead, we can simulate historical availability observations later.
        # For now, we'll skip taxi trips and just create schedules; predictions will be handled later.

    db.commit()

def main():
    require_local_database()
    db = SessionLocal()
    clear_transit_data(db)
    operators = seed_operators(db)
    bus_route, taxi_route = seed_routes(db, operators)
    seed_stops(db, bus_route)
    seed_stops(db, taxi_route)  # same stops for taxi route
    vehicles = seed_vehicles(db, operators)
    schedules = seed_schedules(db, bus_route, taxi_route, vehicles)
    seed_trips_and_observations(db, schedules, bus_route, taxi_route)
    classify_legacy(engine)   # label everything above as synthetic demo data
    print("Transit data seeding complete.")
    print(f"Operators: {db.query(models.TransitOperator).count()}")
    print(f"Routes: {db.query(models.TransitRoute).count()}")
    print(f"Stops: {db.query(models.TransitStop).count()}")
    print(f"Vehicles: {db.query(models.TransitVehicle).count()}")
    print(f"Schedules: {db.query(models.TransitSchedule).count()}")
    print(f"Trips: {db.query(models.TransitTrip).count()}")
    print(f"Observations: {db.query(models.TransitObservation).count()}")
    db.close()

if __name__ == "__main__":
    main()