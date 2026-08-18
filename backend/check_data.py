from .database import SessionLocal
from . import models
db = SessionLocal()

print("Routes:")
for route in db.query(models.Route).all():
    print(f" {route.origin} -> {route.destination} (distance {route.distance_km} km)")

print("\nWeather observation count:", db.query(models.WeatherObservation).count())
print("Inscident count:", db.query(models.Incident).count())
print("Vehicle availability rows:", db.query(models.VehicleAvailability).count())

db.close()