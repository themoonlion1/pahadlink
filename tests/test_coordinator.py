from backend.agents.coordinator import CoordinatorAgent
from backend import models
from datetime import datetime, timedelta

def test_query_success(db_session):
    route = models.Route(origin="A", destination="B", distance_km=10, terrain_type="mountain", base_hazard_score=40)
    db_session.add(route)
    db_session.commit()
    db_session.refresh(route)
    va = models.VehicleAvailability(route_id=route.id, day_of_week=0, hour=8, available_vehicles=10, demand_level=5)
    db_session.add(va)
    db_session.commit()

    coordinator = CoordinatorAgent(db_session)
    target = datetime.now() + timedelta(days=1)
    target = target.replace(hour=8, minute=0, second=0, microsecond=0)
    result = coordinator.query("A", "B", target)
    assert result["success"] is True
    assert "final_recommendation" in result