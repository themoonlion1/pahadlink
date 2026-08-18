import time
from datetime import datetime, timedelta
from backend.database import SessionLocal
from backend import models
from backend.agents.emergency.alert_manager import AlertManager

CHECK_INTERVAL = 5
ESCALATION_THRESHOLD = 30

def monitor():
    print("Emergency monitor started. Checking every", CHECK_INTERVAL, "seconds.")
    while True:
        db = SessionLocal()
        cutoff = datetime.utcnow() - timedelta(seconds=ESCALATION_THRESHOLD)
        pending_events = db.query(models.EmergencyEvent).filter(
            models.EmergencyEvent.status == "detected",
            models.EmergencyEvent.timestamp < cutoff
        ).all()

        alert_manager = AlertManager(db)
        for event in pending_events:
            alert_manager.escalate_if_needed(event)  # it will check threshold again
            print(f"Event {event.id} escalated.")

        db.close()
        time.sleep(CHECK_INTERVAL)

if __name__ == "__main__":
    monitor()