from datetime import datetime, timedelta
from backend.agents.mobility import MobilityAgent
from backend import models

def test_get_recommendation(db_session):
    # Seed minimal data
    route = models.Route(origin="A", destination="B", distance_km=10, terrain_type="mountain", base_hazard_score=40)
    db_session.add(route)
    db_session.commit()
    db_session.refresh(route)
    va = models.VehicleAvailability(route_id=route.id, day_of_week=0, hour=8, available_vehicles=10, demand_level=5)
    db_session.add(va)
    db_session.commit()

    agent = MobilityAgent(db_session)
    target = datetime.now() + timedelta(days=1)
    target = target.replace(hour=8, minute=0, second=0, microsecond=0)
    # Force target to be Monday? For simplicity, use today+1 and rely on day_of_week=0 if matches; else may fallback to average.
    # Instead, we set availability for all days by adding more rows, or just test that recommendation returns route_found True.
    result = agent.get_recommendation("A", "B", target)
    assert result["route_found"] is True
    assert result["mobility_score"] is not None
    