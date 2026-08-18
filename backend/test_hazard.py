from backend.database import SessionLocal
from backend import models
from backend.agents.hazard import HazardAgent

db = SessionLocal()
agent = HazardAgent(db)

# Get first 3 routes from the database
routes = db.query(models.Route).limit(3).all()

if not routes:
    print("No routes found in database.")
else:
    for route in routes:
        result = agent.compute_risk_score(route)
        print(f"\nRisk Assessment for {result['route']}:")
        print(f"  Score: {result['risk_score']} / 100")
        print(f"  Status: {result['status']}")
        print(f"  Components: {result['components']}")
        print(f"  Reasons: {result['reasons']}")

db.close()