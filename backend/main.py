from fastapi.middleware.cors import CORSMiddleware
from fastapi import FastAPI, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional, Dict, Any
from datetime import datetime

from backend.database import SessionLocal
from backend import models
from backend.agents.coordinator import CoordinatorAgent
from backend.agents.emergency import EmergencyAgent

# Note: offline/relay logic lives in ConnectivityAgent (see the /api/offline/* and
# /api/connectivity/* endpoints), so OfflineManager / SyncManager / BluetoothMock are
# intentionally not imported here — there is a single source of truth for that state.
app = FastAPI(
    title="PahadLink API",
    version="0.1.0",
    description="Multi-agent AI platform for mountain mobility and safety",
)
# BUGFIX: the Vite dev-server port is not guaranteed. If 5173 is already in use, Vite
# silently starts on 5174/5175/..., and a hardcoded origin list then makes the browser
# block *every* API call. The symptom is nasty because the app still renders: each card
# just shows "Couldn't reach the PahadLink server". Allowing any localhost port removes
# that whole failure class in development. Restrict this to real origins before deploying.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_origin_regex=r"^http://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# ========== Pydantic Models ==========
class QueryRequest(BaseModel):
    origin: str
    destination: str
    target_time: Optional[str] = None   # ISO format, e.g., "2026-08-17T08:00:00"

class EmergencyRequest(BaseModel):
    sensor_data: Dict[str, float]
    user_id: Optional[int] = None
    route_id: Optional[int] = None

class EmergencyRespondRequest(BaseModel):
    event_id: int
    action: str  # "confirm" or "cancel"

class HelpRequest(BaseModel):
    location_lat: float
    location_lon: float
    problem_type: str
    severity: int
    description: Optional[str] = None
    user_id: Optional[int] = None    

class OfflineMessageRequest(BaseModel):
    content: str
    sender_id: Optional[int] = None
    recipient_id: Optional[int] = None

class ConnectivitySetStateRequest(BaseModel):
    state: str  # ONLINE, LIMITED, OFFLINE, RELAY_AVAILABLE, NO_RELAY

class CommunityReportRequest(BaseModel):
    report_type: str
    description: str
    severity: Optional[int] = None
    origin: Optional[str] = None
    destination: Optional[str] = None
    user_id: Optional[int] = None

# ========== Dependency ==========
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# ========== Basic Endpoints ==========
@app.get("/health")
def health_check():
    return {"status": "ok", "message": "PahadLink backend is running"}

# ========== Route Listing ==========
@app.get("/api/routes")
def get_all_routes(db=Depends(get_db)):
    routes = db.query(models.Route).order_by(models.Route.id).all()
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
            }
            for r in routes
        ]
    }

# ========== Coordinator Query ==========
@app.post("/api/query")
def query(request: QueryRequest, db=Depends(get_db)):
    try:
        target_time = None
        if request.target_time:
            target_time = datetime.fromisoformat(request.target_time)

        coordinator = CoordinatorAgent(db)
        result = coordinator.query(
            origin=request.origin,
            destination=request.destination,
            target_time=target_time,
        )

        if not result.get("success"):
            raise HTTPException(status_code=404, detail=result.get("message", "Route not found"))

        return result

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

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
        parsed_time = datetime.fromisoformat(target_time) if target_time else None
        coordinator = CoordinatorAgent(db)
        return coordinator.get_transit_board(
            origin=origin, destination=destination, target_time=parsed_time
        )
    except ValueError:
        raise HTTPException(status_code=400, detail="target_time must be ISO format, e.g. 2026-08-23T08:00:00")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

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
            "how_to_populate": "python scripts/poll_open_meteo.py --backfill 3",
        }

    age_hours = None
    if w.timestamp:
        age_hours = round((datetime.now() - w.timestamp).total_seconds() / 3600.0, 1)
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
        "age_hours": age_hours,
        "stale": (age_hours is not None and age_hours > 6),
        "is_real_observation": w.source in ("open_meteo", "real"),
    }

# ========== Community Reports ==========
@app.get("/api/community-reports")
def list_community_reports(limit: int = 10, origin: Optional[str] = None,
                           destination: Optional[str] = None, db=Depends(get_db)):
    """Recent community-sourced reports (landslide, fog, taxi/bus sightings, etc.)."""
    route_id = None
    if origin and destination:
        route = db.query(models.Route).filter_by(origin=origin, destination=destination).first()
        route_id = route.id if route else None
        if route_id is None:
            return {"reports": []}

    query = db.query(models.CommunityReport)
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
        ).first()
        route_id = route.id if route else None

    report = models.CommunityReport(
        user_id=request.user_id,
        route_id=route_id,
        report_type=request.report_type,
        description=request.description,
        severity=request.severity,
        source="app_user",
        confidence=0.5,
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return {"success": True, "report_id": report.id}

# ========== Emergency Detection ==========
@app.post("/api/emergency/detect")
def emergency_detect(request: EmergencyRequest, db=Depends(get_db)):
    agent = EmergencyAgent(db)
    result = agent.detect_crash(
        sensor_data=request.sensor_data,
        user_id=request.user_id,
        route_id=request.route_id,
    )
    return result

# ========== Emergency Respond ==========
@app.post("/api/emergency/respond")
def emergency_respond(request: EmergencyRespondRequest, db=Depends(get_db)):
    agent = EmergencyAgent(db)
    result = agent.respond_to_event(request.event_id, request.action)
    if not result["success"]:
        raise HTTPException(status_code=400, detail=result["message"])
    return result

# ========== Emergency Events List ==========
@app.get("/api/emergency/events")
def get_emergency_events(db=Depends(get_db), limit: int = 10):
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
@app.post("/api/offline/message")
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

@app.post("/api/offline/sync")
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
    )
    return result

# ========== Connectivity ==========
@app.get("/api/connectivity/status")
def get_connectivity_status(db=Depends(get_db)):
    from backend.agents.connectivity import ConnectivityAgent
    agent = ConnectivityAgent(db)
    return agent.get_status()

@app.post("/api/connectivity/set-state")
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