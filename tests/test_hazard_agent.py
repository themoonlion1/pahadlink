from backend.agents.hazard import HazardAgent
from backend import models

def test_compute_risk_score(db_session):
    route = models.Route(origin="A", destination="B", distance_km=10, terrain_type="mountain", base_hazard_score=40)
    db_session.add(route)
    db_session.commit()
    db_session.refresh(route)

    agent = HazardAgent(db_session)
    result = agent.compute_risk_score(route)
    assert "risk_score" in result
    assert result["risk_score"] >= 0
    assert result["risk_score"] <= 100