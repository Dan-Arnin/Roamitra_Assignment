"""Distances from coordinates, so the model never needs to know a city."""
import math

EARTH_M = 6_371_000
STREET_FACTOR = 1.3  # streets are longer than a straight line
METERS_PER_MIN = 80


def meters(a_lat: float, a_lng: float, b_lat: float, b_lng: float) -> float:
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lng - a_lng)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_M * math.asin(math.sqrt(h))


def walk_minutes(straight_m: float) -> int:
    return max(1, round(straight_m * STREET_FACTOR / METERS_PER_MIN))


def offset(lat: float, lng: float, distance_m: float, bearing_deg: float) -> tuple[float, float]:
    """Point at a distance and bearing from (lat, lng). Used only to make sample coordinates."""
    b = math.radians(bearing_deg)
    d_lat = distance_m * math.cos(b) / EARTH_M
    d_lng = distance_m * math.sin(b) / (EARTH_M * math.cos(math.radians(lat)))
    return lat + math.degrees(d_lat), lng + math.degrees(d_lng)
