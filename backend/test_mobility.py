from datetime import datetime, timedelta
from backend.database import SessionLocal
from backend import models
from backend.agents.mobility import MobilityAgent

db = SessionLocal()
agent = MobilityAgent(db)

# Get first route
route = db.query(models.Route).first()
if route:
    tomorrow = datetime.now() + timedelta(days=1)
    target_time = tomorrow.replace(hour=8, minute=0, second=0, microsecond=0)
    result = agent.get_recommendation(route.origin, route.destination, target_time)
    print("Mobility Recommendation:")
    for key, value in result.items():
        print(f"  {key}: {value}")
else:
    print("No routes found.")

db.close()