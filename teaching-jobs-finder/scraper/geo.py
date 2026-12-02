"""Geography helpers: distances, OSGB easting/northing -> WGS84, postcodes.io lookups."""
from __future__ import annotations

import math
import re
import time

import requests

EARTH_RADIUS_MILES = 3958.8
POSTCODE_RE = re.compile(r"\b([A-Z]{1,2}\d[A-Z\d]?)\s*(\d[A-Z]{2})\b", re.I)


def haversine_miles(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * math.asin(math.sqrt(a))


def normalise_postcode(text: str | None) -> str | None:
    if not text:
        return None
    m = POSTCODE_RE.search(text.upper())
    if not m:
        return None
    return f"{m.group(1)} {m.group(2)}"


# ---------------------------------------------------------------------------
# OSGB36 National Grid (easting/northing) -> WGS84 lat/lon.
# Pure-Python port of the Ordnance Survey formulae (no pyproj needed).
# Accurate to a few metres, which is far more than we need for "miles away".
# ---------------------------------------------------------------------------
_A, _B = 6377563.396, 6356256.909           # Airy 1830
_F0 = 0.9996012717
_LAT0, _LON0 = math.radians(49), math.radians(-2)
_N0, _E0 = -100000, 400000
_E2 = 1 - (_B * _B) / (_A * _A)
_N = (_A - _B) / (_A + _B)


def _meridional_arc(lat):
    n, n2, n3 = _N, _N * _N, _N ** 3
    return _B * _F0 * (
        (1 + n + 5 / 4 * n2 + 5 / 4 * n3) * (lat - _LAT0)
        - (3 * n + 3 * n2 + 21 / 8 * n3) * math.sin(lat - _LAT0) * math.cos(lat + _LAT0)
        + (15 / 8 * n2 + 15 / 8 * n3) * math.sin(2 * (lat - _LAT0)) * math.cos(2 * (lat + _LAT0))
        - (35 / 24 * n3) * math.sin(3 * (lat - _LAT0)) * math.cos(3 * (lat + _LAT0))
    )


def osgb_to_osgb36_latlon(easting: float, northing: float):
    """Inverse transverse Mercator on the Airy ellipsoid. Returns (lat, lon) in degrees (OSGB36)."""
    lat = _LAT0
    m = 0.0
    while True:
        lat = (northing - _N0 - m) / (_A * _F0) + lat
        m = _meridional_arc(lat)
        if abs(northing - _N0 - m) < 0.00001:
            break
    sin_lat, cos_lat, tan_lat = math.sin(lat), math.cos(lat), math.tan(lat)
    nu = _A * _F0 / math.sqrt(1 - _E2 * sin_lat ** 2)
    rho = _A * _F0 * (1 - _E2) / (1 - _E2 * sin_lat ** 2) ** 1.5
    eta2 = nu / rho - 1
    t2, t4, t6 = tan_lat ** 2, tan_lat ** 4, tan_lat ** 6
    sec = 1 / cos_lat
    VII = tan_lat / (2 * rho * nu)
    VIII = tan_lat / (24 * rho * nu ** 3) * (5 + 3 * t2 + eta2 - 9 * t2 * eta2)
    IX = tan_lat / (720 * rho * nu ** 5) * (61 + 90 * t2 + 45 * t4)
    X = sec / nu
    XI = sec / (6 * nu ** 3) * (nu / rho + 2 * t2)
    XII = sec / (120 * nu ** 5) * (5 + 28 * t2 + 24 * t4)
    XIIA = sec / (5040 * nu ** 7) * (61 + 662 * t2 + 1320 * t4 + 720 * t6)
    de = easting - _E0
    lat_out = lat - VII * de ** 2 + VIII * de ** 4 - IX * de ** 6
    lon_out = _LON0 + X * de - XI * de ** 3 + XII * de ** 5 - XIIA * de ** 7
    return math.degrees(lat_out), math.degrees(lon_out)


def _helmert_osgb36_to_wgs84(lat, lon):
    lat, lon = math.radians(lat), math.radians(lon)
    # to cartesian on Airy
    e2 = _E2
    nu = _A / math.sqrt(1 - e2 * math.sin(lat) ** 2)
    x = nu * math.cos(lat) * math.cos(lon)
    y = nu * math.cos(lat) * math.sin(lon)
    z = (1 - e2) * nu * math.sin(lat)
    # Helmert transform parameters (OSGB36 -> WGS84)
    tx, ty, tz = 446.448, -125.157, 542.060
    s = -20.4894e-6
    rx, ry, rz = (math.radians(v / 3600) for v in (0.1502, 0.2470, 0.8421))
    x2 = tx + (1 + s) * x - rz * y + ry * z
    y2 = ty + rz * x + (1 + s) * y - rx * z
    z2 = tz - ry * x + rx * y + (1 + s) * z
    # back to lat/lon on GRS80/WGS84
    a, b = 6378137.000, 6356752.3141
    e2w = 1 - (b * b) / (a * a)
    p = math.sqrt(x2 * x2 + y2 * y2)
    lat_w = math.atan2(z2, p * (1 - e2w))
    for _ in range(10):
        nu_w = a / math.sqrt(1 - e2w * math.sin(lat_w) ** 2)
        lat_w = math.atan2(z2 + e2w * nu_w * math.sin(lat_w), p)
    lon_w = math.atan2(y2, x2)
    return math.degrees(lat_w), math.degrees(lon_w)


def osgb_to_wgs84(easting: float, northing: float):
    lat, lon = osgb_to_osgb36_latlon(easting, northing)
    return _helmert_osgb36_to_wgs84(lat, lon)


# ---------------------------------------------------------------------------
# postcodes.io (free, no key) lookups, with an in-memory cache.
# ---------------------------------------------------------------------------
class Geocoder:
    BASE = "https://api.postcodes.io"

    def __init__(self, session: requests.Session):
        self.s = session
        self.cache: dict[str, tuple[float, float] | None] = {}

    def postcode(self, pc: str):
        pc = normalise_postcode(pc)
        if not pc:
            return None
        if pc not in self.cache:
            self.bulk([pc])
        return self.cache.get(pc)

    def bulk(self, postcodes):
        todo = sorted({p for p in (normalise_postcode(x) for x in postcodes) if p and p not in self.cache})
        for i in range(0, len(todo), 100):
            chunk = todo[i:i + 100]
            try:
                r = self.s.post(f"{self.BASE}/postcodes", json={"postcodes": chunk}, timeout=30)
                r.raise_for_status()
                for item in r.json().get("result", []):
                    res = item.get("result")
                    self.cache[item["query"]] = (res["latitude"], res["longitude"]) if res and res.get("latitude") is not None else None
            except Exception as exc:  # network blip: leave uncached so a later call can retry
                print(f"  ! postcodes.io bulk lookup failed: {exc}")
            time.sleep(0.2)
        return {p: self.cache.get(p) for p in todo}

    def place(self, name: str):
        """Best-effort lookup of a town/area name (used for Reed, which gives no postcode)."""
        key = "place:" + (name or "").strip().lower()
        if key in self.cache:
            return self.cache[key]
        result = None
        pc = normalise_postcode(name)
        if pc:
            result = self.postcode(pc)
        else:
            q = re.split(r",| - ", name or "")[0].strip()
            if q:
                try:
                    r = self.s.get(f"{self.BASE}/places", params={"q": q, "limit": 1}, timeout=20)
                    if r.ok and r.json().get("result"):
                        p = r.json()["result"][0]
                        result = (p["latitude"], p["longitude"])
                except Exception:
                    pass
        self.cache[key] = result
        return result
