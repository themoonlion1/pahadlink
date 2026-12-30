"""
Corridor geometry from OpenStreetMap (via OSRM), cut into segments with DEM terrain.

Each direction is requested separately, so one-way systems and missing links show up as a
different distance or a rejected route instead of being assumed symmetrical. OSRM travel
times are ignored: they assume speeds hill roads do not allow.
"""
import json
import math
import time
from pathlib import Path

from backend import models
from backend.ingestion.common import (
    DistrictLookup, SourceError, Upserter, fold, haversine_km, http, import_run)
from backend.ingestion.corridors import CORRIDORS, DISTRICTS
from backend.provenance import ESTIMATED, OPEN_DATA

OSRM = "https://router.project-osrm.org/route/v1/driving/"
ELEVATION = "https://api.open-meteo.com/v1/elevation"
CACHE_FILE = Path(__file__).resolve().parents[1] / "cache" / "elevation.json"
SEGMENT_KM = 5.0
MAX_SNAP_M = 1000          # farther than this, the town was matched to the wrong road
_PLACE_RANK = {"city": 0, "town": 1, "village": 2}


def find_place(db, name):
    """The one mapped place with this name in Kumaun; refuses to guess between look-alikes."""
    matches = [p for p in db.query(models.Place).filter(models.Place.district.in_(DISTRICTS))
               if fold(p.name) == fold(name)]
    if not matches:
        raise SourceError(f"No OSM place named '{name}' in the six Kumaun districts")
    best_rank = min(_PLACE_RANK[p.place_type] for p in matches)
    best = [p for p in matches if _PLACE_RANK[p.place_type] == best_rank]
    if any(haversine_km(best[0].latitude, best[0].longitude, p.latitude, p.longitude) > 5
           for p in best[1:]):
        raise SourceError(f"'{name}' is ambiguous: {', '.join(p.source_ref for p in best)}")
    return best[0]


def fetch_route(points):
    """[(lat, lon, road_label), ...] along the road, plus total km and snap distances (m)."""
    coords = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in points)
    data = http("GET", OSRM + coords, params={
        "overview": "false", "steps": "true", "geometries": "geojson"}).json()
    time.sleep(1.1)        # demo-server policy: at most one request per second
    if data.get("code") != "Ok":
        raise SourceError(f"No drivable route found: {data.get('code')}")
    route, line = data["routes"][0], []
    for leg in route["legs"]:
        for step in leg["steps"]:
            label = step.get("ref") or step.get("name") or None
            for lon, lat in step["geometry"]["coordinates"]:
                if not line or line[-1][:2] != (lat, lon):
                    line.append((lat, lon, label))
    return line, route["distance"] / 1000, [w["distance"] for w in data["waypoints"]]


def split_line(line, target_km=SEGMENT_KM):
    """Cut the polyline into near-equal chunks: [(points, start_km, length_km, road), ...]."""
    steps = [haversine_km(*a[:2], *b[:2]) for a, b in zip(line, line[1:])]
    total = sum(steps)
    size = total / max(1, round(total / target_km))
    chunks, points, roads, start, done = [], [line[0][:2]], {}, 0.0, 0.0
    for step, b in zip(steps, line[1:]):
        points.append(b[:2])
        roads[b[2]] = roads.get(b[2], 0) + step
        done += step
        last = len(chunks) == round(total / size) - 1
        if done - start >= size and not last:
            chunks.append((points, start, done - start, max(roads, key=roads.get)))
            points, roads, start = [b[:2]], {}, done
    chunks.append((points, start, done - start, max(roads, key=roads.get)))
    return chunks


class Elevations:
    """
    Lookups against the ~90 m Copernicus DEM served by Open-Meteo, on a 0.002 deg (~200 m)
    lattice so that both directions of a road share points.

    Every point counts as one API call and the free limit is 600 per minute, so requests are
    paced and results are kept in a cache file: terrain does not change, and an interrupted
    import resumes where it stopped.
    """
    STEP = 0.002
    PER_MINUTE = 400

    def __init__(self, cache_file=CACHE_FILE):
        self.file = cache_file
        self.known = json.loads(cache_file.read_text()) if cache_file and cache_file.exists() else {}

    @staticmethod
    def node(i, j):
        return f"{i * Elevations.STEP:.3f},{j * Elevations.STEP:.3f}"

    def load(self, nodes):
        todo = [n for n in dict.fromkeys(nodes) if n not in self.known]
        for i in range(0, len(todo), 100):
            batch = todo[i:i + 100]
            lats, lons = zip(*(n.split(",") for n in batch))
            values = http("GET", ELEVATION, params={
                "latitude": ",".join(lats), "longitude": ",".join(lons)}).json()["elevation"]
            if len(values) != len(batch):
                raise SourceError("Elevation API returned an unexpected number of values")
            self.known.update(zip(batch, values))
            if self.file:
                self.file.parent.mkdir(exist_ok=True)
                self.file.write_text(json.dumps(self.known))
            time.sleep(60 * len(batch) / self.PER_MINUTE)

    def __getitem__(self, node):
        return self.known[node]


def _sites(points):
    """Two lattice nodes per segment (at 1/4 and 3/4), each with its N/S/E/W neighbours."""
    out = []
    for fraction in (0.25, 0.75):
        lat, lon = points[round(fraction * (len(points) - 1))]
        i, j = round(lat / Elevations.STEP), round(lon / Elevations.STEP)
        out.append((lat, [Elevations.node(i + a, j + b)
                          for a, b in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))]))
    return out


def terrain(sites, elevations):
    """(mean elevation m, mean hillside slope degrees) - of the hillside, not the road grade."""
    heights, slopes = [], []
    for lat, (centre, n, s, e, w) in sites:
        run_ns = 2 * Elevations.STEP * 111_200
        run_ew = run_ns * math.cos(math.radians(lat))
        heights.append(elevations[centre])
        slopes.append(math.degrees(math.atan(math.hypot(
            (elevations[n] - elevations[s]) / run_ns, (elevations[e] - elevations[w]) / run_ew))))
    return sum(heights) / len(heights), sum(slopes) / len(slopes)


def terrain_class(elevation, slope):
    if elevation >= 2500:
        return "high_altitude"
    return "plain" if slope < 3 else "hill" if slope < 12 else "mountain" if slope < 22 else "steep_mountain"


def weather_key(lat, lon):
    return f"{lat:.1f},{lon:.1f}"


def _import_direction(db, put, elevations, district_of, corridor, variant, start, end, via):
    stops = [start] + ([via] if via else []) + [end]
    line, km, snaps = fetch_route([(p.latitude, p.longitude) for p in stops])
    label = f"{start.name} -> {end.name} ({variant['name']})"
    if max(snaps) > MAX_SNAP_M:
        raise SourceError(f"{label}: a stop is {max(snaps):.0f} m from the nearest road")

    chunks = split_line(line)
    sites = [_sites(c[0]) for c in chunks]
    elevations.load([node for seg in sites for _, nodes in seg for node in nodes])
    rows, districts, roads = [], [], []
    for (points, start_km, length, road), seg_sites in zip(chunks, sites):
        mid = points[len(points) // 2]
        elevation, slope = terrain(seg_sites, elevations)
        district = district_of(*mid)
        if district and district not in districts:
            districts.append(district)
        if road and road not in roads and road.upper().startswith(("NH", "SH", "MDR")):
            roads.append(road)
        rows.append(dict(
            start_lat=points[0][0], start_lon=points[0][1], end_lat=points[-1][0],
            end_lon=points[-1][1], distance_km=round(length, 2), start_km=round(start_km, 2),
            elevation_m=round(elevation), slope_degree=round(slope, 1),
            terrain_type=terrain_class(elevation, slope),
            # Terrain-only starting point (capped slope in degrees). Everything else is
            # added, with its evidence, by the hazard agent at request time.
            base_hazard_score=round(min(30.0, slope)),
            district=district, road_ref=road, weather_key=weather_key(*mid),
            geometry=json.dumps([[round(a, 5), round(b, 5)] for a, b in points])))
    if missing := [d for d in corridor["expect_districts"] if d not in districts]:
        raise SourceError(f"{label}: route never enters {', '.join(missing)}; check the endpoints")

    ref = "https://www.openstreetmap.org/directions?engine=fossgis_osrm_car&route=" + "%3B".join(
        f"{p.latitude:.5f}%2C{p.longitude:.5f}" for p in stops)
    ext = f"{corridor['key']}|{variant['name']}|{start.name}>{end.name}"
    common = dict(data_class=ESTIMATED, verification_status=OPEN_DATA, source_ref=ref)
    route = put(
        models.Route, "osrm", ext, origin=start.name, destination=end.name,
        distance_km=round(km, 1), corridor_key=corridor["key"], variant=variant["name"],
        districts=", ".join(districts), road_refs=", ".join(roads),
        elevation_m=round(sum(r["elevation_m"] for r in rows) / len(rows)),
        slope_degree=round(sum(r["slope_degree"] for r in rows) / len(rows), 1),
        terrain_type=max((r["terrain_type"] for r in rows),
                         key=[r["terrain_type"] for r in rows].count),
        base_hazard_score=max(r["base_hazard_score"] for r in rows), **common)
    db.flush()
    for i, row in enumerate(rows):
        put(models.RouteSegment, "osrm", f"{ext}|{i}", route_id=route.id, segment_index=i,
            **row, **common)
    # The road got shorter since the last import: drop this importer's surplus segments.
    surplus = db.query(models.RouteSegment).filter(
        models.RouteSegment.route_id == route.id, models.RouteSegment.source == "osrm",
        models.RouteSegment.segment_index >= len(rows)).all()
    for seg in surplus:
        for model in (models.CommunityReport, models.RiskAssessment):
            db.query(model).filter(model.segment_id == seg.id).update({"segment_id": None})
        # Derived links are rebuilt after every roads import. Postgres enforces this foreign key.
        db.query(models.SegmentLink).filter(models.SegmentLink.segment_id == seg.id).delete()
        db.delete(seg)
    return f"{label}: {km:.1f} km, {len(rows)} segments, {route.districts}"


def import_roads(db, only=None):
    """Import every configured corridor (or just ``only``), both directions, all variants."""
    chosen = [c for c in CORRIDORS if only in (None, c["key"])]
    if not chosen:
        raise SourceError(f"Unknown corridor '{only}'. Known: {', '.join(c['key'] for c in CORRIDORS)}")
    with import_run(db, "roads", "osrm", OSRM) as run:
        district_of, elevations, put = DistrictLookup(db), Elevations(), Upserter(db, run)
        if not district_of:
            raise SourceError("Import districts and places first.")
        done = []
        for corridor in chosen:
            a, b = find_place(db, corridor["a"]), find_place(db, corridor["b"])
            for variant in corridor["variants"]:
                via = find_place(db, variant["via"]) if variant.get("via") else None
                for start, end in ((a, b), (b, a)):
                    done.append(_import_direction(
                        db, put, elevations, district_of, corridor, variant, start, end, via))
                    run.fetched += 1
        run.message = "\n".join(done)
    return run
