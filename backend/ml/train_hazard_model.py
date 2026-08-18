import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_absolute_error
import joblib

from backend.database import SessionLocal
from backend import models
from backend.agents.hazard import HazardAgent

def build_dataset():
    db = SessionLocal()
    agent = HazardAgent(db)
    rows = []

    routes = db.query(models.Route).all()
    for route in routes:
        latest_weather = agent.get_latest_weather(route.id)
        recent_incidents = agent.get_recent_incidents(route.id, days=7)

        # Feature values (with safe defaults)
        rainfall = latest_weather.rainfall_mm if latest_weather else 0.0
        visibility = latest_weather.visibility_km if latest_weather else 999.0
        wind_speed = latest_weather.wind_speed_kmh if latest_weather else 0.0
        snow_flag = 1 if (latest_weather and latest_weather.snow_flag) else 0
        total_incident_severity = sum(inc.severity for inc in recent_incidents) if recent_incidents else 0

        # Target = the old weighted formula (our synthetic "truth")
        base_hazard = route.base_hazard_score
        weather_risk = agent.calculate_weather_risk(latest_weather)
        incident_risk = agent.calculate_incident_risk(recent_incidents)
        risk_score = 0.3 * base_hazard + 0.5 * weather_risk + 0.2 * incident_risk

        rows.append({
            "base_hazard": base_hazard,
            "rainfall_mm": rainfall,
            "visibility_km": visibility,   # changed
            "wind_speed_kmh": wind_speed,
            "snow_flag": snow_flag,
            "total_incident_severity": total_incident_severity,
            "risk_score": risk_score
        })

    db.close()
    return pd.DataFrame(rows)

def main():
    df = build_dataset()
    print(f"Dataset shape: {df.shape}")
    print(df.head())

    X = df.drop("risk_score", axis=1)
    y = df["risk_score"]

    # Split (small dataset, just for demonstration)
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)

    model = RandomForestRegressor(n_estimators=100, random_state=42)
    model.fit(X_train, y_train)

    preds = model.predict(X_test)
    mae = mean_absolute_error(y_test, preds)
    print(f"Test MAE: {mae:.2f}")

    # Save the model
    joblib.dump(model, "backend/ml/hazard_model.pkl")
    print("Model saved to backend/ml/hazard_model.pkl")

if __name__ == "__main__":
    main()