"""Moving local data to the hosted database. Runs on SQLite, and on Postgres with PAHADLINK_TEST_POSTGRES."""
from types import SimpleNamespace

import pytest
from sqlalchemy import Column, MetaData, String, Table, create_engine, event, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from backend import models as m
from backend.database import Base
from backend.ingestion.csv_import import KINDS, import_csv
from backend.provenance import DEMO, PILOT, SIMULATED, now_ist
from scripts import copy_to_hosted as tool
from tests.helpers import add_corridor, add_weather


@pytest.fixture
def local(tmp_path):
    """A local SQLite database holding one real corridor and one demo route."""
    path = tmp_path / "local data #1.db"            # characters that would break a file: URI
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    db.path = path
    db.demo_route = add(db, m.Route(origin="Fake", destination="Road", dataset=DEMO))
    db.demo_segment = add(db, m.RouteSegment(route_id=db.demo_route.id, dataset=DEMO))
    add_corridor(db)
    db.route = db.query(m.Route).filter_by(dataset=PILOT).one()
    db.segment = db.query(m.RouteSegment).filter_by(dataset=PILOT).first()
    yield db
    db.close()
    engine.dispose()


def add(db, row):
    db.add(row)
    db.commit()
    return row


def run(local, engine):
    """Copies, and returns (counts, printed text)."""
    lines = []
    return tool.copy(tool.open_source(local.path), engine, report=lines.append), "\n".join(lines)


def everything(engine):
    with engine.connect() as conn:
        return {t.name: conn.execute(select(func.count()).select_from(t)).scalar()
                for t in Base.metadata.sorted_tables}


def test_pilot_rows_arrive_unchanged(local, db_engine, db_session):
    add_weather(local, hours=range(3))
    counts, _ = run(local, db_engine)
    assert (counts["routes"], counts["route_segments"], counts["weather_observations"]) == (1, 2, 3)
    for table in (m.Route.__table__, m.RouteSegment.__table__, m.WeatherObservation.__table__):
        wanted = local.execute(select(table).where(table.c.dataset == PILOT).order_by(table.c.id)).all()
        assert db_session.execute(select(table).order_by(table.c.id)).all() == wanted


def test_demo_rows_and_everything_derived_from_them_stay_behind(local, db_engine, db_session):
    demo_closure = add(local, m.RoadClosure(road_name="Fake", dataset=DEMO))
    demo_place = add(local, m.Place(name="Nowhere", dataset=DEMO))
    real_closure = add(local, m.RoadClosure(road_name="Real", dataset=PILOT))
    place = local.query(m.Place).filter_by(dataset=PILOT).first()
    local.add_all([
        m.SegmentLink(segment_id=local.demo_segment.id, kind="closure", record_id=real_closure.id),
        m.SegmentLink(segment_id=local.segment.id, kind="closure", record_id=demo_closure.id),
        m.SegmentLink(segment_id=local.segment.id, kind="closure", record_id=real_closure.id, basis="keep"),
        m.RoutePlace(route_id=local.demo_route.id, place_id=place.id),
        m.RoutePlace(route_id=local.route.id, place_id=demo_place.id),
        m.RoutePlace(route_id=local.route.id, place_id=place.id, km=1.5)])
    local.commit()
    _, printed = run(local, db_engine)
    assert [link.basis for link in db_session.query(m.SegmentLink)] == ["keep"]
    assert [p.km for p in db_session.query(m.RoutePlace)] == [1.5]
    assert "skipped 1: no copied route_segments row for segment_id" in printed
    assert "skipped 1: its closure or landslide is not copied" in printed


def test_row_marked_pilot_but_labelled_simulated_is_not_copied(local, db_engine, db_session):
    add(local, m.ServiceProvider(name="Invented", dataset=PILOT, data_class=SIMULATED))
    run(local, db_engine)
    assert db_session.query(m.ServiceProvider).count() == 0


FIELD_SHEETS = {
    "bus_timetable": "operator,origin,destination,days,departure_time,document_ref,document_date\n"
                     "Op,Almora,Dwarahat,daily,08:00,Notice 1,2026-07-01\n",
    "bus_observations": "service_date,operator,origin,destination,scheduled_departure,status,observer_code,"
                        "actual_departure,actual_arrival\n"
                        "2026-07-01,Op,Almora,Dwarahat,08:00,completed,OBS1,08:10,10:00\n",
    "taxi_observations": "observed_at,origin,destination,stand,departed,observer_code\n"
                         "2026-07-01 08:00,Almora,Dwarahat,Stand,no,OBS1\n",
    "road_closures": "road_name,district,status,closed_at,observer_code\nRoad,Almora,closed,2026-07-01 08:00,OBS1\n",
    "community_reports": "observed_at,origin,destination,report_type,description,observer_code\n"
                         "2026-07-01 08:00,Almora,Dwarahat,fog,thick,OBS1\n",
    "providers": "name,service_type,latitude,longitude,phone,district,consent_to_list\n"
                 "Garage,mechanic,29.6,79.6,1,Almora,yes\n",
    "provider_observations": "provider_ref,observed_at,available,observer_code\n1,2026-07-01 10:00,yes,OBS1\n",
    "landslides": "event_date,latitude,longitude,document_ref,reuse_permitted\n2020-08-01,29.6,79.6,doc,yes\n",
}


def test_every_kind_of_field_record_reaches_the_beta(local, tmp_path, db_engine, db_session):
    """Field data is typed in by hand and exists nowhere else, so losing it here would be easy to miss."""
    assert set(FIELD_SHEETS) == set(KINDS)
    for kind, content in FIELD_SHEETS.items():
        path = tmp_path / f"ramesh_{kind}.csv"
        path.write_text(content, encoding="utf-8")
        assert import_csv(local, kind, path)[2] == [], kind
    run(local, db_engine)
    labelled = [t for t in tool.tables() if "dataset" in t.c]
    for table in labelled:
        real = select(func.count()).select_from(table).where(table.c.dataset == PILOT)
        assert db_session.execute(real).scalar() == local.execute(real).scalar(), table.name
        assert not [r for r in db_session.execute(select(table.c.source_ref)) if "ramesh" in (r[0] or "")]
    assert db_session.query(m.TransitObservation).count() == 2         # departure and arrival


def test_bus_seen_at_a_stop_that_is_not_copied_is_skipped(local, tmp_path, db_engine, db_session):
    """Clearing the stop would turn it into an arrival at the end of the route."""
    path = tmp_path / "bus.csv"
    path.write_text(FIELD_SHEETS["bus_observations"], encoding="utf-8")
    import_csv(local, "bus_observations", path)
    stop = add(local, m.TransitStop(stop_name="Fake", dataset=DEMO))
    local.query(m.TransitObservation).filter_by(observation_type="arrival").one().stop_id = stop.id
    local.commit()
    run(local, db_engine)
    assert [o.observation_type for o in db_session.query(m.TransitObservation)] == ["departure"]


@pytest.mark.parametrize("parent", ["demo", "missing", "none"])
def test_child_without_its_required_parent_is_skipped_not_orphaned(local, db_engine, db_session, parent):
    route_id = {"demo": local.demo_route.id, "missing": 9999, "none": None}[parent]
    add(local, m.RouteSegment(route_id=route_id, dataset=PILOT))
    _, printed = run(local, db_engine)
    assert {s.route_id for s in db_session.query(m.RouteSegment)} == {local.route.id}
    assert "skipped 1: no copied routes row for route_id" in printed


def test_skipping_a_parent_skips_its_grandchildren(local, db_engine, db_session):
    operator = add(local, m.TransitOperator(name="Fake buses", dataset=DEMO))
    route = add(local, m.TransitRoute(operator_id=operator.id, dataset=PILOT))
    schedule = add(local, m.TransitSchedule(route_id=route.id, dataset=PILOT))
    add(local, m.TransitTrip(schedule_id=schedule.id, dataset=PILOT))
    run(local, db_engine)
    counts = everything(db_engine)
    assert not (counts["transit_routes"] or counts["transit_schedules"] or counts["transit_trips"])


def test_only_listed_optional_links_are_cleared(local, db_engine, db_session):
    add(local, m.CommunityReport(route_id=local.demo_route.id, report_type="fog", source="form", dataset=PILOT))
    _, printed = run(local, db_engine)
    assert db_session.query(m.CommunityReport).one().route_id is None
    assert "1 optional links cleared" in printed


def test_a_not_null_link_is_never_cleared_even_if_listed_as_optional(local, monkeypatch):
    table = m.CommunityReport.__table__
    monkeypatch.setattr(table.c.route_id, "nullable", False)
    row = {"id": 1, "route_id": 9999, "segment_id": None, "source": "form", "data_class": None}
    assert tool.prepare(table, row, {"routes": {1}})[:2] == (None, "no copied routes row for route_id")


def test_route_numbers_without_a_foreign_key_cannot_dangle(local, db_engine, db_session):
    """Otherwise a route added later could be given the demo route's number and inherit its incident."""
    add(local, m.Incident(route_id=local.demo_route.id, severity=5, dataset=PILOT))
    add(local, m.Incident(route_id=None, severity=4, dataset=PILOT))
    add(local, m.Incident(route_id=local.route.id, severity=2, dataset=PILOT))
    run(local, db_engine)
    assert [i.route_id for i in db_session.query(m.Incident)] == [local.route.id]


def test_every_link_in_the_schema_is_covered():
    """A new table or column must be handled on purpose. Unlisted links are required by default."""
    order = [t.name for t in tool.tables()]
    for table in tool.tables():
        for parent in tool.links(table).values():
            assert order.index(parent) < order.index(table.name), (table.name, parent)
        guessed = {c.name for c in table.c if c.name.endswith("_id")} - {"external_id", "user_id", "record_id"}
        assert guessed == set(tool.links(table)), table.name
    assert order.index("road_closures") < order.index("segment_links")        # found through record_id,
    assert order.index("landslide_events") < order.index("segment_links")     # so not a declared link
    names = {t.name: t for t in tool.tables()}
    assert all(column in tool.links(names[table]) for table, column in tool.OPTIONAL_LINKS | tool.MAY_BE_EMPTY)


def test_private_tables_and_local_app_reports_stay_behind(local, db_engine):
    local.add_all([
        m.HelpRequest(location_lat=29.6, location_lon=79.6, problem_type="medical"), m.EmergencyEvent(status="x"),
        m.OfflineMessage(content="hi"), m.ConnectivityEvent(state="ONLINE"), m.RiskAssessment(risk_score=1),
        m.CommunityReport(report_type="landslide", description="testing", source="app_user", dataset=PILOT)])
    local.commit()
    run(local, db_engine)
    counts = everything(db_engine)
    for name in ("help_requests", "emergency_events", "offline_messages", "connectivity_events",
                 "risk_assessments", "community_reports"):
        assert counts[name] == 0, name


def test_import_history_is_filtered_and_stripped(local, db_engine, db_session):
    now = now_ist()
    for pipeline, status in (("warnings", "success"), ("weather", "failed"), ("mystery", "success"),
                             ("csv:providers", "partial")):
        local.add(m.ImportRun(pipeline=pipeline, status=status, started_at=now, finished_at=now,
                              source_ref="ramesh.csv", message="line 3: phone='9000000000'"))
    local.commit()
    run(local, db_engine)
    kept = {r.pipeline: r for r in db_session.query(m.ImportRun)}
    assert set(kept) == {"warnings", "csv:providers"}
    assert kept["warnings"].message and kept["csv:providers"].message is kept["csv:providers"].source_ref is None


def test_any_failure_leaves_the_target_empty(local, db_engine):
    """The error comes late, after routes and segments have already been sent."""
    add(local, m.TaxiObservation(origin="Almora", destination="Dwarahat", dataset=PILOT))

    def fail(conn, cursor, statement, *args):
        if statement.startswith("INSERT INTO taxi_observations"):
            raise RuntimeError("connection lost")
    event.listen(db_engine, "before_cursor_execute", fail)
    try:
        with pytest.raises(RuntimeError, match="connection lost"):
            run(local, db_engine)
    finally:
        event.remove(db_engine, "before_cursor_execute", fail)
    assert not any(everything(db_engine).values())


def test_row_count_mismatch_is_an_error(local, db_engine, monkeypatch):
    real = tool.check_and_number
    monkeypatch.setattr(tool, "check_and_number", lambda dst, table, ids: real(dst, table, ids | {999}))
    with pytest.raises(RuntimeError, match="rolled back"):
        run(local, db_engine)
    assert not any(everything(db_engine).values())


def test_target_with_any_data_is_refused_and_untouched(local, db_engine, db_session):
    add(db_session, m.CommunityReport(description="from a tester", dataset=PILOT))
    before = everything(db_engine)
    with pytest.raises(SystemExit, match="already has data .community_reports."):
        run(local, db_engine)
    assert everything(db_engine) == before


@pytest.mark.parametrize("row", [
    m.HelpRequest(location_lat=29.6, location_lon=79.6, problem_type="medical", description="from a tester"),
    m.EmergencyEvent(status="detected", description="from a tester"),
    m.OfflineMessage(content="from a tester"), m.ConnectivityEvent(state="ONLINE"),
    m.RiskAssessment(risk_score=1), m.TransitPrediction(prediction_type="eta")],
    ids=lambda row: row.__tablename__)
def test_target_holding_only_private_rows_is_refused_and_untouched(local, db_engine, db_session, row):
    """These tables are never copied, but a row in one means the beta is already in use."""
    table = row.__table__
    values = {c.name: getattr(row, c.name) for c in table.c if getattr(row, c.name) is not None}
    db_session.execute(table.insert().values(**values))
    db_session.commit()

    def contents():
        with db_engine.connect() as conn:
            return {t.name: conn.execute(select(t)).all() for t in Base.metadata.sorted_tables}
    before, lines = contents(), []
    assert len(before[table.name]) == 1
    with pytest.raises(SystemExit, match=f"already has data .{table.name}."):
        run(local, db_engine)
    tool.dry_run(tool.open_source(local.path), db_engine, report=lines.append)
    assert f"already has data ({table.name}), so a real copy would refuse to run" in lines[-1]
    assert contents() == before


def test_occupancy_check_does_not_need_an_id_column(monkeypatch):
    other = MetaData()
    notes = Table("notes", other, Column("code", String))
    monkeypatch.setattr(tool, "Base", SimpleNamespace(metadata=other))
    with create_engine("sqlite://").connect() as conn:
        assert tool.occupied(conn) == []            # table not created yet
        other.create_all(conn)
        assert tool.occupied(conn) == []
        conn.execute(notes.insert().values(code=None))
        assert tool.occupied(conn) == ["notes"]


@pytest.mark.parametrize("history", [False, True])
def test_source_without_pilot_records_is_refused(local, db_engine, history):
    """Import history alone would make the beta claim that data had been checked."""
    for table in reversed(Base.metadata.sorted_tables):
        local.execute(table.delete())
    add(local, m.Route(origin="Fake", destination="Road", dataset=DEMO))
    if history:
        now = now_ist()
        add(local, m.ImportRun(pipeline="warnings", status="success", started_at=now, finished_at=now))
    with pytest.raises(SystemExit, match="no pilot data"):
        run(local, db_engine)
    assert not any(everything(db_engine).values())
    lines = []
    assert tool.dry_run(tool.open_source(local.path), db_engine, report=lines.append)["import_runs"] == history
    assert "no pilot data to copy, so a real copy would refuse" in lines[-1]


def test_missing_or_unmigrated_source(tmp_path):
    with pytest.raises(SystemExit, match="No database"):
        tool.open_source(tmp_path / "nope.db")
    old = tmp_path / "old.db"
    old.touch()
    with pytest.raises(SystemExit, match="not been migrated"):
        tool.open_source(old)


def test_dry_run_predicts_the_copy_exactly_and_writes_nothing(local, db_engine):
    add(local, m.RouteSegment(route_id=local.demo_route.id, dataset=PILOT))       # would be skipped
    file_before, lines = local.path.read_bytes(), []
    planned = tool.dry_run(tool.open_source(local.path), db_engine, report=lines.append)
    assert not any(everything(db_engine).values())
    assert "nothing was written" in "\n".join(lines) and "skipped 1" in "\n".join(lines)
    done, printed = run(local, db_engine)
    assert planned == done and printed in "\n".join(lines)
    tool.dry_run(tool.open_source(local.path), db_engine, report=lines.append)
    assert "would refuse to run" in lines[-1]
    assert local.path.read_bytes() == file_before


def test_dry_run_works_before_the_target_has_tables(local):
    bare = create_engine("sqlite://")
    assert tool.dry_run(tool.open_source(local.path), bare, report=lambda line: None)["routes"] == 1


def test_source_is_opened_read_only(local):
    with tool.open_source(local.path).connect() as conn, pytest.raises(OperationalError, match="readonly"):
        conn.execute(m.Route.__table__.delete())


def test_new_rows_after_the_copy_get_fresh_ids(local, db_engine, db_session):
    run(local, db_engine)
    for table in tool.tables():
        top = db_session.execute(select(func.max(table.c.id))).scalar()
        if top:
            assert db_session.execute(table.insert().returning(table.c.id)).scalar() > top, table.name


def test_command_refuses_sqlite_and_hides_connection_errors(monkeypatch, local):
    with pytest.raises(SystemExit, match="Set DATABASE_URL"):
        tool.main([])
    dead = create_engine("postgresql+psycopg://user:hunter2secret@127.0.0.1:1/x", connect_args={"connect_timeout": 2})
    monkeypatch.setattr(tool, "target_engine", dead)
    with pytest.raises(SystemExit) as error:
        tool.main(["--source", str(local.path)])
    assert "OperationalError" in str(error.value) and "hunter2secret" not in str(error.value)
