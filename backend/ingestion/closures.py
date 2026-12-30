"""
Road closures from the Uttarakhand PWD public dashboard (linked from the USDMA website).

The page also shows the reporting officer's name and phone number. Those columns are never
read into a record. Roads are identified by name, km post and district - the dashboard gives
no coordinates - so matching to a corridor happens later, by place names (see
backend/ingestion/matching.py), and is always presented as an inference.
"""
import re
from datetime import datetime
from html.parser import HTMLParser

from backend import models
from backend.ingestion.common import SourceError, Upserter, http, import_run, require_permission
from backend.ingestion.corridors import DISTRICTS
from backend.provenance import OFFICIAL, REPORTED

URL = "https://mis.pwduk.in/pwd/roadClosure"
# Positions are only trusted after the header row has been checked against these names.
COLUMNS = {1: "Name of Road", 2: "KM No", 3: "Road Closed at", 4: "Expected Time of Open",
           6: "Status", 10: "Division", 11: "District", 12: "Road Type", 15: "department"}
STATUSES = {"Closed": "closed", "Partially Closed": "partial", "Partially Opened": "partial",
            "Opened for Traffic": "open"}
DISTRICT_SPELLING = {"Nanital": "Nainital"}


class _Table(HTMLParser):
    """Collects header and body cells of the table with a given id."""

    def __init__(self, table_id):
        super().__init__(convert_charrefs=True)
        self.table_id, self.inside, self.cell = table_id, False, None
        self.header, self.rows = [], []

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.inside = dict(attrs).get("id") == self.table_id
        elif self.inside and tag == "tr":
            self.rows.append([])
        elif self.inside and tag in ("td", "th"):
            self.cell = []

    def handle_endtag(self, tag):
        if tag == "table":
            self.inside = False
        elif self.inside and tag in ("td", "th") and self.cell is not None:
            text = " ".join("".join(self.cell).split())
            if tag == "td":
                self.rows[-1].append(text)
            elif len(self.rows) == 1:            # the page repeats some headers in a later row
                self.header.append(text)
            self.cell = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)


def _when(text):
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def parse_dashboard(html):
    """(records for Kumaun districts, total rows on the page, rows rejected)."""
    table = _Table("detail_table")
    table.feed(html)
    for position, name in COLUMNS.items():
        if position >= len(table.header) or not table.header[position].startswith(name):
            raise SourceError(f"PWD table layout changed: column {position} is not '{name}'")
    rows = [r for r in table.rows if len(r) == len(table.header)]
    if not rows:
        raise SourceError("PWD table contains no rows")
    records, rejected = [], 0
    for r in rows:
        cell = {name: r[i] for i, name in COLUMNS.items()}
        district = DISTRICT_SPELLING.get(cell["District"], cell["District"])
        if district not in DISTRICTS:
            continue
        name = re.fullmatch(r"(.*?)\s*\[(\d+)\]", cell["Name of Road"])
        closed_at, second = _when(cell["Road Closed at"]), _when(cell["Expected Time of Open"])
        if not name or not closed_at:
            rejected += 1
            continue
        status = STATUSES.get(cell["Status"], "unknown")
        records.append(dict(
            road_name=name[1], road_code=name[2], road_type=cell["Road Type"], district=district,
            km_text=re.sub(r"\s*,\s*", ", ", cell["KM No"]).strip(" ,") or None, division=cell["Division"] or None,
            department=cell["department"] or None, status=status, closed_at=closed_at,
            # The dashboard reuses one column: actual reopening once open, else a promise.
            opened_at=second if status == "open" else None,
            expected_open_at=None if status == "open" else second))
    return records, len(rows), rejected


def import_closures(db):
    require_permission("closures", "pwd_uk")
    with import_run(db, "closures", "pwd_uk", URL) as run:
        records, run.fetched, run.rejected = parse_dashboard(http("GET", URL, timeout=90).text)
        put = Upserter(db, run)
        for rec in records:
            put(models.RoadClosure, "pwd_uk", f"{rec['road_code']}|{rec['closed_at']:%Y-%m-%dT%H:%M}",
                data_class=REPORTED, verification_status=OFFICIAL, source_ref=URL,
                observed_at=rec["closed_at"], **rec)
        still = sum(r["status"] in ("closed", "partial") for r in records)
        run.message = f"{len(records)} Kumaun records; {still} not fully open"
    return run
