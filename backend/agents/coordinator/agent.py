from datetime import datetime
from sqlalchemy.orm import Session
from backend import models
from backend.agents.mobility import MobilityAgent
from backend.agents.hazard import HazardAgent
from backend.agents.assistance import AssistanceAgent
from backend.agents.connectivity import ConnectivityAgent
from backend.agents.transit import TransitAgent


class CoordinatorAgent:
    """
    Central agent that orchestrates the Mobility, Hazard, Transit, Assistance,
    and Connectivity agents and produces combined recommendations.
    """

    def __init__(self, db: Session):
        self.db = db
        self.mobility_agent = MobilityAgent(db)
        self.hazard_agent = HazardAgent(db)
        self.transit_agent = TransitAgent(db)
        self.assistance_agent = AssistanceAgent(db)
        self.connectivity_agent = ConnectivityAgent(db)

    def _find_alternative_route(self, origin, destination, current_risk_score):
        alternatives = self.db.query(models.Route).filter_by(
            origin=origin, destination=destination
        ).all()
        best_alt = None
        best_score = current_risk_score
        for alt_route in alternatives:
            # Pure read: no DB writes, no segment work — we only need the number here.
            alt_risk = self.hazard_agent.compute_risk_score(
                alt_route, persist=False, include_segments=False
            )["risk_score"]
            if alt_risk < best_score:
                best_alt = alt_route
                best_score = alt_risk
        if best_alt:
            return {
                "origin": best_alt.origin,
                "destination": best_alt.destination,
                "risk_score": best_score,
                "terrain_type": best_alt.terrain_type,
                "distance_km": best_alt.distance_km,
            }
        return None

    def query(self, origin: str, destination: str, target_time: datetime = None):
        """
        Main entry point for a journey query.
        """
        if target_time is None:
            tomorrow = datetime.now().replace(hour=8, minute=0, second=0, microsecond=0)
            target_time = tomorrow

        mobility_result = self.mobility_agent.get_recommendation(origin, destination, target_time)

        if not mobility_result.get("route_found"):
            return {
                "success": False,
                "message": mobility_result.get("message", "Route not found")
            }

        route = self.hazard_agent.get_route(origin, destination)
        # Persist the primary assessment once (audit trail + segment write-back).
        hazard_result = self.hazard_agent.compute_risk_score(route, persist=True)

        # Transit intelligence: the train/flight-style board for this corridor.
        transit_board = self.transit_agent.get_transit_board(origin, destination, target_time)

        alternative = None
        if hazard_result["risk_score"] >= 70:
            alternative = self._find_alternative_route(origin, destination, hazard_result["risk_score"])

        final_advice = self._combine(mobility_result, hazard_result, alternative, transit_board)

        response = {
            "success": True,
            "route": f"{origin} → {destination}",
            "target_time": target_time.isoformat(),
            "mobility": mobility_result,
            "hazard": hazard_result,
            "transit": transit_board,
            "final_recommendation": final_advice,
        }
        if alternative:
            response["alternative_route"] = alternative
        return response

    def _combine(self, mobility: dict, hazard: dict, alternative: dict = None,
                 transit: dict = None) -> str:
        mobility_level = mobility.get("availability_level", "Unknown")
        hazard_score = hazard.get("risk_score", 0)
        recommended_window = mobility.get("recommended_window_tomorrow")

        if hazard_score >= 70:
            risk_advice = "⚠️ Travel is NOT recommended due to high risk."
        elif hazard_score >= 40:
            risk_advice = "⚠️ Travel with caution. Consider delaying or taking an alternative route."
        else:
            risk_advice = "✅ Route seems safe for travel."

        if mobility_level == "High":
            mobility_advice = "Vehicle availability is high."
        elif mobility_level == "Moderate":
            mobility_advice = "Vehicle availability is moderate; you may need to wait."
        else:
            mobility_advice = "Vehicle availability is low; plan ahead or arrange a lift."

        advice = f"{mobility_advice} {risk_advice}"

        # Prefer the concrete transit board headline when we have one — it is the most
        # actionable, honestly-hedged piece of information ("bus expected 08:15–08:24").
        transit_summary = None
        if transit and transit.get("best_option"):
            transit_summary = transit["best_option"].get("summary")
        if transit_summary:
            advice += f" {transit_summary}"
        elif recommended_window:
            advice += f" Best departure window tomorrow: {recommended_window}."

        if alternative:
            advice += (
                f" Consider alternative: {alternative['origin']} → {alternative['destination']} "
                f"via {alternative['terrain_type']} (risk {alternative['risk_score']})."
            )

        return advice

    # New methods for V1
    def request_help(self, location_lat: float, location_lon: float, problem_type: str,
                     severity: int, description: str = None, user_id=None):
        """
        Create a help request using AssistanceAgent.
        """
        return self.assistance_agent.create_help_request(
            location_lat=location_lat,
            location_lon=location_lon,
            problem_type=problem_type,
            severity=severity,
            description=description,
            user_id=user_id,
        )

    def get_transit_board(self, origin: str, destination: str, target_time: datetime = None):
        """
        Return the transit board for a corridor (exposed directly for the transit endpoint).
        """
        return self.transit_agent.get_transit_board(origin, destination, target_time)

    def get_connectivity_status(self):
        """
        Return current connectivity status.
        """
        return self.connectivity_agent.get_status()
