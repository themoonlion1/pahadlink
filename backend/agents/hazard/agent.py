import json
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from backend import models
from backend.agents.hazard.predictor import HazardPredictor
from backend.agents.hazard.risk_engine import calculate_weighted_risk
from backend.agents.hazard.segment_risk import SegmentRiskAssessor, summarise
from backend.provenance import PILOT, now_ist, visible


class HazardAgent:
    # Terrain adds a fixed number of risk points; steeper/higher terrain is more
    # exposed to landslides, ice and rockfall. Slope contributes proportionally.
    TERRAIN_RISK_MODIFIER = {
        "valley": 0,
        "plain": 0,
        "mountain": 3,
        "hill": 3,
        "steep_mountain": 8,
        "high_altitude": 12,
    }

    def __init__(self, db: Session):
        self.db = db
        self.predictor = HazardPredictor()

    def get_route(self, origin: str, destination: str):
        # Lowest id = the corridor's main road; variants are imported after it.
        return self.db.query(models.Route).filter_by(
            origin=origin, destination=destination
        ).filter(visible(models.Route)).order_by(models.Route.id).first()

    def get_latest_weather(self, route_id: int):
        return self.db.query(models.WeatherObservation).filter_by(
            route_id=route_id
        ).order_by(models.WeatherObservation.timestamp.desc()).first()

    def get_recent_incidents(self, route_id: int, days=7):
        cutoff = datetime.now() - timedelta(days=days)
        return self.db.query(models.Incident).filter(
            models.Incident.route_id == route_id,
            models.Incident.timestamp >= cutoff
        ).all()

    def calculate_weather_risk(self, weather: models.WeatherObservation) -> float:
        if not weather:
            return 0.0
        rainfall = weather.rainfall_mm if weather.rainfall_mm is not None else 0.0
        visibility = weather.visibility_km if weather.visibility_km is not None else 999.0
        wind_speed = weather.wind_speed_kmh if weather.wind_speed_kmh is not None else 0.0
        snow = weather.snow_flag if weather.snow_flag is not None else False

        risk = 0.0
        if rainfall > 15:
            risk += 40
        elif rainfall > 8:
            risk += 30
        elif rainfall > 3:
            risk += 20
        elif rainfall > 0:
            risk += 10

        if visibility < 1:
            risk += 30
        elif visibility < 3:
            risk += 20
        elif visibility < 5:
            risk += 10

        if wind_speed > 30:
            risk += 20
        elif wind_speed > 15:
            risk += 10

        if snow:
            risk += 30

        return min(risk, 100.0)

    def calculate_incident_risk(self, incidents: list) -> float:
        if not incidents:
            return 0.0
        total = sum(incident.severity for incident in incidents) * 10
        return min(total, 100.0)

    def compute_risk_score(self, route: models.Route, persist: bool = False,
                           include_segments: bool = True, when: datetime = None) -> dict:
        """
        Compute a route's hazard assessment.

        This is a *pure read* by default: it performs no database writes, so it is
        safe to call repeatedly (e.g. once per route on a map refresh, or per candidate
        when searching for a safer alternative).

        Set ``persist=True`` to also store a ``RiskAssessment`` audit row (and, when
        ``include_segments`` is on, to write back each segment's current risk). Callers
        that want a stored record should ask for it explicitly rather than every read
        silently writing to the database.
        """
        if route.dataset == PILOT:
            return self._assess_imported_route(route, persist, include_segments, when)

        base = route.base_hazard_score
        latest_weather = self.get_latest_weather(route.id)
        weather_risk = self.calculate_weather_risk(latest_weather)
        recent_incidents = self.get_recent_incidents(route.id, days=7)
        incident_risk = self.calculate_incident_risk(recent_incidents)

        # Prepare feature vector for model / fallback
        features = {
            "base_hazard": base,
            "rainfall_mm": latest_weather.rainfall_mm if latest_weather else 0.0,
            "visibility_km": latest_weather.visibility_km if latest_weather else 999.0,
            "wind_speed_kmh": latest_weather.wind_speed_kmh if latest_weather else 0.0,
            "snow_flag": 1 if (latest_weather and latest_weather.snow_flag) else 0,
            "total_incident_severity": sum(inc.severity for inc in recent_incidents) if recent_incidents else 0,
        }

        # Use ML model if available, otherwise fallback weighted formula
        predicted_risk_score = self.predictor.predict(features)
        if predicted_risk_score is None:
            predicted_risk_score = calculate_weighted_risk(base, weather_risk, incident_risk)
            source = "fallback_weighted_formula"
            confidence = 0.6
        else:
            source = "ml_model"
            # Confidence based on distance from training data (simple heuristic)
            confidence = min(0.9, 0.5 + (abs(predicted_risk_score - 50) / 100))

        # Derive final risk score
        final_score = round(predicted_risk_score, 1)
        predicted_probability = final_score / 100.0

        if final_score >= 70:
            status = "High Risk"
        elif final_score >= 40:
            status = "Moderate Risk"
        else:
            status = "Low Risk"

        reasons = []
        observed_condition = {
            "rainfall_mm": latest_weather.rainfall_mm if latest_weather else None,
            "visibility_km": latest_weather.visibility_km if latest_weather else None,
            "wind_speed_kmh": latest_weather.wind_speed_kmh if latest_weather else None,
            "snow_flag": bool(latest_weather.snow_flag) if latest_weather else False,
            "recent_incidents_count": len(recent_incidents),
            "recent_incidents_severity_total": sum(inc.severity for inc in recent_incidents) if recent_incidents else 0,
        }

        if latest_weather:
            if latest_weather.rainfall_mm and latest_weather.rainfall_mm > 0:
                reasons.append(f"Rainfall {latest_weather.rainfall_mm:.1f} mm")
            if latest_weather.visibility_km and latest_weather.visibility_km < 5:
                reasons.append(f"Visibility {latest_weather.visibility_km:.1f} km")
            if latest_weather.wind_speed_kmh and latest_weather.wind_speed_kmh > 15:
                reasons.append(f"Wind {latest_weather.wind_speed_kmh:.1f} km/h")
            if latest_weather.snow_flag:
                reasons.append("Snowfall")

        if recent_incidents:
            reasons.append(f"{len(recent_incidents)} recent incident(s)")

        # Per-segment breakdown ("where on the route is the danger").
        segments = []
        if include_segments:
            segments = self.compute_segment_risks(
                route, weather_risk, incident_risk, persist=persist
            )

        # Optionally store an audit record (separates observed vs predicted vs derived).
        if persist:
            risk_assessment = models.RiskAssessment(
                route_id=route.id,
                timestamp=datetime.utcnow(),
                observed_condition=json.dumps(observed_condition),
                predicted_probability=predicted_probability,
                risk_score=int(round(final_score)),
                confidence=round(confidence, 2),
                source=source,
                explanation="; ".join(reasons) if reasons else "No significant hazards",
            )
            self.db.add(risk_assessment)
            self.db.commit()

        return {
            "route": f"{route.origin} → {route.destination}",
            "risk_score": final_score,
            "status": status,
            "components": {
                "base_hazard": base,
                "weather_risk": weather_risk,
                "incident_risk": incident_risk,
            },
            "reasons": reasons if reasons else ["No significant hazards"],
            "confidence": round(confidence, 2),
            "source": source,
            "predicted_probability": predicted_probability,
            "segments": segments,
        }

    def _assess_imported_route(self, route, persist, include_segments, when):
        """Real corridors: evidence per segment, no model trained on synthetic labels."""
        assessor = SegmentRiskAssessor(self.db, self.calculate_weather_risk)
        results, feeds, warnings, weather = assessor.assess(route, when)
        if not results:
            raise ValueError(f"Route {route.id} has no segments; re-run the roads import")
        summary = summarise(route, results, feeds, warnings, weather, assessor.now)
        if persist:
            self.db.add(models.RiskAssessment(
                route_id=route.id, timestamp=now_ist(),
                observed_condition=json.dumps({"available": summary["evidence"]["available"],
                                               "missing": summary["evidence"]["missing"]}),
                predicted_probability=None, risk_score=summary["risk_score"],
                confidence=summary["confidence"], source=summary["source"],
                explanation="; ".join(summary["reasons"])))
            for seg in self.db.query(models.RouteSegment).filter_by(route_id=route.id):
                match = next(r for r in results if r["segment_id"] == seg.id)
                seg.current_risk_score, seg.risk_level = match["risk_score"], match["risk_level"]
                seg.last_updated = now_ist()
            self.db.commit()
        if not include_segments:
            summary["segments"] = []
        return summary

    def compute_segment_risks(self, route: models.Route, weather_risk: float,
                              incident_risk: float, persist: bool = False) -> list:
        """
        Break a route down into its segments and score each one, so the user can see
        *where* on the corridor the danger is (a landslide-prone descent, an exposed
        high-altitude stretch) rather than a single number for the whole route.

        Weather and incidents are route-level here, but each segment carries its own
        base hazard, terrain and slope — which is what makes segments differ. Scores
        are bounded to 0–100.
        """
        segments = self.db.query(models.RouteSegment).filter_by(
            route_id=route.id
        ).order_by(models.RouteSegment.segment_index).all()

        results = []
        for seg in segments:
            seg_base = seg.base_hazard_score if seg.base_hazard_score is not None else 0
            terrain_mod = self.TERRAIN_RISK_MODIFIER.get(seg.terrain_type, 0)
            slope = seg.slope_degree if seg.slope_degree is not None else 0.0
            slope_mod = slope * 0.3  # ~9 points at a steep 30°

            # Contributions (kept explicit so the score stays explainable).
            base_contrib = 0.4 * seg_base
            weather_contrib = 0.4 * weather_risk
            incident_contrib = 0.2 * incident_risk
            terrain_contrib = terrain_mod + slope_mod

            raw = base_contrib + weather_contrib + incident_contrib + terrain_contrib
            score = int(round(max(0.0, min(100.0, raw))))

            if score >= 70:
                level = "High"
            elif score >= 40:
                level = "Moderate"
            else:
                level = "Low"

            # Dominant reason, so the UI can label the worst segment honestly.
            contributions = {
                "terrain/slope": terrain_contrib,
                "weather": weather_contrib,
                "recent incidents": incident_contrib,
                "baseline terrain hazard": base_contrib,
            }
            top_reason = max(contributions, key=contributions.get)

            if persist:
                seg.current_risk_score = score
                seg.risk_level = level
                seg.last_updated = datetime.utcnow()

            results.append({
                "segment_index": seg.segment_index,
                "terrain_type": seg.terrain_type,
                "distance_km": seg.distance_km,
                "elevation_m": seg.elevation_m,
                "slope_degree": seg.slope_degree,
                "risk_score": score,
                "risk_level": level,
                "top_reason": top_reason,
            })

        if persist and results:
            self.db.commit()

        return results

    def persist_risk_assessment(self, route: models.Route) -> dict:
        """
        Convenience wrapper: compute a route's risk *and* store the audit record
        (plus segment write-backs). Equivalent to ``compute_risk_score(route, persist=True)``.
        """
        return self.compute_risk_score(route, persist=True)
