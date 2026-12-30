"""
Walks through the PahadLink demonstration scenario end-to-end by calling the live
API. Start the backend first (uvicorn backend.main:app --reload), then run:

    python scripts/demo.py

The scenario was written for the invented demo dataset. To see it as designed, start the
backend with PAHADLINK_DATA_MODE=demo; against pilot data it will show gaps as "Unknown".
"""
import requests
from datetime import datetime, timedelta

BASE = "http://127.0.0.1:8000"


def section(title):
    print("\n" + "=" * 50)
    print(title)
    print("=" * 50)


def demo():
    section("Health Check")
    r = requests.get(f"{BASE}/health")
    print(r.json())

    section("Journey Query: Almora -> Dwarahat")
    target_time = (datetime.now() + timedelta(days=1)).replace(
        hour=8, minute=0, second=0, microsecond=0
    )
    payload = {"origin": "Almora", "destination": "Dwarahat", "target_time": target_time.isoformat()}
    r = requests.post(f"{BASE}/api/query", json=payload)
    if r.status_code != 200:
        print(f"Query failed ({r.status_code}): {r.text}")
        return
    data = r.json()
    print(f"Route: {data['route']}")
    print(f"Mobility: {data['mobility']['availability_level']} (score {data['mobility']['mobility_score']})")
    print(f"Hazard: {data['hazard']['status']} (score {data['hazard']['risk_score']})")
    print(f"Recommendation: {data['final_recommendation']}")
    if "alternative_route" in data:
        alt = data["alternative_route"]
        print(f"Alternative: {alt['origin']} -> {alt['destination']} (risk {alt['risk_score']})")

    section("Help Request (Puncture near Almora)")
    help_payload = {
        "location_lat": 29.5975,
        "location_lon": 79.6591,
        "problem_type": "puncture",
        "severity": 1,
        "description": "Bike puncture near Almora",
    }
    r = requests.post(f"{BASE}/api/help/request", json=help_payload)
    help_result = r.json()
    print(f"Help request ID: {help_result.get('help_request_id')}")
    if help_result.get("matched_provider"):
        provider = help_result["matched_provider"]
        print(f"Matched provider: {provider['name']} ({provider['service_type']}, {provider['distance_km']} km)")
    else:
        print("No provider matched.")

    section("Connectivity Disappears")
    r = requests.post(f"{BASE}/api/connectivity/set-state", json={"state": "OFFLINE"})
    print(r.json())

    section("Help Request Queued Offline")
    r = requests.post(f"{BASE}/api/offline/message", json={"content": "Need help near Almora — offline"})
    print(r.json())

    section("Connectivity Restored, Sync")
    r = requests.post(f"{BASE}/api/connectivity/set-state", json={"state": "ONLINE"})
    print(r.json())
    r = requests.post(f"{BASE}/api/offline/sync")
    print(r.json())

    section("Emergency Detection (Simulated Crash)")
    sensor_data = {
        "acceleration_g": 5.2,
        "rotation_rate_dps": 400,
        "orientation_change_deg": 45,
        "impact_force": 9.5,
        "post_impact_inactivity_sec": 15,
    }
    r = requests.post(f"{BASE}/api/emergency/detect", json={"sensor_data": sensor_data})
    event = r.json()
    print(event)

    section("Emergency Confirmed by User")
    r = requests.post(f"{BASE}/api/emergency/respond", json={"event_id": event["event_id"], "action": "confirm"})
    print(r.json())

    print("\nDemo complete.")


if __name__ == "__main__":
    demo()