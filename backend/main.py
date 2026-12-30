import logging
from time import perf_counter

from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi import FastAPI, Depends, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from typing import Annotated, Literal, Optional, Dict
from datetime import datetime

from backend.database import SessionLocal, provider
from backend import models
from backend.hosting import beta_gate, check_configuration, cors_options, hosted, simulation_only
from backend.agents.coordinator import CoordinatorAgent
from backend.agents.emergency import EmergencyAgent
from backend.ingestion.sources import FEEDS, SOURCES, connected
from backend.provenance import (
    IST, PILOT, REPORTED, UNVERIFIED, age_hours, data_mode, is_stale, now_ist,
    provenance_dict, visible)

# Note: offline/relay logic lives in ConnectivityAgent (see the /api/offline/* and
# /api/connectivity/* endpoints), so OfflineManager / SyncManager / BluetoothMock are
# intentionally not imported here — there is a single source of truth for that state.
logger = logging.getLogger("pahadlink")

check_configuration()
app = FastAPI(
    title="PahadLink API",
    version="0.1.0",
    description="Multi-agent AI platform for mountain mobility and safety",
    **({"docs_url": None, "redoc_url": None, "openapi_url": None} if hosted() else {}),
)
# Order matters: the last middleware added runs first. CORS has to wrap the beta gate, or the
# browser would hide a 401 behind an unexplained network error.
app.middleware("http")(beta_gate)
app.add_middleware(GZipMiddleware, minimum_size=2000)
app.add_middleware(CORSMiddleware, allow_methods=["GET", "POST"], allow_headers=["*"], **cors_options())
# ========== Pydantic Models ==========
# Bounded because Postgres rejects numbers and LIMITs that SQLite quietly accepts.
Id = Annotated[int, Field(ge=0, le=2**31 - 1)]
Limit = Annotated[int, Query(ge=1, le=200)]

class QueryRequest(BaseModel):
    origin: str = Field(max_length=100)
    destination: str = Field(max_length=100)
    target_time: Optional[str] = None   # ISO format, e.g., "2026-08-17T08:00:00"

class EmergencyRequest(BaseModel):
    sensor_data: Dict[str, float] = Field(max_length=20)
    user_id: Optional[Id] = None
    route_id: Optional[Id] = None

class EmergencyRespondRequest(BaseModel):
    event_id: Id
    action: str  # "confirm" or "cancel"

class HelpRequest(BaseModel):
    location_lat: float = Field(ge=-90, le=90)
    location_lon: float = Field(ge=-180, le=180)
    # True when the phone gave no position and the app sent a placeholder town instead.
    location_approximate: bool = False
    problem_type: str = Field(max_length=50)
    severity: int = Field(ge=1, le=5)
    description: Optional[str] = Field(None, max_length=1000)
    user_id: Optional[Id] = None

class OfflineMessageRequest(BaseModel):
    content: str = Field(max_length=1000)
    sender_id: Optional[Id] = None
    recipient_id: Optional[Id] = None

class ConnectivitySetStateRequest(BaseModel):
    state: str  # ONLINE, LIMITED, OFFLINE, RELAY_AVAILABLE, NO_RELAY

class CommunityReportRequest(BaseModel):
    report_type: str = Field(max_length=50)
    description: str = Field(max_length=1000)
    severity: Optional[int] = Field(None, ge=1, le=5)
    origin: Optional[str] = None
    destination: Optional[str] = None
    user_id: Optional[Id] = None

class FeedbackRequest(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    rating: Optional[Literal["useful", "partly", "not_useful"]] = None
    screen: Optional[str] = Field(None, max_length=30)

# ========== Dependency ==========
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def parse_time(value):
    """ISO text -> naive Indian time, which is what every stored timestamp uses."""
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(value)
        return moment.astimezone(IST).replace(tzinfo=None) if moment.tzinfo else moment
    except (ValueError, OverflowError):
        raise HTTPException(status_code=400, detail="target_time must be ISO format, e.g. 2026-08-23T08:00:00")


# ========== Basic Endpoints ==========
@app.get("/health")
def health_check():
    return {"status": "ok", "message": "PahadLink backend is running"}

@app.get("/api/health/database")
def database_health(db=Depends(get_db)):
    """Which database this server really uses. Needs the access code; names no host or user."""
    started = perf_counter()
    db.execute(text("SELECT 1"))
    return {"status": "ok", "engine": db.get_bind().dialect.name, "provider": provider(), "hosted": hosted(),
            "mode": data_mode(), "response_ms": round((perf_counter() - started) * 1000)}

# ========== Route Listing ==========
@app.get("/api/routes")
def get_all_routes(db=Depends(get_db)):
    routes = db.query(models.Route).filter(visible(models.Route)).order_by(models.Route.id).all()
    # BUGFIX: `id` used to be omitted. One corridor can legitimately have several
    # variants (Almora->Dwarahat exists twice: a 32 km mountain road and a 36.8 km
    # valley road), so without an id the client cannot tell them apart and any
    # `.find(o === origin && d === destination)` silently picks whichever happens to
    # come first. Terrain and base score are exposed for the same reason.
    return {
        "routes": [
            {
                "id": r.id,
                "origin": r.origin,
                "destination": r.destination,
                "distance_km": r.distance_km,
                "terrain_type": r.terrain_type,
                "elevation_m": r.elevation_m,
                "slope_degree": r.slope_degree,
                "base_hazard_score": r.base_hazard_score,
                "variant": r.variant,
                "districts": r.districts,
                "road_refs": r.road_refs,
                "provenance": provenance_dict(r, "roads"),
            }
            for r in routes
        ]
    }

# ========== Coordinator Query ==========
@app.post("/api/query")
def query(request: QueryRequest, db=Depends(get_db)):
    try:
        target_time = parse_time(request.target_time)
        coordinator = CoordinatorAgent(db)
        result = coordinator.query(
            origin=request.origin,
            destination=request.destination,
            target_time=target_time,
        )

        if not result.get("success"):
            raise HTTPException(status_code=404, detail=result.get("message", "Route not found"))

        return result

    except (HTTPException, SQLAlchemyError):        # database faults: see beta_gate
        raise
    except Exception:
        logger.exception("request failed")      # details go to the log: they can name hosts and SQL
        raise HTTPException(status_code=500, detail="Something went wrong on the server.")

# ========== Transit Board ==========
@app.get("/api/transit/board")
def transit_board(origin: str, destination: str, target_time: Optional[str] = None,
                  db=Depends(get_db)):
    """
    Train/flight-style transit board for a corridor: scheduled services with an honest
    arrival *window* + confidence, and shared-taxi availability probabilities. Each
    number carries the evidence behind it (sample_count, data_freshness_hours).
    """
    try:
        parsed_time = parse_time(target_time)
        coordinator = CoordinatorAgent(db)
        board = coordinator.get_transit_board(
            origin=origin, destination=destination, target_time=parsed_time
        )
        board["places_along_route"] = _places_along(db, origin, destination)
        return board
    except (HTTPException, SQLAlchemyError):
        raise
    except Exception:
        logger.exception("request failed")      # details go to the log: they can name hosts and SQL
        raise HTTPException(status_code=500, detail="Something went wrong on the server.")

# ========== Weather (latest observation for a corridor) ==========
@app.get("/api/weather/latest")
def get_latest_weather(origin: str, destination: str, db=Depends(get_db)):
    """
    Latest real observation behind the hazard score, exposed directly so the UI can
    show it (temperature, rainfall, etc.) without re-deriving it from the risk score.
    """
    from backend.agents.hazard import HazardAgent
    agent = HazardAgent(db)
    route = agent.get_route(origin, destination)
    if not route:
        raise HTTPException(status_code=404, detail="Route not found")
    if route.dataset == PILOT:
        return _corridor_weather(db, agent, route)
    w = agent.get_latest_weather(route.id)
    if not w:
        # BUGFIX: this used to return a bare {"available": false}, which the UI could
        # only render as "No reading yet" — indistinguishable from a bug. The pilot
        # corridor genuinely has zero observations (Phase 1 purged the synthetic rows
        # and the Open-Meteo poller has not been run yet), so say exactly that and tell
        # the caller how to fix it. An honest empty state beats a mystery blank.
        return {
            "available": False,
            "route_id": route.id,
            "reason": (
                f"No weather observations recorded for {origin} to {destination} "
                f"(route {route.id}) yet."
            ),
            "how_to_populate": "python scripts/repair_demo_db.py --apply --seed-demo-weather",
        }

    age = None
    if w.timestamp:
        age = age_hours(w.timestamp)
    return {
        "available": True,
        "route_id": route.id,
        "timestamp": w.timestamp.isoformat() if w.timestamp else None,
        "temperature_c": w.temperature_c,
        "rainfall_mm": w.rainfall_mm,
        "visibility_km": w.visibility_km,
        "wind_speed_kmh": w.wind_speed_kmh,
        "snow_flag": bool(w.snow_flag),
        "source": w.source,
        # Provenance and freshness travel with the reading so the UI never has to
        # imply a 5-day-old simulated value is a live measurement.
        "age_hours": age,
        "stale": (age is not None and age > 6),
        "is_real_observation": w.source in ("open_meteo", "real"),
        "data_class": w.data_class,
    }

def _corridor_weather(db, agent, route):
    """
    Conditions now in every grid cell the road crosses. The headline is the cell with the
    worst conditions, since that is what a traveller has to get through.
    """
    from backend.agents.hazard.segment_risk import SegmentRiskAssessor
    segments = db.query(models.RouteSegment).filter_by(route_id=route.id).order_by(
        models.RouteSegment.segment_index).all()
    now = now_ist()
    cells = SegmentRiskAssessor(db, agent.calculate_weather_risk).weather_at(
        {s.weather_key for s in segments}, now)
    if not cells:
        return {
            "available": False, "route_id": route.id,
            "reason": "No weather covering the current hour. It was never imported, or the last forecast has run out.",
            "how_to_populate": "python -m scripts.ingest weather",
        }
    along, seen = [], set()
    for s in segments:
        cell = cells.get(s.weather_key)
        if s.weather_key in seen or not cell:
            continue
        seen.add(s.weather_key)
        w = cell["row"]
        along.append({
            "from_km": s.start_km, "district": s.district, "temperature_c": w.temperature_c,
            "rainfall_mm": w.rainfall_mm, "rain_24h_mm": cell["rain_24h_mm"],
            "peak_rain_next_6h_mm": cell["peak_rain_next_6h_mm"], "visibility_km": w.visibility_km,
            "wind_speed_kmh": w.wind_speed_kmh, "snow_flag": w.snow_flag, "data_class": w.data_class,
        })
    head = max((c["row"] for c in cells.values()), key=agent.calculate_weather_risk)
    fetched = min(c["row"].last_seen_at for c in cells.values())
    return {
        "available": True, "route_id": route.id, "timestamp": head.timestamp.isoformat(),
        "temperature_c": head.temperature_c, "rainfall_mm": head.rainfall_mm,
        "visibility_km": head.visibility_km, "wind_speed_kmh": head.wind_speed_kmh,
        "snow_flag": bool(head.snow_flag), "source": head.source, "data_class": head.data_class,
        # Age of the model run we hold, not of the hour it describes.
        "age_hours": age_hours(fetched, now), "stale": is_stale("weather", fetched, now),
        "is_real_observation": False,       # numerical model output, never a station reading
        "cells_missing": len({s.weather_key for s in segments}) - len(along),
        "along_route": along,
    }


def _places_along(db, origin, destination):
    """Mapped towns and villages the main road passes. Not a list of bus stops."""
    route = db.query(models.Route).filter_by(origin=origin, destination=destination).filter(
        visible(models.Route)).order_by(models.Route.id).first()
    if not route:
        return []
    rows = db.query(models.RoutePlace, models.Place).join(
        models.Place, models.Place.id == models.RoutePlace.place_id).filter(
        models.RoutePlace.route_id == route.id).order_by(models.RoutePlace.km).all()
    return [{"name": p.name, "km": r.km, "place_type": p.place_type}
            for r, p in rows if p.place_type != "village" or r.offset_km <= 0.3]


# ========== Data provenance, coverage, warnings, closures ==========
@app.get("/api/data/status")
def get_data_status(db=Depends(get_db)):
    """Which dataset is being served, from which sources, how fresh, and on what terms."""
    from backend.ingestion.coverage import source_status
    return {"mode": data_mode(), "sources": source_status(db)}


@app.get("/api/coverage")
def get_coverage(db=Depends(get_db)):
    from backend.ingestion.coverage import corridor_coverage, district_coverage
    return {"corridors": corridor_coverage(db), "districts": district_coverage(db)}


def _feed_meta(db, pipeline):
    """An empty list from a feed that has not been read lately does not mean 'all clear'."""
    from backend.ingestion.common import last_success
    official = {"official_url": SOURCES[FEEDS[pipeline]]["url"]}
    if not connected(pipeline):
        return {"connected": False, "last_checked": None, "age_hours": None, "stale": True,
                "incomplete": True, **official}
    run = last_success(db, pipeline)
    checked = run.finished_at if run else None
    return {"connected": True, **official, "last_checked": checked.isoformat() if checked else None,
            "age_hours": age_hours(checked), "stale": is_stale(pipeline, checked),
            "incomplete": bool(run and run.status == "partial")}      # some of it could not be read


def _route_or_404(db, origin, destination):
    route = db.query(models.Route).filter_by(origin=origin, destination=destination).filter(
        visible(models.Route)).order_by(models.Route.id).first()
    if not route:
        raise HTTPException(status_code=404, detail="Route not found")
    return route


@app.get("/api/warnings")
def get_warnings(origin: Optional[str] = None, destination: Optional[str] = None, db=Depends(get_db)):
    """Official warnings in force now, for all of Kumaun or for the districts a corridor crosses."""
    W, now = models.OfficialWarning, now_ist()
    rows = db.query(W).filter(visible(W), W.expires_at >= now, W.effective_at <= now).order_by(
        W.effective_at.desc()).all()
    if origin and destination:
        crossed = {d.strip() for d in (_route_or_404(db, origin, destination).districts or "").split(",")}
        rows = [w for w in rows if crossed & set(w.districts.strip(",").split(","))]
    return {**_feed_meta(db, "warnings"), "warnings": [{
        "id": w.id, "event": w.event, "severity": w.severity, "headline": w.headline,
        "sender": w.sender, "districts": w.districts.strip(",").split(","),
        "effective_at": w.effective_at.isoformat(), "expires_at": w.expires_at.isoformat(),
        "provenance": provenance_dict(w)} for w in rows]}


@app.get("/api/closures")
def get_closures(origin: Optional[str] = None, destination: Optional[str] = None,
                 district: Optional[str] = None, include_open: bool = False, limit: Limit = 50,
                 db=Depends(get_db)):
    """Reported road closures. With a corridor, only those matched to it (``basis`` says how)."""
    C = models.RoadClosure
    query, basis = db.query(C).filter(visible(C)), {}
    if origin and destination:
        route = _route_or_404(db, origin, destination)
        links = db.query(models.SegmentLink).join(
            models.RouteSegment, models.RouteSegment.id == models.SegmentLink.segment_id).filter(
            models.RouteSegment.route_id == route.id, models.SegmentLink.kind == "closure").all()
        basis = {link.record_id: link.basis for link in links}
        query = query.filter(C.id.in_(basis))
    if district:
        query = query.filter(C.district == district)
    if not include_open:
        query = query.filter(C.status.in_(("closed", "partial")))
    rows = query.order_by(C.closed_at.desc()).limit(limit).all()
    return {**_feed_meta(db, "closures"), "closures": [{
        "id": c.id, "road_name": c.road_name, "road_type": c.road_type, "district": c.district,
        "km_text": c.km_text, "status": c.status, "closed_at": c.closed_at.isoformat(),
        "expected_open_at": c.expected_open_at.isoformat() if c.expected_open_at else None,
        "opened_at": c.opened_at.isoformat() if c.opened_at else None,
        "reason": c.reason, "basis": basis.get(c.id), "provenance": provenance_dict(c)} for c in rows]}


# ========== Community Reports ==========
@app.get("/api/community-reports")
def list_community_reports(limit: Limit = 10, origin: Optional[str] = None,
                           destination: Optional[str] = None, db=Depends(get_db)):
    """Recent community-sourced reports (landslide, fog, taxi/bus sightings, etc.)."""
    route_id = None
    if origin and destination:
        route = db.query(models.Route).filter_by(origin=origin, destination=destination).filter(
            visible(models.Route)).order_by(models.Route.id).first()
        route_id = route.id if route else None
        if route_id is None:
            return {"reports": []}

    query = db.query(models.CommunityReport).filter(visible(models.CommunityReport))
    if route_id is not None:
        query = query.filter_by(route_id=route_id)
    reports = query.order_by(models.CommunityReport.created_at.desc()).limit(limit).all()

    result = []
    for r in reports:
        route = db.query(models.Route).filter_by(id=r.route_id).first() if r.route_id else None
        result.append({
            "id": r.id,
            "report_type": r.report_type,
            "description": r.description,
            "severity": r.severity,
            "confidence": r.confidence,
            "verified_count": r.verified_count,
            "source": r.source,
            "data_class": r.data_class,
            "verification_status": r.verification_status,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "route": {"origin": route.origin, "destination": route.destination} if route else None,
        })
    return {"reports": result}

@app.post("/api/community-reports")
def create_community_report(request: CommunityReportRequest, db=Depends(get_db)):
    route_id = None
    if request.origin and request.destination:
        route = db.query(models.Route).filter_by(
            origin=request.origin, destination=request.destination
        ).filter(visible(models.Route)).order_by(models.Route.id).first()
        route_id = route.id if route else None

    report = models.CommunityReport(
        user_id=request.user_id,
        route_id=route_id,
        report_type=request.report_type,
        description=request.description,
        severity=request.severity,
        source="app_user",
        confidence=0.5,
        dataset=data_mode(), data_class=REPORTED, verification_status=UNVERIFIED,
        created_at=now_ist(), updated_at=now_ist(), observed_at=now_ist(), imported_at=now_ist(),
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return {"success": True, "report_id": report.id}

# ========== Emergency Detection ==========
# Off when hosted: no phone sensor feeds these yet, event numbers are guessable, and a stranger
# could confirm or cancel someone else's test.
@app.post("/api/emergency/detect", dependencies=[Depends(simulation_only)])
def emergency_detect(request: EmergencyRequest, db=Depends(get_db)):
    agent = EmergencyAgent(db)
    result = agent.detect_crash(
        sensor_data=request.sensor_data,
        user_id=request.user_id,
        route_id=request.route_id,
    )
    return result

# ========== Emergency Respond ==========
@app.post("/api/emergency/respond", dependencies=[Depends(simulation_only)])
def emergency_respond(request: EmergencyRespondRequest, db=Depends(get_db)):
    agent = EmergencyAgent(db)
    result = agent.respond_to_event(request.event_id, request.action)
    if not result["success"]:
        raise HTTPException(status_code=400, detail=result["message"])
    return result

# ========== Emergency Events List ==========
@app.get("/api/emergency/events", dependencies=[Depends(simulation_only)])
def get_emergency_events(db=Depends(get_db), limit: Limit = 10):
    events = db.query(models.EmergencyEvent).order_by(models.EmergencyEvent.timestamp.desc()).limit(limit).all()
    return {
        "events": [
            {
                "id": e.id,
                "timestamp": e.timestamp.isoformat(),
                "confidence": e.confidence_score,
                "status": e.status,
                "description": e.description,
            }
            for e in events
        ]
    }

# ========== Risk Map Data ==========
@app.get("/api/risk-map-data")
def get_risk_map_data(origin: Optional[str] = None, destination: Optional[str] = None,
                      db=Depends(get_db)):
    """
    Risk for every route, or just one corridor when origin/destination are given.

    The filter matters for more than tidiness: scoring every route runs the hazard
    model once per route (63 of them here), and the home screen only ever needs one
    corridor. Unfiltered, opening the app did 63 model predictions to render a single
    card.
    """
    from backend.services.map_service import get_route_risk_data
    data = get_route_risk_data(db, origin=origin, destination=destination)
    return {"routes": data}

# ========== Offline Communication ==========
# Note: these delegate to ConnectivityAgent (not OfflineManager/SyncManager/BluetoothMock
# directly) so offline state is consistent with /api/connectivity/* rather than being a
# second, independent implementation of the same thing.
@app.post("/api/offline/message", dependencies=[Depends(simulation_only)])
def store_offline_message(request: OfflineMessageRequest, db=Depends(get_db)):
    from backend.agents.connectivity import ConnectivityAgent
    agent = ConnectivityAgent(db)
    msg = agent.store_offline_message(
        content=request.content,
        sender_id=request.sender_id,
        recipient_id=request.recipient_id,
    )
    return {
        "success": True,
        "message_id": msg.id,
        "is_synced": msg.is_synced,
    }

@app.post("/api/offline/sync", dependencies=[Depends(simulation_only)])
def sync_offline_messages(db=Depends(get_db)):
    from backend.agents.connectivity import ConnectivityAgent
    agent = ConnectivityAgent(db)
    synced_count = agent.sync_messages()
    return {"success": True, "synced_count": synced_count}

@app.get("/api/offline/status")
def offline_status(db=Depends(get_db)):
    from backend.agents.connectivity import ConnectivityAgent
    agent = ConnectivityAgent(db)
    return agent.get_status()

# ========== Assistance / Help ==========
@app.post("/api/help/request")
def create_help_request(request: HelpRequest, db=Depends(get_db)):
    coordinator = CoordinatorAgent(db)
    result = coordinator.request_help(
        location_lat=request.location_lat,
        location_lon=request.location_lon,
        problem_type=request.problem_type,
        severity=request.severity,
        description=request.description,
        user_id=request.user_id,
        approximate=request.location_approximate,
    )
    return result

# ========== Beta feedback ==========
@app.post("/api/feedback")
def create_feedback(request: FeedbackRequest, db=Depends(get_db)):
    db.add(models.BetaFeedback(message=request.message, rating=request.rating, screen=request.screen,
                               created_at=now_ist()))
    db.commit()
    return {"success": True}

# ========== Connectivity ==========
@app.get("/api/connectivity/status")
def get_connectivity_status(db=Depends(get_db)):
    from backend.agents.connectivity import ConnectivityAgent
    agent = ConnectivityAgent(db)
    return agent.get_status()

@app.post("/api/connectivity/set-state", dependencies=[Depends(simulation_only)])
def set_connectivity_state(request: ConnectivitySetStateRequest, db=Depends(get_db)):
    """
    Manually set the connectivity state. In a real client, the device itself would
    detect network changes and call this; here it lets the state actually be exercised
    (before this endpoint existed, ConnectivityAgent's state machine was permanently
    stuck at ONLINE because nothing ever called set_state()).
    """
    from backend.agents.connectivity import ConnectivityAgent
    agent = ConnectivityAgent(db)
    try:
        new_state = agent.set_state(request.state)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"success": True, "state": new_state}