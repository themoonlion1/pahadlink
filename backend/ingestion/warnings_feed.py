"""
Official warnings (IMD, state and national agencies) from NDMA's SACHET CAP feed.

Alerts are matched to districts by LGD code, not by reading place names out of free text.
"""
import xml.etree.ElementTree as ET
from datetime import datetime

from backend import models
from backend.ingestion.common import SourceError, Upserter, http, import_run, require_permission
from backend.ingestion.corridors import DISTRICTS
from backend.provenance import FORECAST, IST, OFFICIAL, now_ist

LIST_URL = "https://sachet.ndma.gov.in/cap_public_website/FetchAllAlertDetails"
ALERT_URL = "https://sachet.ndma.gov.in/cap_public_website/FetchXMLFile"
CAP = "{urn:oasis:names:tc:emergency:cap:1.2}"
_BY_CODE = {code: name for name, code in DISTRICTS.items()}


def _time(text):
    if not text:
        return None
    stamp = datetime.fromisoformat(text.strip())
    return stamp.astimezone(IST).replace(tzinfo=None) if stamp.tzinfo else stamp


def parse_alert(xml_text):
    """Values for OfficialWarning, or None when the alert does not concern Kumaun."""
    root = ET.fromstring(xml_text)
    infos = root.findall(f"{CAP}info")
    if root.findtext(f"{CAP}status") != "Actual" or not infos:     # skip Test / Exercise
        return None
    districts = {_BY_CODE[g.findtext(f"{CAP}value")]
                 for info in infos for g in info.iter(f"{CAP}geocode")
                 if "LGD District" in (g.findtext(f"{CAP}valueName") or "")
                 and g.findtext(f"{CAP}value") in _BY_CODE}
    if not districts:
        return None
    info = next((i for i in infos if (i.findtext(f"{CAP}language") or "").lower().startswith("en")), infos[0])
    get = lambda tag: (info.findtext(f"{CAP}{tag}") or "").strip() or None
    issuer = (root.findtext(f"{CAP}references") or "").split(",")[0]
    sender = (root.findtext(f"{CAP}sender") or "").strip()
    expires = _time(get("expires"))
    if root.findtext(f"{CAP}msgType") == "Cancel":
        expires = _time(root.findtext(f"{CAP}sent"))
    return dict(
        event=get("event"), severity=get("severity"), certainty=get("certainty"),
        headline=get("headline"), instruction=get("instruction"),
        sender=f"{issuer} via {sender}" if issuer and issuer != sender else sender,
        districts="," + ",".join(sorted(districts)) + ",",
        effective_at=_time(get("effective")), expires_at=expires,
        observed_at=_time(root.findtext(f"{CAP}sent")))


def import_warnings(db):
    require_permission("warnings", "ndma_sachet")
    with import_run(db, "warnings", "ndma_sachet", LIST_URL) as run:
        listing = http("GET", LIST_URL).json()
        if not isinstance(listing, list):
            raise SourceError("SACHET alert list is not a list; the feed format changed")
        if not listing:
            # Somewhere in India there is always an alert. Believing an empty list would withdraw
            # every warning and report "none in force"; failing lets them go stale instead.
            raise SourceError("SACHET returned an empty alert list")
        run.fetched, put, matched, opened = len(listing), Upserter(db, run), 0, 0
        for item in listing:
            issuer = item.get("alert_source", "")
            # Another state's own authority cannot be warning about Kumaun. National bodies
            # (IMD, CWC, FSI, DGRE ...) are opened and judged by their district codes.
            if issuer.endswith("SDMA") and "Uttarakhand" not in issuer:
                continue
            ident = str(item["identifier"])
            opened += 1
            try:
                values = parse_alert(http("GET", ALERT_URL, params={"identifier": ident}).text)
            except (SourceError, ET.ParseError, ValueError) as exc:
                run.rejected, run.status = run.rejected + 1, "partial"
                run.message = f"Alert {ident}: {exc}"[:500]
                continue
            if values:
                matched += 1
                put(models.OfficialWarning, "ndma_sachet", ident, data_class=FORECAST,
                    verification_status=OFFICIAL,
                    source_ref=f"{ALERT_URL}?identifier={ident}", **values)
        if opened and run.rejected == opened:
            raise SourceError(f"None of the {opened} relevant alerts could be read. {run.message}")
        # Withdrawn early: still inside its validity period but gone from the active list.
        listed = {str(i["identifier"]) for i in listing}
        for old in db.query(models.OfficialWarning).filter(
                models.OfficialWarning.source == "ndma_sachet",
                models.OfficialWarning.expires_at > now_ist()):
            if old.external_id not in listed:
                old.expires_at = now_ist()
        run.message = run.message or f"{matched} of {len(listing)} active alerts concern Kumaun"
    return run
