from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from backend import models
from backend.agents.hazard.predictor import HazardPredictor
from backend.agents.hazard.risk_engine import calculate_weighted_risk

class HazardAgent:
    def __init__(self, db: Session):
        self.db = db
        self.predictor = HazardPredictor()

    def get_route(self, origin: str, destination: str):
        return self.db.query(models.Route).filter_by(
            origin=origin, destination=destination
        ).first()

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
        visibility = weather.visibility_m if weather.visibility_m is not None else 999.0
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

    def compute_risk_score(self, route: models.Route) -> dict:
        base = route.base_hazard_score
        latest_weather = self.get_latest_weather(route.id)
        weather_risk = self.calculate_weather_risk(latest_weather)
        recent_incidents = self.get_recent_incidents(route.id, days=7)
        incident_risk = self.calculate_incident_risk(recent_incidents)

        # Use predictor if model exists, else fallback weighted
        features = {
            "base_hazard": base,
            "rainfall_mm": latest_weather.rainfall_mm if latest_weather else 0.0,
            "visibility_m": latest_weather.visibility_m if latest_weather else 999.0,
            "wind_speed_kmh": latest_weather.wind_speed_kmh if latest_weather else 0.0,
            "snow_flag": 1 if (latest_weather and latest_weather.snow_flag) else 0,
            "total_incident_severity": sum(inc.severity for inc in recent_incidents) if recent_incidents else 0,
        }
        final_score = self.predictor.predict(features)
        if final_score is None:
            final_score = calculate_weighted_risk(base, weather_risk, incident_risk)

        final_score = round(final_score, 1)

        if final_score >= 70:
            status = "High Risk"
        elif final_score >= 40:
            status = "Moderate Risk"
        else:
            status = "Low Risk"

        reasons = []
        if latest_weather:
            rainfall = latest_weather.rainfall_mm
            visibility = latest_weather.visibility_m
            wind_speed = latest_weather.wind_speed_kmh
            snow_flag = latest_weather.snow_flag

            if rainfall is not None and rainfall > 0:
                reasons.append(f"Rainfall {rainfall:.1f} mm")
            if visibility is not None and visibility < 5:
                reasons.append(f"Visibility {visibility:.1f} km")
            if wind_speed is not None and wind_speed > 15:
                reasons.append(f"Wind {wind_speed:.1f} km/h")
            if snow_flag:
                reasons.append("Snowfall")

        if recent_incidents:
            reasons.append(f"{len(recent_incidents)} recent incident(s)")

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
        }