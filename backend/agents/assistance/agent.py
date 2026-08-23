import math
from datetime import datetime
from sqlalchemy.orm import Session
from backend import models

class AssistanceAgent:
    # Not every problem has its own provider category in the directory. "police" is the
    # clearest failure: the app sends problem_type="police" when a user reports an
    # accident, but the service_provider table contains no police rows at all (its types
    # are mechanic, puncture, fuel, towing, medical, general, food, accommodation,
    # electric_charge). An exact-type match therefore found nothing and *every* accident
    # came back "no provider matched" — the worst possible moment to return nothing.
    #
    # Falling back to a related category is better than silence, as long as the response
    # says plainly that it is not what was asked for.
    PROBLEM_TYPE_FALLBACKS = {
        "police": ["towing", "medical", "general"],
        "accident": ["towing", "medical", "general"],
        "medical": ["general"],
        "mechanic": ["towing", "puncture", "general"],
        "puncture": ["mechanic", "general"],
        "fuel": ["general", "mechanic"],
        "towing": ["mechanic", "general"],
        "battery": ["mechanic", "towing", "general"],
    }

    # Mountain roads are sparse: 20 km can contain nobody at all. Try close first, then
    # widen, and report which radius produced the match.
    SEARCH_RADII_KM = (20.0, 50.0)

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

    def find_providers_for_problem(self, lat: float, lon: float, problem_type: str,
                                   radius_km: float = None):
        """
        Find providers for a reported problem, degrading gracefully rather than
        returning nothing.

        Order of attempts: the exact service type, then related types (see
        PROBLEM_TYPE_FALLBACKS), then any provider at all — each at an increasing
        radius. Returns ``(results, match)`` where ``match`` records how the result was
        obtained so the caller can be honest about it:

            {"requested_type": "police", "service_type": "towing",
             "exact_type_match": False, "radius_km": 20.0}
        """
        radii = (radius_km,) if radius_km else self.SEARCH_RADII_KM
        chain = [problem_type] + self.PROBLEM_TYPE_FALLBACKS.get(problem_type, [])

        for radius in radii:
            for position, service_type in enumerate(chain):
                found = self.find_nearby_providers(
                    lat, lon, service_type=service_type, radius_km=radius
                )
                if found:
                    return found, {
                        "requested_type": problem_type,
                        "service_type": service_type,
                        "exact_type_match": position == 0,
                        "radius_km": radius,
                    }

        # Last resort: anyone within the widest radius. A food stall that can relay a
        # message is still better than an empty result on a mountain road.
        found = self.find_nearby_providers(lat, lon, service_type=None, radius_km=radii[-1])
        if found:
            return found, {
                "requested_type": problem_type,
                "service_type": "any",
                "exact_type_match": False,
                "radius_km": radii[-1],
            }
        return [], {
            "requested_type": problem_type,
            "service_type": None,
            "exact_type_match": False,
            "radius_km": radii[-1],
        }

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

        # Find matching providers, widening the search rather than giving up.
        nearby, match = self.find_providers_for_problem(
            location_lat, location_lon, problem_type
        )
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
                "match": match,
                # Say so when the responder is not the category that was asked for,
                # instead of quietly presenting a tow truck as if it were the police.
                "message": (
                    None if match["exact_type_match"] else
                    f"No '{match['requested_type']}' provider is listed nearby — showing "
                    f"the closest '{match['service_type']}' provider within "
                    f"{match['radius_km']:.0f} km instead."
                ),
            }
        else:
            return {
                "success": True,
                "help_request_id": help_req.id,
                "matched_provider": None,
                "all_nearby_count": 0,
                "match": match,
                "message": (
                    f"No providers of any type found within {match['radius_km']:.0f} km. "
                    f"Request saved for manual dispatch."
                ),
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