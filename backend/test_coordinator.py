from datetime import datetime, timedelta
from backend.database import SessionLocal, require_local_database
from backend import models
from backend.agents.coordinator import CoordinatorAgent

require_local_database()      # writes test rows
db = SessionLocal()
coordinator = CoordinatorAgent(db)

route = db.query(models.Route).first()
if route:
    tomorrow = datetime.now() + timedelta(days=1)
    target = tomorrow.replace(hour=8, minute=0, second=0, microsecond=0)
    result = coordinator.query(route.origin, route.destination, target)
    print("=== Coordinator Output ===")
    if result["success"]:
        print(f"Route: {result['route']}")
        print(f"Target time: {result['target_time']}")
        print(f"Mobility level: {result['mobility']['availability_level']}")
        print(f"Hazard status: {result['hazard']['status']}")
        print(f"Final recommendation: {result['final_recommendation']}")
    else:
        print("Failed:", result.get("message"))
else:
    print("No routes found.")

db.close()