"""
Ties point/name-based records to corridor segments. Pure derivation: rebuilt on each run.

* Records with coordinates -> segments within a fixed distance.
* PWD closures have only a road name listing the places a road serves ("Bageshwar Girechhina
  Someshwar Dwarahat ..."). One is linked to a corridor only if at least TWO places in that
  name lie on the corridor, the district agrees and the road class is compatible. If the name
  lists a mapped place far from the corridor between those two, it is a different road that
  merely shares its ends, so that stretch is not linked. The km post cannot be mapped, so the
  result means "this road, somewhere between A and B".
"""
import difflib
import json
import re

from backend import models
from backend.ingestion.common import fold, haversine_km, import_run
from backend.provenance import PILOT, permitted

PLACE_ON_ROUTE_KM = 1.5
PLACE_ELSEWHERE_KM = 3.0         # a mapped place this far off proves a road goes elsewhere
CLOSURE_KM = 1.0
LANDSLIDE_KM = 2.0
MATCHED_ROAD_TYPES = ("NH", "SH", "MDR")
_NOISE = {"road", "motor", "state", "national", "highway", "marg", "junction", "terminating",
          "starting", "connecting", "near", "from", "with", "bend", "gate"}


def nearest(segments, lat, lon):
    """(distance km, segment, km along route) of the closest geometry vertex."""
    best = (float("inf"), None, None)
    for seg, points in segments:
        for i, (a, b) in enumerate(points):
            # cheap reject: 0.05 deg of latitude is already more than 5 km
            if abs(a - lat) > 0.05 or abs(b - lon) > 0.05:
                continue
            d = haversine_km(lat, lon, a, b)
            if d < best[0]:
                share = i / max(1, len(points) - 1)
                best = (d, seg, (seg.start_km or 0) + share * (seg.distance_km or 0))
    return best


def places_in_name(road_name, place_names):
    """Which of ``place_names`` (folded) occur in a road name, tolerating spelling drift."""
    words = [w for w in re.findall(r"[a-z]+", fold(road_name)) if len(w) > 3 and w not in _NOISE]
    text = " ".join(words)
    found = set()
    for name in place_names:
        if name in _NOISE or len(name) < 4:
            continue
        if re.search(rf"\b{re.escape(name)}\b", text) or (
                len(name) >= 6 and difflib.get_close_matches(name, words, 1, 0.88)):
            found.add(name)
    return found


def shared_stretches(road_name, on_route, elsewhere):
    """
    Pairs of corridor places, in the order the road name lists them, that the named road and
    the corridor both run between. ``elsewhere``: folded names of places far off the corridor.
    """
    words = re.findall(r"[a-z]+", fold(road_name))

    def position(name):
        first = name.split()[0]
        if first in words:
            return words.index(first)
        close = difflib.get_close_matches(name, words, 1, 0.88)
        return words.index(close[0]) if close else None

    hits = sorted((p, n) for n in places_in_name(road_name, on_route) if (p := position(n)) is not None)
    return [(a, b) for (i, a), (j, b) in zip(hits, hits[1:])
            if not any(w in elsewhere for w in words[i + 1:j])]


def class_compatible(road_type, road_ref):
    on_national = (road_ref or "").upper().replace(" ", "").startswith("NH")
    return on_national if road_type == "NH" else not on_national


def _load_segments(db, route):
    rows = db.query(models.RouteSegment).filter_by(route_id=route.id).order_by(
        models.RouteSegment.segment_index).all()
    return [(s, json.loads(s.geometry)) for s in rows if s.geometry]


def rebuild(db):
    with import_run(db, "matching", "derived") as run:
        db.query(models.SegmentLink).delete()
        db.query(models.RoutePlace).delete()
        places = db.query(models.Place).all()
        closures = db.query(models.RoadClosure).filter(permitted(models.RoadClosure)).all()
        slides = db.query(models.LandslideEvent).all()
        for route in db.query(models.Route).filter(
                models.Route.dataset == PILOT, models.Route.corridor_key.isnot(None)):
            segments, on_route, close_by = _load_segments(db, route), {}, set()
            for place in places:
                dist, seg, km = nearest(segments, place.latitude, place.longitude)
                if dist <= PLACE_ELSEWHERE_KM:
                    close_by.add(fold(place.name))
                if dist <= PLACE_ON_ROUTE_KM:
                    db.add(models.RoutePlace(route_id=route.id, place_id=place.id,
                                             km=round(km, 1), offset_km=round(dist, 2)))
                    on_route.setdefault(fold(place.name), (km, place.name))
                    run.inserted += 1

            # Village names repeat, so a name counts as elsewhere only if no bearer is close by.
            elsewhere = {fold(p.name) for p in places} - close_by

            def link(seg, kind, record, basis):
                db.add(models.SegmentLink(segment_id=seg.id, kind=kind, record_id=record.id, basis=basis))
                run.inserted += 1

            for c in closures:
                if c.latitude is not None and c.longitude is not None:
                    dist, seg, _ = nearest(segments, c.latitude, c.longitude)
                    if dist <= CLOSURE_KM:
                        link(seg, "closure", c, f"reported {dist * 1000:.0f} m from this segment")
                elif c.road_type in MATCHED_ROAD_TYPES:
                    linked = set()
                    for pair in shared_stretches(c.road_name, on_route, elsewhere):
                        (low, first), (high, last) = sorted(on_route[n] for n in pair)
                        for seg, _ in segments:
                            if (seg.id not in linked and seg.start_km < high
                                    and seg.start_km + seg.distance_km > low and seg.district == c.district
                                    and class_compatible(c.road_type, seg.road_ref)):
                                linked.add(seg.id)
                                link(seg, "closure", c, f"road name matches {first} - {last}; exact km not mapped")
            for s in slides:
                for seg, points in segments:
                    dist, _, _ = nearest([(seg, points)], s.latitude, s.longitude)
                    if dist <= max(LANDSLIDE_KM, s.location_accuracy_km or 0):
                        link(seg, "landslide", s, f"recorded {dist:.1f} km from this segment")
        run.fetched = len(places) + len(closures) + len(slides)
    return run
