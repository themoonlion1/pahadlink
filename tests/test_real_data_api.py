"""What the agents and API say when data is real, missing, stale, thin or demo."""
from datetime import datetime, timedelta

import pytest

from backend import models
from backend.agents.hazard import HazardAgent
from backend.ingestion import matching
from backend.ingestion.coverage import corridor_coverage, report_markdown
from backend.provenance import DEMO, PILOT, now_ist
from tests.helpers import add_corridor, add_run, add_weather

PAIR = {"origin": "Almora", "destination": "Dwarahat"}


def _provider(db, name, dataset, lat=29.60, kind="medical", **over):
    db.add(models.ServiceProvider(name=name, service_type=kind, latitude=lat, longitude=79.6,
                                  dataset=dataset, last_seen_at=now_ist(), **over))
    db.commit()


# ----------------------------------------------------------------- demo / pilot separation
def test_demo_rows_never_reach_pilot_users_and_vice_versa(client, db_session, monkeypatch):
    add_corridor(db_session)
    db_session.add(models.Route(origin="Almora", destination="Munsiyari", base_hazard_score=50, dataset=DEMO))
    db_session.commit()
    seen = lambda: {r["destination"] for r in client.get("/api/routes").json()["routes"]}
    assert seen() == {"Dwarahat"}
    monkeypatch.setenv("PAHADLINK_DATA_MODE", "demo")
    assert seen() == {"Munsiyari"}
    assert client.get("/api/data/status").json()["mode"] == "demo"


def test_sos_ignores_simulated_provider_and_admits_nobody_was_contacted(client, db_session):
    _provider(db_session, "Fake", DEMO, phone="1")
    ask = {"location_lat": 29.6, "location_lon": 79.6, "problem_type": "medical", "severity": 5}
    nothing = client.post("/api/help/request", json=ask).json()
    assert nothing["matched_provider"] is None and nothing["notified"] is False
    assert "112" in [n["number"] for n in nothing["emergency_numbers"]]
    _provider(db_session, "Near clinic", PILOT, lat=29.62, subtype="clinic")
    _provider(db_session, "Hospital", PILOT, lat=29.65, subtype="hospital")
    found = client.post("/api/help/request", json=ask).json()
    assert found["matched_provider"]["name"] == "Hospital"       # severe: hospital before a nearer clinic
    assert found["matched_provider"]["trust_score"] is None and found["notified"] is False
    assert [a["name"] for a in found["alternatives"]] == ["Near clinic"]


def test_crash_detection_is_marked_experimental(client):
    reply = client.post("/api/emergency/detect", json={"sensor_data": {"acceleration_g": 1.0}}).json()
    assert reply["experimental"] is True


# ----------------------------------------------------------------- hazard
def test_no_data_is_insufficient_not_low_risk(db_session):
    result = HazardAgent(db_session).compute_risk_score(add_corridor(db_session))
    assert result["status"] == "Insufficient data"
    assert set(result["evidence"]["missing"]) == {"weather", "warnings", "closures", "landslides"}
    assert result["confidence"] == 0.2


@pytest.mark.usefixtures("feeds_permitted")
def test_fresh_inputs_give_low_risk_and_stale_weather_withdraws_it(db_session):
    route = add_corridor(db_session)
    add_weather(db_session)
    add_run(db_session, "warnings"), add_run(db_session, "closures")
    agent = HazardAgent(db_session)
    assert agent.compute_risk_score(route)["status"] == "Low Risk"
    db_session.query(models.WeatherObservation).update({"last_seen_at": now_ist() - timedelta(hours=7)})
    db_session.query(models.ImportRun).update({"finished_at": now_ist() - timedelta(days=2)})
    db_session.commit()
    stale = agent.compute_risk_score(route)
    assert stale["status"] == "Insufficient data"
    assert {"weather", "warnings", "closures"} <= set(stale["evidence"]["missing"])


@pytest.mark.usefixtures("feeds_permitted")
def test_segments_differ_and_explain_themselves(db_session):
    route = add_corridor(db_session)
    add_weather(db_session, rain=5.0)
    run = add_run(db_session, "closures")
    db_session.add(models.RoadClosure(road_name="Almora Dwarahat state highway", road_type="SH", district="Almora",
                                      status="closed", closed_at=now_ist() - timedelta(hours=5), dataset=PILOT,
                                      source="pwd_uk", external_id="1", data_class="reported", last_seen_at=run.started_at))
    db_session.add(models.OfficialWarning(event="Heavy Rain", severity="Severe", districts=",Almora,", sender="IMD",
                                          dataset=PILOT, source="ndma_sachet", external_id="1", data_class="forecast",
                                          effective_at=now_ist() - timedelta(hours=1), expires_at=now_ist() + timedelta(hours=2)))
    db_session.add(models.OfficialWarning(event="Hail", severity="Moderate", districts=",Almora,", sender="IMD",
                                          dataset=PILOT, source="ndma_sachet", external_id="2", data_class="forecast",
                                          effective_at=now_ist() - timedelta(hours=1), expires_at=now_ist() + timedelta(hours=2)))
    db_session.commit()
    matching.rebuild(db_session)
    national, state = HazardAgent(db_session).compute_risk_score(route)["segments"]
    names = lambda s: {f["factor"] for f in s["factors"]}
    assert names(national) == {"terrain", "weather", "warning"}
    assert names(state) == names(national) | {"active_closure"}
    assert state["risk_score"] > national["risk_score"] and state["closure_status"] == "closed"
    assert "exact km not mapped" in next(f for f in state["factors"] if f["factor"] == "active_closure")["evidence"]
    assert sum(f["points"] for f in state["factors"]) == state["risk_score"]


@pytest.mark.parametrize("elevation, applies", [(300, True), (1500, False)])
def test_plains_only_warning_skips_hill_segments(db_session, elevation, applies):
    from backend.agents.hazard.segment_risk import warning_applies
    alert = models.OfficialWarning(districts=",Almora,Udham Singh Nagar,",
                                   headline="Dense Fog over Udham Singh Nagar and Plains of Almora, Pauri districts")
    assert warning_applies(alert, models.RouteSegment(district="Almora", elevation_m=elevation)) is applies
    assert warning_applies(alert, models.RouteSegment(district="Udham Singh Nagar", elevation_m=1500))


@pytest.mark.usefixtures("feeds_permitted")
def test_expired_warning_is_ignored(client, db_session):
    add_corridor(db_session)
    db_session.add(models.OfficialWarning(event="Old", districts=",Almora,", dataset=PILOT, sender="x", severity="Minor",
                                          effective_at=now_ist() - timedelta(hours=5), expires_at=now_ist() - timedelta(hours=1)))
    db_session.commit()
    reply = client.get("/api/warnings", params=PAIR).json()
    assert reply["warnings"] == [] and reply["stale"] is True    # never checked: not "all clear"


# ----------------------------------------------------------------- weather endpoint
def test_weather_reports_model_output_not_measurement(client, db_session):
    add_corridor(db_session)
    assert client.get("/api/weather/latest", params=PAIR).json()["available"] is False
    add_weather(db_session, fetched_hours_ago=8, visibility=None)
    reply = client.get("/api/weather/latest", params=PAIR).json()
    assert reply["stale"] is True and reply["is_real_observation"] is False
    assert reply["data_class"] in ("estimated", "forecast") and reply["visibility_km"] is None


def test_forecast_that_has_run_out_is_not_shown_as_current(client, db_session):
    add_corridor(db_session)
    add_weather(db_session, hours=range(-30, -5))
    assert client.get("/api/weather/latest", params=PAIR).json()["available"] is False


# ----------------------------------------------------------------- transit
def _bus(db, trips):
    op = models.TransitOperator(name="Test Op", operator_type="government_bus", dataset=PILOT)
    db.add(op), db.flush()
    route = models.TransitRoute(operator_id=op.id, name="Test bus", route_type="scheduled", dataset=PILOT, **PAIR)
    db.add(route), db.flush()
    schedule = models.TransitSchedule(route_id=route.id, status="active", dataset=PILOT, data_class="reported",
                                      scheduled_departure_time=datetime(2026, 1, 1, 8, 0))
    db.add(schedule), db.flush()
    for i in range(trips):
        planned = (now_ist() - timedelta(days=i + 1)).replace(hour=8, minute=0, second=0, microsecond=0)
        db.add(models.TransitTrip(schedule_id=schedule.id, status="completed", dataset=PILOT,
                                  scheduled_departure_datetime=planned,
                                  actual_departure_datetime=planned + timedelta(minutes=10 + i)))
    db.commit()


def test_empty_board_says_data_is_missing(client):
    board = client.get("/api/transit/board", params=PAIR).json()
    assert board["services"] == [] and "No verified timetable" in board["data_gap"]


@pytest.mark.parametrize("trips, evidence", [(0, "timetable_only"), (4, "insufficient"), (5, "observed")])
def test_prediction_needs_enough_observed_trips(client, db_session, trips, evidence):
    _bus(db_session, trips)
    service = client.get("/api/transit/board", params=PAIR).json()["services"][0]
    assert service["evidence_status"] == evidence and service["scheduled_departure"]
    predicted = evidence == "observed"
    assert (service["window_label"] is not None) == predicted
    assert (service["confidence"] is not None) == predicted
    assert service["reliability_score"] is None


@pytest.mark.parametrize("waits, share", [([10] * 4, None), ([10, 10, 30, 30, None], 0.4)])
def test_taxi_probability_comes_from_recorded_waits(client, db_session, waits, share):
    for i, wait in enumerate(waits):
        db_session.add(models.TaxiObservation(observed_at=now_ist() - timedelta(days=i + 1), wait_minutes=wait,
                                              departed=wait is not None, dataset=PILOT, **PAIR))
    db_session.commit()
    service = client.get("/api/transit/board", params=PAIR).json()["services"][0]
    assert service["availability_probability"] == share
    if share:
        low, high = service["availability_interval"]
        assert low < share < high


def test_query_without_transport_data_says_unknown_and_never_safe(client, db_session):
    add_corridor(db_session)
    reply = client.post("/api/query", json=PAIR).json()
    assert reply["mobility"]["availability_level"] == "Unknown" and reply["mobility"]["mobility_score"] is None
    assert "safe" not in reply["final_recommendation"].lower()


# ----------------------------------------------------------------- coverage
def test_coverage_never_claims_what_was_not_imported(client, db_session):
    add_corridor(db_session)
    body = client.get("/api/coverage").json()
    assert not any(c["complete"] for c in body["corridors"])
    states = {c["key"]: c for c in corridor_coverage(db_session)}
    assert states["haldwani-almora"]["summary"] == "not started"
    assert states["almora-dwarahat"]["checks"]["road geometry (both directions)"] == "missing"
    assert "No corridor, and no district, is fully covered" in report_markdown(db_session)
