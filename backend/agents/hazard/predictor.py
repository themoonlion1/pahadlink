import os


class HazardPredictor:
    """
    Loads the trained hazard model and returns a 0–100 risk score for a feature dict.

    The model is now a *classifier* (see backend/ml/train_hazard_model.py): its
    predict_proba gives P(hazard event), which we scale to 0–100 so the rest of the
    system (HazardAgent) keeps its existing 0–100 contract, and so risk_score / 100
    equals the predicted probability. A regressor pickle is still supported as a
    fallback for backward compatibility.
    """

    def __init__(self):
        self.model = None
        self.model_path = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "..", "ml", "hazard_model.pkl")
        )
        self._load_model()

    def _load_model(self):
        if os.path.exists(self.model_path):
            try:
                import joblib       # imported late: the hosted beta has no model and no scikit-learn
                self.model = joblib.load(self.model_path)
            except Exception:
                self.model = None

    def predict(self, features: dict):
        """Return a 0–100 risk score, or None if no model is loaded."""
        if self.model is None:
            return None

        import pandas as pd
        df = pd.DataFrame([features])
        # Align columns to what the model was trained on (guards against dict-order
        # or missing/extra keys), when the model records its feature names.
        expected = getattr(self.model, "feature_names_in_", None)
        if expected is not None:
            for col in expected:
                if col not in df.columns:
                    df[col] = 0
            df = df[list(expected)]

        if hasattr(self.model, "predict_proba"):
            # Classifier: probability of the positive (hazard) class, scaled to 0–100.
            proba = float(self.model.predict_proba(df)[0][1])
            return proba * 100.0
        # Regressor fallback (older model): already on a 0–100 scale.
        return float(self.model.predict(df)[0])
