from sqlalchemy import Column, Integer, String, Float, DateTime, Boolean, Text, ForeignKey
from sqlalchemy.orm import relationship
from datetime import datetime
from .database import Base

class Route(Base):
    __tablename__ = "routes"

    id = Column(Integer, primary_key=True, index=True)
    origin = Column(String, index=True)
    destination = Column(String, index=True)
    distance_km = Column(Float)
    terrain_type = Column(String)
    elevation_m = Column(Float, nullable=True)        # NEW: average elevation in meters
    slope_degree = Column(Float, nullable=True)       # NEW: average slope in degrees
    base_hazard_score = Column(Integer)

class RouteSegment(Base):
    __tablename__ = "route_segments"

    id = Column(Integer, primary_key=True, index=True)
    route_id = Column(Integer, ForeignKey("routes.id"))
    segment_index = Column(Integer)
    start_lat = Column(Float, nullable=True)
    start_lon = Column(Float, nullable=True)
    end_lat = Column(Float, nullable=True)
    end_lon = Column(Float, nullable=True)
    distance_km = Column(Float)
    terrain_type = Column(String)
    elevation_m = Column(Float, nullable=True)        # NEW
    slope_degree = Column(Float, nullable=True)       # NEW
    base_hazard_score = Column(Integer)
    current_risk_score = Column(Integer, nullable=True)
    risk_level = Column(String, nullable=True)
    source = Column(String, nullable=True)   # "real" (hand-mapped) | "synthetic" (random generator) | None
    last_updated = Column(DateTime, default=datetime.utcnow)

class WeatherObservation(Base):
    __tablename__ = "weather_observations"

    id = Column(Integer, primary_key=True, index=True)
    route_id = Column(Integer, index=True)
    timestamp = Column(DateTime)
    rainfall_mm = Column(Float)
    visibility_km = Column(Float)                     # RENAMED from visibility_m; now explicitly km
    temperature_c = Column(Float)
    wind_speed_kmh = Column(Float)
    snow_flag = Column(Boolean, default=False)
    confidence = Column(Float, nullable=True)         # 0.0 to 1.0
    source = Column(String, nullable=True)            # e.g., "simulated", "user_report", "sensor"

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
    sensor_data = Column(Text)                         # JSON string
    confidence_score = Column(Float)
    status = Column(String)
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

class ServiceProvider(Base):
    __tablename__ = "service_providers"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String)
    service_type = Column(String)
    latitude = Column(Float)
    longitude = Column(Float)
    phone = Column(String, nullable=True)
    is_verified = Column(Boolean, default=False)
    trust_score = Column(Float, default=0.5)
    availability = Column(String, nullable=True)
    response_radius_km = Column(Float, default=10.0)
    description = Column(Text, nullable=True)

class HelpRequest(Base):
    __tablename__ = "help_requests"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True)
    location_lat = Column(Float, nullable=True)
    location_lon = Column(Float, nullable=True)
    problem_type = Column(String)
    severity = Column(Integer)
    description = Column(Text, nullable=True)
    status = Column(String)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    matched_provider_id = Column(Integer, ForeignKey("service_providers.id"), nullable=True)
    connectivity_state = Column(String, nullable=True)
    is_synced = Column(Boolean, default=True)
    synced_at = Column(DateTime, nullable=True)

class ConnectivityEvent(Base):
    __tablename__ = "connectivity_events"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True)
    state = Column(String)
    timestamp = Column(DateTime, default=datetime.utcnow)
    details = Column(Text, nullable=True)

class CommunityReport(Base):
    __tablename__ = "community_reports"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True)
    route_id = Column(Integer, ForeignKey("routes.id"), nullable=True)
    segment_id = Column(Integer, ForeignKey("route_segments.id"), nullable=True)
    report_type = Column(String)
    description = Column(Text)
    severity = Column(Integer, nullable=True)
    confidence = Column(Float, default=0.5)
    source = Column(String, nullable=True)
    verified_count = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class RiskAssessment(Base):
    """
    Stores the output of hazard evaluation for a route or segment.
    Separates observed conditions from predicted probability and derived risk.
    """
    __tablename__ = "risk_assessments"

    id = Column(Integer, primary_key=True, index=True)
    route_id = Column(Integer, ForeignKey("routes.id"), nullable=True)
    segment_id = Column(Integer, ForeignKey("route_segments.id"), nullable=True)
    timestamp = Column(DateTime, default=datetime.utcnow)

    # Observed condition summary (JSON string with actual observed data)
    observed_condition = Column(Text)

    # Predicted probability from ML model (0.0 - 1.0)
    predicted_probability = Column(Float)

    # Derived risk score (0-100)
    risk_score = Column(Integer)

    # Confidence in the assessment (0.0 - 1.0)
    confidence = Column(Float)

    # Source of the data used (e.g., "simulated", "user_report", "ml_model")
    source = Column(String)

    # Optional explanation text
    explanation = Column(Text, nullable=True)

class TransitOperator(Base):
    __tablename__ = "transit_operators"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String)
    operator_type = Column(String)  # government_bus, private_bus, shared_taxi, local_taxi, community_transport
    contact_info = Column(String, nullable=True)
    reliability_score = Column(Float, default=0.7)  # 0.0 to 1.0
    is_verified = Column(Boolean, default=False)

class TransitRoute(Base):
    __tablename__ = "transit_routes"

    id = Column(Integer, primary_key=True, index=True)
    operator_id = Column(Integer, ForeignKey("transit_operators.id"))
    name = Column(String)               # e.g., "Almora-Dwarahat Bus 402"
    origin = Column(String)
    destination = Column(String)
    route_type = Column(String)         # scheduled, semi_scheduled, on_demand
    distance_km = Column(Float)
    terrain_type = Column(String, nullable=True)
    base_hazard_score = Column(Integer, nullable=True)

class TransitStop(Base):
    __tablename__ = "transit_stops"

    id = Column(Integer, primary_key=True, index=True)
    route_id = Column(Integer, ForeignKey("transit_routes.id"))
    stop_name = Column(String)
    latitude = Column(Float)
    longitude = Column(Float)
    sequence = Column(Integer)           # 0-based order
    is_major = Column(Boolean, default=False)

class TransitVehicle(Base):
    __tablename__ = "transit_vehicles"

    id = Column(Integer, primary_key=True, index=True)
    operator_id = Column(Integer, ForeignKey("transit_operators.id"))
    vehicle_number = Column(String)
    vehicle_type = Column(String)        # bus, shared_taxi, local_taxi, van
    capacity = Column(Integer, nullable=True)
    gps_enabled = Column(Boolean, default=False)
    last_location_lat = Column(Float, nullable=True)
    last_location_lon = Column(Float, nullable=True)
    last_updated = Column(DateTime, nullable=True)

class TransitSchedule(Base):
    __tablename__ = "transit_schedules"

    id = Column(Integer, primary_key=True, index=True)
    route_id = Column(Integer, ForeignKey("transit_routes.id"))
    vehicle_id = Column(Integer, ForeignKey("transit_vehicles.id"), nullable=True)
    day_of_week = Column(Integer)        # 0=Monday, 6=Sunday
    scheduled_departure_time = Column(DateTime)  # base time for that day (or a generic time)
    frequency_minutes = Column(Integer, nullable=True)  # for semi-scheduled services
    status = Column(String, default="active")  # active, inactive, cancelled

class TransitTrip(Base):
    __tablename__ = "transit_trips"

    id = Column(Integer, primary_key=True, index=True)
    schedule_id = Column(Integer, ForeignKey("transit_schedules.id"))
    vehicle_id = Column(Integer, ForeignKey("transit_vehicles.id"), nullable=True)
    scheduled_departure_datetime = Column(DateTime)
    actual_departure_datetime = Column(DateTime, nullable=True)
    scheduled_arrival_datetime = Column(DateTime, nullable=True)
    actual_arrival_datetime = Column(DateTime, nullable=True)
    status = Column(String)              # scheduled, in_progress, completed, canceled
    current_location_lat = Column(Float, nullable=True)
    current_location_lon = Column(Float, nullable=True)

class TransitObservation(Base):
    __tablename__ = "transit_observations"

    id = Column(Integer, primary_key=True, index=True)
    trip_id = Column(Integer, ForeignKey("transit_trips.id"), nullable=True)
    route_id = Column(Integer, ForeignKey("transit_routes.id"), nullable=True)
    stop_id = Column(Integer, ForeignKey("transit_stops.id"), nullable=True)
    observed_time = Column(DateTime)
    source = Column(String)              # user, sensor, driver, community
    observation_type = Column(String)    # arrival, departure, passing, delay_report
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    note = Column(Text, nullable=True)
    confidence = Column(Float, default=0.8)

class TransitPrediction(Base):
    __tablename__ = "transit_predictions"

    id = Column(Integer, primary_key=True, index=True)
    route_id = Column(Integer, ForeignKey("transit_routes.id"))
    stop_id = Column(Integer, ForeignKey("transit_stops.id"), nullable=True)
    prediction_type = Column(String)     # eta, availability, delay
    predicted_value = Column(Float)      # minutes or probability
    confidence = Column(Float)
    source = Column(String)              # statistical_model, ml_model, user_report
    timestamp = Column(DateTime, default=datetime.utcnow)
    valid_until = Column(DateTime, nullable=True)    