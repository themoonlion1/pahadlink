import json
from datetime import datetime
from sqlalchemy.orm import Session
from backend import models
from backend.agents.emergency.crash_detector import CrashDetector
from backend.agents.emergency.alert_manager import AlertManager

EXPERIMENTAL = {
    "experimental": True, "notified": False,
    "notice": "Experimental detection, not field-validated. Nobody has been contacted; call 112.",
}


class EmergencyAgent:
    def __init__(self, db: Session):
        self.db = db
        self.detector = CrashDetector()
        self.alert_manager = AlertManager(db)

    def detect_crash(self, sensor_data: dict, user_id=None, route_id=None):
        result = self.detector.evaluate(sensor_data)
        confidence = result["confidence"]
        status = result["status"]
        description = result["description"]

        event = models.EmergencyEvent(
            user_id=user_id,
            route_id=route_id,
            timestamp=datetime.utcnow(),
            sensor_data=json.dumps(sensor_data),
            confidence_score=confidence,
            status=status,
            description=description,
        )
        self.db.add(event)
        self.db.commit()
        self.db.refresh(event)

        return {
            "event_id": event.id,
            "confidence": confidence,
            "status": status,
            "description": description,
            "sensor_data": sensor_data,
            # Thresholds have never been tested against real crashes or real mountain roads.
            **EXPERIMENTAL,
        }

    def respond_to_event(self, event_id: int, action: str):
        event = self.db.query(models.EmergencyEvent).filter_by(id=event_id).first()
        if not event:
            return {"success": False, "message": "Event not found"}

        if action == "confirm":
            event.status = "confirmed"
            event.description = "Crash confirmed by user"
        elif action == "cancel":
            event.status = "canceled"
            event.description = "False alarm canceled by user"
        else:
            return {"success": False, "message": "Invalid action"}

        self.db.commit()
        return {"success": True, "event_id": event.id, "new_status": event.status, **EXPERIMENTAL}