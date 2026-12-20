from __future__ import annotations
import math
from pydantic import BaseModel, Field

class GeoPoint(BaseModel):
    location_id: str
    name: str
    country_or_zone: str
    kind: str
    lat: float = Field(ge=-90.0, le=90.0)
    lon: float = Field(ge=-180.0, le=180.0)
    corridor_multiplier: float = Field(default=1.25, ge=1.0)
    sanction_or_export_flag: bool = False

def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin(math.radians(lat2 - lat1)/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(math.radians(lon2 - lon1)/2)**2
    return 2 * r * math.asin(math.sqrt(a))

def estimated_route_km(origin: GeoPoint, dest: GeoPoint) -> float:
    return round(haversine_km(origin.lat, origin.lon, dest.lat, dest.lon) * origin.corridor_multiplier, 2)
