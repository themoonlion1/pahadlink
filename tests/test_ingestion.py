"""Importers: parsing, repeatability, duplicates, missing values and failure handling. No network."""
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from backend import models
from backend.ingestion import closures, common, matching, osm, roads, warnings_feed, weather
from backend.ingestion.common import SourceError, Upserter, import_run
from backend.provenance import DEMO, ESTIMATED, FORECAST, PILOT, now_ist
from tests.helpers import add_corridor, square

PWD_HTML = (Path(__file__).parent / "fixtures" / "pwd_dashboard.html").read_text(encoding="utf-8")


class Reply:
    def __init__(self, data=None, text=""):
        self._data, self.text = data, text

    def json(self):
        return self._data


# ----------------------------------------------------------------- shared plumbing
def test_upsert_is_repeatable_and_keeps_first_import_time(db_session):
    def run_once(name):
        with import_run(db_session, "t", "osm") as run:
            Upserter(db_session, run)(models.Place, "osm", "node/1", name=name, place_type="town")
        return run

    first = run_once("A")
    imported = db_session.query(models.Place).one().imported_at
    again, renamed = run_once("A"), run_once("B")
    row = db_session.query(models.Place).one()
    assert (first.inserted, again.unchanged, renamed.updated) == (1, 1, 1)
    assert row.name == "B" and row.dataset == PILOT
    assert row.imported_at == imported and row.last_seen_at > imported


def test_failed_run_rolls_back_and_is_recorded(db_session):
    with pytest.raises(SourceError):
        with import_run(db_session, "t", "osm") as run:
            Upserter(db_session, run)(models.Place, "osm", "node/1", name="A")
            raise SourceError("feed broke half way")
    assert db_session.query(models.Place).count() == 0
    failed = db_session.query(models.ImportRun).one()
    assert failed.status == "failed" and "half way" in failed.message
    assert common.last_success(db_session, "t") is None


def test_http_gives_up_on_repeated_server_errors(monkeypatch):
    calls = []

    class Down:
        status_code, text = 503, ""
    monkeypatch.setattr(common.requests, "request", lambda *a, **k: calls.append(1) or Down())
    monkeypatch.setattr(common.time, "sleep", lambda s: None)
    with pytest.raises(SourceError, match="503"):
        common.http("GET", "https://example.invalid")
    assert len(calls) == 3


# ----------------------------------------------------------------- OSM and roads
def test_display_name_drops_macrons_but_keeps_devanagari():
    assert osm.display_name({"name": "Rānikhet"}) == "Ranikhet"
    assert osm.display_name({"name": "kosi"}) == "Kosi"
    assert osm.display_name({"name": "अल्मोड़ा"}) == "अल्मोड़ा"
    assert osm.display_name({}) is None


def test_boundary_ways_join_in_any_order_and_open_boundary_is_rejected():
    a, b, c, d = [0, 0], [0, 1], [1, 1], [1, 0]
    ring = osm._join_rings([[a, b], [d, c, b], [d, a]])[0]
    assert ring[0] == ring[-1] and len(ring) == 5
    with pytest.raises(SourceError):
        osm._join_rings([[a, b], [b, c]])


def test_providers_import_without_inventing_trust_or_phone(db_session, monkeypatch):
    db_session.add(models.District(name="Almora", geometry=square(29.6, 79.6), dataset=PILOT))
    db_session.commit()
    monkeypatch.setattr(osm, "overpass", lambda q: [
        {"type": "node", "id": 7, "lat": 29.6, "lon": 79.6, "tags": {"amenity": "hospital"}}])
    osm.import_providers(db_session)
    osm.import_providers(db_session)
    p = db_session.query(models.ServiceProvider).one()
    assert p.name == "Unnamed hospital" and p.service_type == "medical" and p.district == "Almora"
    assert p.trust_score is None and p.phone is None and p.response_radius_km is None
    assert p.is_verified is False


def test_split_line_covers_whole_road():
    line = [(29.0 + i * 0.01, 79.0, "NH1" if i < 10 else None) for i in range(21)]
    chunks = roads.split_line(line, target_km=5)
    assert sum(c[2] for c in chunks) == pytest.approx(22.24, abs=0.05)
    assert chunks[0][0][0] == line[0][:2] and chunks[-1][0][-1] == line[-1][:2]
    for before, after in zip(chunks, chunks[1:]):
        assert before[0][-1] == after[0][0]
    assert chunks[0][3] == "NH1"


def _road_setup(db, monkeypatch, snap=10.0):
    db.add(models.District(name="Almora", geometry=square(29.7, 79.55), dataset=PILOT))
    for name, lat in (("Almora", 29.60), ("Dwarahat", 29.80), ("Ranikhet", 29.70)):
        db.add(models.Place(name=name, place_type="town", latitude=lat, longitude=79.6, district="Almora", dataset=PILOT))
    db.commit()

    def fake_route(points):
        (a, _), (b, _) = points[0], points[-1]
        return [(a + (b - a) * i / 20, 79.6, "NH109") for i in range(21)], 22.2, [snap, 5.0]

    class Flat(dict):
        def load(self, nodes):
            self.update({n: 1000.0 for n in nodes})
    monkeypatch.setattr(roads, "fetch_route", fake_route)
    monkeypatch.setattr(roads, "Elevations", type("E", (Flat,), {
        "STEP": 0.002, "node": staticmethod(roads.Elevations.node)}))


def test_roads_import_both_directions_without_duplicates(db_session, monkeypatch):
    _road_setup(db_session, monkeypatch)
    roads.import_roads(db_session, "almora-dwarahat")
    count = db_session.query(models.RouteSegment).count()
    second = roads.import_roads(db_session, "almora-dwarahat")
    pairs = {(r.origin, r.destination) for r in db_session.query(models.Route)}
    assert pairs == {("Almora", "Dwarahat"), ("Dwarahat", "Almora")}
    assert db_session.query(models.Route).count() == 4            # 2 variants x 2 directions
    assert db_session.query(models.RouteSegment).count() == count and second.inserted == 0


def test_road_far_from_town_is_rejected(db_session, monkeypatch):
    _road_setup(db_session, monkeypatch, snap=5000)
    with pytest.raises(SourceError, match="from the nearest road"):
        roads.import_roads(db_session, "almora-dwarahat")
    assert db_session.query(models.Route).count() == 0


# ----------------------------------------------------------------- weather
def _forecast_block(times, **over):
    n = len(times)
    return {"hourly": {"time": times, "temperature_2m": [10.0] * n, "precipitation": [1.0] * n,
                       "snowfall": [0.0] * n, "wind_speed_10m": [5.0] * n, "weather_code": [3] * n,
                       "visibility": [None] * n, **over}}


def test_weather_labels_future_hours_as_forecast_and_repeats_cleanly(db_session, monkeypatch):
    add_corridor(db_session)
    now = now_ist().replace(minute=0, second=0, microsecond=0)
    times = [(now + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in (-1, 2)]
    monkeypatch.setattr(weather, "http", lambda *a, **k: Reply(_forecast_block(times)))
    weather.import_weather(db_session)
    again = weather.import_weather(db_session)
    past, future = db_session.query(models.WeatherObservation).order_by(models.WeatherObservation.timestamp)
    assert (past.data_class, future.data_class) == (ESTIMATED, FORECAST)
    assert past.visibility_km is None                            # was silently 10 km before
    assert again.inserted == 0 and again.unchanged == 2


def test_weather_skips_hours_the_model_has_not_produced(db_session, monkeypatch):
    add_corridor(db_session)
    monkeypatch.setattr(weather, "http", lambda *a, **k: Reply(_forecast_block(
        ["2026-01-01T00:00", "2026-01-01T01:00"], temperature_2m=[5.0, None], precipitation=[0.0, None])))
    run = weather.import_weather(db_session)
    assert (run.inserted, run.rejected) == (1, 1)


# ----------------------------------------------------------------- official warnings
def _cap(code="45", status="Actual", kind="Alert"):
    return f"""<cap:alert xmlns:cap="urn:oasis:names:tc:emergency:cap:1.2"><cap:sender>Test-SDMA</cap:sender>
      <cap:sent>2026-07-01T10:00:00+05:30</cap:sent><cap:status>{status}</cap:status><cap:msgType>{kind}</cap:msgType>
      <cap:references>IMD-Test,1,x</cap:references><cap:info><cap:language>en-IN</cap:language><cap:event>Heavy Rain</cap:event>
      <cap:severity>Severe</cap:severity><cap:effective>2026-07-01T04:30:00+00:00</cap:effective>
      <cap:expires>2026-07-01T13:00:00+05:30</cap:expires><cap:headline>Test only</cap:headline><cap:area><cap:geocode>
      <cap:valueName>LGD District Code</cap:valueName><cap:value>{code}</cap:value></cap:geocode></cap:area></cap:info></cap:alert>"""


def test_cap_alert_is_matched_by_district_code_and_converted_to_ist():
    alert = warnings_feed.parse_alert(_cap())
    assert alert["districts"] == ",Almora," and alert["sender"] == "IMD-Test via Test-SDMA"
    assert alert["effective_at"] == datetime(2026, 7, 1, 10, 0)
    assert warnings_feed.parse_alert(_cap(code="999")) is None
    assert warnings_feed.parse_alert(_cap(status="Exercise")) is None
    assert warnings_feed.parse_alert(_cap(kind="Cancel"))["expires_at"] == datetime(2026, 7, 1, 10, 0)


@pytest.mark.parametrize("listing", [[], [{"identifier": 1, "alert_source": "IMD"}]])
@pytest.mark.usefixtures("feeds_permitted")
def test_unreadable_warning_feed_is_a_failure_not_an_all_clear(db_session, monkeypatch, listing):
    """No alerts at all, or none that parse: existing warnings must stay in force."""
    monkeypatch.setattr(warnings_feed, "http", lambda m, url, params=None, **k:
                        Reply(text="<broken") if params else Reply(listing))
    db_session.add(models.OfficialWarning(event="Rain", source="ndma_sachet", external_id="old",
                                          expires_at=now_ist() + timedelta(hours=5)))
    db_session.commit()
    with pytest.raises(SourceError):
        warnings_feed.import_warnings(db_session)
    assert db_session.query(models.OfficialWarning).one().expires_at > now_ist()
    assert db_session.query(models.ImportRun).one().status == "failed"


@pytest.mark.usefixtures("feeds_permitted")
def test_one_unreadable_alert_makes_the_run_partial_not_silent(db_session, monkeypatch):
    listing = [{"identifier": 1, "alert_source": "Uttarakhand SDMA"}, {"identifier": 2, "alert_source": "IMD"},
               {"identifier": 3, "alert_source": "Punjab SDMA"}]
    texts = {"1": _cap(), "2": "<broken"}
    monkeypatch.setattr(warnings_feed, "http", lambda m, url, params=None, **k:
                        Reply(text=texts[params["identifier"]]) if params else Reply(listing))
    run = warnings_feed.import_warnings(db_session)
    assert (run.status, run.inserted, run.rejected) == ("partial", 1, 1)


# ----------------------------------------------------------------- PWD closures
def test_pwd_parser_keeps_kumaun_rows_and_drops_personal_details():
    records, total, rejected = closures.parse_dashboard(PWD_HTML)
    assert (total, len(records), rejected) == (4, 2, 1)
    opened, shut = records
    assert opened["km_text"] == "1, 2"
    assert opened["status"] == "open" and opened["opened_at"] == datetime(2026, 7, 1, 12)
    assert shut["district"] == "Nainital" and shut["opened_at"] is None
    assert shut["expected_open_at"] == datetime(2026, 7, 20, 12)
    assert "Officer" not in str(records) and "0100000001" not in str(records)


def test_pwd_layout_change_is_an_error_not_garbage():
    with pytest.raises(SourceError, match="layout changed"):
        closures.parse_dashboard(PWD_HTML.replace("<th>District</th>", "<th>Zone</th>"))


@pytest.mark.usefixtures("feeds_permitted")
def test_reopened_road_updates_the_same_record(db_session, monkeypatch):
    page = {"html": PWD_HTML}
    monkeypatch.setattr(closures, "http", lambda *a, **k: Reply(text=page["html"]))
    closures.import_closures(db_session)
    page["html"] = PWD_HTML.replace("<td>Closed</td>", "<td>Opened for Traffic</td>")
    run = closures.import_closures(db_session)
    assert db_session.query(models.RoadClosure).count() == 2
    assert run.updated == 1
    assert {c.status for c in db_session.query(models.RoadClosure)} == {"open"}


# ----------------------------------------------------------------- matching
def _closure(db, name, road_type="SH", district="Almora", **over):
    row = models.RoadClosure(road_name=name, road_type=road_type, district=district, status="open", dataset=PILOT,
                             source="pwd_uk", external_id=name + road_type, closed_at=datetime(2026, 7, 1), **over)
    db.add(row)
    db.commit()
    return row


@pytest.mark.parametrize("name, road_type, district, segments", [
    ("Almora Dwarahat state highway", "SH", "Almora", {1}),      # SH must not land on the NH109 segment
    ("Almora Dwarahatt national highway", "NH", "Almora", {0}),  # spelling drift tolerated
    ("Almora Elsewhere state highway", "SH", "Almora", set()),   # one shared town is not enough
    ("Almora Dwarahat state highway", "SH", "Nainital", set()),
    ("Almora Dwarahat village road", "VR", "Almora", set()),
])
@pytest.mark.usefixtures("feeds_permitted")
def test_closure_matching_rules(db_session, name, road_type, district, segments):
    add_corridor(db_session)
    _closure(db_session, name, road_type, district)
    matching.rebuild(db_session)
    matching.rebuild(db_session)                                 # rebuilding must not accumulate
    links = db_session.query(models.SegmentLink).all()
    found = [db_session.get(models.RouteSegment, link.segment_id).segment_index for link in links]
    assert sorted(found) == sorted(segments)


@pytest.mark.usefixtures("feeds_permitted")
def test_parallel_road_sharing_only_its_ends_is_not_linked(db_session):
    """Seen in real data: a district road Kosi - Bagwali - Binta is not the Someshwar highway."""
    add_corridor(db_session)
    db_session.add(models.Place(name="Faraway", place_type="village", latitude=29.65, longitude=79.70,
                                district="Almora", dataset=PILOT))
    db_session.commit()
    _closure(db_session, "Almora Faraway Dwarahat motor road", "MDR")
    matching.rebuild(db_session)
    assert db_session.query(models.SegmentLink).count() == 0


@pytest.mark.usefixtures("feeds_permitted")
def test_closure_with_coordinates_links_only_the_nearest_segment(db_session):
    add_corridor(db_session)
    _closure(db_session, "Unnamed", "VR", latitude=29.62, longitude=79.601)
    matching.rebuild(db_session)
    link = db_session.query(models.SegmentLink).one()
    assert db_session.get(models.RouteSegment, link.segment_id).segment_index == 0


# ----------------------------------------------------------------- migration
def _old_database(path):
    """The pre-migration schema for a few tables, with rows like the shipped database's."""
    from sqlalchemy import create_engine, text
    from backend.database import Base
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    old = {"routes": "id INTEGER PRIMARY KEY, origin VARCHAR, destination VARCHAR",
           "community_reports": "id INTEGER PRIMARY KEY, source VARCHAR, description TEXT",
           "vehicle_availability": "id INTEGER PRIMARY KEY, source VARCHAR"}
    with engine.begin() as c:
        for table, columns in old.items():
            c.execute(text(f"DROP TABLE {table}"))
            c.execute(text(f"CREATE TABLE {table} ({columns})"))
        c.execute(text("INSERT INTO routes VALUES (1,'A','B')"))
        c.execute(text("INSERT INTO community_reports VALUES (1,'community_report','x'),(2,'app_user','y')"))
        c.execute(text("INSERT INTO vehicle_availability VALUES (1,'real_schedule')"))
    return engine


def test_migration_backs_up_preserves_rows_and_labels_them(tmp_path):
    from sqlalchemy import text
    from backend.migrate_real_data import migrate
    engine = _old_database(tmp_path / "old.db")
    first, second = migrate(engine), migrate(engine)
    assert first["backup"].exists() and first["columns"] > 0
    assert second == {"backup": None, "tables": [], "columns": 0, "labelled": 0}
    with engine.connect() as c:
        assert c.execute(text("SELECT origin, dataset, data_class FROM routes")).one() == ("A", DEMO, "synthetic")
        assert c.execute(text("SELECT dataset FROM community_reports ORDER BY id")).scalars().all() == [DEMO, PILOT]
        # "real_schedule" never cited a source, so it must not be served as pilot data
        assert c.execute(text("SELECT dataset, data_class FROM vehicle_availability")).one() == (DEMO, "estimated")
    engine.dispose()
