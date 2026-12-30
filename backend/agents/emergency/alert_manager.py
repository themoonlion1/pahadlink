from backend.services.notification_service import send_alert
from backend import models
from datetime import datetime

class AlertManager:
    def __init__(self, db):
        self.db = db

    def send_notification(self, event: models.EmergencyEvent, location: str = "Unknown"):
        send_alert(event.id, event.confidence_score, location, event.user_id)

    def escalate_if_needed(self, event: models.EmergencyEvent, threshold_seconds: int = 30):
        """
        Mark event as escalated if still detected after threshold.
        Returns True if escalated.
        """
        if event.status != "detected":
            return False
        elapsed = (datetime.utcnow() - event.timestamp).total_seconds()
        if elapsed >= threshold_seconds:
            event.status = "escalated"
            event.description = "No user response. Simulated escalation: nobody has been contacted."
            self.db.commit()
            location = "Unknown"
            if event.route_id:
                route = self.db.query(models.Route).filter_by(id=event.route_id).first()
                if route:
                    location = f"{route.origin} → {route.destination}"
            self.send_notification(event, location)
            return True
        return False