"""Rules for the internet-facing beta. No network."""
import json
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import DataError, OperationalError
from sqlalchemy.orm import sessionmaker

from backend import database, hosting, models
from backend.database import build_engine, describe, resolve_url
from backend.ingestion import matching, weather
from backend.provenance import now_ist
from tests.helpers import add_corridor, add_run, add_weather

ROOT = Path(__file__).resolve().parents[1]
CODE = "correct-horse-battery"
SECRET_URL = "postgresql://user:hunter2secret@db.example.com/pahadlink"


# ----------------------------------------------------------------- choosing the database
def test_local_default_is_still_the_sqlite_file():
    assert resolve_url({}).database.endswith("pahadlink.db")
    assert resolve_url({"PAHADLINK_DB_PATH": "x.db"}).database == "x.db"


@pytest.mark.parametrize("scheme", ["postgres", "postgresql"])
def test_hosted_url_uses_installed_driver_and_tls_over_the_internet(scheme):
    url = resolve_url({"DATABASE_URL": SECRET_URL.replace("postgresql", scheme)})
    assert url.drivername == "postgresql+psycopg" and url.query["sslmode"] == "require"
    inside = resolve_url({"DATABASE_URL": SECRET_URL, "RENDER": "true"})
    assert "sslmode" not in inside.query


@pytest.mark.parametrize("env", [
    {"RENDER": "true"},                                          # would be a throwaway SQLite file
    {"VERCEL": "1"},
    {"VERCEL": "1", "PAHADLINK_DB_PATH": "x.db"},                # not even a named one
    {"PAHADLINK_HOSTED": "1"},
    {"DATABASE_URL": SECRET_URL, "PAHADLINK_DB_PATH": "x.db"},
    {"DATABASE_URL": "mysql://user:hunter2secret@h/d"},
    {"DATABASE_URL": "hunter2secret"},
])
def test_unsafe_database_settings_stop_the_app_without_leaking_the_password(env):
    with pytest.raises(RuntimeError) as error:
        resolve_url(env)
    assert "hunter2secret" not in str(error.value)


def test_describe_hides_credentials():
    assert describe(resolve_url({"DATABASE_URL": SECRET_URL})) == "Postgres pahadlink on ***.example.com"


def test_demo_generators_refuse_a_hosted_database(monkeypatch):
    from backend import add_v1_data, generate_large_data, seed_data, seed_transit_data
    fake = create_engine(resolve_url({"DATABASE_URL": SECRET_URL}))      # never connected to
    monkeypatch.setattr(database, "engine", fake)
    for run in (generate_large_data.main, add_v1_data.main, seed_transit_data.main, seed_data.seed_database):
        with pytest.raises(SystemExit, match="Refusing to write demo data"):
            run()


# ----------------------------------------------------------------- access
@pytest.fixture
def hosted(monkeypatch):
    monkeypatch.setenv("PAHADLINK_HOSTED", "1")
    monkeypatch.setenv("PAHADLINK_BETA_CODE", CODE)


def test_every_api_route_needs_the_code_but_health_does_not(client, hosted):
    from backend.main import app
    paths = [(m, r.path) for r in app.routes if getattr(r, "path", "").startswith("/api/") for m in r.methods]
    assert len(paths) > 15
    for method, path in paths:
        assert client.request(method, path).status_code == 401, path
    assert client.get("/api/routes", headers={"X-Beta-Code": "wrong"}).status_code == 401
    assert client.get("/api/routes", headers={"X-Beta-Code": "é".encode()}).status_code == 401
    reply = client.get("/api/routes", headers={"X-Beta-Code": CODE})
    assert reply.status_code == 200 and reply.headers["cache-control"] == "no-store"
    assert client.get("/health").status_code == 200


def test_local_use_needs_no_code(client):
    assert client.get("/api/routes").status_code == 200


@pytest.mark.parametrize("code", ["", "short"])
def test_hosted_app_will_not_start_without_a_real_code(monkeypatch, code):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("PAHADLINK_BETA_CODE", code)
    with pytest.raises(RuntimeError, match="PAHADLINK_BETA_CODE"):
        hosting.check_configuration()


def test_cors_allows_only_listed_origins_when_hosted(monkeypatch, hosted):
    monkeypatch.setenv("PAHADLINK_CORS_ORIGINS", "https://a.example/, https://b.example")
    assert hosting.cors_options() == {"allow_origins": ["https://a.example", "https://b.example"]}
    monkeypatch.setenv("PAHADLINK_CORS_ORIGINS", "https://PahadLink.example")      # browsers send lower case
    assert hosting.cors_options() == {"allow_origins": ["https://pahadlink.example"]}
    monkeypatch.setenv("PAHADLINK_CORS_ORIGINS", "")
    assert hosting.cors_options() == {"allow_origins": []}


@pytest.mark.parametrize("origin", ["*", "https://*.vercel.app", "http://a.example", "https://a.example/app",
                                    "a.example", "null", "https://a.example https://b.example"])
def test_inexact_cors_origins_stop_the_app(monkeypatch, hosted, origin):
    monkeypatch.setenv("PAHADLINK_CORS_ORIGINS", f"https://ok.example,{origin}")
    with pytest.raises(RuntimeError, match="exact https origins"):
        hosting.cors_options()


def test_access_code_pasted_into_the_origins_setting_is_not_logged(monkeypatch, hosted):
    monkeypatch.setenv("PAHADLINK_CORS_ORIGINS", CODE)
    with pytest.raises(RuntimeError) as error:
        hosting.cors_options()
    assert CODE not in str(error.value)


def test_hosted_app_as_it_really_starts(tmp_path):
    """CORS and the documentation pages are fixed when the app is created, so this needs a new process."""
    script = f"""
from fastapi.testclient import TestClient
from backend.database import Base, engine
from backend.main import app
Base.metadata.create_all(engine)
client, code = TestClient(app), {{"X-Beta-Code": "{CODE}"}}
def origin(name, **headers):
    return client.get("/api/routes", headers={{"Origin": name, **headers}}).headers.get("access-control-allow-origin")
assert origin("https://beta.example", **code) == "https://beta.example"
assert origin("https://beta.example") == "https://beta.example"        # so the app can show "wrong code"
assert origin("https://other.example", **code) is None
assert origin("http://localhost:5173", **code) is None
ask = {{"Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "x-beta-code"}}
assert client.options("/api/routes", headers={{"Origin": "https://beta.example", **ask}}).status_code == 200
assert client.options("/api/routes", headers={{"Origin": "https://other.example", **ask}}).status_code == 400
assert [client.get(p).status_code for p in ("/docs", "/redoc", "/openapi.json")] == [404] * 3
print("all checked")
"""
    env = {**os.environ, "PAHADLINK_HOSTED": "1", "PAHADLINK_BETA_CODE": CODE, "PAHADLINK_DATA_MODE": "pilot",
           "PAHADLINK_CORS_ORIGINS": "https://beta.example", "PAHADLINK_DB_PATH": str(tmp_path / "x.db")}
    done = subprocess.run([sys.executable, "-c", script], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    assert "all checked" in done.stdout, done.stderr


@pytest.mark.parametrize("mode", ["demo", "DEMO ", "plot"])
def test_hosted_app_will_not_start_in_another_data_mode(monkeypatch, hosted, mode):
    monkeypatch.setenv("PAHADLINK_DATA_MODE", mode)
    with pytest.raises(RuntimeError, match="must be 'pilot'"):
        hosting.check_configuration()


def test_unlabelled_rows_are_hidden_when_hosted(client, db_session, monkeypatch, hosted):
    db_session.add(models.Route(origin="Who", destination="Knows"))
    db_session.commit()
    assert client.get("/api/routes", headers={"X-Beta-Code": CODE}).json()["routes"] == []
    monkeypatch.delenv("PAHADLINK_HOSTED")
    assert len(client.get("/api/routes", headers={"X-Beta-Code": CODE}).json()["routes"]) == 1


def test_testers_are_not_shown_invented_connectivity(client, hosted):
    status = client.get("/api/connectivity/status", headers={"X-Beta-Code": CODE}).json()
    assert status["state"] == "UNKNOWN" and status["nearby_devices"] == []


def test_shared_simulation_state_is_off_when_hosted(client, hosted):
    head = {"X-Beta-Code": CODE}
    assert client.post("/api/connectivity/set-state", json={"state": "OFFLINE"}, headers=head).status_code == 403
    assert client.get("/api/emergency/events", headers=head).status_code == 403


def test_oversized_and_impossible_input_is_rejected(client):
    ask = {"location_lat": 29.6, "location_lon": 79.6, "problem_type": "medical", "severity": 5}
    assert client.post("/api/help/request", json={**ask, "description": "x" * 1001}).status_code == 422
    assert client.post("/api/help/request", json={**ask, "location_lat": 200}).status_code == 422
    assert client.post("/api/help/request", json={**ask, "user_id": 10 ** 12}).status_code == 422
    assert client.get("/api/community-reports?limit=-1").status_code == 422
    assert client.get("/api/closures?limit=100000").status_code == 422


def test_target_time_is_checked_and_converted_to_indian_time(client, db_session):
    add_corridor(db_session)
    trip = {"origin": "Almora", "destination": "Dwarahat"}
    assert client.post("/api/query", json={**trip, "target_time": "soon"}).status_code == 400
    assert client.get("/api/transit/board", params={**trip, "target_time": "soon"}).status_code == 400
    reply = client.post("/api/query", json={**trip, "target_time": "2026-12-30T04:30:00Z"})
    assert reply.json()["target_time"] == "2026-12-30T10:00:00"


@pytest.mark.parametrize("path, body", [("/api/routes", None), ("/api/risk-map-data", None),
                                        ("/api/query", {"origin": "a", "destination": "b"})])
def test_database_outage_is_reported_as_one(client, path, body):
    """With CORS headers, or the browser would claim the server can't be reached. Without details."""
    from backend.main import app, get_db

    class Down:
        def __getattr__(self, name):
            raise OperationalError("SELECT", {}, Exception("no route to db.internal as hunter2secret"))
    app.dependency_overrides[get_db] = Down
    init = {"headers": {"Origin": "http://localhost:5173"}}
    reply = client.post(path, json=body, **init) if body else client.get(path, **init)
    assert reply.status_code == 503 and "hunter2secret" not in reply.text
    assert reply.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert client.get("/health").status_code == 200           # Render must not restart the app for this


def test_failed_inserts_do_not_log_locations():
    assert build_engine(resolve_url({"DATABASE_URL": SECRET_URL})).hide_parameters


def test_rejected_field_rows_are_not_published(client, db_session):
    now = now_ist()
    db_session.add(models.ImportRun(pipeline="csv:providers", source="field_csv", status="partial",
                                    started_at=now, finished_at=now, message="line 3: phone='9000000000'"))
    db_session.commit()
    reply = client.get("/api/data/status").text
    assert "csv:providers" in reply and "9000000000" not in reply


def test_server_errors_do_not_reveal_internals(client, monkeypatch):
    from backend.agents.coordinator import CoordinatorAgent

    def boom(*a, **k):
        raise RuntimeError("password=hunter2secret host=db.internal")
    monkeypatch.setattr(CoordinatorAgent, "query", boom)
    reply = client.post("/api/query", json={"origin": "Almora", "destination": "Dwarahat"})
    assert reply.status_code == 500 and "hunter2secret" not in reply.text


# ----------------------------------------------------------------- emergency honesty
def test_crash_flow_never_claims_anyone_was_contacted(client, db_session, monkeypatch, tmp_path):
    from backend.agents.emergency.alert_manager import AlertManager
    monkeypatch.chdir(tmp_path)                                  # the simulated alert writes a log file
    crash = {"acceleration_g": 5.0, "rotation_rate_dps": 400, "orientation_change_deg": 45}
    found = client.post("/api/emergency/detect", json={"sensor_data": crash}).json()
    done = client.post("/api/emergency/respond", json={"event_id": found["event_id"], "action": "confirm"}).json()
    for reply in (found, done):
        assert reply["experimental"] is True and reply["notified"] is False and "112" in reply["notice"]
    event = db_session.get(models.EmergencyEvent, found["event_id"])
    event.status, event.timestamp = "detected", event.timestamp - timedelta(minutes=5)
    db_session.commit()
    assert AlertManager(db_session).escalate_if_needed(event)
    assert "nobody has been contacted" in event.description


# ----------------------------------------------------------------- jobs
def test_one_broken_source_does_not_stop_the_others(db_session, monkeypatch, capsys):
    from scripts import ingest
    ran = []
    monkeypatch.setattr(ingest, "PIPELINES", {
        "weather": lambda db, args: {}["hourly"],              # the reply lost a field we rely on
        "warnings": lambda db, args: ran.append(1) or models.ImportRun(pipeline="warnings", status="success")})
    assert ingest.run_pipelines(db_session, ["weather", "warnings"], None) == 1
    assert ran and "Existing data was kept" in capsys.readouterr().out


def test_value_the_database_rejects_only_fails_its_own_source(db_session, monkeypatch):
    from scripts import ingest
    ran = []

    def rejected(db, args):
        raise DataError("INSERT", {}, Exception("numeric value out of range"))
    monkeypatch.setattr(ingest, "PIPELINES", {
        "weather": rejected,
        "warnings": lambda db, args: ran.append(1) or models.ImportRun(pipeline="warnings", status="success")})
    assert ingest.run_pipelines(db_session, ["weather", "warnings"], None) == 1 and ran


@pytest.mark.usefixtures("feeds_permitted")
def test_partly_read_warnings_do_not_count_as_known(db_session):
    from backend.agents.hazard.segment_risk import SegmentRiskAssessor
    add_run(db_session, "warnings")
    assert SegmentRiskAssessor(db_session, None).feed_state()["warnings"] is True
    add_run(db_session, "warnings", status="partial")
    assert SegmentRiskAssessor(db_session, None).feed_state()["warnings"] is False


def test_refresh_reports_an_unreachable_database_without_a_traceback(monkeypatch, capsys):
    from scripts import ingest
    monkeypatch.setattr(ingest, "engine", create_engine(
        "postgresql+psycopg://user:hunter2secret@127.0.0.1:1/x", connect_args={"connect_timeout": 2}))
    assert ingest.main(["refresh"]) == 1
    printed = capsys.readouterr().out
    assert "database problem (OperationalError)" in printed and "hunter2secret" not in printed


def test_scheduled_refresh_leaves_an_empty_database_untouched(db_session, db_engine, monkeypatch, capsys):
    from scripts import ingest
    monkeypatch.setattr(ingest, "SessionLocal", sessionmaker(bind=db_engine))
    monkeypatch.setattr(ingest, "engine", db_engine)
    assert ingest.main(["refresh"]) == 1
    assert "nothing was refreshed" in capsys.readouterr().out
    assert db_session.query(models.ImportRun).count() == 0


def test_weather_import_ignores_old_rows_but_still_matches_recent_ones(db_session, monkeypatch):
    """The job must not load the whole history, or its memory use grows for the life of the beta."""
    add_corridor(db_session)
    add_weather(db_session, hours=range(-24 * 30, 3))
    loaded = []
    monkeypatch.setattr(weather, "_fetch", lambda *a, **k: [{"hourly": {
        "time": [f"{now_ist():%Y-%m-%dT%H:00}"], "temperature_2m": [1.0], "precipitation": [0.0],
        "snowfall": [0.0], "wind_speed_10m": [1.0], "weather_code": [0]}}])
    real = weather.Upserter._existing
    monkeypatch.setattr(weather.Upserter, "_existing", lambda self, *a: loaded.append(real(self, *a)) or loaded[-1])
    run = weather.import_weather(db_session)
    assert (run.inserted, run.updated) == (0, 1)
    assert len(loaded[-1]) < 24 * 6


@pytest.mark.usefixtures("feeds_permitted")
def test_shortened_road_can_drop_a_segment_that_has_links(db_session, monkeypatch):
    """Postgres enforces the link's foreign key; SQLite never did."""
    from backend.ingestion import roads
    from tests.test_ingestion import _closure, _road_setup
    _road_setup(db_session, monkeypatch)
    roads.import_roads(db_session, "almora-dwarahat")
    before = db_session.query(models.RouteSegment).count()
    last = db_session.query(models.RouteSegment).order_by(models.RouteSegment.segment_index.desc()).first()
    _closure(db_session, "Near the end", "VR", latitude=last.end_lat, longitude=last.end_lon)
    matching.rebuild(db_session)
    assert db_session.query(models.SegmentLink).filter_by(segment_id=last.id).count()
    whole = roads.split_line
    monkeypatch.setattr(roads, "split_line", lambda line, *a, **k: whole(line, *a, **k)[:-1])
    roads.import_roads(db_session, "almora-dwarahat")
    assert db_session.query(models.RouteSegment).count() < before


# ----------------------------------------------------------------- repository and config
def test_blueprint_starts_the_right_app_and_holds_no_secret():
    text = (ROOT / "render.yaml").read_text(encoding="utf-8")
    assert "uvicorn backend.main:app" in text and "python -m scripts.ingest refresh" in text
    for key in ("PAHADLINK_BETA_CODE", "PAHADLINK_CORS_ORIGINS"):
        assert f"key: {key}\n        sync: false" in text
    assert "value: pilot" in text and "value: demo" not in text
    assert json.loads((ROOT / "frontend/vercel.json").read_text())["buildCommand"] == "npm run build:hosted"


@pytest.mark.parametrize("path", [
    ".env", "prod.env", ".venv/pyvenv.cfg", "emergency_alerts.log", "frontend/dist/index.html",
    "frontend/.env.local", "frontend/.env.production", "backend/pahadlink.db", "frontend/.vercel/project.json",
    "backend/backups/a.db", "data/field/providers.csv", "beta.dump", "2027-01-01.dir.tar.gz", "backend/pahadlink.db-wal"])
def test_private_files_are_ignored_by_git(path):
    try:
        result = subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT)
    except FileNotFoundError:
        pytest.skip("git not installed")
    if result.returncode == 128:
        pytest.skip("not a git checkout")
    assert result.returncode == 0
