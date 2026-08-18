from sqlalchemy import Column,  Float, String, Boolean, Integer, DateTime, Text, ForeignKey
from .database import Base
from sqlalchemy.orm import relationship
from datetime import datetime

class Route(Base):
    __tablename__ = "routes"

    id = Column(Integer, primary_key=True, index=True)
    origin = Column(String, index=True)
    destination = Column(String, index=True)
    distance_km = Column(Float)
    terrain_type = Column(String)
    base_hazard_score = Column(Integer)


class WeatherObservation(Base):
    __tablename__ = "weather_observations"

    id = Column(Integer, primary_key=True, index=True)
    route_id = Column(Integer, index=True)
    timestamp = Column(DateTime)
    rainfall_mm = Column(Float)
    visibility_m = Column(Float)
    temperature_c = Column(Float)
    wind_speed_kmh = Column(Float)
    snow_flag = Column(Boolean, default=False)
    confidence = Column(Float, nullable=True)   # 0.0 to 1.0
    source = Column(String, nullable=True)      # e.g., "simulated", "user_report"

class Incident(Base):
    __tablename__ = "incidents"

    id = Column(Integer, primary_key=True, index=True)
    route_id = Column(Integer, index=True)
    timestamp = Column(DateTime)
    incident_type = Column(String)
    severity = Column(Integer)
    description = Column(String, nullable=True)
    confidence = Column(Float, nullable=True)
    source = Column(String, nullable=True)

class VehicleAvailability(Base):
    __tablename__ = "vehicle_availability"

    id = Column(Integer, primary_key=True, index=True)
    route_id = Column(Integer, index=True)
    day_of_week = Column(Integer)
    hour = Column(Integer)
    available_vehicles = Column(Integer)
    demand_level = Column(Integer)
    confidence = Column(Float, nullable=True)
    source = Column(String, nullable=True)

class EmergencyEvent(Base):
    __tablename__ = "emergency_events"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True)
    route_id = Column(Integer, nullable=True)
    timestamp = Column(DateTime, default=datetime.utcnow)
    sensor_data = Column(String)  # JSON string containing sensor readings
    confidence_score = Column(Float)
    status = Column(String)  # "detected", "confirmed", "canceled"
    description = Column(String, nullable=True) 

class OfflineMessage(Base):
    __tablename__ = "offline_messages"

    id = Column(Integer, primary_key=True, index=True)
    sender_id = Column(Integer, nullable=True)
    recipient_id = Column(Integer, nullable=True)
    content = Column(String)
    timestamp = Column(DateTime, default=datetime.utcnow)
    is_synced = Column(Boolean, default=False)
    synced_at = Column(DateTime, nullable=True)     

class RouteSegment(Base):
    __tablename__ = "route_segments"

    id = Column(Integer, primary_key=True, index=True)
    route_id = Column(Integer, ForeignKey("routes.id"))
    segment_index = Column(Integer)                # 0-based order
    start_lat = Column(Float, nullable=True)
    start_lon = Column(Float, nullable=True)
    end_lat = Column(Float, nullable=True)
    end_lon = Column(Float, nullable=True)
    distance_km = Column(Float)
    terrain_type = Column(String)                  # valley, mountain, steep_mountain, high_altitude
    base_hazard_score = Column(Integer)            # 0-100
    current_risk_score = Column(Integer, nullable=True)  # computed later
    risk_level = Column(String, nullable=True)     # low, moderate, high
    last_updated = Column(DateTime, default=datetime.utcnow)

class ServiceProvider(Base):
    __tablename__ = "service_providers"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String)
    service_type = Column(String)                  # mechanic, fuel, puncture, medical, police, food, accommodation, towing, electric_charge, general
    latitude = Column(Float)
    longitude = Column(Float)
    phone = Column(String, nullable=True)
    is_verified = Column(Boolean, default=False)
    trust_score = Column(Float, default=0.5)       # 0.0 to 1.0
    availability = Column(String, nullable=True)   # "24x7", "daytime", etc.
    response_radius_km = Column(Float, default=10.0)
    description = Column(Text, nullable=True)

class HelpRequest(Base):
    __tablename__ = "help_requests"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True)
    location_lat = Column(Float, nullable=True)
    location_lon = Column(Float, nullable=True)
    problem_type = Column(String)                  # breakdown, puncture, fuel, battery, medical, accident, blocked, lost, stranded, other
    severity = Column(Integer)                     # 1 (assistance), 2 (urgent), 3 (emergency)
    description = Column(Text, nullable=True)
    status = Column(String)                        # pending, matched, in_progress, resolved, canceled
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    matched_provider_id = Column(Integer, ForeignKey("service_providers.id"), nullable=True)
    connectivity_state = Column(String, nullable=True)  # online, limited, offline, relay
    is_synced = Column(Boolean, default=True)
    synced_at = Column(DateTime, nullable=True)

class ConnectivityEvent(Base):
    __tablename__ = "connectivity_events"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True)
    state = Column(String)                         # online, limited, offline, relay_available, no_relay
    timestamp = Column(DateTime, default=datetime.utcnow)
    details = Column(Text, nullable=True)

class CommunityReport(Base):
    __tablename__ = "community_reports"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True)
    route_id = Column(Integer, ForeignKey("routes.id"), nullable=True)
    segment_id = Column(Integer, ForeignKey("route_segments.id"), nullable=True)
    report_type = Column(String)                   # hazard, weather, road_condition, incident, transportation
    description = Column(Text)
    severity = Column(Integer, nullable=True)
    confidence = Column(Float, default=0.5)        # 0.0 to 1.0
    source = Column(String, nullable=True)         # official, verified_user, user, sensor, unverified
    verified_count = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)   