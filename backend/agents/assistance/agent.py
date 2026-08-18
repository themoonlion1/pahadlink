import math
from datetime import datetime
from sqlalchemy.orm import Session
from backend import models

class AssistanceAgent:
    def __init__(self, db: Session):
        self.db = db

    def haversine_distance(self, lat1, lon1, lat2, lon2):
        """Calculate distance in km between two lat/lon points."""
        R = 6371.0
        lat1_rad = math.radians(lat1)
        lat2_rad = math.radians(lat2)
        dlat = math.radians(lat2 - lat1)
        dlon = math.radians(lon2 - lon1)
        a = math.sin(dlat/2)**2 + math.cos(lat1_rad)*math.cos(lat2_rad)*math.sin(dlon/2)**2
        c = 2*math.atan2(math.sqrt(a), math.sqrt(1-a))
        return R * c

    def find_nearby_providers(self, lat: float, lon: float, service_type: str = None, radius_km: float = 20.0):
        """Return list of providers near a location, optionally filtered by service type."""
        providers = self.db.query(models.ServiceProvider).all()
        results = []
        for provider in providers:
            if service_type and provider.service_type != service_type:
                continue
            dist = self.haversine_distance(lat, lon, provider.latitude, provider.longitude)
            if dist <= radius_km:
                results.append({
                    "provider": provider,
                    "distance_km": round(dist, 2)
                })
        # Sort by distance, then trust score (higher better)
        results.sort(key=lambda x: (x["distance_km"], -x["provider"].trust_score))
        return results

    def create_help_request(self, location_lat: float, location_lon: float, problem_type: str, severity: int, description: str = None, user_id=None):
        # Create help request record
        help_req = models.HelpRequest(
            user_id=user_id,
            location_lat=location_lat,
            location_lon=location_lon,
            problem_type=problem_type,
            severity=severity,
            description=description,
            status="pending",
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        self.db.add(help_req)
        self.db.commit()
        self.db.refresh(help_req)

        # Find matching providers
        nearby = self.find_nearby_providers(location_lat, location_lon, service_type=problem_type)
        if nearby:
            # Assign best provider
            best = nearby[0]
            help_req.matched_provider_id = best["provider"].id
            help_req.status = "matched"
            self.db.commit()
            self.db.refresh(help_req)
            return {
                "success": True,
                "help_request_id": help_req.id,
                "matched_provider": {
                    "id": best["provider"].id,
                    "name": best["provider"].name,
                    "service_type": best["provider"].service_type,
                    "distance_km": best["distance_km"],
                    "trust_score": best["provider"].trust_score,
                    "phone": best["provider"].phone,
                },
                "all_nearby_count": len(nearby),
            }
        else:
            return {
                "success": True,
                "help_request_id": help_req.id,
                "matched_provider": None,
                "all_nearby_count": 0,
                "message": "No nearby providers found. Request saved for manual dispatch.",
            }

    def get_help_request(self, request_id: int):
        req = self.db.query(models.HelpRequest).filter_by(id=request_id).first()
        if not req:
            return None
        provider = None
        if req.matched_provider_id:
            provider = self.db.query(models.ServiceProvider).filter_by(id=req.matched_provider_id).first()
        return {
            "id": req.id,
            "status": req.status,
            "problem_type": req.problem_type,
            "severity": req.severity,
            "matched_provider": {
                "id": provider.id,
                "name": provider.name,
                "service_type": provider.service_type,
                "phone": provider.phone,
            } if provider else None,
        }