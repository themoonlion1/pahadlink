"""Shared plumbing: HTTP with retries, idempotent upserts, and the ImportRun audit trail."""
import json
import math
import os
import re
import time
import unicodedata
from contextlib import contextmanager

import requests
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from backend import models
from backend.ingestion.sources import SOURCES, connected
from backend.provenance import PILOT, now_ist

# Deliberately generic. Set INGEST_USER_AGENT to something that identifies your deployment
# (with a contact) before running imports on a schedule - the OSM services ask for this.
USER_AGENT = os.environ.get("INGEST_USER_AGENT", "osm-ingest-script/1.0")


class SourceError(RuntimeError):
    """The source could not be read or did not look as expected. Existing rows are kept."""


def safe_error(exc):
    """
    An error as text that can go in a log or the import history. Database errors quote rows, server
    names and users, so only their kind is given.
    """
    if isinstance(exc, SQLAlchemyError):
        return f"database error ({type(exc).__name__})"
    return re.sub(r"\bpostgres\w*(\+\w+)?://\S+", "[database address removed]", f"{type(exc).__name__}: {exc}")[:1000]


def require_permission(feed, source):
    if not connected(feed):
        raise SourceError(f"{SOURCES[source]['name']} is switched off until its owner permits reuse. "
                          "See docs/data_sources.md")


def http(method, url, *, timeout=60, attempts=3, **kwargs):
    """Request with back-off on 429/5xx/network errors. Raises SourceError when it gives up."""
    headers = {"User-Agent": USER_AGENT, **kwargs.pop("headers", {})}
    problem = None
    for attempt in range(attempts):
        if attempt:      # rate limits here are per minute, so a short pause would be pointless
            time.sleep(attempt * (31 if problem == "HTTP 429" else 2))
        try:
            resp = requests.request(method, url, timeout=timeout, headers=headers, **kwargs)
        except requests.RequestException as exc:
            problem = type(exc).__name__
            continue
        if resp.status_code == 429 or resp.status_code >= 500:
            problem = f"HTTP {resp.status_code}"
            continue
        if resp.status_code >= 400:
            raise SourceError(f"{url} returned HTTP {resp.status_code}: {resp.text[:200]}")
        return resp
    raise SourceError(f"{url} failed after {attempts} attempts ({problem})")


def strip_marks(text: str) -> str:
    """'Rānikhet' -> 'Ranikhet'."""
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).strip()


def fold(text: str) -> str:
    """'Rānikhet' -> 'ranikhet': for matching names across sources, never for display."""
    return strip_marks(text).lower()


def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(a)))


def in_rings(lat, lon, rings) -> bool:
    """Even-odd point-in-polygon over outer rings of [lat, lon] points."""
    inside = False
    for ring in rings:
        j = len(ring) - 1
        for i in range(len(ring)):
            (yi, xi), (yj, xj) = ring[i], ring[j]
            if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
                inside = not inside
            j = i
    return inside


class DistrictLookup:
    def __init__(self, db):
        self.rings = {d.name: json.loads(d.geometry) for d in db.query(models.District).all()}

    def __bool__(self):
        return bool(self.rings)

    def __call__(self, lat, lon):
        return next((n for n, r in self.rings.items() if in_rings(lat, lon, r)), None)


class Upserter:
    """
    Insert-or-update on (source, external_id), counting what happened.

    A row whose values are unchanged only gets a new ``last_seen_at``. ``imported_at``
    always keeps the first import time.
    """

    def __init__(self, db, run, only=None):
        """``only``: {model: condition} covering every row this import can touch, for tables
        that grow without limit. A row outside it would fail on the unique index, not duplicate."""
        self.db, self.run, self.now = db, run, now_ist()
        self._cache, self._only = {}, only or {}

    def _existing(self, model, source):
        key = (model, source)
        if key not in self._cache:
            query = self.db.query(model).filter(model.source == source, model.external_id.isnot(None))
            if model in self._only:
                query = query.filter(self._only[model])
            self._cache[key] = {r.external_id: r for r in query}
        return self._cache[key]

    def __call__(self, model, source, external_id, **values):
        rows = self._existing(model, source)
        row = rows.get(external_id)
        if row is None:
            row = model(source=source, external_id=external_id, dataset=PILOT,
                        imported_at=self.now, last_seen_at=self.now, **values)
            self.db.add(row)
            rows[external_id] = row
            self.run.inserted += 1
            return row
        changed = False
        for name, value in values.items():
            if getattr(row, name) != value:
                setattr(row, name, value)
                changed = True
        row.last_seen_at = self.now
        if changed:
            self.run.updated += 1
        else:
            self.run.unchanged += 1
        return row


@contextmanager
def import_run(db, pipeline, source, source_ref=None):
    """
    Record an importer execution. All data changes commit together at the end; on any
    error they roll back, the run is stored as 'failed', and previous data stays usable.
    """
    if db.get_bind().dialect.name == "postgresql":
        # Two imports at once (a scheduled and a manual one) could each rebuild the same derived rows.
        # Held until this transaction ends, so it also works through a connection pooler.
        if not db.execute(text("SELECT pg_try_advisory_xact_lock(7242301)")).scalar():
            db.rollback()
            raise SourceError("Another import is running. Try again in a few minutes")
    started = now_ist()
    run = models.ImportRun(pipeline=pipeline, source=source, source_ref=source_ref,
                           started_at=started, status="success", fetched=0, inserted=0,
                           updated=0, unchanged=0, rejected=0)
    try:
        yield run
        run.finished_at = now_ist()
        db.add(run)
        db.commit()
    except Exception as exc:
        db.rollback()
        db.add(models.ImportRun(pipeline=pipeline, source=source, source_ref=source_ref,
                                started_at=started, finished_at=now_ist(), status="failed",
                                message=safe_error(exc)))
        db.commit()
        raise


def last_success(db, pipeline):
    return db.query(models.ImportRun).filter(
        models.ImportRun.pipeline == pipeline, models.ImportRun.status != "failed"
    ).order_by(models.ImportRun.finished_at.desc()).first()
