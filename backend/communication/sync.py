from datetime import datetime
from sqlalchemy.orm import Session
from backend import models

class SyncManager:
    def __init__(self, db: Session):
        self.db = db

    def sync_messages(self):
        """
        Simulate syncing unsynced messages to a central server.
        Marks them as synced and records the sync time.
        """
        unsynced = self.db.query(models.OfflineMessage).filter_by(is_synced=False).all()
        for msg in unsynced:
            msg.is_synced = True
            msg.synced_at = datetime.utcnow()
        self.db.commit()
        return len(unsynced)