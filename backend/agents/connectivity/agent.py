from datetime import datetime
from sqlalchemy.orm import Session
from backend import models
from backend.hosting import hosted
from backend.communication.offline_manager import OfflineManager
from backend.communication.sync import SyncManager
from backend.communication.bluetooth_mock import BluetoothMock

class ConnectivityAgent:
    VALID_STATES = ["ONLINE", "LIMITED", "OFFLINE", "RELAY_AVAILABLE", "NO_RELAY"]

    def __init__(self, db: Session):
        self.db = db
        self.offline_manager = OfflineManager(db)
        self.sync_manager = SyncManager(db)
        self.bluetooth = BluetoothMock()

    def set_state(self, new_state: str):
        """
        Set network state and record an event. State is persisted via the
        ConnectivityEvent table (not an in-memory attribute), because a new
        ConnectivityAgent is created per-request — an in-memory attribute would
        silently reset to ONLINE on every single request.
        """
        if new_state not in self.VALID_STATES:
            raise ValueError(f"Invalid state: {new_state}")
        event = models.ConnectivityEvent(
            state=new_state,
            timestamp=datetime.utcnow(),
            details=f"State changed to {new_state}"
        )
        self.db.add(event)
        self.db.commit()
        return new_state

    def get_state(self):
        """Return the most recently recorded connectivity state, defaulting to ONLINE."""
        latest = self.db.query(models.ConnectivityEvent).order_by(
            models.ConnectivityEvent.timestamp.desc()
        ).first()
        return latest.state if latest else "ONLINE"

    def store_offline_message(self, content: str, sender_id=None, recipient_id=None):
        """Store a message offline via OfflineManager."""
        return self.offline_manager.store_message(content, sender_id, recipient_id)

    def get_unsynced_messages(self):
        return self.offline_manager.get_unsynced_messages()

    def sync_messages(self):
        """Sync unsynced messages using SyncManager."""
        return self.sync_manager.sync_messages()

    def discover_nearby_devices(self):
        """Simulate Bluetooth discovery."""
        return self.bluetooth.discover_nearby_devices()

    def get_status(self):
        """Return comprehensive connectivity status."""
        if hosted():
            # The state machine and the device list are invented. Testers must not be shown either.
            return {"simulated": False, "state": "UNKNOWN", "unsynced_messages": 0, "nearby_devices": [],
                    "is_offline": False, "has_pending_sync": False}
        state = self.get_state()
        unsynced_count = len(self.get_unsynced_messages())
        nearby_devices = self.discover_nearby_devices()
        return {
            "simulated": True,      # a demo state machine, not anyone's real signal
            "state": state,
            "unsynced_messages": unsynced_count,
            "nearby_devices": nearby_devices,
            # BUGFIX: `or unsynced_count > 0` meant a single queued message made the app
            # report itself offline while it was demonstrably online (it had just talked
            # to the server to ask). Having a backlog is a separate fact from being
            # offline, so it is reported separately.
            "is_offline": state in ("OFFLINE", "NO_RELAY"),
            "has_pending_sync": unsynced_count > 0,
        }