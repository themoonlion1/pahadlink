"""
Open-Meteo weather for every ~10 km grid cell an imported corridor passes through.

All of it is numerical-model output, so nothing here is ever labelled "measured":
    hours already past  -> estimated   (recent model analysis, or ERA5-based archive)
    hours still to come -> forecast
Re-importing overwrites the same hour, so a forecast row becomes an estimate once its hour
has passed, and repeated runs never add duplicates.
"""
from datetime import datetime, timedelta

from sqlalchemy import func

from backend import models
from backend.ingestion.common import SourceError, Upserter, http, import_run
from backend.provenance import ESTIMATED, FORECAST, OPEN_DATA, PILOT, now_ist

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
SNOW_CODES = {71, 73, 75, 77, 85, 86}
HOURLY = ["temperature_2m", "precipitation", "snowfall", "wind_speed_10m", "weather_code"]
BATCH = 40


def cells(db):
    """[(grid_key, lat, lon, mean road elevation)]. Road elevation matters: a valley road and
    the ridge above it share a cell but not a temperature."""
    rows = db.query(models.RouteSegment.weather_key, func.avg(models.RouteSegment.elevation_m)).filter(
        models.RouteSegment.dataset == PILOT, models.RouteSegment.weather_key.isnot(None)
    ).group_by(models.RouteSegment.weather_key).all()
    return [(key, *map(float, key.split(",")), round(elev)) for key, elev in rows]


def _store(put, run, block, key, source, ref, now):
    hourly = block["hourly"]
    for i, stamp in enumerate(hourly["time"]):
        run.fetched += 1
        temp, rain, wind = (hourly[v][i] for v in ("temperature_2m", "precipitation", "wind_speed_10m"))
        if temp is None and rain is None:      # the model has not produced this hour
            run.rejected += 1
            continue
        when = datetime.fromisoformat(stamp)
        snow, code = hourly["snowfall"][i], hourly["weather_code"][i]
        visibility = (hourly.get("visibility") or [None] * (i + 1))[i]
        put(models.WeatherObservation, source, f"{key}|{stamp}", grid_key=key, timestamp=when,
            observed_at=when, rainfall_mm=rain, temperature_c=temp, wind_speed_kmh=wind,
            visibility_km=None if visibility is None else round(visibility / 1000, 2),
            snow_flag=None if snow is None and code is None else bool((snow or 0) > 0 or code in SNOW_CODES),
            data_class=FORECAST if when > now else ESTIMATED,
            verification_status=OPEN_DATA, source_ref=ref)


def _fetch(url, batch, variables, **params):
    data = http("GET", url, params={
        "latitude": ",".join(str(c[1]) for c in batch),
        "longitude": ",".join(str(c[2]) for c in batch),
        "elevation": ",".join(str(c[3]) for c in batch),
        "hourly": ",".join(variables), "timezone": "Asia/Kolkata", **params}).json()
    blocks = data if isinstance(data, list) else [data]
    if len(blocks) != len(batch):
        raise SourceError(f"Open-Meteo returned {len(blocks)} locations for {len(batch)} requested")
    return blocks


def _run(db, pipeline, source, url, variables, since, **params):
    with import_run(db, pipeline, source, url) as run:
        W = models.WeatherObservation
        todo, now = cells(db), now_ist()
        put = Upserter(db, run, only={W: W.timestamp >= datetime.combine(since, datetime.min.time())})
        if not todo:
            raise SourceError("No imported corridors yet. Run the roads pipeline first.")
        for i in range(0, len(todo), BATCH):
            batch = todo[i:i + BATCH]
            for cell, block in zip(batch, _fetch(url, batch, variables, **params)):
                _store(put, run, block, cell[0], source, url, now)
        run.message = f"{len(todo)} grid cells"
    return run


def import_weather(db, past_days=3, forecast_days=3):
    return _run(db, "weather", "open_meteo", FORECAST_URL, HOURLY + ["visibility"],
                since=now_ist().date() - timedelta(days=past_days + 1), past_days=past_days, forecast_days=forecast_days)


def import_weather_history(db, days=30):
    """ERA5-based history. The archive lags real time by several days, hence the end date."""
    end = now_ist().date() - timedelta(days=6)
    start = end - timedelta(days=days - 1)
    return _run(db, "weather_history", "open_meteo_archive", ARCHIVE_URL, HOURLY,
                since=start, start_date=str(start), end_date=str(end))
