"""Geometrie um einen Standort: km-Koordinaten, Distanzen, Richtungen."""
import math

R_KM = 6371.0088
DIRS = ['N', 'NO', 'O', 'SO', 'S', 'SW', 'W', 'NW']


def xy_km(lat0: float, lon0: float, lat: float, lon: float) -> tuple[float, float]:
    """Ost/Nord in km relativ zum Standort (gleichabständig, genau genug bis ca. 150 km)."""
    x = math.radians(lon - lon0) * math.cos(math.radians((lat + lat0) / 2)) * R_KM
    y = math.radians(lat - lat0) * R_KM
    return x, y


def dist_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_KM * math.asin(math.sqrt(a))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def sector(deg: float) -> str:
    return DIRS[int(((deg % 360) + 22.5) // 45) % 8]


def elevation_deg(dist: float, height_m: float) -> float:
    """Winkel über der Waagrechten: 0 = am Horizont, 90 = senkrecht über dem Standort. dist in km."""
    return math.degrees(math.atan2(height_m / 1000, dist))


def cross_track_km(lat1, lon1, lat2, lon2, lat, lon) -> tuple[float, float]:
    """Abstand eines Punkts von der Grosskreis-Route 1->2 und Strecke entlang der Route (km)."""
    d13 = dist_km(lat1, lon1, lat, lon) / R_KM
    t13 = math.radians(bearing_deg(lat1, lon1, lat, lon))
    t12 = math.radians(bearing_deg(lat1, lon1, lat2, lon2))
    xt = math.asin(max(-1.0, min(1.0, math.sin(d13) * math.sin(t13 - t12))))
    at = math.acos(max(-1.0, min(1.0, math.cos(d13) / max(math.cos(xt), 1e-9))))
    if math.cos(t13 - t12) < 0:
        at = -at
    return abs(xt) * R_KM, at * R_KM


def destination(lat: float, lon: float, brg: float, d_km: float) -> tuple[float, float]:
    """Punkt in Distanz d_km und Richtung brg (Grad) ab lat/lon."""
    p1, l1, t = math.radians(lat), math.radians(lon), math.radians(brg)
    dr = d_km / R_KM
    p2 = math.asin(math.sin(p1) * math.cos(dr) + math.cos(p1) * math.sin(dr) * math.cos(t))
    l2 = l1 + math.atan2(math.sin(t) * math.sin(dr) * math.cos(p1), math.cos(dr) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), (math.degrees(l2) + 540) % 360 - 180
