from datetime import datetime
from sqlalchemy.orm import Session
from backend import models

class OfflineManager:
    def __init__(self, db: Session):
        self.db = db

    def store_message(self, content: str, sender_id=None, recipient_id=None):
        """
        Store a message locally (simulates offline storage).
        """    
        msg = models.OfflineMessage(
            sender_id=sender_id,
            recipient_id=recipient_id, 
            content=content,
            is_synced=False,
        )
        self.db.add(msg)
        self.db.commit()
        self.db.refresh(msg)
        return msg

    def get_unsynced_messages(self):
        return self.db.query(models.OfflineMessage).filter_by(is_synced=False).all()