"""
API-level tests hitting the actual FastAPI app through TestClient, as opposed to
calling agent classes directly (that's what test_hazard_agent.py / test_mobility_agent.py /
test_coordinator.py already do). This file was previously empty (0 lines) — nothing
here was actually being tested at the HTTP layer.
"""
from datetime import datetime, timedelta
from backend import models


def _seed_basic_route(db_session):
    route = models.Route(
        origin="TestOrigin", destination="TestDestination",
        distance_km=20, terrain_type="mountain", base_hazard_score=30,
    )
    db_session.add(route)
    db_session.commit()
    db_session.refresh(route)

    va = models.VehicleAvailability(
        route_id=route.id, day_of_week=0, hour=8,
        available_vehicles=8, demand_level=4,
    )
    db_session.add(va)
    db_session.commit()
    return route


def test_health_check(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_query_success(client, db_session):
    _seed_basic_route(db_session)
    target_time = (datetime.now() + timedelta(days=1)).replace(hour=8, minute=0, second=0, microsecond=0)
    resp = client.post("/api/query", json={
        "origin": "TestOrigin",
        "destination": "TestDestination",
        "target_time": target_time.isoformat(),
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is True
    assert "final_recommendation" in data
    assert "mobility" in data and "hazard" in data


def test_query_route_not_found_returns_404(client, db_session):
    resp = client.post("/api/query", json={
        "origin": "Nowhere",
        "destination": "Nowhere Else",
    })
    assert resp.status_code == 404


def test_emergency_detect_and_respond_flow(client, db_session):
    sensor_data = {
        "acceleration_g": 5.2,
        "rotation_rate_dps": 400,
        "orientation_change_deg": 45,
        "impact_force": 9.5,
        "post_impact_inactivity_sec": 15,
    }
    detect_resp = client.post("/api/emergency/detect", json={"sensor_data": sensor_data})
    assert detect_resp.status_code == 200
    event_id = detect_resp.json()["event_id"]
    assert detect_resp.json()["status"] == "detected"

    respond_resp = client.post("/api/emergency/respond", json={"event_id": event_id, "action": "confirm"})
    assert respond_resp.status_code == 200
    assert respond_resp.json()["new_status"] == "confirmed"


def test_emergency_respond_invalid_action_returns_400(client, db_session):
    sensor_data = {"acceleration_g": 5.2, "rotation_rate_dps": 400,
                    "orientation_change_deg": 45, "impact_force": 9.5,
                    "post_impact_inactivity_sec": 15}
    event_id = client.post("/api/emergency/detect", json={"sensor_data": sensor_data}).json()["event_id"]
    resp = client.post("/api/emergency/respond", json={"event_id": event_id, "action": "not_a_real_action"})
    assert resp.status_code == 400


def test_emergency_respond_nonexistent_event_returns_400(client, db_session):
    resp = client.post("/api/emergency/respond", json={"event_id": 999999, "action": "confirm"})
    assert resp.status_code == 400


def test_help_request_creates_and_matches(client, db_session):
    provider = models.ServiceProvider(
        name="Test Mechanic", service_type="mechanic",
        latitude=29.60, longitude=79.66,
        phone="9999999999", is_verified=True, trust_score=0.9,
        availability="24x7", response_radius_km=15.0,
    )
    db_session.add(provider)
    db_session.commit()

    resp = client.post("/api/help/request", json={
        "location_lat": 29.5975, "location_lon": 79.6591,
        "problem_type": "mechanic", "severity": 1,
        "description": "test breakdown",
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is True
    assert data["matched_provider"] is not None
    assert data["matched_provider"]["service_type"] == "mechanic"


def test_help_request_no_provider_nearby(client, db_session):
    resp = client.post("/api/help/request", json={
        "location_lat": 29.5975, "location_lon": 79.6591,
        "problem_type": "mechanic", "severity": 1,
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is True
    assert data["matched_provider"] is None


def test_connectivity_status_defaults_online(client, db_session):
    resp = client.get("/api/connectivity/status")
    assert resp.status_code == 200
    assert resp.json()["state"] == "ONLINE"


def test_connectivity_set_state_persists(client, db_session):
    set_resp = client.post("/api/connectivity/set-state", json={"state": "OFFLINE"})
    assert set_resp.status_code == 200

    status_resp = client.get("/api/connectivity/status")
    assert status_resp.json()["state"] == "OFFLINE"
    assert status_resp.json()["is_offline"] is True


def test_connectivity_set_state_rejects_invalid_state(client, db_session):
    resp = client.post("/api/connectivity/set-state", json={"state": "MADE_UP_STATE"})
    assert resp.status_code == 400


def test_offline_message_and_sync(client, db_session):
    store_resp = client.post("/api/offline/message", json={"content": "test message"})
    assert store_resp.status_code == 200
    assert store_resp.json()["is_synced"] is False

    sync_resp = client.post("/api/offline/sync")
    assert sync_resp.status_code == 200
    assert sync_resp.json()["synced_count"] == 1