"""
Segment-by-segment hazard assessment for imported (pilot) corridors.

This is an explainable heuristic, not a trained model: the only hazard model in the project
was trained on synthetic labels, so it is never applied to real roads. Each factor adds
points up to a cap and carries its evidence. The weights are judgement calls that have NOT
been validated against outcomes; they exist to rank segments and to show their reasons.

A factor with no usable data is listed under ``missing`` and adds nothing. "Low" is therefore only
said when weather, warnings and closures were all checked. Without fresh weather a low score is
"Insufficient data"; without warnings or closures it is "Partial check". Evidence of danger still
counts: a road can be Moderate or High with inputs missing.
"""
import json
import re
from collections import defaultdict
from datetime import timedelta

from backend import models
from backend.ingestion.common import last_success
from backend.ingestion.sources import connected
from backend.provenance import FORECAST, IST, age_hours, is_stale, now_ist, visible

CAPS = {"terrain": 30, "weather": 40, "warning": 25, "closure_history": 10,
        "landslide_history": 15, "community": 10}
WARNING_POINTS = {"Extreme": 25, "Severe": 18, "Moderate": 10, "Minor": 5}
ACTIVE_CLOSURE_POINTS = {"closed": 60, "partial": 30}
PLAINS_BELOW_M = 600       # "plains of Nainital" means the Bhabar/Terai strip, not the hills
COMMUNITY_HAZARDS = ("landslide", "road_blocked", "flooding", "fog", "snow", "accident")
COMMUNITY_HOURS = 48
INPUTS = ("terrain", "weather", "warnings", "closures", "landslides")
DISCLAIMER = "Rule-based estimate with unvalidated weights. Not a safety guarantee."


def level_of(score):
    return "High" if score >= 70 else "Moderate" if score >= 40 else "Low"


def honest_level(level, missing):
    if level != "Low":
        return level
    if "weather" in missing:
        return "Insufficient data"
    return "Partial check" if {"warnings", "closures"} & set(missing) else level


def _factor(name, points, text, data_class, **extra):
    return {"factor": name, "points": int(round(points)), "evidence": text, "data_class": data_class, **extra}


def warning_applies(warning, seg):
    """District match, refined when the text limits a district to its plains."""
    if f",{seg.district}," not in (warning.districts or ""):
        return False
    plains = re.search(r"plains of(.*?)(?:districts?\b|$)", warning.headline or "", re.I | re.S)
    return not (plains and seg.district.lower() in plains[1].lower()
                and (seg.elevation_m or 0) >= PLAINS_BELOW_M)


class SegmentRiskAssessor:
    def __init__(self, db, weather_scale):
        self.db, self.weather_scale, self.now = db, weather_scale, now_ist()

    # ------------------------------------------------------------- shared evidence
    def feed_state(self):
        """Which feeds are fresh and complete enough to rely on; a quiet stale feed is not good news."""
        state = {}
        for name, pipeline in (("warnings", "warnings"), ("closures", "closures")):
            run = last_success(self.db, pipeline)
            state[name] = (connected(name) and run is not None and run.status == "success"
                           and not is_stale(name, run.finished_at, self.now))
        state["landslides"] = self.db.query(models.LandslideEvent.id).filter(
            visible(models.LandslideEvent)).first() is not None
        return state

    def weather_at(self, keys, when):
        """
        {grid_key: conditions} at ``when``: the nearest hour, rain over the previous 24 h, and
        the heaviest hour of the next 6. Cells without a row within 90 minutes are absent.
        """
        W = models.WeatherObservation
        rows = self.db.query(W).filter(
            W.grid_key.in_(keys), W.source == "open_meteo", visible(W),
            W.timestamp > when - timedelta(hours=24), W.timestamp <= when + timedelta(hours=6)).all()
        grouped, out = defaultdict(list), {}
        for row in rows:
            grouped[row.grid_key].append(row)
        for key, items in grouped.items():
            current = min(items, key=lambda r: abs(r.timestamp - when))
            if abs(current.timestamp - when) > timedelta(minutes=90):
                continue
            past = [r.rainfall_mm for r in items if r.timestamp <= when and r.rainfall_mm is not None]
            ahead = [r.rainfall_mm for r in items if r.timestamp > when and r.rainfall_mm is not None]
            out[key] = {
                "row": current, "stale": is_stale("weather", current.last_seen_at, self.now),
                "rain_24h_mm": round(sum(past), 1) if len(past) >= 20 else None,
                "peak_rain_next_6h_mm": max(ahead) if ahead else None}
        return out

    def _links(self, segment_ids, kind, model):
        found = defaultdict(list)
        for link, record in self.db.query(models.SegmentLink, model).join(
                model, model.id == models.SegmentLink.record_id).filter(
                models.SegmentLink.segment_id.in_(segment_ids), models.SegmentLink.kind == kind,
                visible(model)):
            found[link.segment_id].append((link, record))
        return found

    # ------------------------------------------------------------- factors
    def _weather_factor(self, wx):
        row, parts, points = wx["row"], [], 0.4 * self.weather_scale(wx["row"])
        if row.rainfall_mm:
            parts.append(f"{row.rainfall_mm:.1f} mm rain in the hour")
        rain = wx["rain_24h_mm"]
        if rain is not None and rain >= 20:         # saturated slopes fail after the rain, not during it
            points += 15 if rain >= 50 else 8
            parts.append(f"{rain:.0f} mm rain in the previous 24 h")
        peak = wx["peak_rain_next_6h_mm"]
        if peak is not None and peak > 3 and peak > (row.rainfall_mm or 0):
            points += 5
            parts.append(f"up to {peak:.1f} mm/h expected within 6 h")
        if row.visibility_km is not None and row.visibility_km < 5:
            parts.append(f"visibility about {row.visibility_km:.1f} km")
        if row.wind_speed_kmh is not None and row.wind_speed_kmh > 15:
            parts.append(f"wind {row.wind_speed_kmh:.0f} km/h")
        if row.snow_flag:
            parts.append("snowfall")
        return _factor("weather", min(CAPS["weather"], points),
                       ("; ".join(parts) or "no adverse weather indicated").capitalize(),
                       row.data_class, source=row.source)

    def assess(self, route, when=None):
        when = when or self.now
        if when.tzinfo:
            when = when.astimezone(IST).replace(tzinfo=None)
        segments = self.db.query(models.RouteSegment).filter_by(route_id=route.id).order_by(
            models.RouteSegment.segment_index).all()
        ids = [s.id for s in segments]
        feeds = self.feed_state()
        weather = self.weather_at({s.weather_key for s in segments}, when)
        closures = self._links(ids, "closure", models.RoadClosure)
        slides = self._links(ids, "landslide", models.LandslideEvent)
        W, C = models.OfficialWarning, models.CommunityReport
        warnings = self.db.query(W).filter(
            visible(W), W.effective_at <= when, W.expires_at >= when).all()
        reports = self.db.query(C).filter(
            visible(C), C.route_id == route.id, C.report_type.in_(COMMUNITY_HAZARDS),
            C.created_at >= when - timedelta(hours=COMMUNITY_HOURS), C.created_at <= when).all()
        closure_run = last_success(self.db, "closures")
        results = [self._segment(s, feeds, weather.get(s.weather_key), closures[s.id], slides[s.id],
                                 warnings, reports, closure_run) for s in segments]
        return results, feeds, warnings, weather

    def _segment(self, seg, feeds, wx, closures, slides, warnings, reports, closure_run):
        factors, missing = [], []
        closed = None
        if seg.slope_degree is None:
            missing.append("terrain")
        else:
            factors.append(_factor(
                "terrain", min(CAPS["terrain"], seg.base_hazard_score or 0),
                f"hillside slope about {seg.slope_degree:.0f}°, elevation about {seg.elevation_m:.0f} m",
                "estimated", source="open_meteo"))
        if wx is None or wx["stale"]:
            missing.append("weather")
        else:
            factors.append(self._weather_factor(wx))
        if not feeds["warnings"]:
            missing.append("warnings")
        for w in warnings:      # an alert still in force counts even if the feed has since gone quiet
            if warning_applies(w, seg):
                factors.append(_factor("warning", WARNING_POINTS.get(w.severity, 5),
                                       f"{w.sender}: {w.headline or w.event}", w.data_class,
                                       source=w.source, expires_at=w.expires_at.isoformat()))
        if not feeds["closures"]:
            missing.append("closures")
        history = []
        for link, c in closures:
            # A dashboard record is current only if the latest import still listed it.
            current = c.source != "pwd_uk" or (closure_run and c.last_seen_at >= closure_run.started_at)
            if c.status in ACTIVE_CLOSURE_POINTS and current:
                exact = c.latitude is not None
                if closed != "closed":
                    closed = c.status
                factors.append(_factor(
                    "active_closure", ACTIVE_CLOSURE_POINTS[c.status] * (1 if exact else 0.5),
                    f"{c.road_name}: reported {c.status} since {c.closed_at:%d %b %Y} ({link.basis})",
                    c.data_class, source=c.source, located_exactly=exact))
            else:
                history.append(c)
        if history:
            newest = max(c.closed_at for c in history)
            factors.append(_factor(
                "closure_history", min(CAPS["closure_history"], 2 * len(history)),
                f"{len(history)} past closure(s) recorded on this road in {seg.district} district, "
                f"latest {newest:%d %b %Y}; exact km not mapped", "reported", source=history[0].source))
        if not feeds["landslides"]:
            missing.append("landslides")
        if slides:
            factors.append(_factor("landslide_history", min(CAPS["landslide_history"], 5 * len(slides)),
                                   f"{len(slides)} recorded landslide(s) nearby", "reported",
                                   source=slides[0][1].source))
        near = [r for r in reports if r.segment_id in (None, seg.id)]
        if near:
            worst = max(near, key=lambda r: r.severity or 1)
            factors.append(_factor(
                "community", min(CAPS["community"], 2 * (worst.severity or 1)),
                f"{len(near)} unverified traveller report(s) in {COMMUNITY_HOURS} h: "
                f"{worst.report_type.replace('_', ' ')}", "reported", source=worst.source))

        # Several warnings for one district describe the same weather: count the worst only.
        # The rest stay listed at 0 points, so the points shown always add up to the score.
        factors.sort(key=lambda f: -f["points"])
        counted = set()
        for f in factors:
            f["counted"] = f["factor"] not in counted
            counted.add(f["factor"])
            if not f["counted"]:
                f["points"] = 0
        factors.sort(key=lambda f: -f["points"])
        score = min(100, sum(f["points"] for f in factors))
        level = honest_level(level_of(score), missing)
        return {
            "segment_index": seg.segment_index, "segment_id": seg.id,
            "start_km": seg.start_km, "distance_km": seg.distance_km,
            "district": seg.district, "road_ref": seg.road_ref,
            "terrain_type": seg.terrain_type, "elevation_m": seg.elevation_m,
            "slope_degree": seg.slope_degree, "risk_score": score, "risk_level": level,
            "closure_status": closed, "top_reason": factors[0]["evidence"] if factors else "no evidence available",
            "factors": factors, "missing": missing,
            "geometry": json.loads(seg.geometry) if seg.geometry else None,
        }


def summarise(route, results, feeds, warnings, weather, now):
    """Route-level view in the same shape the demo scorer returns."""
    worst = max(results, key=lambda r: r["risk_score"])
    missing = sorted({m for r in results for m in r["missing"]})
    available = [i for i in INPUTS if i not in missing]
    score = worst["risk_score"]
    level = honest_level(level_of(score), missing)
    status = level if level in ("Insufficient data", "Partial check") else f"{level} Risk"
    by_factor = {f["factor"]: f["points"] for f in reversed(worst["factors"])}
    reasons = [f["evidence"] for f in worst["factors"] if f["points"] > 0][:4]
    rows = [w["row"] for w in weather.values()]
    return {
        "route": f"{route.origin} → {route.destination}",
        "risk_score": score, "status": status,
        "mean_score": round(sum(r["risk_score"] * r["distance_km"] for r in results)
                            / sum(r["distance_km"] for r in results), 1),
        "components": {
            "base_hazard": by_factor.get("terrain", 0), "weather_risk": by_factor.get("weather", 0),
            "incident_risk": sum(v for k, v in by_factor.items() if k not in ("terrain", "weather"))},
        "reasons": reasons or ["No adverse evidence in the available data"],
        # Share of the five inputs that were present and fresh - NOT a probability of being right.
        "confidence": round(len(available) / len(INPUTS), 2),
        "evidence": {"available": available, "missing": missing, "disclaimer": DISCLAIMER,
                     "weather_age_hours": max((age_hours(r.last_seen_at, now) for r in rows), default=None),
                     "uses_forecast": any(r.data_class == FORECAST for r in rows)},
        "source": "segment_rules_v1", "predicted_probability": None,
        "worst_segment": {k: worst[k] for k in ("segment_index", "start_km", "distance_km", "district")},
        "active_warnings": len({w.id for w in warnings
                                if any(f",{r['district']}," in (w.districts or "") for r in results)}),
        "segments": results,
    }
