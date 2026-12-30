from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from backend import models
from backend.provenance import now_ist, visible

class MobilityAgent:
    """
    Agent responsible for matching passengers with vehicles and predicting
    transportation availability on mountain routes.
    """

    def __init__(self, db: Session):
        self.db = db

    def get_route(self, origin: str, destination: str):
        """Find a route by origin and destination."""
        return self.db.query(models.Route).filter_by(
            origin=origin, destination=destination
        ).filter(visible(models.Route)).order_by(models.Route.id).first()

    def get_availability(self, route_id: int, target_time: datetime):
        """
        Return average available vehicles and demand for a route
        at the same day-of-week and hour as target_time.
        """
        day_of_week = target_time.weekday()  # Monday=0, Sunday=6
        hour = target_time.hour

        # Query all matching rows (should be at most one per day/hour)
        rows = self.db.query(models.VehicleAvailability).filter_by(
            route_id=route_id,
            day_of_week=day_of_week,
            hour=hour
        ).all()

        if not rows:
            # No data for this exact time, fallback to daily average for that route
            all_rows = self.db.query(models.VehicleAvailability).filter_by(
                route_id=route_id
            ).all()
            if not all_rows:
                return None
            avg_avail = sum(r.available_vehicles for r in all_rows) / len(all_rows)
            avg_demand = sum(r.demand_level for r in all_rows) / len(all_rows)
            return {
                "available_vehicles": avg_avail,
                "demand_level": avg_demand,
                "data_type": "route_average"
            }

        # Use exact matching data (if multiple, average)
        avg_avail = sum(r.available_vehicles for r in rows) / len(rows)
        avg_demand = sum(r.demand_level for r in rows) / len(rows)
        return {
            "available_vehicles": avg_avail,
            "demand_level": avg_demand,
            "data_type": "exact_match"
        }

    def compute_score(self, availability: dict):
        """
        Calculate a mobility score (0-100) from available vehicles and demand.
        Higher score = better chance of getting a ride.
        """
        if availability is None:
            return None        # no data is not the same thing as no vehicles

        avail = availability["available_vehicles"]
        demand = availability["demand_level"]

        # Simple formula: availability relative to demand
        # If avail >= demand => good
        # Score = min(100, (avail / max(demand, 1)) * 50)
        score = min(100, (avail / max(demand, 1)) * 50)
        return round(score, 1)

    def recommend_departure_window(self, route_id: int):
        """
        Find the best 2-hour departure window for the next day.
        We'll look at all hours and return the window with highest availability/demand ratio.
        """
        tomorrow = now_ist() + timedelta(days=1)
        day_of_week = tomorrow.weekday()

        rows = self.db.query(models.VehicleAvailability).filter_by(
            route_id=route_id,
            day_of_week=day_of_week
        ).all()

        if not rows:
            return None

        best_start = None
        best_score = -1
        for hour in range(0, 23, 2):  # check 0-1, 2-3, ... 22-23
            window_rows = [r for r in rows if hour <= r.hour <= hour+1]
            if not window_rows:
                continue
            avg_avail = sum(r.available_vehicles for r in window_rows) / len(window_rows)
            avg_demand = sum(r.demand_level for r in window_rows) / len(window_rows)
            score = avg_avail / max(avg_demand, 1)
            if score > best_score:
                best_score = score
                best_start = hour
        if best_start is None:
            return None
        return f"{best_start}:00 - {best_start+2}:00"

    def get_recommendation(self, origin: str, destination: str, target_time: datetime):
        """
        Main method: return a mobility recommendation for a user query.
        """
        route = self.get_route(origin, destination)
        if not route:
            return {
                "route_found": False,
                "message": f"No route found between {origin} and {destination}."
            }

        availability = self.get_availability(route.id, target_time)
        score = self.compute_score(availability)
        window = self.recommend_departure_window(route.id)

        # Map score to a descriptive level
        if score is None:
            level = "Unknown"
        elif score >= 70:
            level = "High"
        elif score >= 40:
            level = "Moderate"
        else:
            level = "Low"

        return {
            "route_found": True,
            "route": f"{origin} → {destination}",
            "target_time": target_time.isoformat(),
            "mobility_score": score,
            "availability_level": level,
            "available_vehicles_avg": availability["available_vehicles"] if availability else None,
            "demand_level_avg": availability["demand_level"] if availability else None,
            "recommended_window_tomorrow": window,
        }