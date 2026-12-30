"""Field-collection CSVs: validation, duplicates, corrections and templates."""
import pytest

from backend import models
from backend.ingestion.common import SourceError
from backend.ingestion.csv_import import KINDS, TEMPLATE_DIR, import_csv, template_text
from tests.helpers import add_corridor

BUS = "service_date,operator,origin,destination,scheduled_departure,status,observer_code,actual_departure,scheduled_arrival,actual_arrival,note\n"
TAXI = "observed_at,origin,destination,stand,departed,observer_code,vehicles_waiting,wait_minutes,fare_inr,operator\n"


@pytest.fixture
def load(db_session, tmp_path):
    add_corridor(db_session)

    def _load(kind, content, **options):
        path = tmp_path / f"{kind}.csv"
        path.write_text(content, encoding="utf-8")
        return import_csv(db_session, kind, path, **options)
    return _load


@pytest.mark.parametrize("kind", KINDS)
def test_shipped_templates_match_the_schema_and_contain_no_records(kind, load):
    shipped = (TEMPLATE_DIR / f"{kind}.csv").read_text(encoding="utf-8")
    assert shipped == template_text(kind)
    _, valid, errors = load(kind, shipped, dry_run=True)
    assert (valid, errors) == (0, [])


def test_reimport_and_correction_do_not_duplicate(db_session, load):
    row = "2026-07-01,Test Op,Almora,Dwarahat,08:00,completed,OBS1,{},,09:50,\n"
    load("bus_observations", BUS + row.format("08:10"))
    run, _, _ = load("bus_observations", BUS + row.format("08:10"))
    assert run.inserted == 0
    load("bus_observations", BUS + row.format("08:25"))
    trip = db_session.query(models.TransitTrip).one()
    assert trip.actual_departure_datetime.minute == 25 and trip.data_class == "measured"
    assert db_session.query(models.TransitObservation).count() == 2


def test_one_sighting_does_not_create_a_daily_service(db_session, load):
    load("bus_observations", BUS + "2026-07-01,Test Op,Almora,Dwarahat,08:00,completed,OBS1,08:10,,,\n")
    assert db_session.query(models.TransitSchedule).one().status == "observed_only"


def test_arrival_after_midnight(db_session, load):
    load("bus_observations", BUS + "2026-07-01,Test Op,Almora,Dwarahat,22:00,completed,OBS1,22:10,,01:30,\n")
    assert db_session.query(models.TransitTrip).one().actual_arrival_datetime.day == 2


def test_any_bad_row_rejects_the_file_with_line_numbers(db_session, load):
    content = "# comment\n" + TAXI + (
        "2026-07-01 08:00,Almora,Dwarahat,Stand,yes,OBS1,2,15,,\n"
        "2026-07-01 09:00,Almora,Atlantis,Stand,yes,OBS1,2,15,,\n"
        "2026-07-01 10:00,Almora,Dwarahat,Stand,yes,9000000000,2,900,,\n"
        "2026-07-01 08:00,Almora,Dwarahat,Stand,yes,OBS1,2,15,,\n"
        "2999-01-01 08:00,Almora,Dwarahat,Stand,no,OBS1,2,,,\n")
    run, valid, errors = load("taxi_observations", content)
    assert run is None and valid == 1 and db_session.query(models.TaxiObservation).count() == 0
    assert [e.split(":")[0] for e in errors] == ["line 4", "line 5", "line 6", "line 7"]
    assert "not a mapped Kumaun place" in errors[0] and "phone number" in errors[1]
    assert "duplicates line 3" in errors[2] and "future" in errors[3]
    run, _, _ = load("taxi_observations", content, skip_invalid=True)
    assert run.status == "partial" and db_session.query(models.TaxiObservation).count() == 1


def test_dry_run_writes_nothing(db_session, load):
    run, valid, _ = load("taxi_observations", TAXI + "2026-07-01 08:00,Almora,Dwarahat,S,no,OBS1,0,,,\n", dry_run=True)
    assert run is None and valid == 1 and db_session.query(models.TaxiObservation).count() == 0


def test_missing_column_is_named(load):
    with pytest.raises(SourceError, match="observer_code"):
        load("taxi_observations", "observed_at,origin,destination,stand,departed\n")


def test_closure_is_official_only_with_authority_and_document(db_session, load):
    head = "road_name,district,status,closed_at,observer_code,issuing_authority,document_ref\n"
    load("road_closures", head + "Road A,Almora,closed,2026-07-01 08:00,OBS1,District Office,Order 1\n"
                                 "Road B,Almora,closed,2026-07-01 08:00,OBS1,District Office,\n")
    status = {c.road_name: c.verification_status for c in db_session.query(models.RoadClosure)}
    assert status == {"Road A": "official", "Road B": "unverified"}


def test_consent_and_reuse_permission_are_enforced(load):
    _, valid, errors = load("providers", "name,service_type,latitude,longitude,phone,district,consent_to_list\n"
                                         "X,mechanic,29.6,79.6,1,Almora,no\n")
    assert valid == 0 and "consent" in errors[0]
    _, valid, errors = load("landslides", "event_date,latitude,longitude,document_ref,reuse_permitted\n"
                                          "2020-08-01,29.6,79.6,doc,no\n")
    assert valid == 0 and "reuse_permitted" in errors[0]


# ----------------------------------------------------------------- the older form importer
def test_form_importer_keeps_report_time_and_skips_rows_already_in_the_shipped_db(db_session, tmp_path, monkeypatch):
    from sqlalchemy import text
    from scripts import import_community_reports as form
    add_corridor(db_session)
    monkeypatch.setattr(form, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(db_session, "close", lambda: None)
    path = tmp_path / "form.csv"
    path.write_text("Timestamp,What did you see?,Where?\n2026-07-01 07:35:12,Test bus,Almora\n"
                    "05/07/2026 07:35,Test bus,Almora\nsoon,Test bus,Almora\n", encoding="utf-8")
    form.main(str(path))
    report = db_session.query(models.CommunityReport).one()      # ambiguous and unreadable dates rejected
    assert report.created_at.isoformat() == "2026-07-01T07:35:12" and report.dataset == "pilot"
    db_session.execute(text("UPDATE community_reports SET created_at = '2026-07-01 07:35:12'"))
    db_session.commit()
    form.main(str(path))
    assert db_session.query(models.CommunityReport).count() == 1


def test_provider_check_must_identify_exactly_one_provider(db_session, load):
    from backend.ingestion.csv_import import visit_list
    head = "name,service_type,latitude,longitude,phone,district,consent_to_list\n"
    load("providers", head + "A,mechanic,29.6,79.6,1,Almora,yes\nB,mechanic,29.6,79.6,1,Almora,yes\n")
    second = db_session.query(models.ServiceProvider).filter_by(name="B").one()
    assert f"{second.id},B,mechanic,Almora" in visit_list(db_session, "Almora")
    check = "provider_ref,observed_at,available,observer_code,response_minutes\n{},2026-07-01 10:00,yes,OBS1,12\n"
    load("provider_observations", check.format(second.id))
    assert db_session.query(models.ProviderObservation).one().provider_id == second.id
    with pytest.raises(SourceError, match="several providers"):     # both came from the same file
        load("provider_observations", check.format(second.source_ref))
    with pytest.raises(SourceError, match="no provider"):
        load("provider_observations", check.format(99999))
