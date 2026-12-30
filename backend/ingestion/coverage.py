"""What has actually been imported, per corridor and per district. Computed, never asserted."""
from collections import Counter
from datetime import timedelta
from pathlib import Path

from sqlalchemy import func

from backend import models
from backend.ingestion.common import haversine_km, last_success
from backend.ingestion.corridors import CORRIDORS, DISTRICTS
from backend.ingestion.sources import SOURCES, awaiting_permission, connected
from backend.provenance import PILOT, age_hours, is_stale, now_ist, permitted

REPORT = Path(__file__).resolve().parents[2] / "docs" / "coverage_report.md"
MIN_TRIPS, MIN_WAITS = 30, 30        # rough floor for per-corridor transit estimates
STALE_KIND = {"weather": "weather", "warnings": "warnings", "closures": "closures",
              "providers": "providers", "roads": "roads"}


def _pilot(db, model):
    return db.query(model).filter(model.dataset == PILOT, permitted(model))


def _feed(db, pipeline):
    if not connected(pipeline):
        return "not connected"
    run = last_success(db, pipeline)
    if run is None:
        return "missing"
    return "stale" if is_stale(STALE_KIND[pipeline], run.finished_at) else "present"


def _transit(db, a, b):
    """Timetabled services, observed trips and taxi waits between two places, both directions."""
    pairs = [(a, b), (b, a)]
    R, S, T, X = models.TransitRoute, models.TransitSchedule, models.TransitTrip, models.TaxiObservation
    routes = [r.id for o, d in pairs for r in _pilot(db, R).filter(R.origin == o, R.destination == d)]
    schedules = _pilot(db, S).filter(S.route_id.in_(routes)).all()
    return (sum(s.status == "active" for s in schedules),
            _pilot(db, T).filter(T.schedule_id.in_([s.id for s in schedules])).count(),
            sum(_pilot(db, X).filter(X.origin == o, X.destination == d).count() for o, d in pairs))


def corridor_coverage(db):
    warnings, closures = _feed(db, "warnings"), _feed(db, "closures")
    providers, out = _pilot(db, models.ServiceProvider).all(), []
    slides = _pilot(db, models.LandslideEvent).count()
    for c in CORRIDORS:
        routes = _pilot(db, models.Route).filter(models.Route.corridor_key == c["key"]).order_by(
            models.Route.id).all()
        entry = {"key": c["key"], "name": f"{c['a']} – {c['b']}", "routes": [
            {"origin": r.origin, "destination": r.destination, "variant": r.variant,
             "distance_km": r.distance_km, "districts": r.districts} for r in routes]}
        segments = _pilot(db, models.RouteSegment).filter(
            models.RouteSegment.route_id.in_([r.id for r in routes])).all()
        keys = {s.weather_key for s in segments}
        now = now_ist()
        W = models.WeatherObservation
        fresh = {k for k, seen in db.query(W.grid_key, func.max(W.last_seen_at)).filter(
            W.source == "open_meteo", W.grid_key.in_(keys), W.timestamp >= now - timedelta(hours=1)
        ).group_by(W.grid_key) if not is_stale("weather", seen, now)}
        main = [s for s in segments if routes and s.route_id == routes[0].id]
        near = Counter(p.service_type for p in providers if any(
            abs(p.latitude - s.start_lat) < 0.1 and haversine_km(
                p.latitude, p.longitude, s.start_lat, s.start_lon) <= 5 for s in main))
        timetable, trips, waits = _transit(db, c["a"], c["b"])
        both_ways = {(c["a"], c["b"]), (c["b"], c["a"])} <= {(r.origin, r.destination) for r in routes}
        entry["checks"] = {
            "road geometry (both directions)": "present" if both_ways else "missing",
            "terrain": "present" if segments and all(s.slope_degree is not None for s in segments) else "missing",
            "weather": "missing" if not keys else "present" if fresh == keys else "stale",
            "official warnings feed": warnings, "PWD closures feed": closures,
            "assistance providers": "present" if near else "missing",
            "landslide history": "present" if slides else "missing",
            "bus timetable": "present" if timetable else "missing",
            "bus observations": "present" if trips >= MIN_TRIPS else f"{trips} of {MIN_TRIPS}" if trips else "missing",
            "shared-taxi observations": "present" if waits >= MIN_WAITS else f"{waits} of {MIN_WAITS}" if waits else "missing",
        }
        entry["providers_within_5km"] = dict(sorted(near.items()))
        ready = sum(v == "present" for v in entry["checks"].values())
        entry["complete"] = ready == len(entry["checks"])
        entry["summary"] = ("not started" if not routes else
                            f"{ready} of {len(entry['checks'])} datasets present")
        out.append(entry)
    return out


def district_coverage(db):
    out = []
    for name in DISTRICTS:
        P, C, W = models.ServiceProvider, models.RoadClosure, models.OfficialWarning
        kinds = Counter(p.service_type for p in _pilot(db, P).filter(P.district == name))
        segs = _pilot(db, models.RouteSegment).filter(models.RouteSegment.district == name).all()
        keys = {r.id: r.corridor_key for r in _pilot(db, models.Route)}
        closures = _pilot(db, C).filter(C.district == name)
        out.append({
            "district": name,
            "boundary": _pilot(db, models.District).filter(models.District.name == name).count() == 1,
            "corridors": sorted({keys[s.route_id] for s in segs}),
            "places": _pilot(db, models.Place).filter(models.Place.district == name).count(),
            "providers": dict(sorted(kinds.items())),
            "providers_with_phone": _pilot(db, P).filter(P.district == name, P.phone.isnot(None)).count(),
            "closure_records": closures.count(),
            "closures_not_fully_open": closures.filter(C.status.in_(("closed", "partial"))).count(),
            "active_warnings": _pilot(db, W).filter(
                W.districts.like(f"%,{name},%"), W.expires_at >= now_ist()).count(),
        })
    return out


def source_status(db):
    """
    Every known source with its terms and its last run. Public, so without ImportRun.message:
    rejected field rows are quoted there and can contain names and phone numbers.
    """
    out = []
    for key, info in SOURCES.items():
        runs = {}
        if key in awaiting_permission():     # an old import must not read as "checked"
            out.append({"key": key, **info, "last_runs": runs})
            continue
        for run in db.query(models.ImportRun).filter(models.ImportRun.source == key).order_by(
                models.ImportRun.started_at):
            runs[run.pipeline] = {
                "status": run.status, "finished_at": run.finished_at.isoformat(),
                "age_hours": age_hours(run.finished_at)}
        out.append({"key": key, **info, "last_runs": runs})
    return out


def status_text(db):
    lines = [f"{'pipeline':<26}{'last run (IST)':<19}{'result':<10}{'new':>7}{'updated':>9}{'rejected':>10}"]
    latest = {}
    for run in db.query(models.ImportRun).order_by(models.ImportRun.started_at):
        latest[run.pipeline] = run
    for name, r in sorted(latest.items()):
        lines.append(f"{name:<26}{r.finished_at:%Y-%m-%d %H:%M}   {r.status:<10}"
                     f"{r.inserted or 0:>7}{r.updated or 0:>9}{r.rejected or 0:>10}")
    return "\n".join(lines if latest else ["Nothing imported yet. Run: python -m scripts.ingest setup"])


def report_markdown(db):
    corridors, districts = corridor_coverage(db), district_coverage(db)
    full = [c["name"] for c in corridors if c["complete"]]
    lines = [
        "# District and corridor coverage", "",
        f"Generated from the database on {now_ist():%Y-%m-%d %H:%M} IST by "
        "`python -m scripts.ingest coverage`. Do not edit by hand.", "",
        (f"**Fully covered corridors: {', '.join(full)}.**" if full else
         "**No corridor, and no district, is fully covered yet.**")
        + " A corridor counts as fully covered only when every dataset below is present and fresh.", "",
        "## Corridors", "", "| Dataset | " + " | ".join(c["name"] for c in corridors) + " |",
        "|---|" + "---|" * len(corridors)]
    for check in corridors[0]["checks"]:
        lines.append(f"| {check} | " + " | ".join(
            ("**" + c["checks"][check] + "**") if c["checks"][check] == "missing" else c["checks"][check]
            for c in corridors) + " |")
    lines.append("| **Total** | " + " | ".join(c["summary"] for c in corridors) + " |")
    lines += ["", "### Imported roads", "", "| From | To | Variant | Road km | Districts crossed |", "|---|---|---|---:|---|"]
    lines += [f"| {r['origin']} | {r['destination']} | {r['variant']} | {r['distance_km']} | {r['districts']} |"
              for c in corridors for r in c["routes"]]
    lines += ["", "### Mapped providers within 5 km of each main road", ""]
    lines += [f"- **{c['name']}**: " + (", ".join(f"{k} {v}" for k, v in c["providers_within_5km"].items()) or "none")
              for c in corridors]
    lines += ["", "## Districts", "",
              "Only the corridors listed are covered; the rest of each district has places, providers, "
              "warnings and closure records but no road segments, weather or transit data.", "",
              "| District | Corridors crossing it | Places | Providers (with phone) | PWD closure records | Not fully open | Active warnings |",
              "|---|---|---:|---:|---:|---:|---:|"]
    lines += [f"| {d['district']} | {', '.join(d['corridors']) or '**none**'} | {d['places']} | "
              f"{sum(d['providers'].values())} ({d['providers_with_phone']}) | {d['closure_records']} | "
              f"{d['closures_not_fully_open']} | {d['active_warnings']} |" for d in districts]
    lines += ["", "### Providers by type", "", "| District | " + " | ".join(
        kinds := sorted({k for d in districts for k in d["providers"]})) + " |", "|---|" + "---:|" * len(kinds)]
    lines += [f"| {d['district']} | " + " | ".join(str(d["providers"].get(k, 0)) for k in kinds) + " |" for d in districts]
    return "\n".join(lines) + "\n"


def write_report(db, path=REPORT):
    path.write_text(report_markdown(db), encoding="utf-8", newline="\n")
    return path
