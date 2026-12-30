from backend.database import SessionLocal, require_local_database
from backend.agents.emergency import EmergencyAgent

require_local_database()      # writes test rows
db = SessionLocal()
agent = EmergencyAgent(db)

import json
from datetime import datetime
from sqlalchemy.orm import Session
from backend import models

class EmergencyAgent:
    """
    Agent that processes sensor data to detect possible crashes.
    """

    def __init__(self, db: Session):
        self.db = db

    def detect_crash(self, sensor_data: dict, user_id=None, route_id=None):
        """
        sensor_data should contain keys like:
        - acceleration_g (e.g., 9.8 for 1g)
        - rotation_rate_dps (degrees per second)
        - orientation_change_deg (change in orientation)
        - impact_force (arbitrary units)
        - post_impact_inactivity_sec (seconds of no movement after impact)
        """
        # Extract values safely
        accel = sensor_data.get("acceleration_g", 0.0)
        rotation = sensor_data.get("rotation_rate_dps", 0.0)
        orientation_change = sensor_data.get("orientation_change_deg", 0.0)
        impact_force = sensor_data.get("impact_force", 0.0)
        inactivity = sensor_data.get("post_impact_inactivity_sec", 0.0)

        # Simple threshold-based scoring
        score = 0
        if accel > 4.0:        # high acceleration (likely crash)
            score += 40
        elif accel > 2.5:
            score += 20

        if rotation > 300:     # sudden rotation
            score += 30
        elif rotation > 150:
            score += 15

        if orientation_change > 30:
            score += 20

        if impact_force > 8.0:
            score += 10

        if inactivity > 10:    # possible unconsciousness
            score += 20

        confidence = min(score, 100.0)

        # Determine status
        if confidence >= 70:
            status = "detected"
            description = "High confidence crash detected"
        elif confidence >= 40:
            status = "suspected"
            description = "Possible crash - needs user confirmation"
        else:
            status = "normal"
            description = "No crash suspected"

        # Save event to database
        event = models.EmergencyEvent(
            user_id=user_id,
            route_id=route_id,
            timestamp=datetime.utcnow(),
            sensor_data=json.dumps(sensor_data),
            confidence_score=confidence,
            status=status,
            description=description
        )
        self.db.add(event)
        self.db.commit()
        self.db.refresh(event)

        return {
            "event_id": event.id,
            "confidence": confidence,
            "status": status,
            "description": description,
            "sensor_data": sensor_data
        }