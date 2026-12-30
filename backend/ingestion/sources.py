"""
Registry of every external source: what we may do with it, and what we actually do.

``status``
    active      - an automated importer exists and the terms allow this use
    manual      - no reusable feed; collected through a CSV template
    unavailable - checked, and either not reusable or not reachable
    awaiting_permission - an importer exists but is switched OFF until the owner gives written
                  permission to reuse the data. Nothing is fetched, copied to a hosted database or
                  shown, including rows imported earlier. To connect one, get the permission, note it
                  in docs/data_sources.md and change the status to "active". Nothing else is needed.
Terms were checked on 2026-12-30. Re-check them before any public or commercial launch.
"""

SOURCES = {
    "osm": {
        "name": "OpenStreetMap",
        "provides": "District boundaries, places, hospitals, fuel, mechanics, police",
        "url": "https://www.openstreetmap.org/copyright",
        "licence": "ODbL 1.0",
        "attribution": "© OpenStreetMap contributors (ODbL)",
        "status": "active",
        "note": "Via the Overpass API. Community-maintained: listings are not field-verified by PahadLink. "
                "Share-alike applies if a derived database is published.",
    },
    "osrm": {
        "name": "OSRM routing over OpenStreetMap",
        "provides": "Road geometry, distance, connectivity in each direction",
        "url": "https://github.com/Project-OSRM/osrm-backend/wiki/Demo-server",
        "licence": "ODbL 1.0 (road data); demo server for reasonable non-commercial use, max 1 request/s",
        "attribution": "Routing: OSRM · © OpenStreetMap contributors",
        "status": "active",
        "note": "OSRM's drive times assume plains-like speeds and are NOT imported.",
    },
    "open_meteo": {
        "name": "Open-Meteo",
        "provides": "Hourly forecast, recent model analysis, ERA5-based history, terrain elevation",
        "url": "https://open-meteo.com/en/terms",
        "licence": "CC BY 4.0; free API is non-commercial, under 10,000 calls/day",
        "attribution": "Weather data by Open-Meteo.com (CC BY 4.0)",
        "status": "active",
        "note": "Numerical model output on a grid several km wide - estimates and forecasts, never station measurements.",
    },
    "ndma_sachet": {
        "name": "NDMA SACHET (CAP alerts from IMD, SDMAs and others)",
        "provides": "Official weather and disaster warnings by district",
        "url": "https://sachet.ndma.gov.in/",
        "licence": "Public government alert feed; no explicit reuse licence found",
        "attribution": "Warnings: NDMA SACHET / issuing agency",
        "status": "awaiting_permission",
        "note": "Used instead of IMD's own API, whose access conditions could not be confirmed. "
                "Switched off until NDMA confirms the reuse terms in writing.",
    },
    "pwd_uk": {
        "name": "Uttarakhand PWD road-closure dashboard",
        "provides": "Reported closures and reopenings by road, km and district",
        "url": "https://mis.pwduk.in/pwd/roadClosure",
        "licence": "Public government dashboard; no explicit reuse licence found",
        "attribution": "Road closures: Public Works Department, Uttarakhand",
        "status": "awaiting_permission",
        "note": "Linked from the USDMA website. Officers' names and phone numbers on the page are discarded. "
                "Switched off until PWD gives written permission.",
    },
    "utc": {
        "name": "Uttarakhand Transport Corporation timetable",
        "provides": "Scheduled bus departures",
        "url": "https://utc.uk.gov.in/timetable.aspx",
        "licence": "No reuse licence stated; interactive booking form only",
        "attribution": "Timetable: Uttarakhand Transport Corporation",
        "status": "manual",
        "note": "Not scraped. Obtain a depot timetable, then import it with the bus_timetable template.",
    },
    "bhuvan": {
        "name": "ISRO/NRSC Bhuvan landslide inventory",
        "provides": "Historical landslides",
        "url": "https://bhuvan.nrsc.gov.in/",
        "licence": "Terms prohibit copying, bulk download and redistribution",
        "attribution": "NRSC/ISRO",
        "status": "unavailable",
        "note": "Request the data from NRSC. An authorised extract can be loaded with the landslides template.",
    },
    "nasa_coolr": {
        "name": "NASA COOLR / Global Landslide Catalog",
        "provides": "Historical landslides",
        "url": "https://gpm.nasa.gov/applications/landslides/coolr",
        "licence": "Terms not confirmed (page unreachable when checked)",
        "attribution": "NASA COOLR; Kirschbaum et al. (2015)",
        "status": "unavailable",
        "note": "Feature services returned 404 on 2026-12-30. A downloaded extract fits the landslides template.",
    },
    "field_csv": {
        "name": "PahadLink field collection",
        "provides": "Bus times, shared-taxi waits, closures, community reports, provider checks",
        "url": "data/templates/README.md",
        "licence": "Collected by the project",
        "attribution": "PahadLink field observations",
        "status": "manual",
        "note": "Entered through validated CSV templates.",
    },
}

# Which source each hazard feed (an ImportRun.pipeline) depends on.
FEEDS = {"warnings": "ndma_sachet", "closures": "pwd_uk"}


def awaiting_permission():
    return [key for key, info in SOURCES.items() if info["status"] == "awaiting_permission"]


def connected(feed):
    """False while the feed's source is switched off. Unlisted feeds need no permission."""
    return FEEDS.get(feed) not in awaiting_permission()
