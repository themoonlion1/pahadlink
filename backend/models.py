from sqlalchemy import Column, Integer, String, Float, DateTime, Boolean, Text, ForeignKey, Index
from sqlalchemy.orm import declared_attr, relationship
from datetime import datetime
from .database import Base


class ProvenanceMixin:
    """
    Where a row came from and how far to trust it. Vocabulary: backend/provenance.py.

    ``external_id`` is the source's own stable identifier. The unique index on
    (source, external_id) is what makes imports repeatable: re-running an importer
    updates the existing row instead of adding another. Rows without an external_id
    (all legacy demo rows) are exempt, because SQLite treats NULLs as distinct.
    """
    dataset = Column(String, nullable=True)               # pilot | demo
    data_class = Column(String, nullable=True)            # measured | reported | estimated | forecast | synthetic | simulated
    source = Column(String, nullable=True)
    source_ref = Column(String, nullable=True)            # URL, document or notebook reference
    external_id = Column(String, nullable=True)
    verification_status = Column(String, nullable=True)   # official | verified | open_data | unverified
    observed_at = Column(DateTime, nullable=True)         # when it was true (IST)
    imported_at = Column(DateTime, nullable=True)         # when this row was first imported (IST)
    last_seen_at = Column(DateTime, nullable=True)        # last import that still contained it (IST)

    @declared_attr.directive
    def __table_args__(cls):
        return (Index(f"ux_{cls.__tablename__}_source_ext", "source", "external_id", unique=True),)

class Route(ProvenanceMixin, Base):
    __tablename__ = "routes"

    id = Column(Integer, primary_key=True, index=True)
    origin = Column(String, index=True)
    destination = Column(String, index=True)
    distance_km = Column(Float)
    terrain_type = Column(String)
    elevation_m = Column(Float, nullable=True)        # NEW: average elevation in meters
    slope_degree = Column(Float, nullable=True)       # NEW: average slope in degrees
    base_hazard_score = Column(Integer)
    # --- imported (pilot) routes only ---
    corridor_key = Column(String, nullable=True, index=True)   # e.g. "almora-dwarahat"
    variant = Column(String, nullable=True)                    # e.g. "via Someshwar"
    districts = Column(String, nullable=True)                  # comma-separated, in travel order
    road_refs = Column(String, nullable=True)                  # e.g. "NH109, SH 58"

class RouteSegment(ProvenanceMixin, Base):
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
    # --- imported (pilot) segments only ---
    district = Column(String, nullable=True)
    road_ref = Column(String, nullable=True)
    geometry = Column(Text, nullable=True)            # JSON [[lat, lon], ...]
    start_km = Column(Float, nullable=True)           # distance from the route's origin
    weather_key = Column(String, nullable=True, index=True)   # -> WeatherObservation.grid_key

class WeatherObservation(ProvenanceMixin, Base):
    __tablename__ = "weather_observations"

    id = Column(Integer, primary_key=True, index=True)
    route_id = Column(Integer, index=True)
    timestamp = Column(DateTime)
    rainfall_mm = Column(Float)
    visibility_km = Column(Float)                     # RENAMED from visibility_m; now explicitly km
    temperature_c = Column(Float)
    wind_speed_kmh = Column(Float)
    snow_flag = Column(Boolean, default=False)
    grid_key = Column(String, nullable=True, index=True)      # "29.60,79.70"; shared by nearby segments
    confidence = Column(Float, nullable=True)         # 0.0 to 1.0
    source = Column(String, nullable=True)            # e.g., "simulated", "user_report", "sensor"

class Incident(ProvenanceMixin, Base):
    __tablename__ = "incidents"

    id = Column(Integer, primary_key=True, index=True)
    route_id = Column(Integer, index=True)
    timestamp = Column(DateTime)
    incident_type = Column(String)
    severity = Column(Integer)
    description = Column(String, nullable=True)
    confidence = Column(Float, nullable=True)
    source = Column(String, nullable=True)

class VehicleAvailability(ProvenanceMixin, Base):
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

class ServiceProvider(ProvenanceMixin, Base):
    __tablename__ = "service_providers"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String)
    service_type = Column(String)
    latitude = Column(Float)
    longitude = Column(Float)
    phone = Column(String, nullable=True)
    is_verified = Column(Boolean, default=False)
    trust_score = Column(Float, nullable=True)        # NULL = not rated (never defaulted)
    availability = Column(String, nullable=True)
    response_radius_km = Column(Float, nullable=True) # NULL = unknown
    description = Column(Text, nullable=True)
    subtype = Column(String, nullable=True)           # hospital, clinic, pharmacy ... (source's own category)
    district = Column(String, nullable=True)
    address = Column(String, nullable=True)

class HelpRequest(Base):
    __tablename__ = "help_requests"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True)
    location_lat = Column(Float, nullable=True)     # rounded to about 1 km; NULL = position unknown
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

class BetaFeedback(Base):
    """What testers type into the feedback form. Never copied, published or used for scoring."""
    __tablename__ = "beta_feedback"

    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime)                  # IST
    rating = Column(String, nullable=True)         # useful, partly, not_useful
    screen = Column(String, nullable=True)
    message = Column(Text)

class ConnectivityEvent(Base):
    __tablename__ = "connectivity_events"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True)
    state = Column(String)
    timestamp = Column(DateTime, default=datetime.utcnow)
    details = Column(Text, nullable=True)

class CommunityReport(ProvenanceMixin, Base):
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

class TransitOperator(ProvenanceMixin, Base):
    __tablename__ = "transit_operators"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String)
    operator_type = Column(String)  # government_bus, private_bus, shared_taxi, local_taxi, community_transport
    contact_info = Column(String, nullable=True)
    reliability_score = Column(Float, nullable=True)  # 0.0 to 1.0; NULL = never assessed
    is_verified = Column(Boolean, default=False)

class TransitRoute(ProvenanceMixin, Base):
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

class TransitStop(ProvenanceMixin, Base):
    __tablename__ = "transit_stops"

    id = Column(Integer, primary_key=True, index=True)
    route_id = Column(Integer, ForeignKey("transit_routes.id"))
    stop_name = Column(String)
    latitude = Column(Float)
    longitude = Column(Float)
    sequence = Column(Integer)           # 0-based order
    is_major = Column(Boolean, default=False)

class TransitVehicle(ProvenanceMixin, Base):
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

class TransitSchedule(ProvenanceMixin, Base):
    __tablename__ = "transit_schedules"

    id = Column(Integer, primary_key=True, index=True)
    route_id = Column(Integer, ForeignKey("transit_routes.id"))
    vehicle_id = Column(Integer, ForeignKey("transit_vehicles.id"), nullable=True)
    day_of_week = Column(Integer)        # 0=Monday, 6=Sunday
    scheduled_departure_time = Column(DateTime)  # base time for that day (or a generic time)
    frequency_minutes = Column(Integer, nullable=True)  # for semi-scheduled services
    status = Column(String, default="active")  # active, inactive, cancelled

class TransitTrip(ProvenanceMixin, Base):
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

class TransitObservation(ProvenanceMixin, Base):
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


# ---------------------------------------------------------------------------
# Real-data tables (populated only by backend/ingestion; no demo generator writes here)
# ---------------------------------------------------------------------------
class District(ProvenanceMixin, Base):
    __tablename__ = "districts"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True)
    lgd_code = Column(String, index=True)     # Local Government Directory code, used by CAP alerts
    geometry = Column(Text)                   # JSON list of outer rings [[lat, lon], ...]


class Place(ProvenanceMixin, Base):
    __tablename__ = "places"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True)
    place_type = Column(String)               # city, town, village
    latitude = Column(Float)
    longitude = Column(Float)
    district = Column(String, nullable=True, index=True)


class OfficialWarning(ProvenanceMixin, Base):
    __tablename__ = "official_warnings"

    id = Column(Integer, primary_key=True, index=True)
    event = Column(String)
    severity = Column(String, nullable=True)  # CAP: Extreme, Severe, Moderate, Minor, Unknown
    certainty = Column(String, nullable=True)
    headline = Column(Text, nullable=True)
    instruction = Column(Text, nullable=True)
    sender = Column(String, nullable=True)
    districts = Column(String, nullable=True)  # ",Almora,Nainital," - delimited for exact LIKE matching
    effective_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True)


class RoadClosure(ProvenanceMixin, Base):
    __tablename__ = "road_closures"

    id = Column(Integer, primary_key=True, index=True)
    road_name = Column(String)
    road_code = Column(String, nullable=True)
    road_type = Column(String, nullable=True)   # NH, SH, MDR, ODR, VR ...
    km_text = Column(String, nullable=True)
    district = Column(String, nullable=True, index=True)
    division = Column(String, nullable=True)
    department = Column(String, nullable=True)
    status = Column(String)                     # closed, partial, open, unknown
    closed_at = Column(DateTime, nullable=True)
    opened_at = Column(DateTime, nullable=True)            # only once actually reopened
    expected_open_at = Column(DateTime, nullable=True)     # while still closed
    reason = Column(String, nullable=True)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)


class LandslideEvent(ProvenanceMixin, Base):
    __tablename__ = "landslide_events"

    id = Column(Integer, primary_key=True, index=True)
    event_date = Column(DateTime, nullable=True)
    latitude = Column(Float)
    longitude = Column(Float)
    location_accuracy_km = Column(Float, nullable=True)
    district = Column(String, nullable=True)
    trigger = Column(String, nullable=True)
    description = Column(Text, nullable=True)


class TaxiObservation(ProvenanceMixin, Base):
    __tablename__ = "taxi_observations"

    id = Column(Integer, primary_key=True, index=True)
    origin = Column(String, index=True)
    destination = Column(String, index=True)
    stand = Column(String, nullable=True)
    vehicles_waiting = Column(Integer, nullable=True)
    wait_minutes = Column(Float, nullable=True)   # arrival at stand -> vehicle departed; NULL = gave up / unknown
    departed = Column(Boolean, nullable=True)
    fare_inr = Column(Float, nullable=True)
    operator = Column(String, nullable=True)


class ProviderObservation(ProvenanceMixin, Base):
    __tablename__ = "provider_observations"

    id = Column(Integer, primary_key=True, index=True)
    provider_id = Column(Integer, ForeignKey("service_providers.id"))
    available = Column(Boolean, nullable=True)
    response_minutes = Column(Float, nullable=True)
    note = Column(Text, nullable=True)


class ImportRun(Base):
    """One row per importer execution: the audit trail behind "last updated"."""
    __tablename__ = "import_runs"

    id = Column(Integer, primary_key=True, index=True)
    pipeline = Column(String, index=True)
    source = Column(String)
    source_ref = Column(String, nullable=True)
    started_at = Column(DateTime)
    finished_at = Column(DateTime, nullable=True)
    status = Column(String)                       # success, partial, failed
    fetched = Column(Integer, default=0)
    inserted = Column(Integer, default=0)
    updated = Column(Integer, default=0)
    unchanged = Column(Integer, default=0)
    rejected = Column(Integer, default=0)
    message = Column(Text, nullable=True)


# Derived from the tables above by backend/ingestion/matching.py and rebuilt in full on every
# run, so these hold inferences only - never the sole copy of anything.
class SegmentLink(Base):
    """A closure or landslide record tied to the road segment(s) it probably affects."""
    __tablename__ = "segment_links"

    id = Column(Integer, primary_key=True, index=True)
    segment_id = Column(Integer, ForeignKey("route_segments.id"), index=True)
    kind = Column(String, index=True)        # closure, landslide
    record_id = Column(Integer, index=True)
    basis = Column(String)                   # how the match was made, in words


class RoutePlace(Base):
    """A mapped place the corridor passes, in travel order."""
    __tablename__ = "route_places"

    id = Column(Integer, primary_key=True, index=True)
    route_id = Column(Integer, ForeignKey("routes.id"), index=True)
    place_id = Column(Integer, ForeignKey("places.id"))
    km = Column(Float)
    offset_km = Column(Float)
