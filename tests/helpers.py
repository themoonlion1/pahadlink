"""Builders for the real-data tests. All values are obviously artificial test inputs."""
import json
from datetime import timedelta

from backend import models
from backend.provenance import ESTIMATED, FORECAST, PILOT, now_ist


def square(lat, lon, half=1.0):
    return json.dumps([[[lat - half, lon - half], [lat - half, lon + half],
                        [lat + half, lon + half], [lat + half, lon - half], [lat - half, lon - half]]])


def add_corridor(db, origin="Almora", destination="Dwarahat", slope=10, road_refs=("NH109", "SH 58")):
    """A two-segment imported road, plus its towns and district."""
    if not db.query(models.District).first():
        db.add(models.District(name="Almora", lgd_code="45", geometry=square(29.7, 79.55),
                               source="osm", external_id="relation/1", dataset=PILOT))
    route = models.Route(origin=origin, destination=destination, distance_km=10, terrain_type="mountain",
                         base_hazard_score=slope, corridor_key="almora-dwarahat", variant="fastest",
                         districts="Almora", dataset=PILOT, data_class=ESTIMATED, source="osrm",
                         external_id=f"{origin}>{destination}")
    db.add(route)
    db.flush()
    for i, ref in enumerate(road_refs):
        line = [[29.60 + 0.05 * (i + t / 10), 79.60] for t in range(11)]
        db.add(models.RouteSegment(
            route_id=route.id, segment_index=i, start_km=5.0 * i, distance_km=5.0, district="Almora",
            road_ref=ref, slope_degree=slope, elevation_m=1500, base_hazard_score=slope,
            terrain_type="mountain", geometry=json.dumps(line), weather_key="29.6,79.6",
            start_lat=line[0][0], start_lon=79.6, end_lat=line[-1][0], end_lon=79.6,
            dataset=PILOT, data_class=ESTIMATED, source="osrm", external_id=f"{origin}>{destination}|{i}"))
    for name, lat in ((origin, 29.60), (destination, 29.70)):
        if not db.query(models.Place).filter_by(name=name).first():
            db.add(models.Place(name=name, place_type="town", latitude=lat, longitude=79.6, district="Almora",
                                dataset=PILOT, source="osm", external_id=f"node/{name}"))
    db.commit()
    return route


def add_weather(db, rain=0.0, fetched_hours_ago=0.0, hours=range(-24, 13), visibility=10.0, **over):
    now = now_ist().replace(minute=0, second=0, microsecond=0)
    for h in hours:
        when = now + timedelta(hours=h)
        db.add(models.WeatherObservation(**{**dict(
            grid_key="29.6,79.6", timestamp=when, rainfall_mm=rain, temperature_c=10.0, wind_speed_kmh=5.0,
            visibility_km=visibility, snow_flag=False, dataset=PILOT, source="open_meteo",
            data_class=FORECAST if h > 0 else ESTIMATED, external_id=f"29.6,79.6|{when:%Y-%m-%dT%H:%M}",
            last_seen_at=now_ist() - timedelta(hours=fetched_hours_ago)), **over}))
    db.commit()


def add_run(db, pipeline, hours_ago=0.0, status="success"):
    when = now_ist() - timedelta(hours=hours_ago)
    run = models.ImportRun(pipeline=pipeline, source="test", started_at=when, finished_at=when, status=status)
    db.add(run)
    db.commit()
    return run
