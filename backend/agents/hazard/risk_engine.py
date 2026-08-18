def calculate_weighted_risk(base_hazard: float, weather_risk: float, incident_risk: float) -> float:
    return (0.3 * base_hazard) + (0.5 * weather_risk) + (0.2 * incident_risk)