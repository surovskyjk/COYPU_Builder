"""The sun's position from a place and a UTC time (ADR 0025 §2, T-234).

The low-accuracy solar algorithm of Jean Meeus, "Astronomical Algorithms" (2nd edition), chapter 25: the sun's
geometric longitude with the equation of the centre, the aberration and the longitude of the nutation, the
mean obliquity of the ecliptic, and the right ascension and declination; the sidereal time of chapter 12; and
the horizontal coordinates of chapter 13. It is accurate to 0.01° between 1950 and 2100 (Meeus states 1950 to
2050; the polynomial terms stay that accurate to 2100 because the epoch's century is the only input).

The position is geocentric and geometric: no atmospheric refraction, and no parallax (at most 0.0025°). The
time shift between UT and TT (under 0.001° of solar longitude) is neglected. The azimuth is measured from true
north, clockwise, in [0, 360). Pure: no I/O.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

from coypu_kernel.message_keys import MESSAGES
from coypu_kernel.messages import keyed

J2000: Final = datetime(2000, 1, 1, 12, 0, 0, tzinfo=UTC)
DEFAULT_YEAR: Final = 2026
DEFAULT_MONTH: Final = 6
DEFAULT_DAY: Final = 21
DEFAULT_LOCAL_HOUR: Final = 14


@dataclass(frozen=True, slots=True)
class SunPosition:
    """The sun seen from a place: the azimuth from true north, clockwise, in [0, 360), and the geometric
    elevation above the horizon, in [-90, 90], both in degrees."""

    azimuth_deg: float
    elevation_deg: float


def _utc(moment: datetime) -> datetime:
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise keyed(MESSAGES, "sun.naive_time", time=moment.isoformat())
    return moment.astimezone(UTC)


def _days_since_j2000(moment: datetime) -> float:
    """Days since 2000 January 1.5 (12:00 UTC), the epoch of Meeus's formulas (taken as UT, see the
    module)."""
    return (moment - J2000).total_seconds() / 86400.0


def _sun_equatorial(days: float) -> tuple[float, float, float]:
    """(apparent longitude, right ascension, declination) of the sun, in degrees; the right ascension in
    [0, 360)."""
    t = days / 36525.0
    mean_longitude = 280.46646 + 36000.76983 * t + 0.0003032 * t * t
    mean_anomaly = math.radians(357.52911 + 35999.05029 * t - 0.0001537 * t * t)
    centre = (
        (1.914602 - 0.004817 * t - 0.000014 * t * t) * math.sin(mean_anomaly)
        + (0.019993 - 0.000101 * t) * math.sin(2 * mean_anomaly)
        + 0.000289 * math.sin(3 * mean_anomaly)
    )
    omega = math.radians(125.04 - 1934.136 * t)
    apparent = mean_longitude + centre - 0.00569 - 0.00478 * math.sin(omega)
    obliquity0 = 23.4392911 - (46.8150 * t + 0.00059 * t * t - 0.001813 * t**3) / 3600.0
    obliquity = math.radians(obliquity0 + 0.00256 * math.cos(omega))
    lam = math.radians(apparent)
    right_ascension = math.degrees(math.atan2(math.cos(obliquity) * math.sin(lam), math.cos(lam))) % 360.0
    declination = math.degrees(math.asin(math.sin(obliquity) * math.sin(lam)))
    return apparent % 360.0, right_ascension, declination


def apparent_equatorial(moment: datetime) -> tuple[float, float]:
    """(right ascension, declination) of the sun at `moment`, in degrees (geocentric, apparent)."""
    _, right_ascension, declination = _sun_equatorial(_days_since_j2000(_utc(moment)))
    return right_ascension, declination


def _apparent_sidereal_deg(days: float) -> float:
    """Greenwich apparent sidereal time in degrees: mean sidereal time plus the equation of the equinoxes."""
    t = days / 36525.0
    mean = 280.46061837 + 360.98564736629 * days + 0.000387933 * t * t - t**3 / 38710000.0
    omega = math.radians(125.04 - 1934.136 * t)
    nutation_longitude = -0.00478 * math.sin(omega)
    obliquity = math.radians(23.4392911 - 0.0130042 * t)
    return (mean + nutation_longitude * math.cos(obliquity)) % 360.0


def position(lat_deg: float, lon_deg: float, utc: datetime) -> SunPosition:
    """The sun seen from (`lat_deg`, `lon_deg`, east positive) at `utc`. A naive time is refused with a
    `ValueError` whose key is `sun.naive_time`; an aware time is converted to UTC first."""
    if not -90.0 <= lat_deg <= 90.0:
        raise keyed(MESSAGES, "sun.latitude_range", lat_deg=lat_deg)
    moment = _utc(utc)
    days = _days_since_j2000(moment)
    _, right_ascension, declination = _sun_equatorial(days)
    hour_angle = math.radians(_apparent_sidereal_deg(days) + lon_deg - right_ascension)
    lat = math.radians(lat_deg)
    dec = math.radians(declination)
    sin_elevation = math.sin(lat) * math.sin(dec) + math.cos(lat) * math.cos(dec) * math.cos(hour_angle)
    elevation = math.degrees(math.asin(max(-1.0, min(1.0, sin_elevation))))
    from_south_westward = math.atan2(
        math.sin(hour_angle), math.cos(hour_angle) * math.sin(lat) - math.tan(dec) * math.cos(lat)
    )
    azimuth = (math.degrees(from_south_westward) + 180.0) % 360.0
    if azimuth >= 360.0:
        azimuth = 0.0
    return SunPosition(azimuth_deg=azimuth, elevation_deg=elevation)


def default_utc(lon_deg: float) -> datetime:
    """The default time of the sun: the June solstice of 2026 at 14:00 local standard time, where the offset
    is the longitude over 15° rounded to whole hours, so the same place gets the same default on every
    machine."""
    offset_hours = round(lon_deg / 15.0)
    local = datetime(DEFAULT_YEAR, DEFAULT_MONTH, DEFAULT_DAY, DEFAULT_LOCAL_HOUR, tzinfo=UTC)
    return local - timedelta(hours=offset_hours)


def godot_direction(grid_azimuth_deg: float, elevation_deg: float) -> tuple[float, float, float]:
    """The unit vector towards the sun in Godot axes (x east, y up, z = -north), for the grid azimuth and the
    elevation. A light shines along its -Z, so the light's direction is the negative of this."""
    azimuth = math.radians(grid_azimuth_deg)
    elevation = math.radians(elevation_deg)
    east = math.sin(azimuth) * math.cos(elevation)
    north = math.cos(azimuth) * math.cos(elevation)
    up = math.sin(elevation)
    return east, up, -north
