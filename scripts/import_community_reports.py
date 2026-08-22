#!/usr/bin/env python3
"""
Import community bus/hazard sightings for the PILOT CORRIDOR (Almora <-> Dwarahat)
into CommunityReport rows with source='community_report'.

Intended flow (roadmap Phase 1, "community observation logging"):

    Google Form  /  Telegram-WhatsApp bot
          |  (people report "saw the 7:30 taxi at Kosi", "road blocked near Majkhali")
          v
    a CSV export  (data/community_reports_almora_dwarahat.csv)
          |  run nightly (cron)
          v
    CommunityReport(route_id=<pilot>, report_type, description,
                    severity, source='community_report')

Why this matters for Phase 1
----------------------------
It is the FIRST real, non-synthetic *demand/observation* signal in the system.
The published timetable tells us what is *scheduled*; community reports tell us
what people *actually saw*. Both are tagged with an honest `source`, so the
dashboard can always show how much of what it displays is real.

Honesty / provenance
---------------------
  * source            = 'community_report'  (never NULL)
  * confidence        = 0.5  (a single UNVERIFIED human report; corroboration /
                        verified_count bumping is roadmap Phase 5)
  * We do NOT store reporter names or phone numbers as data. A contact column,
    if present, is only used to derive a stable anonymous user_id hash so the
    same person's repeat reports don't all look like user 'None'. The raw
    contact string is never written to the DB.

Column mapping (robust to verbose Google-Form headers)
------------------------------------------------------
Headers are matched by keyword, case-insensitive, so the real form can ask
friendly questions. Recognised keywords:
    timestamp / time submitted     -> created_at
    observ / see / what / spotted  -> report_type (normalised) + description
    where / stop / landmark / loc  -> location text (-> nearest segment, best effort)
    when / approx time             -> observed-time text (-> description)
    direction / towards / heading   -> which way (-> route_id)
    serious / severity / how bad   -> severity (1-5)
    detail / note / comment / desc -> free-text detail (-> description)
    contact / name / phone / who    -> anonymous user_id hash ONLY

Idempotent: a report is skipped if a community_report row with the same
(user_id, created_at, description) already exists.

Run:  python scripts/import_community_reports.py [path/to/export.csv]
"""
import csv
import hashlib
import os
import re
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.database import SessionLocal          # noqa: E402
from backend import models                          # noqa: E402
from backend import pilot_corridor as pilot         # noqa: E402

DEFAULT_CSV = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data", "community_reports_almora_dwarahat.csv",
)

# free text -> canonical report_type. ORDER MATTERS: negations ("no taxi came")
# and hazards are checked before the plain "seen" rules so a report of a *missing*
# service isn't misread as a sighting.
_REPORT_TYPE_RULES = [
    ("no_service",   ("no bus", "no taxi", "nothing", "cancel", "didn't come", "did not come", "never came")),
    ("landslide",    ("landslide", "slide", "boulder", "rockfall", "malba")),
    ("road_blocked", ("block", "closed", "shut", "barrier", "jam")),
    ("flooding",     ("flood", "water", "washed", "overflow")),
    ("fog",          ("fog", "mist", "visibility", "kohra")),
    ("snow",         ("snow", "ice", "sleet")),
    ("bus_seen",     ("bus", "roadways", "kmou", "state transport")),
    ("taxi_seen",    ("taxi", "shared", "max", "sumo", "jeep")),
]

_TS_FORMATS = (
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S",
    "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M",
    "%m/%d/%Y", "%Y-%m-%d",
)


def _norm(s):
    return (s or "").strip().lower()


def _match_header(headers, *keywords, exclude=()):
    for h in headers:
        if h in exclude:
            continue
        hl = _norm(h)
        if any(k in hl for k in keywords):
            return h
    return None


def _parse_ts(text):
    text = (text or "").strip()
    for fmt in _TS_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return datetime.utcnow()


def _classify(observation, detail):
    blob = f"{_norm(observation)} {_norm(detail)}"
    for label, keys in _REPORT_TYPE_RULES:
        if any(k in blob for k in keys):
            return label
    return "other"


def _parse_severity(text):
    m = re.search(r"[1-5]", text or "")
    return int(m.group()) if m else None


def _anon_user_id(contact):
    """Stable small positive int from a contact string; never stores the contact."""
    contact = (contact or "").strip().lower()
    if not contact:
        return None
    digest = hashlib.sha256(contact.encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % 1_000_000  # 0..999999, deterministic, non-reversible


def _resolve_routes(db):
    """Return (fwd_route, rev_route_or_None). fwd = Almora->Dwarahat primary."""
    fwd = db.query(models.Route).filter_by(
        origin=pilot.PILOT_ORIGIN, destination=pilot.PILOT_DESTINATION).all()
    rev = db.query(models.Route).filter_by(
        origin=pilot.PILOT_DESTINATION, destination=pilot.PILOT_ORIGIN).all()
    if not fwd:
        raise SystemExit(f"No {pilot.PILOT_ORIGIN}->{pilot.PILOT_DESTINATION} route; seed the DB first.")
    pick = lambda rs: (next((r for r in rs if (r.terrain_type or "") == "mountain"), None)
                       or (min(rs, key=lambda r: r.id) if rs else None))
    return pick(fwd), pick(rev)


def _nearest_segment_id(db, route_id, location_text):
    """Best-effort: map a location phrase to the corridor segment nearest a known
    anchor (Almora / Kosi / Dwarahat). Unmatched -> None (route-level report)."""
    loc = _norm(location_text)
    anchor = None
    if "kosi" in loc or "kausani road" in loc:
        anchor = pilot.ANCHORS["Kosi"]
    elif "dwarahat" in loc or "dunagiri" in loc:
        anchor = pilot.ANCHORS["Dwarahat"]
    elif "almora" in loc:
        anchor = pilot.ANCHORS["Almora"]
    if anchor is None:
        return None
    segs = db.query(models.RouteSegment).filter_by(route_id=route_id).all()
    if not segs:
        return None
    alat, alon = anchor[0], anchor[1]
    best = min(segs, key=lambda s: pilot.haversine_km(
        alat, alon, (s.start_lat + s.end_lat) / 2, (s.start_lon + s.end_lon) / 2))
    return best.id


def main(csv_path=None):
    csv_path = csv_path or DEFAULT_CSV
    if not os.path.exists(csv_path):
        raise SystemExit(f"CSV not found: {csv_path}")

    db = SessionLocal()
    try:
        fwd, rev = _resolve_routes(db)

        with open(csv_path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            headers = reader.fieldnames or []
            col_ts   = _match_header(headers, "timestamp", "submitted")
            col_obs  = _match_header(headers, "observ", "spotted", "see", "what")
            col_loc  = _match_header(headers, "where", "stop", "landmark", "location")
            col_when = _match_header(headers, "approx", "when", "time", exclude=(col_ts,))
            col_dir  = _match_header(headers, "direction", "towards", "heading", "going")
            col_sev  = _match_header(headers, "serious", "severity", "how bad")
            col_desc = _match_header(headers, "detail", "note", "comment", "desc")
            col_who  = _match_header(headers, "contact", "phone", "name", "who")
            rows = list(reader)

        inserted = skipped = 0
        for row in rows:
            observation = (row.get(col_obs, "") if col_obs else "").strip()
            detail      = (row.get(col_desc, "") if col_desc else "").strip()
            location    = (row.get(col_loc, "") if col_loc else "").strip()
            when_text   = (row.get(col_when, "") if col_when else "").strip()
            direction   = _norm(row.get(col_dir, "") if col_dir else "")
            if not (observation or detail):
                continue  # empty submission

            created_at = _parse_ts(row.get(col_ts, "") if col_ts else "")
            report_type = _classify(observation, detail)
            severity = _parse_severity(row.get(col_sev, "") if col_sev else "")
            user_id = _anon_user_id(row.get(col_who, "") if col_who else "")

            # route direction: default forward (Almora->Dwarahat)
            route = fwd
            if rev is not None and (pilot.PILOT_ORIGIN.lower() in direction and
                                    direction.find(pilot.PILOT_ORIGIN.lower()) >
                                    direction.find(pilot.PILOT_DESTINATION.lower())):
                route = rev  # "...towards Almora"

            segment_id = _nearest_segment_id(db, route.id, location)

            # deterministic description so re-imports dedupe cleanly
            parts = []
            if observation: parts.append(observation)
            if location:    parts.append(f"at {location}")
            if when_text:   parts.append(f"~{when_text}")
            if detail:      parts.append(f"| {detail}")
            description = " ".join(parts).strip()

            exists = db.query(models.CommunityReport).filter_by(
                user_id=user_id, created_at=created_at, description=description,
                source=pilot.SOURCE_COMMUNITY).first()
            if exists:
                skipped += 1
                continue

            db.add(models.CommunityReport(
                user_id=user_id,
                route_id=route.id,
                segment_id=segment_id,
                report_type=report_type,
                description=description,
                severity=severity,
                confidence=0.5,                    # single unverified report
                source=pilot.SOURCE_COMMUNITY,
                verified_count=0,
            ))
            inserted += 1
        db.commit()

        total = db.query(models.CommunityReport).filter_by(source=pilot.SOURCE_COMMUNITY).count()
        print(f"Community import from {os.path.basename(csv_path)}:")
        print(f"  inserted {inserted}, skipped {skipped} duplicate(s).")
        print(f"  corridor now holds {total} '{pilot.SOURCE_COMMUNITY}' report(s).")
    finally:
        db.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
