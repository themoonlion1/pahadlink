"""OpenStreetMap importers: district boundaries, places and assistance providers."""
import json

from backend import models
from backend.ingestion.common import DistrictLookup, SourceError, Upserter, http, import_run, strip_marks
from backend.ingestion.corridors import DISTRICTS
from backend.provenance import OPEN_DATA, REPORTED

OVERPASS = "https://overpass-api.de/api/interpreter"
_CODES = "|".join(DISTRICTS.values())
_AREAS = f'area["ref:LGD:district"~"^({_CODES})$"]["admin_level"="5"]->.a;'


def overpass(query):
    data = http("POST", OVERPASS, data={"data": f"[out:json][timeout:90];{query}"}, timeout=100).json()
    # Overpass reports timeouts and memory limits as HTTP 200 plus a remark.
    if "error" in data.get("remark", "").lower():
        raise SourceError(f"Overpass: {data['remark']}")
    return data["elements"]


def display_name(tags):
    """Prefer the English name, without the transliteration macrons OSM uses."""
    name = tags.get("name:en") or tags.get("name")
    if not name:
        return None
    plain = strip_marks(name)
    if not plain.isascii():
        return name                              # leave Devanagari names untouched
    return plain.title() if plain.islower() else plain


def _join_rings(ways):
    """Stitch boundary ways into closed rings of [lat, lon]."""
    ways = [list(w) for w in ways if len(w) > 1]
    rings = []
    while ways:
        ring = ways.pop()
        while ring[0] != ring[-1]:
            for i, w in enumerate(ways):
                if w[0] == ring[-1]:
                    ring += w[1:]
                elif w[-1] == ring[-1]:
                    ring += w[-2::-1]
                else:
                    continue
                ways.pop(i)
                break
            else:
                raise SourceError("District boundary is not closed in OpenStreetMap")
        rings.append(ring)
    return rings


def import_districts(db):
    with import_run(db, "districts", "osm", OVERPASS) as run:
        elements = overpass(f'rel["ref:LGD:district"~"^({_CODES})$"]["admin_level"="5"];out geom;')
        run.fetched = len(elements)
        put, by_code = Upserter(db, run), {v: k for k, v in DISTRICTS.items()}
        found = set()
        for el in elements:
            name = by_code[el["tags"]["ref:LGD:district"]]
            rings = _join_rings([
                [[round(p["lat"], 5), round(p["lon"], 5)] for p in m["geometry"]]
                for m in el["members"] if m["type"] == "way" and m.get("role") in ("outer", "")])
            found.add(name)
            put(models.District, "osm", f"relation/{el['id']}", name=name,
                lgd_code=DISTRICTS[name], geometry=json.dumps(rings), data_class=REPORTED,
                verification_status=OPEN_DATA,
                source_ref=f"https://www.openstreetmap.org/relation/{el['id']}")
        if missing := set(DISTRICTS) - found:
            raise SourceError(f"OSM returned no boundary for: {', '.join(sorted(missing))}")
    return run


def import_places(db):
    with import_run(db, "places", "osm", OVERPASS) as run:
        district_of = DistrictLookup(db)
        if not district_of:
            raise SourceError("Import districts first.")
        elements = overpass(f'{_AREAS}node(area.a)["place"~"^(city|town|village)$"]["name"];out;')
        run.fetched, put = len(elements), Upserter(db, run)
        for el in elements:
            put(models.Place, "osm", f"node/{el['id']}", name=display_name(el["tags"]),
                place_type=el["tags"]["place"], latitude=el["lat"], longitude=el["lon"],
                district=district_of(el["lat"], el["lon"]), data_class=REPORTED,
                verification_status=OPEN_DATA,
                source_ref=f"https://www.openstreetmap.org/node/{el['id']}")
    return run


# OSM tag -> (our service_type, subtype). Order matters: first match wins.
PROVIDER_TAGS = [
    ("amenity", "hospital", "medical", "hospital"),
    ("amenity", "clinic", "medical", "clinic"),
    ("amenity", "doctors", "medical", "doctor"),
    ("amenity", "pharmacy", "pharmacy", "pharmacy"),
    ("amenity", "police", "police", "police"),
    ("amenity", "fire_station", "fire", "fire station"),
    ("amenity", "fuel", "fuel", "fuel station"),
    ("amenity", "charging_station", "electric_charge", "charging station"),
    ("shop", "tyres", "puncture", "tyre shop"),
    ("shop", "car_repair", "mechanic", "vehicle repair"),
    ("shop", "motorcycle_repair", "mechanic", "motorcycle repair"),
]


def import_providers(db):
    with import_run(db, "providers", "osm", OVERPASS) as run:
        district_of = DistrictLookup(db)
        if not district_of:
            raise SourceError("Import districts first.")
        selectors = "".join(f'nwr(area.a)["{k}"="{v}"];' for k, v, _, _ in PROVIDER_TAGS)
        elements = overpass(f"{_AREAS}({selectors});out center;")
        run.fetched, put = len(elements), Upserter(db, run)
        for el in elements:
            tags, pos = el["tags"], el.get("center", el)
            service, subtype = next((s, t) for k, v, s, t in PROVIDER_TAGS if tags.get(k) == v)
            phone = tags.get("phone") or tags.get("contact:phone") or tags.get("contact:mobile")
            place = ", ".join(v for v in (tags.get("addr:street"), tags.get("addr:city")) if v)
            put(models.ServiceProvider, "osm", f"{el['type']}/{el['id']}",
                name=display_name(tags) or f"Unnamed {subtype}",
                service_type=service, subtype=subtype,
                latitude=pos["lat"], longitude=pos["lon"],
                phone=phone.split(";")[0].strip() if phone else None,
                is_verified=False, availability=tags.get("opening_hours"), address=place or None,
                district=district_of(pos["lat"], pos["lon"]), data_class=REPORTED,
                verification_status=OPEN_DATA,
                source_ref=f"https://www.openstreetmap.org/{el['type']}/{el['id']}")
    return run
