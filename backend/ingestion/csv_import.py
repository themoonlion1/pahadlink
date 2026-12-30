"""
Validated CSV import for everything that has to be collected by people.

A file is checked completely before anything is written: one bad row rejects the file and
every problem is listed with its line number (``skip_invalid`` imports the good rows).
Re-importing a file, or one that overlaps it, updates rows instead of duplicating them.

Conventions: UTF-8, first non-comment line is the header, '#' lines are ignored, times are
IST, dates are YYYY-MM-DD. ``observer_code`` is a code agreed with the team - never a
person's name or phone number.
"""
import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from backend import models
from backend.ingestion.common import SourceError, Upserter, fold, import_run
from backend.ingestion.corridors import DISTRICTS
from backend.ingestion.matching import nearest
from backend.provenance import MEASURED, OFFICIAL, PILOT, REPORTED, UNVERIFIED, VERIFIED, now_ist

SOURCE = "field_csv"
TEMPLATE_DIR = Path(__file__).resolve().parents[2] / "data" / "templates"
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


# ------------------------------------------------------------------ cell parsers
def text(v):
    return v


def provider_ref(v):
    return v.strip()


def date(v):
    return datetime.strptime(v, "%Y-%m-%d")


def moment(v):
    return datetime.strptime(v.replace("T", " "), "%Y-%m-%d %H:%M")


def clock(v):
    return datetime.strptime(v, "%H:%M").time()


def yes_no(v):
    if v.lower() not in ("yes", "no"):
        raise ValueError("must be yes or no")
    return v.lower() == "yes"


def number(low, high, whole=False):
    def parse(v):
        n = int(v) if whole else float(v)
        if not low <= n <= high:
            raise ValueError(f"must be between {low} and {high}")
        return n
    parse.hint = f"{'whole number' if whole else 'number'} {low}-{high}"
    return parse


def one_of(*options):
    def parse(v):
        if v not in options:
            raise ValueError(f"must be one of: {', '.join(options)}")
        return v
    parse.hint = " | ".join(options)
    return parse


def days(v):
    if v.lower() == "daily":
        return [None]
    out = [d.strip().lower()[:3] for d in v.split(";")]
    if any(d not in DAYS for d in out):
        raise ValueError("must be 'daily' or days like Mon;Wed;Fri")
    return [DAYS.index(d) for d in out]


text.hint, date.hint, moment.hint = "text", "YYYY-MM-DD", "YYYY-MM-DD HH:MM"
clock.hint, yes_no.hint, days.hint = "HH:MM (24 h)", "yes | no", "daily, or Mon;Wed;Fri"
provider_ref.hint = "id from: python -m scripts.ingest visit-list (or the OpenStreetMap link)"
LAT, LON = number(28.5, 31.0), number(78.5, 81.5)      # Kumaun plus a margin
DISTRICT = one_of(*DISTRICTS)


@dataclass
class Kind:
    purpose: str
    required: dict
    optional: dict
    key: tuple                      # columns identifying the same real-world record
    write: callable
    check: callable = lambda row: None
    pair: bool = field(default=False)   # has origin/destination that must be known places

    @property
    def columns(self):
        return {**self.required, **self.optional}


# ------------------------------------------------------------------ helpers for writers
class Context:
    def __init__(self, db, put, file_ref):
        self.db, self.put, self.ref, self.now = db, put, file_ref, now_ist()

    def meta(self, row, **over):
        return {"data_class": REPORTED, "verification_status": UNVERIFIED,
                "source_ref": row.get("document_ref") or self.ref, **over}

    def operator(self, name, kind):
        op = self.put(models.TransitOperator, SOURCE, fold(name), name=name, operator_type=kind,
                      **self.meta({}))
        self.db.flush()
        return op

    def transit_route(self, row, route_type, service="Bus"):
        op = self.operator(row["operator"], "government_bus" if route_type == "scheduled" else "shared_taxi")
        name = row.get("service_name") or f"{row['origin']}-{row['destination']} {service}"
        route = self.put(
            models.TransitRoute, SOURCE, "|".join(map(fold, (row["operator"], row["origin"], row["destination"]))),
            operator_id=op.id, name=name, origin=row["origin"], destination=row["destination"],
            route_type=route_type, **self.meta({}))
        self.db.flush()
        return route

    def corridor(self, row):
        return self.db.query(models.Route).filter_by(
            origin=row["origin"], destination=row["destination"], dataset=PILOT
        ).order_by(models.Route.id).first()

    def segment_near(self, route, lat, lon, limit_km=2.0):
        if not route or lat is None or lon is None:
            return None
        segs = self.db.query(models.RouteSegment).filter_by(route_id=route.id).all()
        dist, seg, _ = nearest([(s, json.loads(s.geometry)) for s in segs if s.geometry], lat, lon)
        return seg.id if dist <= limit_km else None


# ------------------------------------------------------------------ writers
def write_timetable(ctx, row, ext):
    route = ctx.transit_route(row, "scheduled")
    for day in row["days"]:
        ctx.put(models.TransitSchedule, SOURCE, f"{ext}|{day}", route_id=route.id, day_of_week=day,
                scheduled_departure_time=datetime.combine(row["document_date"], row["departure_time"]),
                status="active", observed_at=row["document_date"],
                **ctx.meta(row, verification_status=VERIFIED if row["checked_at_stand_on"] else UNVERIFIED))


def _near(day, t, reference=None):
    """Put a clock time on a date, rolling past midnight when it would precede reference."""
    if t is None:
        return None
    stamp = datetime.combine(day, t)
    if reference and stamp < reference - timedelta(hours=6):
        stamp += timedelta(days=1)
    return stamp


def _trip_times(row):
    planned = _near(row["service_date"], row["scheduled_departure"])
    left = _near(row["service_date"], row["actual_departure"], planned)
    due = _near(row["service_date"], row["scheduled_arrival"], planned)
    arrived = _near(row["service_date"], row["actual_arrival"], left or planned)
    return planned, left, due, arrived


def check_bus(row):
    planned, left, _, arrived = _trip_times(row)
    if row["status"] == "completed" and not left:
        return "a completed trip needs actual_departure"
    if row["status"] != "completed" and (left or arrived):
        return f"a {row['status']} trip cannot have actual times"
    if left and arrived and arrived <= left:
        return "actual_arrival is not after actual_departure"
    if left and left - planned < timedelta(hours=-1):
        return "actual_departure is over an hour before the scheduled time"
    if (arrived or left or planned) > now_ist():
        return "trip is in the future"


def write_bus(ctx, row, ext):
    route = ctx.transit_route(row, "scheduled")
    planned, left, due, arrived = _trip_times(row)
    schedule = next((s for s in ctx.db.query(models.TransitSchedule).filter_by(
        route_id=route.id, status="active") if s.scheduled_departure_time.time() == planned.time()
        and s.day_of_week in (None, planned.weekday())), None)
    if schedule is None:
        # Seeing a bus once does not prove a daily service, so this is never offered as a
        # "next departure"; it only anchors the trip to its route.
        schedule = ctx.put(models.TransitSchedule, SOURCE, f"observed|{route.id}|{planned:%H:%M}",
                           route_id=route.id, scheduled_departure_time=planned.replace(year=2000, month=1, day=1),
                           status="observed_only", **ctx.meta({}))
    ctx.db.flush()
    meta = ctx.meta(row, data_class=MEASURED)
    trip = ctx.put(models.TransitTrip, SOURCE, ext, schedule_id=schedule.id, status=row["status"],
                   scheduled_departure_datetime=planned, actual_departure_datetime=left,
                   scheduled_arrival_datetime=due, actual_arrival_datetime=arrived,
                   observed_at=arrived or left or planned, **meta)
    ctx.db.flush()
    for what, when in (("departure", left), ("arrival", arrived)):
        if when:
            ctx.put(models.TransitObservation, SOURCE, f"{ext}|{what}", trip_id=trip.id,
                    route_id=route.id, observed_time=when, observed_at=when,
                    observation_type=what, note=row["note"], confidence=None, **meta)


def check_taxi(row):
    if row["observed_at"] > now_ist():
        return "observed_at is in the future"
    if row["departed"] and row["wait_minutes"] is None:
        return "departed=yes needs wait_minutes"


def write_taxi(ctx, row, ext):
    ctx.put(models.TaxiObservation, SOURCE, ext, data_class=MEASURED, verification_status=UNVERIFIED,
            source_ref=ctx.ref, **{k: row[k] for k in (
                "origin", "destination", "stand", "observed_at", "vehicles_waiting", "wait_minutes",
                "departed", "fare_inr", "operator")})


def check_closure(row):
    if (row["latitude"] is None) != (row["longitude"] is None):
        return "give both latitude and longitude, or neither"
    if row["status"] == "open" and not row["opened_at"]:
        return "status=open needs opened_at"
    if row["opened_at"] and row["opened_at"] < row["closed_at"]:
        return "opened_at is before closed_at"


def write_closure(ctx, row, ext):
    official = bool(row["issuing_authority"] and row["document_ref"])
    ctx.put(models.RoadClosure, SOURCE, ext, department=row["issuing_authority"], observed_at=row["closed_at"],
            **ctx.meta(row, verification_status=OFFICIAL if official else UNVERIFIED),
            **{k: row[k] for k in ("road_name", "road_type", "district", "km_text", "status", "closed_at",
                                   "opened_at", "reason", "latitude", "longitude")})


def write_report(ctx, row, ext):
    route = ctx.corridor(row)
    ctx.put(models.CommunityReport, SOURCE, ext, route_id=route.id if route else None,
            segment_id=ctx.segment_near(route, row["latitude"], row["longitude"]),
            report_type=row["report_type"], severity=row["severity"], confidence=None,
            description=" at ".join(v for v in (row["description"], row["place"]) if v),
            observed_at=row["observed_at"], created_at=row["observed_at"], **ctx.meta(row))


def check_consent(row):
    if not row["consent_to_list"]:
        return "consent_to_list must be yes before a provider is imported"


def write_provider(ctx, row, ext):
    ctx.put(models.ServiceProvider, SOURCE, ext, is_verified=bool(row["checked_on"]), subtype=row["service_type"],
            availability=row["opening_hours"], observed_at=row["checked_on"],
            **ctx.meta(row, verification_status=VERIFIED if row["checked_on"] else UNVERIFIED),
            **{k: row[k] for k in ("name", "service_type", "latitude", "longitude", "phone", "district", "address")})


def write_provider_check(ctx, row, ext):
    P, ref = models.ServiceProvider, row["provider_ref"]
    # Providers added by CSV all share one source_ref, so the id is the main key.
    match = P.id == int(ref) if ref.isdigit() else P.source_ref == ref
    found = ctx.db.query(P).filter(P.dataset == PILOT, match).limit(2).all()
    if len(found) != 1:
        raise ValueError(f"provider_ref '{ref}' matches {'several providers' if found else 'no provider'}; "
                         "use the id from: python -m scripts.ingest visit-list")
    provider = found[0]
    ctx.put(models.ProviderObservation, SOURCE, ext, provider_id=provider.id, observed_at=row["observed_at"],
            available=row["available"], response_minutes=row["response_minutes"], note=row["note"],
            data_class=MEASURED, verification_status=UNVERIFIED, source_ref=ctx.ref)


def check_landslide(row):
    if not row["reuse_permitted"]:
        return "reuse_permitted must be yes (check the publisher's terms first)"


def write_landslide(ctx, row, ext):
    ctx.put(models.LandslideEvent, SOURCE, ext, observed_at=row["event_date"], **ctx.meta(row),
            **{k: row[k] for k in ("event_date", "latitude", "longitude", "location_accuracy_km",
                                   "district", "trigger", "description")})


# ------------------------------------------------------------------ schemas
OBSERVER = {"observer_code": text}
PAIR = {"origin": text, "destination": text}
KINDS = {
    "bus_timetable": Kind(
        "Scheduled departures copied from a depot notice or a timetable you are authorised to use",
        {"operator": text, **PAIR, "days": days, "departure_time": clock,
         "document_ref": text, "document_date": date},
        {"service_name": text, "checked_at_stand_on": date},
        ("operator", "origin", "destination", "departure_time"), write_timetable, pair=True),
    "bus_observations": Kind(
        "One bus trip seen at the stand: scheduled and actual times",
        {"service_date": date, "operator": text, **PAIR, "scheduled_departure": clock,
         "status": one_of("completed", "cancelled", "not_seen"), **OBSERVER},
        {"actual_departure": clock, "scheduled_arrival": clock, "actual_arrival": clock, "note": text},
        ("service_date", "operator", "origin", "destination", "scheduled_departure"),
        write_bus, check_bus, pair=True),
    "taxi_observations": Kind(
        "One wait at a shared-taxi stand",
        {"observed_at": moment, **PAIR, "stand": text, "departed": yes_no, **OBSERVER},
        {"vehicles_waiting": number(0, 200, True), "wait_minutes": number(0, 600),
         "fare_inr": number(0, 10000), "operator": text},
        ("observed_at", "origin", "destination", "stand", "observer_code"), write_taxi, check_taxi, pair=True),
    "road_closures": Kind(
        "A closure from an official notice, or seen in the field",
        {"road_name": text, "district": DISTRICT, "status": one_of("closed", "partial", "open"),
         "closed_at": moment, **OBSERVER},
        {"road_type": one_of("NH", "SH", "MDR", "ODR", "VR"), "km_text": text, "latitude": LAT, "longitude": LON,
         "opened_at": moment, "reason": text, "issuing_authority": text, "document_ref": text},
        ("road_name", "district", "closed_at"), write_closure, check_closure),
    "community_reports": Kind(
        "Something a traveller or resident saw",
        {"observed_at": moment, **PAIR, "report_type": one_of(
            "landslide", "road_blocked", "flooding", "fog", "snow", "accident", "no_service",
            "bus_seen", "taxi_seen", "other"), "description": text, **OBSERVER},
        {"severity": number(1, 5, True), "place": text, "latitude": LAT, "longitude": LON},
        ("observed_at", "origin", "destination", "report_type", "observer_code"), write_report, pair=True),
    "providers": Kind(
        "A mechanic, towing service, taxi union, clinic ... that agreed to be listed",
        {"name": text, "service_type": one_of(
            "mechanic", "puncture", "towing", "fuel", "medical", "pharmacy", "police", "fire",
            "electric_charge", "accommodation", "general"), "latitude": LAT, "longitude": LON,
         "phone": text, "district": DISTRICT, "consent_to_list": yes_no},
        {"address": text, "opening_hours": text, "checked_on": date},
        ("name", "service_type", "district"), write_provider, check_consent),
    "provider_observations": Kind(
        "A check on a listed provider: were they available, how long did they take",
        {"provider_ref": provider_ref, "observed_at": moment, "available": yes_no, **OBSERVER},
        {"response_minutes": number(0, 1440), "note": text},
        ("provider_ref", "observed_at", "observer_code"), write_provider_check),
    "landslides": Kind(
        "Historical landslides from a dataset you are permitted to reuse",
        {"event_date": date, "latitude": LAT, "longitude": LON, "document_ref": text, "reuse_permitted": yes_no},
        {"location_accuracy_km": number(0, 50), "district": DISTRICT, "trigger": text, "description": text},
        ("event_date", "latitude", "longitude"), write_landslide, check_landslide),
}
_PHONE_LIKE = re.compile(r"\d{7,}")


def read_rows(path, kind, known_places=None):
    """(valid rows as {column: parsed value}, ['line N: problem', ...])."""
    spec, rows, errors, seen = KINDS[kind], [], [], {}
    with open(path, newline="", encoding="utf-8-sig") as fh:
        lines = [(n, line) for n, line in enumerate(fh, 1) if line.strip() and not line.startswith("#")]
    reader = csv.reader(line for _, line in lines)
    header = [h.strip() for h in next(reader, [])]
    if missing := [c for c in spec.required if c not in header]:
        raise SourceError(f"{path}: missing column(s): {', '.join(missing)}")
    if unknown := [h for h in header if h not in spec.columns]:
        raise SourceError(f"{path}: unknown column(s): {', '.join(unknown)}")
    for cells in reader:
        line_no, problems = lines[reader.line_num - 1][0], []
        if not any(c.strip() for c in cells):
            continue
        if len(cells) != len(header):
            errors.append(f"line {line_no}: {len(cells)} cells but {len(header)} columns")
            continue
        raw, row = dict(zip(header, (c.strip() for c in cells))), {}
        for name, parse in spec.columns.items():
            value = raw.get(name, "")
            row[name] = None
            if value:
                try:
                    row[name] = parse(value)
                except ValueError as exc:
                    problems.append(f"{name}='{value}': {exc}")
            elif name in spec.required:
                problems.append(f"{name} is required")
        if spec.pair and known_places is not None:
            for name in ("origin", "destination"):
                if row[name]:
                    known = known_places.get(fold(row[name]))
                    if known is None:
                        problems.append(f"{name}='{row[name]}' is not a mapped Kumaun place")
                    row[name] = known or row[name]
        if row.get("observer_code") and _PHONE_LIKE.search(row["observer_code"]):
            problems.append("observer_code looks like a phone number; use a code")
        if not problems and (issue := spec.check(row)):
            problems.append(issue)
        key = tuple(fold(str(row[k])) for k in spec.key)
        if not problems and key in seen:
            problems.append(f"duplicates line {seen[key]}")
        if problems:
            errors.append(f"line {line_no}: " + "; ".join(problems))
        else:
            seen[key] = line_no
            rows.append((line_no, key, row))
    return rows, errors


def import_csv(db, kind, path, dry_run=False, skip_invalid=False):
    """Returns (ImportRun or None for a dry run, valid row count, errors)."""
    if kind not in KINDS:
        raise SourceError(f"Unknown kind '{kind}'. Known: {', '.join(KINDS)}")
    places = {fold(p.name): p.name for p in db.query(models.Place).filter(
        models.Place.place_type.in_(("city", "town", "village")))} if KINDS[kind].pair else None
    if places is not None and not places:
        raise SourceError("Import places first, so origins and destinations can be checked.")
    rows, errors = read_rows(path, kind, places)
    if dry_run or (errors and not skip_invalid):
        return None, len(rows), errors
    with import_run(db, f"csv:{kind}", SOURCE, Path(path).name) as run:
        # Rows are shown to users with their source_ref, and a file name can identify the collector.
        # The name is kept in import_runs only.
        ctx = Context(db, Upserter(db, run), f"csv:{kind}")
        run.fetched, run.rejected = len(rows) + len(errors), len(errors)
        for line_no, key, row in rows:
            ext = kind + "|" + hashlib.sha256("|".join(key).encode()).hexdigest()[:20]
            try:
                KINDS[kind].write(ctx, row, ext)
            except ValueError as exc:
                raise SourceError(f"line {line_no}: {exc}") from exc
        if errors:
            run.status, run.message = "partial", "\n".join(errors)[:2000]
    return run, len(rows), errors


def template_text(kind):
    spec = KINDS[kind]
    lines = [f"# {spec.purpose}", "# Lines starting with # are ignored. Times are IST. * = required"]
    lines += [f"#   {name}{'*' if name in spec.required else ''}: {parse.hint}"
              for name, parse in spec.columns.items()]
    return "\n".join(lines + [",".join(spec.columns)]) + "\n"


def visit_list(db, district=None):
    """CSV text of imported providers with the id to use as provider_ref."""
    P, out = models.ServiceProvider, io.StringIO()
    rows = db.query(P).filter(P.dataset == PILOT)
    if district:
        rows = rows.filter(P.district == district)
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["provider_ref", "name", "type", "district", "latitude", "longitude", "phone", "source_ref"])
    for p in rows.order_by(P.district, P.service_type, P.id):
        writer.writerow([p.id, p.name, p.subtype or p.service_type, p.district, p.latitude, p.longitude,
                         p.phone, p.source_ref])
    return out.getvalue()


def write_templates(folder=TEMPLATE_DIR):
    folder.mkdir(parents=True, exist_ok=True)
    for kind in KINDS:
        (folder / f"{kind}.csv").write_text(template_text(kind), encoding="utf-8", newline="\n")
    return folder
