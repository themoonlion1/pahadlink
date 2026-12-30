import logging
from datetime import datetime

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("notification_service")

def send_alert(event_id: int, confidence: float, location: str = "Unknown", user_id=None):
    """
    Mock notification: log to console and write to a file.
    In a real system, this would send SMS/push notifications.
    """
    message = (
        f"🚨 SIMULATED EMERGENCY ALERT (written to a local log; nobody was contacted)\n"
        f"Event ID: {event_id}\n"
        f"Confidence: {confidence}\n"
        f"Location: {location}\n"
        f"User: {user_id or 'Anonymous'}\n"
        f"Time: {datetime.utcnow().isoformat()}\n"
    )
    logger.info(message)

    # Append to a local file for demonstration
    with open("emergency_alerts.log", "a") as f:
        f.write(message + "\n---\n")

    return message
