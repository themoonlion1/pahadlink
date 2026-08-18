class CrashDetector:
    def __init__(self):
        pass

    def evaluate(self, sensor_data: dict) -> dict:
        accel = sensor_data.get("acceleration_g", 0.0)
        rotation = sensor_data.get("rotation_rate_dps", 0.0)
        orientation_change = sensor_data.get("orientation_change_deg", 0.0)
        impact_force = sensor_data.get("impact_force", 0.0)
        inactivity = sensor_data.get("post_impact_inactivity_sec", 0.0)

        score = 0
        if accel > 4.0:
            score += 40
        elif accel > 2.5:
            score += 20

        if rotation > 300:
            score += 30
        elif rotation > 150:
            score += 15

        if orientation_change > 30:
            score += 20

        if impact_force > 8.0:
            score += 10

        if inactivity > 10:
            score += 20

        confidence = min(score, 100.0)

        if confidence >= 70:
            status = "detected"
            description = "High confidence crash detected"
        elif confidence >= 40:
            status = "suspected"
            description = "Possible crash - needs user confirmation"
        else:
            status = "normal"
            description = "No crash suspected"

        return {
            "confidence": confidence,
            "status": status,
            "description": description,
        }