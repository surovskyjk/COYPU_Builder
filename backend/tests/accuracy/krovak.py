"""The national grid and its datum by hand (T-309): the published formulas of the oblique conformal cone on
the Bessel ellipsoid, a seven-parameter shift, and the map's scale from its derivative. Shares no code with
the product, and calls no projection library."""

from __future__ import annotations

import math

BESSEL = (6_377_397.155, 1.0 / 299.1528128)
WGS84 = (6_378_137.0, 1.0 / 298.257223563)
CZECH_SHIFT = (572.213, 85.334, 461.94, -4.9732, -1.529, -5.2484, 3.5378)
SLOVAK_SHIFT = (485.021, 169.465, 483.839, -7.786342, -4.397554, -4.102655, 0.0)
"""Metres, arc seconds and parts per million of two published shifts from S-JTSK to WGS 84."""


def grid(lon_deg: float, lat_deg: float) -> tuple[float, float]:
    """(E, N) of a point given on the Bessel ellipsoid: both negative in the country."""
    a, f = BESSEL
    e2 = f * (2.0 - f)
    e = math.sqrt(e2)
    lat, lon = math.radians(lat_deg), math.radians(lon_deg)
    lat_c, cone, base = math.radians(49.5), math.radians(30.0 + 17.0 / 60.0 + 17.30311 / 3600.0), 78.5
    base = math.radians(base)
    b = math.sqrt(1.0 + e2 * math.cos(lat_c) ** 4 / (1.0 - e2))
    size = a * math.sqrt(1.0 - e2) / (1.0 - e2 * math.sin(lat_c) ** 2)

    def ratio(angle: float) -> float:
        s = e * math.sin(angle)
        return ((1.0 + s) / (1.0 - s)) ** (e * b / 2.0) / math.tan(math.pi / 4.0 + angle / 2.0) ** b

    t0 = math.tan(math.pi / 4.0 + math.asin(math.sin(lat_c) / b) / 2.0) * ratio(lat_c)
    u = 2.0 * (math.atan(t0 / ratio(lat)) - math.pi / 4.0)
    v = b * (math.radians(24.0 + 50.0 / 60.0) - lon)
    t = math.asin(math.cos(cone) * math.sin(u) + math.sin(cone) * math.cos(u) * math.cos(v))
    d = math.asin(math.cos(u) * math.sin(v) / math.cos(t))
    n = math.sin(base)
    r0 = 0.9999 * size / math.tan(base)
    r = r0 * (math.tan(math.pi / 4.0 + base / 2.0) / math.tan(math.pi / 4.0 + t / 2.0)) ** n
    return -r * math.sin(n * d), -r * math.cos(n * d)


def _cartesian(lon_deg: float, lat_deg: float, ellipsoid) -> tuple[float, float, float]:
    a, f = ellipsoid
    e2 = f * (2.0 - f)
    lat, lon = math.radians(lat_deg), math.radians(lon_deg)
    normal = a / math.sqrt(1.0 - e2 * math.sin(lat) ** 2)
    out = normal * math.cos(lat)
    return out * math.cos(lon), out * math.sin(lon), normal * (1.0 - e2) * math.sin(lat)


def _geographic(x: float, y: float, z: float, ellipsoid) -> tuple[float, float]:
    a, f = ellipsoid
    e2 = f * (2.0 - f)
    out = math.hypot(x, y)
    lat = math.atan2(z, out * (1.0 - e2))
    for _ in range(12):
        lat = math.atan2(z + e2 * a * math.sin(lat) / math.sqrt(1.0 - e2 * math.sin(lat) ** 2), out)
    return math.degrees(math.atan2(y, x)), math.degrees(lat)


def from_wgs84(lon: float, lat: float, shift=CZECH_SHIFT) -> tuple[float, float]:
    """(E, N) of a WGS 84 point on its ellipsoid: the shift is undone exactly, by its inverse matrix."""
    tx, ty, tz, rx, ry, rz, ppm = shift
    x, y, z = _cartesian(lon, lat, WGS84)
    x, y, z = ((v - t) / (1.0 + ppm * 1e-6) for v, t in ((x, tx), (y, ty), (z, tz)))
    a, b, c = (math.radians(angle / 3600.0) for angle in (rx, ry, rz))
    # the forward frame rotation is M = I + W with W = [[0, c, -b], [-c, 0, a], [b, -a, 0]]
    det = 1.0 + a * a + b * b + c * c
    rows = (
        ((1.0 + a * a), (a * b - c), (a * c + b)),
        ((a * b + c), (1.0 + b * b), (b * c - a)),
        ((a * c - b), (b * c + a), (1.0 + c * c)),
    )
    back = [(r[0] * x + r[1] * y + r[2] * z) / det for r in rows]
    return grid(*_geographic(*back, BESSEL))


def scale(lon: float, lat: float) -> float:
    """Grid length over ellipsoid length at a point of the Bessel ellipsoid, from a step along its meridian
    and one along its parallel. The map is conformal, so the two agree; their mean is given."""
    a, f = BESSEL
    e2 = f * (2.0 - f)
    w = 1.0 - e2 * math.sin(math.radians(lat)) ** 2
    meridian, normal = a * (1.0 - e2) / w**1.5, a / math.sqrt(w)
    step = 1e-4  # degrees, about 10 m
    north = math.dist(grid(lon, lat + step), grid(lon, lat - step)) / (2.0 * math.radians(step) * meridian)
    parallel = normal * math.cos(math.radians(lat))
    east = math.dist(grid(lon + step, lat), grid(lon - step, lat)) / (2.0 * math.radians(step) * parallel)
    assert abs(north - east) < 1e-7
    return 0.5 * (north + east)
