import os
import joblib
import pandas as pd

class HazardPredictor:
    def __init__(self):
        self.model = None
        self.model_path = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "..", "ml", "hazard_model.pkl")
        )
        self._load_model()

    def _load_model(self):
        if os.path.exists(self.model_path):
            try:
                self.model = joblib.load(self.model_path)
            except Exception:
                self.model = None

    def predict(self, features: dict):
        if self.model is None:
            return None
        df = pd.DataFrame([features])
        return float(self.model.predict(df)[0])