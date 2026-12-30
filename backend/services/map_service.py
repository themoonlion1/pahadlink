import logging

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from backend import models
from backend.agents.hazard import HazardAgent
from backend.provenance import PILOT, visible

logger = logging.getLogger("pahadlink")

# Approximate coordinates for towns in Uttarakhand
TOWN_COORDS = {
    "Almora": (29.5975, 79.6591),
    "Dwarahat": (29.7787, 79.4286),
    "Ranikhet": (29.6408, 79.4324),
    "Nainital": (29.3919, 79.4542),
    "Haldwani": (29.2183, 79.5130),
    "Bageshwar": (29.8377, 79.7706),
    "Pithoragarh": (29.5829, 80.2091),
    "Champawat": (29.3333, 80.1000),
    "Lohaghat": (29.4018, 80.0900),
    "Kausani": (29.8437, 79.6033),
    "Mukteshwar": (29.4725, 79.6483),
    "Bhimtal": (29.3472, 79.5636),
    "Ramgarh": (29.4500, 79.5500),
    "Jageshwar": (29.6510, 79.8540),
    "Sitlakhet": (29.6167, 79.6667),
    "Didihat": (29.8000, 80.2500),
    "Munsiyari": (30.0667, 80.2333),
    "Berinag": (29.8000, 80.0500),
    "Gangolihat": (29.6667, 80.0333),
    "Patal Bhuvaneshwar": (29.5833, 80.2000),
    "Karnaprayag": (30.2667, 79.2167),
    "Rudraprayag": (30.2833, 78.9833),
    "Ukhimath": (30.5167, 79.0833),
    "Chopta": (30.4833, 79.2000),
    "Gopeshwar": (30.4000, 79.3167),
    "Joshimath": (30.5667, 79.5667),
    "Badrinath": (30.7333, 79.4833),
    "Mana": (30.7667, 79.5000),
    "Auli": (30.5333, 79.5667),
    "Dehradun": (30.3165, 78.0322),
    "Rishikesh": (30.0869, 78.2676),
    "Haridwar": (29.9457, 78.1642),
    "Mussoorie": (30.4598, 78.0664),
    "Dhanaulti": (30.4500, 78.2500),
    "Chakrata": (30.7000, 77.8500),
    "Tehri": (30.3833, 78.4833),
    "Narendranagar": (30.1667, 78.3000),
    "Pauri": (30.1500, 78.7833),
    "Srinagar": (30.2167, 78.7833),
    "Devprayag": (30.1500, 78.6000),
}

def get_route_risk_data(db: Session, origin: str = None, destination: str = None):
    """
    Compute a risk score per route using HazardAgent.

    Returns a list of dicts with route_id, origin, destination, terrain_type,
    distance_km, risk_score, status and coordinates.

    Pass ``origin``/``destination`` to score a single corridor. Each route costs one
    hazard-model prediction, so scoring all of them to render one card is wasteful —
    callers that need a single corridor should say so.

    Note ``route_id`` in the output: a corridor may have more than one variant (the
    pilot corridor has both a mountain and a valley road under the same origin and
    destination), and callers need to tell them apart rather than assuming the first
    match is the right one.
    """
    hazard_agent = HazardAgent(db)
    query = db.query(models.Route).filter(visible(models.Route))
    if origin:
        query = query.filter(models.Route.origin == origin)
    if destination:
        query = query.filter(models.Route.destination == destination)
    routes = query.order_by(models.Route.id).all()
    data = []
    for route in routes:
        try:
            # Pure read: the map renders many routes on every refresh, so we must not
            # write a RiskAssessment row per route per load. Segments aren't needed here.
            imported = route.dataset == PILOT
            risk = hazard_agent.compute_risk_score(route, persist=False, include_segments=imported)
        except SQLAlchemyError:
            raise           # a database fault must not come back as "no roads"
        except Exception:
            logger.exception("could not score route %s", route.id)
            continue
        if imported:       # surveyed-by-mappers road line, not a straight line between towns
            lines = [s.pop("geometry") for s in risk["segments"]]
            for seg, line in zip(risk["segments"], lines):
                seg["line"] = line[::max(1, len(line) // 25)] + [line[-1]]    # thinned for display
            origin_coords, dest_coords = lines[0][0], lines[-1][-1]
        else:
            origin_coords = TOWN_COORDS.get(route.origin)
            dest_coords = TOWN_COORDS.get(route.destination)
        data.append({
            "route_id": route.id,
            "origin": route.origin,
            "destination": route.destination,
            "terrain_type": route.terrain_type,
            "distance_km": route.distance_km,
            "risk_score": risk["risk_score"],
            "status": risk["status"],
            "confidence": risk.get("confidence"),
            "reasons": risk.get("reasons", []),
            "origin_coords": origin_coords,
            "dest_coords": dest_coords,
            "dataset": route.dataset, "data_class": route.data_class, "source": route.source,
            "variant": route.variant, "districts": route.districts, "road_refs": route.road_refs,
            "evidence": risk.get("evidence"), "worst_segment": risk.get("worst_segment"),
            # Factor-level detail only for a single corridor: the overview needs just the line.
            "segments": [s if origin and destination else
                         {k: s[k] for k in ("segment_index", "risk_score", "risk_level", "line")}
                         for s in risk["segments"]] if imported else [],
        })
    return data

def create_risk_map(db: Session):
    """
    Build a Folium map centered on Uttarakhand with routes colored by risk.
    Returns the map object.
    """
    import folium       # only this local helper needs it; the hosted API does not install it
    m = folium.Map(location=[30.0, 79.5], zoom_start=8)

    # Add all town markers
    for town, coords in TOWN_COORDS.items():
        folium.CircleMarker(
            location=coords,
            radius=4,
            color="blue",
            fill=True,
            fill_color="blue",
            fill_opacity=0.6,
            popup=town,
        ).add_to(m)

    routes_data = get_route_risk_data(db)

    for route in routes_data:
        origin_coords = route.get("origin_coords")
        dest_coords = route.get("dest_coords")
        if not origin_coords or not dest_coords:
            continue

        if route["risk_score"] >= 70:
            color = "red"
        elif route["risk_score"] >= 40:
            color = "orange"
        else:
            color = "green"

        popup_text = f"{route['origin']} → {route['destination']}<br>Risk: {route['risk_score']} ({route['status']})"
        folium.PolyLine(
            locations=[p for s in route["segments"] for p in s["line"]] or [origin_coords, dest_coords],
            color=color,
            weight=3,
            opacity=0.7,
            popup=popup_text,
            tooltip=f"{route['origin']}→{route['destination']} risk {route['risk_score']}"
        ).add_to(m)

    return m

def create_risk_map_html(db: Session) -> str:
    m = create_risk_map(db)
    return m._repr_html_()