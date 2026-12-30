"""
Provenance vocabulary shared by the models, importers, agents and API.

Two independent questions are answered for every imported row:

* ``dataset``    - which world does it belong to? ``pilot`` (real sources, field
                   collection, app users) or ``demo`` (generators, sample files).
* ``data_class`` - what kind of statement is it? measured / reported / estimated /
                   forecast / synthetic / simulated.

The API serves exactly one dataset at a time (``PAHADLINK_DATA_MODE``), so a made-up
demo mechanic can never answer a real SOS.

Time convention: observation-style timestamps are naive **IST** (that is what the sources
publish and what the original tables hold); ``imported_at`` / ``last_seen_at`` are naive
IST as well, so ages can be computed by plain subtraction on any server timezone.
"""
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, or_

from backend.hosting import hosted
from backend.ingestion.sources import awaiting_permission

IST = timezone(timedelta(hours=5, minutes=30))

PILOT, DEMO = "pilot", "demo"

MEASURED, REPORTED, ESTIMATED = "measured", "reported", "estimated"
FORECAST, SYNTHETIC, SIMULATED = "forecast", "synthetic", "simulated"
DATA_CLASSES = (MEASURED, REPORTED, ESTIMATED, FORECAST, SYNTHETIC, SIMULATED)

# verification_status values
UNVERIFIED = "unverified"          # one uncorroborated source
OFFICIAL = "official"              # published by the responsible authority
VERIFIED = "verified"              # corroborated / checked in the field
OPEN_DATA = "open_data"            # community-maintained open data, not field-checked here

# How old evidence may be (hours) before the UI must call it stale.
STALE_AFTER_HOURS = {
    "weather": 6,
    "warnings": 3,
    "closures": 24,
    "providers": 24 * 180,
    "roads": 24 * 365,
    "transit": 24 * 30,
    "taxi": 24 * 30,
}


def now_ist() -> datetime:
    return datetime.now(IST).replace(tzinfo=None)


def data_mode() -> str:
    """'pilot' (default) or 'demo', from PAHADLINK_DATA_MODE."""
    mode = os.environ.get("PAHADLINK_DATA_MODE", PILOT).strip().lower()
    return DEMO if mode == DEMO else PILOT


def permitted(model):
    """SQL condition leaving out rows from sources we do not yet have permission to reuse."""
    return or_(model.source.is_(None), model.source.notin_(awaiting_permission()))


def visible(model):
    """
    SQL condition restricting ``model`` to the active dataset. Rows with no dataset
    (created before the migration, or by hand in a test) stay visible in both modes on a
    local machine. On the internet an unlabelled row is not assumed to be real, so it is hidden.
    Rows from a source that is switched off are never shown.
    """
    if hosted():
        return and_(model.dataset == data_mode(), permitted(model))
    return and_(or_(model.dataset == data_mode(), model.dataset.is_(None)), permitted(model))


def age_hours(moment, now=None):
    if moment is None:
        return None
    return round(((now or now_ist()) - moment).total_seconds() / 3600.0, 1)


def is_stale(kind: str, moment, now=None) -> bool:
    """Unknown age counts as stale: absence of a timestamp is not evidence of freshness."""
    age = age_hours(moment, now)
    return age is None or age > STALE_AFTER_HOURS[kind]


def provenance_dict(row, kind: str = None) -> dict:
    """The provenance block attached to records in API responses."""
    out = {
        "dataset": row.dataset,
        "data_class": row.data_class,
        "source": row.source,
        "source_ref": row.source_ref,
        "verification_status": row.verification_status,
        "observed_at": row.observed_at.isoformat() if row.observed_at else None,
        "imported_at": row.imported_at.isoformat() if row.imported_at else None,
        "last_seen_at": row.last_seen_at.isoformat() if row.last_seen_at else None,
    }
    if kind:
        out["age_hours"] = age_hours(row.last_seen_at)
        out["stale"] = is_stale(kind, row.last_seen_at)
    return out
