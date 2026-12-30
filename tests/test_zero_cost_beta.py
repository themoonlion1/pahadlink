"""The free hosted beta: starting on Vercel, switched-off sources, honest risk labels, help and feedback."""
import json
import os
import re
import subprocess
import sys
import threading
import tomllib
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy.exc import DataError, OperationalError
from sqlalchemy.orm import sessionmaker

from backend import hosting, models
from backend.agents.hazard import HazardAgent
from backend.agents.hazard.segment_risk import honest_level
from backend.database import build_engine, provider, resolve_url
from backend.ingestion import closures, common, matching, warnings_feed
from backend.ingestion.common import SourceError, import_run, safe_error
from backend.provenance import PILOT, now_ist
from scripts import copy_to_hosted, ingest
from tests.helpers import add_corridor, add_run, add_weather

ROOT = Path(__file__).resolve().parents[1]
CODE = "correct-horse-battery"
NEON = "postgresql://owner:hunter2secret@ep-cool-name-123-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
PAIR = {"origin": "Almora", "destination": "Dwarahat"}
HELP = {"location_lat": 29.597512, "location_lon": 79.659134, "problem_type": "medical", "severity": 5}


# ----------------------------------------------------------------- starting on Vercel
def start(**settings):
    """Import vercel_app the way Vercel does: in a new process, with only these settings."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("PAHADLINK_") and k not in ("DATABASE_URL", "RENDER", "VERCEL")}
    return subprocess.run([sys.executable, "-c", "from vercel_app import app; print('started', app.docs_url)"],
                          cwd=ROOT, env={**env, **settings}, capture_output=True, text=True, timeout=60)


GOOD = {"DATABASE_URL": NEON, "PAHADLINK_BETA_CODE": CODE, "PAHADLINK_CORS_ORIGINS": "https://beta.example"}


@pytest.mark.parametrize("change, message", [
    ({"DATABASE_URL": ""}, "Refusing to use a SQLite file"),
    ({"DATABASE_URL": "", "PAHADLINK_DB_PATH": "x.db"}, "Refusing to use a SQLite file"),
    ({"DATABASE_URL": "sqlite:///hunter2secret.db"}, "must be a postgresql"),
    ({"PAHADLINK_BETA_CODE": ""}, "PAHADLINK_BETA_CODE must be set"),
    ({"PAHADLINK_CORS_ORIGINS": "*"}, "exact https origins"),
    ({"PAHADLINK_DATA_MODE": "demo"}, "must be 'pilot'")], ids=lambda v: "" if isinstance(v, dict) else v)
def test_wrong_settings_stop_the_vercel_app_with_a_clear_reason(change, message):
    result = start(**{**GOOD, **change})
    assert result.returncode and message in result.stderr and "hunter2secret" not in result.stderr


def test_vercel_app_starts_with_complete_settings_and_hosted_rules():
    result = start(**GOOD)
    assert "started None" in result.stdout, result.stderr          # no documentation pages


def test_vercel_files_agree_with_each_other():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    pinned = [line for line in (ROOT / "requirements-backend.txt").read_text().splitlines() if line and line[0] != "#"]
    assert project["project"]["dependencies"] == pinned
    module, name = project["tool"]["vercel"]["entrypoint"].split(":")
    assert (ROOT / f"{module}.py").exists() and name == "app"
    config = json.loads((ROOT / "vercel.json").read_text())
    assert list(config["functions"]) == [f"{module}.py"] and config["regions"] == ["sin1"]


def test_neon_address_keeps_its_security_options_and_gets_a_small_pool():
    url = resolve_url({"DATABASE_URL": NEON, "VERCEL": "1"})
    assert url.query == {"sslmode": "require", "channel_binding": "require"}
    engine = build_engine(url, {"VERCEL": "1"})
    assert engine.pool.size() + engine.pool._max_overflow == 5
    assert build_engine(url, {}).pool._max_overflow == 10           # Render and local commands are unchanged
    assert provider(url) == "neon" and provider(resolve_url({})) == "sqlite"


def test_database_check_says_what_is_in_use_and_nothing_private(client, monkeypatch, db_engine):
    monkeypatch.setenv("PAHADLINK_HOSTED", "1")
    monkeypatch.setenv("PAHADLINK_BETA_CODE", CODE)
    assert client.get("/api/health/database").status_code == 401
    body = client.get("/api/health/database", headers={"X-Beta-Code": CODE}).json()
    assert body["engine"] == db_engine.dialect.name and body["hosted"] is True
    assert set(body) == {"status", "engine", "provider", "hosted", "mode", "response_ms"}


def test_crash_simulation_is_off_when_hosted(client, monkeypatch):
    monkeypatch.setenv("PAHADLINK_HOSTED", "1")
    monkeypatch.setenv("PAHADLINK_BETA_CODE", CODE)
    head = {"X-Beta-Code": CODE}
    assert client.post("/api/emergency/detect", json={"sensor_data": {}}, headers=head).status_code == 403
    assert client.post("/api/emergency/respond", json={"event_id": 1, "action": "confirm"}, headers=head).status_code == 403


def test_outage_log_leaves_out_the_server_and_user(client, caplog):
    from backend.main import app, get_db

    class Down:
        def __getattr__(self, name):
            raise OperationalError("SELECT", {}, Exception("host ep-private user neondb_owner"))
    app.dependency_overrides[get_db] = Down
    assert client.get("/api/routes").status_code == 503
    assert "database unavailable" in caplog.text and "ep-private" not in caplog.text


# ----------------------------------------------------------------- sources waiting for permission
def add_unpermitted_rows(db):
    now = now_ist()
    db.add(models.RoadClosure(road_name="Almora Dwarahat state highway", road_type="SH", district="Almora", status="closed",
                              closed_at=now, dataset=PILOT, source="pwd_uk", external_id="1", data_class="reported"))
    db.add(models.OfficialWarning(event="Rain", severity="Extreme", districts=",Almora,", dataset=PILOT, source="ndma_sachet",
                                  external_id="1", sender="x", effective_at=now - timedelta(hours=1),
                                  expires_at=now + timedelta(hours=5)))
    for pipeline, source in (("warnings", "ndma_sachet"), ("closures", "pwd_uk")):
        db.add(models.ImportRun(pipeline=pipeline, source=source, status="success", started_at=now, finished_at=now))
    db.commit()


def test_switched_off_importers_do_not_even_make_a_request(db_session, monkeypatch):
    def reached(*a, **k):
        raise AssertionError("a request was made")
    for module, run in ((warnings_feed, warnings_feed.import_warnings), (closures, closures.import_closures)):
        monkeypatch.setattr(module, "http", reached)
        with pytest.raises(SourceError, match="switched off"):
            run(db_session)
    assert db_session.query(models.ImportRun).count() == 0


def test_rows_imported_earlier_are_not_served_or_scored(client, db_session):
    route = add_corridor(db_session)
    add_weather(db_session)
    add_unpermitted_rows(db_session)
    matching.rebuild(db_session)
    assert db_session.query(models.SegmentLink).count() == 0
    for path, key in (("/api/warnings", "warnings"), ("/api/closures", "closures")):
        reply = client.get(path, params=PAIR).json()
        assert reply["connected"] is False and reply["last_checked"] is None and reply[key] == []
        assert reply["official_url"].startswith("https://")
    result = HazardAgent(db_session).compute_risk_score(route)
    assert result["status"] == "Partial check" and result["active_warnings"] == 0
    assert {"warnings", "closures"} <= set(result["evidence"]["missing"])
    sources = {s["key"]: s for s in client.get("/api/data/status").json()["sources"]}
    assert sources["pwd_uk"]["status"] == "awaiting_permission" and sources["pwd_uk"]["last_runs"] == {}
    checks = client.get("/api/coverage").json()["corridors"][0]["checks"]
    assert checks["official warnings feed"] == checks["PWD closures feed"] == "not connected"


def test_refresh_skips_switched_off_feeds_and_says_so(capsys):
    assert ingest.wanted("refresh") == ["weather"]
    assert "matching" in ingest.wanted("setup") and "warnings" not in ingest.wanted("setup")
    assert capsys.readouterr().out.count("waiting for permission") == 6      # two feeds, three calls


@pytest.mark.usefixtures("feeds_permitted")
def test_permission_reconnects_everything_by_changing_only_the_status():
    assert ingest.wanted("refresh") == ["weather", "warnings", "closures", "matching"]


def test_unpermitted_rows_are_not_copied(tmp_path, db_engine, db_session):
    from sqlalchemy import create_engine
    from backend.database import Base
    path = tmp_path / "local.db"
    source = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(source)
    local = sessionmaker(bind=source)()
    add_corridor(local), add_unpermitted_rows(local), add_run(local, "weather")
    lines = []
    copy_to_hosted.copy(copy_to_hosted.open_source(path), db_engine, report=lines.append)
    local.close(), source.dispose()
    assert db_session.query(models.RoadClosure).count() == db_session.query(models.OfficialWarning).count() == 0
    assert [r.pipeline for r in db_session.query(models.ImportRun)] == ["weather"]
    assert "\n".join(lines).count("waiting for reuse permission") == 3


# ----------------------------------------------------------------- risk labels
@pytest.mark.parametrize("missing, label", [
    ([], "Low"), (["landslides"], "Low"), (["warnings"], "Partial check"), (["closures"], "Partial check"),
    (["warnings", "closures", "landslides"], "Partial check"), (["weather"], "Insufficient data"),
    (["weather", "warnings", "closures"], "Insufficient data")])
def test_low_is_only_said_after_checking_weather_warnings_and_closures(missing, label):
    assert honest_level("Low", missing) == label
    assert honest_level("High", missing) == "High"           # evidence of danger is never watered down


def test_journey_advice_admits_a_partial_check(client, db_session):
    add_corridor(db_session)
    add_weather(db_session)
    advice = client.post("/api/query", json=PAIR).json()["final_recommendation"]
    assert "Only part of the risk could be checked" in advice and "closures" in advice


# ----------------------------------------------------------------- help and feedback
def test_help_request_keeps_only_a_rounded_position(client, db_session):
    assert client.post("/api/help/request", json=HELP).json()["location_basis"] == "device"
    row = db_session.query(models.HelpRequest).one()
    assert (row.location_lat, row.location_lon) == (29.6, 79.66)


def test_placeholder_town_is_never_stored_as_a_location(client, db_session):
    reply = client.post("/api/help/request", json={**HELP, "location_approximate": True}).json()
    assert reply["location_basis"] == "placeholder" and reply["notified"] is False
    row = db_session.query(models.HelpRequest).one()
    assert row.location_lat is None and row.location_lon is None


def test_feedback_is_saved_and_checked(client, db_session):
    assert client.post("/api/feedback", json={"message": " Clear map ", "rating": "useful", "screen": "map"}).json()["success"]
    assert db_session.query(models.BetaFeedback).one().message == "Clear map"
    for bad in ({"message": ""}, {"message": "   "}, {"message": "x" * 1001}, {"message": "x", "rating": "5"}):
        assert client.post("/api/feedback", json=bad).status_code == 422


# ----------------------------------------------------------------- logs and overlapping imports
def test_error_text_never_holds_an_address_or_a_row():
    assert "hunter2secret" not in safe_error(ValueError(f"cannot use {NEON}"))
    shown = safe_error(DataError("INSERT", {}, Exception("DETAIL: phone 9000000000")))
    assert shown == "database error (DataError)"


def test_failed_import_prints_and_stores_no_private_text(db_session, monkeypatch, capsys):
    def broken(db, args):
        with import_run(db, "weather", "open_meteo"):
            raise OperationalError("INSERT", {}, Exception("host ep-private password hunter2secret"))
    monkeypatch.setattr(ingest, "PIPELINES", {"weather": broken})
    with pytest.raises(OperationalError):
        ingest.run_pipelines(db_session, ["weather"], None)
    assert "ep-private" not in db_session.query(models.ImportRun).one().message
    monkeypatch.setattr(ingest, "PIPELINES", {"weather": lambda db, a: (_ for _ in ()).throw(ValueError(NEON))})
    ingest.run_pipelines(db_session, ["weather"], None)
    assert "hunter2secret" not in capsys.readouterr().out


def test_two_imports_cannot_run_at_once(db_engine, db_session):
    if db_engine.dialect.name != "postgresql":
        pytest.skip("SQLite locks the whole file instead")
    other = sessionmaker(bind=db_engine)()
    try:
        with import_run(other, "weather", "open_meteo"):
            with pytest.raises(SourceError, match="Another import is running"):
                with import_run(db_session, "weather", "open_meteo"):
                    pass
        with import_run(db_session, "weather", "open_meteo"):       # released after the first one ends
            pass
    finally:
        other.close()
    assert db_session.query(models.ImportRun).count() == 2


def test_simultaneous_requests_fit_the_small_pool(db_engine):
    if db_engine.dialect.name != "postgresql":
        pytest.skip("needs Postgres")
    from sqlalchemy import text
    engine, errors = build_engine(db_engine.url, {"VERCEL": "1"}), []

    def ask():
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT pg_sleep(0.05)"))
        except Exception as exc:
            errors.append(exc)
    threads = [threading.Thread(target=ask) for _ in range(20)]
    [t.start() for t in threads], [t.join() for t in threads]
    engine.dispose()
    assert not errors


# ----------------------------------------------------------------- the repository is public
def test_no_secret_is_written_in_a_tracked_or_new_file():
    try:
        listed = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True)
    except FileNotFoundError:
        pytest.skip("git not installed")
    if listed.returncode:
        pytest.skip("not a git checkout")
    real_address = re.compile(r"postgres(?:ql)?://[^\s:/@]+:([^\s@]+)@([^\s/\"'`]+)")
    for name in listed.stdout.splitlines():
        path = ROOT / name
        if path.suffix not in (".py", ".md", ".json", ".toml", ".yml", ".yaml", ".js", ".jsx", ".ps1", ".example", ".txt"):
            continue
        for password, host in real_address.findall(path.read_text(encoding="utf-8", errors="replace")):
            assert password in ("hunter2secret", "yourpassword", "postgres") or "{" in password, f"{name}: {host}"


def test_hosted_detection_has_one_definition():
    assert hosting.hosted({"VERCEL": "1"}) and hosting.hosted({"RENDER": "true"}) and hosting.hosted({"PAHADLINK_HOSTED": "1"})
    assert not hosting.hosted({}) and not hosting.on_platform({"PAHADLINK_HOSTED": "1"})
    assert common.USER_AGENT
