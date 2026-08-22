#!/usr/bin/env python3
"""
Open-Meteo weather poller for the PahadLink PILOT CORRIDOR (Almora -> Dwarahat).

Open-Meteo is free and needs no API key. This writes WeatherObservation rows with
source='open_meteo' for the primary corridor route, so the Hazard Agent can score
the corridor from REAL weather instead of the random generator.

Modes
-----
  (default)            append ONE current observation (run every few hours via cron)
  --backfill N         load the last N days of REAL hourly history (every 3rd hour)
  --elevation          overwrite each segment's elevation_m with the real Open-Meteo
                       elevation-API value and recompute slope_degree from it
  --dry-run            fetch + print, do not write to the DB

Examples
--------
  python scripts/poll_open_meteo.py --backfill 14      # ~2 weeks real history, once
  python scripts/poll_open_meteo.py                    # current obs; cron: 0 */3 * * *
  python scripts/poll_open_meteo.py --elevation        # refine segment elevations/slopes

Cron (every 3 hours), from the repo root with your venv:
  0 */3 * * *  cd /path/to/PL-V1 && ./venv/bin/python scripts/poll_open_meteo.py >> logs/poller.log 2>&1
"""
import argparse
import math
import os
import sys
from datetime import datetime

import requests

# Make "backend" importable when run as a plain script.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.database import SessionLocal          # noqa: E402
from backend import models                          # noqa: E402
from backend import pilot_corridor as pilot         # noqa: E402

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ELEVATION_URL = "https://api.open-meteo.com/v1/elevation"
SNOW_CODES = {71, 73, 75, 77, 85, 86}   # WMO weather codes for snow
HOURLY_VARS = "temperature_2m,precipitation,rain,snowfall,wind_speed_10m,visibility,weather_code"
CURRENT_VARS = "temperature_2m,precipitation,rain,snowfall,wind_speed_10m,weather_code"


def _primary_route(db):
    routes = db.query(models.Route).filter_by(
        origin=pilot.PILOT_ORIGIN, destination=pilot.PILOT_DESTINATION
    ).all()
    if not routes:
        raise SystemExit(f"No {pilot.PILOT_ORIGIN}->{pilot.PILOT_DESTINATION} route; seed the DB first.")
    return (next((r for r in routes if (r.terrain_type or "") == "mountain"), None)
            or min(routes, key=lambda r: r.id))


def _obs_from_fields(route_id, ts, temp, precip, snowfall_cm, wind, vis_m, code):
    """Build a WeatherObservation from Open-Meteo fields (units: mm, cm, km/h, m)."""
    snow = bool((snowfall_cm or 0) > 0 or (code in SNOW_CODES))
    vis_km = round(vis_m / 1000.0, 2) if vis_m is not None else None
    return models.WeatherObservation(
        route_id=route_id,
        timestamp=ts,
        rainfall_mm=round(float(precip or 0.0), 2),
        visibility_km=vis_km if vis_km is not None else 10.0,
        temperature_c=round(float(temp), 2) if temp is not None else None,
        wind_speed_kmh=round(float(wind or 0.0), 2),
        snow_flag=snow,
        confidence=0.95,                      # a real measured/forecast observation
        source=pilot.SOURCE_OPEN_METEO,
    )


def fetch_current(lat, lon):
    params = {"latitude": lat, "longitude": lon, "current": CURRENT_VARS,
              "hourly": "visibility", "timezone": "auto", "forecast_days": 1}
    r = requests.get(FORECAST_URL, params=params, timeout=30)
    r.raise_for_status()
    return r.json()


def fetch_history(lat, lon, past_days):
    params = {"latitude": lat, "longitude": lon, "hourly": HOURLY_VARS,
              "timezone": "auto", "past_days": int(past_days), "forecast_days": 1}
    r = requests.get(FORECAST_URL, params=params, timeout=60)
    r.raise_for_status()
    return r.json()


def fetch_elevation(lats, lons):
    params = {"latitude": ",".join(f"{v:.5f}" for v in lats),
              "longitude": ",".join(f"{v:.5f}" for v in lons)}
    r = requests.get(ELEVATION_URL, params=params, timeout=30)
    r.raise_for_status()
    return r.json().get("elevation", [])


def do_current(db, route, lat, lon, dry_run):
    data = fetch_current(lat, lon)
    cur = data.get("current", {})
    ts = datetime.fromisoformat(cur["time"]) if cur.get("time") else datetime.now()
    # match the current hour's visibility from the hourly block
    vis_m = None
    hourly = data.get("hourly", {})
    if hourly.get("time") and hourly.get("visibility"):
        key = cur.get("time")
        if key in hourly["time"]:
            vis_m = hourly["visibility"][hourly["time"].index(key)]
    obs = _obs_from_fields(route.id, ts, cur.get("temperature_2m"), cur.get("precipitation"),
                           cur.get("snowfall"), cur.get("wind_speed_10m"), vis_m, cur.get("weather_code"))
    print(f"current @ {ts:%Y-%m-%d %H:%M}: {obs.temperature_c}C, rain {obs.rainfall_mm}mm, "
          f"vis {obs.visibility_km}km, wind {obs.wind_speed_kmh}km/h, snow={obs.snow_flag}")
    if not dry_run:
        db.add(obs); db.commit()
        print("  -> wrote 1 open_meteo observation.")
    return 1


def do_backfill(db, route, lat, lon, past_days, dry_run, step_hours=3):
    data = fetch_history(lat, lon, past_days)
    h = data["hourly"]
    times = h["time"]
    n = 0
    for idx in range(0, len(times), step_hours):
        ts = datetime.fromisoformat(times[idx])
        if ts > datetime.now():
            continue
        obs = _obs_from_fields(
            route.id, ts,
            h["temperature_2m"][idx], h["precipitation"][idx], h["snowfall"][idx],
            h["wind_speed_10m"][idx], h["visibility"][idx], h["weather_code"][idx],
        )
        if not dry_run:
            db.add(obs)
        n += 1
    if not dry_run:
        db.commit()
    print(f"backfill: {'(dry-run) ' if dry_run else ''}{n} open_meteo observations "
          f"over ~{past_days} days (every {step_hours}h).")
    return n


def do_elevation(db, dry_run):
    """Refine segment elevation_m (real DEM) and recompute slope_degree from it."""
    route = _primary_route(db)
    segs = db.query(models.RouteSegment).filter_by(route_id=route.id).order_by(
        models.RouteSegment.segment_index).all()
    if not segs:
        print("No corridor segments to enrich; run define_real_segments first.")
        return 0
    mids_lat = [(s.start_lat + s.end_lat) / 2 for s in segs]
    mids_lon = [(s.start_lon + s.end_lon) / 2 for s in segs]
    start_elev = fetch_elevation([s.start_lat for s in segs], [s.start_lon for s in segs])
    end_elev = fetch_elevation([s.end_lat for s in segs], [s.end_lon for s in segs])
    mid_elev = fetch_elevation(mids_lat, mids_lon)
    for i, s in enumerate(segs):
        s.elevation_m = round(float(mid_elev[i]), 1)
        rise = abs(float(end_elev[i]) - float(start_elev[i]))
        run_m = max(s.distance_km * 1000.0, 1.0)
        s.slope_degree = round(math.degrees(math.atan(rise / run_m)), 2)
        s.source = pilot.SOURCE_REAL   # still real, now DEM-backed
        print(f"  seg[{s.segment_index}] {s.terrain_type:<14} elev~{s.elevation_m}m "
              f"slope~{s.slope_degree}deg (from real elevation API)")
    if not dry_run:
        db.commit()
        print("  -> updated segment elevations/slopes from Open-Meteo elevation API.")
    return len(segs)


def main():
    ap = argparse.ArgumentParser(description="Open-Meteo poller for the Almora->Dwarahat corridor.")
    ap.add_argument("--backfill", type=int, metavar="DAYS", help="load last DAYS of real hourly history")
    ap.add_argument("--elevation", action="store_true", help="refine segment elevations/slopes from the elevation API")
    ap.add_argument("--dry-run", action="store_true", help="fetch and print, do not write")
    args = ap.parse_args()

    db = SessionLocal()
    try:
        if args.elevation:
            do_elevation(db, args.dry_run)
            return
        route = _primary_route(db)
        lat, lon = pilot.WEATHER_LAT, pilot.WEATHER_LON
        print(f"Corridor route id {route.id}; weather point ({lat}, {lon}) [Kosi, mid-corridor].")
        if args.backfill:
            do_backfill(db, route, lat, lon, args.backfill, args.dry_run)
        else:
            do_current(db, route, lat, lon, args.dry_run)
    finally:
        db.close()


if __name__ == "__main__":
    main()
