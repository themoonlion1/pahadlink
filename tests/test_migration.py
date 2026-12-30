"""The schema migration, on throwaway databases only."""
import os

import pytest
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import sessionmaker

from backend import models as m
from backend.database import Base
from backend.migrate_real_data import LEGACY_RULES, migrate, missing_schema
from tests.conftest import POSTGRES

LABELS = ("dataset", "data_class", "external_id")


@pytest.fixture
def blank(tmp_path, request):
    """A database with no tables: a SQLite file, or an emptied Postgres one."""
    if POSTGRES:
        engine = request.getfixturevalue("postgres_engine")
        Base.metadata.drop_all(engine)
        yield engine
        Base.metadata.drop_all(engine)
        Base.metadata.create_all(engine)
        return
    engine = create_engine(f"sqlite:///{tmp_path / 'x.db'}")
    yield engine
    engine.dispose()


@pytest.fixture
def legacy(blank):
    """The original schema: some tables only, no labels, and a few rows."""
    old = [t for t in Base.metadata.sorted_tables if t.name in (
        "routes", "route_segments", "weather_observations", "community_reports", "help_requests",
        "service_providers", "incidents", "vehicle_availability")]
    with blank.begin() as conn:
        Base.metadata.create_all(conn, tables=old)
        for table in old:
            for index in table.indexes:
                if index.name.startswith("ux_"):
                    conn.execute(text(f"DROP INDEX {index.name}"))
            for column in LABELS:
                if column in table.c:
                    conn.execute(text(f"ALTER TABLE {table.name} DROP COLUMN {column}"))
        conn.execute(text("INSERT INTO routes (id, origin) VALUES (1, 'Almora')"))
        conn.execute(text("INSERT INTO route_segments (route_id, source) VALUES (1, 'real')"))
        conn.execute(text("INSERT INTO community_reports (source) VALUES ('app_user'), ('sample')"))
        conn.execute(text("INSERT INTO help_requests (problem_type) VALUES ('medical')"))
        conn.execute(text("INSERT INTO incidents (severity) VALUES (5)"))
        conn.execute(text("INSERT INTO service_providers (name) VALUES ('Invented garage')"))
        conn.execute(text("INSERT INTO weather_observations (source) VALUES ('open_meteo'), ('simulated')"))
        conn.execute(text("INSERT INTO vehicle_availability (source) VALUES ('real_schedule')"))
    return blank


def rows(engine, sql):
    with engine.connect() as conn:
        return [tuple(r) for r in conn.execute(text(sql))]


def test_empty_database_gets_the_full_schema_once(blank):
    """What Render's pre-deploy command does on the first deploy, and then on every later one."""
    assert len(migrate(blank)["tables"]) == len(Base.metadata.sorted_tables)
    assert missing_schema(blank) == ([], [])
    assert migrate(blank) == {"backup": None, "tables": [], "columns": 0, "labelled": 0}
    insp = inspect(blank)
    for table in Base.metadata.sorted_tables:
        assert {i.name for i in table.indexes} <= {i["name"] for i in insp.get_indexes(table.name)}, table.name
        wanted = {c.name for c in table.c if c.foreign_keys}
        assert {k["constrained_columns"][0] for k in insp.get_foreign_keys(table.name)} == wanted, table.name


def test_legacy_rows_are_kept_and_never_labelled_as_verified_real_data(legacy):
    result = migrate(legacy)
    assert result["columns"] > 0 and missing_schema(legacy) == ([], [])
    assert rows(legacy, "SELECT origin, dataset FROM routes") == [("Almora", "demo")]
    assert rows(legacy, "SELECT dataset, data_class FROM route_segments") == [("demo", "estimated")]
    assert rows(legacy, "SELECT source, dataset FROM community_reports ORDER BY source") == [
        ("app_user", "pilot"), ("sample", "demo")]
    for table in ("incidents", "service_providers", "weather_observations", "vehicle_availability"):
        assert set(rows(legacy, f"SELECT dataset FROM {table}")) == {("demo",)}, table
    assert rows(legacy, "SELECT count(*) FROM help_requests") == [(1,)]
    assert migrate(legacy)["labelled"] == 0


def test_repeat_run_leaves_labelled_rows_alone(blank):
    migrate(blank)
    db = sessionmaker(bind=blank)()
    db.add(m.Route(origin="Real", dataset="pilot", data_class="estimated"))
    db.commit()
    db.close()
    migrate(blank)
    assert rows(blank, "SELECT dataset, data_class FROM routes") == [("pilot", "estimated")]


def test_failure_part_way_changes_nothing(legacy):
    """Schema changes and labelling succeed together or not at all, on both databases."""
    before = missing_schema(legacy)

    def fail(conn, cursor, statement, *args):
        if statement.startswith("UPDATE vehicle_availability"):
            raise RuntimeError("power cut")
    event.listen(legacy, "before_cursor_execute", fail)
    with pytest.raises(RuntimeError, match="power cut"):
        migrate(legacy)
    event.remove(legacy, "before_cursor_execute", fail)
    after = missing_schema(legacy)
    assert after[0] == before[0] and [c.name for _, c in after[1]] == [c.name for _, c in before[1]]
    assert rows(legacy, "SELECT origin FROM routes") == [("Almora",)]
    assert migrate(legacy)["labelled"] == 9         # and the retry works


@pytest.mark.skipif(bool(POSTGRES), reason="Render makes the Postgres backups")
def test_sqlite_is_backed_up_before_any_change(legacy):
    backup = migrate(legacy)["backup"]
    assert backup.exists() and os.path.dirname(backup).endswith("backups")
    old = create_engine(f"sqlite:///{backup}")
    assert "dataset" not in {c["name"] for c in inspect(old).get_columns("routes")}
    assert rows(old, "SELECT origin FROM routes") == [("Almora",)]
    old.dispose()


def test_every_labelled_table_has_a_rule():
    """Without one, old rows in that table would stay unlabelled."""
    original = {r[0] for r in LEGACY_RULES}
    real_only = {"districts", "places", "official_warnings", "road_closures", "landslide_events",
                 "taxi_observations", "provider_observations"}
    assert {t.name for t in Base.metadata.sorted_tables if "dataset" in t.c} == original | real_only
