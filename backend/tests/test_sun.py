"""T-234 (ADR 0025 §2): the sun's position, `coypu_kernel.sun`. The references are published numbers, written
as plain values: Meeus's apparent position of the sun on 1992 October 13 at 0h TD (the equatorial example
of chapter 25), Meeus's sidereal time of 1987 April 10 at 19h21m UT (the example of chapter 12), and the
equinoxes and solstices of 2030, whose declination is known from the obliquity of the ecliptic.
"""

from __future__ import annotations

import math
import random
from datetime import UTC, datetime, timedelta, timezone

import pytest

from coypu_kernel import sun
from coypu_kernel.messages import MessageError

UTC = UTC
KRALUPY_LAT = 50.2
KRALUPY_LON = 14.3


def test_apparent_position_matches_the_published_example_of_meeus():
    right_ascension, declination = sun.apparent_equatorial(datetime(1992, 10, 13, 0, 0, tzinfo=UTC))
    assert right_ascension == pytest.approx(198.38083, abs=0.01)
    assert declination == pytest.approx(-7.78507, abs=0.01)


def test_sidereal_time_matches_the_published_example_of_meeus():
    # Meeus, example 12.a: the mean sidereal time at Greenwich on 1987 April 10, 19h21m UT is 8h34m57.09s,
    # which is 128.73788°. The apparent time adds the equation of the equinoxes, at most 0.005°.
    moment = datetime(1987, 4, 10, 19, 21, 0, tzinfo=UTC)
    days = (moment - sun.J2000).total_seconds() / 86400.0
    mean = sun._apparent_sidereal_deg(days)
    assert mean == pytest.approx(128.73788, abs=0.01)


def test_the_azimuth_and_elevation_follow_from_the_published_equatorial_position():
    # The horizontal coordinates from the equatorial ones and the local sidereal time (Meeus, chapter 13).
    moment = datetime(1992, 10, 13, 0, 0, tzinfo=UTC)
    right_ascension, declination = sun.apparent_equatorial(moment)
    lat, lon = 38.92, -77.07
    days = (moment - sun.J2000).total_seconds() / 86400.0
    hour_angle = math.radians(sun._apparent_sidereal_deg(days) + lon - 198.38083)
    phi, dec = math.radians(lat), math.radians(declination)
    elevation = math.degrees(
        math.asin(math.sin(phi) * math.sin(dec) + math.cos(phi) * math.cos(dec) * math.cos(hour_angle))
    )
    west_of_south = math.degrees(
        math.atan2(math.sin(hour_angle), math.cos(hour_angle) * math.sin(phi) - math.tan(dec) * math.cos(phi))
    )
    azimuth = (west_of_south + 180.0) % 360.0
    got = sun.position(lat, lon, moment)
    assert got.elevation_deg == pytest.approx(elevation, abs=0.01)
    assert got.azimuth_deg == pytest.approx(azimuth, abs=0.01)


def test_the_noon_elevation_at_the_2030_equinoxes_and_solstices_is_90_minus_lat_plus_declination():
    lat, lon = 50.0, 14.0
    # The declination at the solar noon of each day: within half a degree of 0 at an equinox (the equinox
    # itself is hours away), and the obliquity of the ecliptic at a solstice (23.4353° in 2030, from the mean
    # obliquity of Meeus).
    for day, declination_tolerance, expected_declination in (
        (datetime(2030, 3, 20, tzinfo=UTC), 0.5, 0.0),
        (datetime(2030, 6, 21, tzinfo=UTC), 0.01, 23.4353),
        (datetime(2030, 9, 22, tzinfo=UTC), 0.5, 0.0),
        (datetime(2030, 12, 21, tzinfo=UTC), 0.01, -23.4353),
    ):
        # Solar noon at 14° E falls near 11:05 UTC; the highest elevation of the day is sampled every minute.
        samples = [
            (
                day + timedelta(hours=10, minutes=minute),
                sun.position(lat, lon, day + timedelta(hours=10, minutes=minute)),
            )
            for minute in range(151)
        ]
        moment, highest = max(samples, key=lambda item: item[1].elevation_deg)
        _, declination = sun.apparent_equatorial(moment)
        assert declination == pytest.approx(expected_declination, abs=declination_tolerance)
        assert highest.elevation_deg == pytest.approx(90.0 - lat + declination, abs=0.01)


def test_a_naive_time_is_refused_with_its_key():
    with pytest.raises(ValueError) as refused:
        sun.position(KRALUPY_LAT, KRALUPY_LON, datetime(2026, 6, 21, 13, 0))
    assert isinstance(refused.value, MessageError)
    assert refused.value.key == "sun.naive_time"


def test_an_aware_time_in_another_zone_is_the_same_instant():
    utc = datetime(2026, 6, 21, 13, 0, tzinfo=UTC)
    cet = utc.astimezone(timezone(timedelta(hours=1)))
    assert sun.position(KRALUPY_LAT, KRALUPY_LON, cet) == sun.position(KRALUPY_LAT, KRALUPY_LON, utc)


def test_a_latitude_outside_the_globe_is_refused():
    with pytest.raises(MessageError) as refused:
        sun.position(91.0, 0.0, datetime(2026, 6, 21, 12, tzinfo=UTC))
    assert refused.value.key == "sun.latitude_range"


def test_the_default_time_is_the_june_solstice_at_fourteen_local_standard_time():
    assert sun.default_utc(KRALUPY_LON) == datetime(2026, 6, 21, 13, 0, tzinfo=UTC)
    assert sun.default_utc(0.0) == datetime(2026, 6, 21, 14, 0, tzinfo=UTC)
    assert sun.default_utc(-75.0) == datetime(2026, 6, 21, 19, 0, tzinfo=UTC)
    # local time taken as UTC would put the sun 14:00 UTC: not the default at Kralupy (mutant)
    assert sun.default_utc(KRALUPY_LON) != datetime(2026, 6, 21, 14, 0, tzinfo=UTC)


def test_the_default_gives_an_elevation_between_50_and_60_degrees_at_kralupy():
    position = sun.position(KRALUPY_LAT, KRALUPY_LON, sun.default_utc(KRALUPY_LON))
    assert 50.0 < position.elevation_deg < 60.0


def test_the_angles_are_in_range_and_the_direction_agrees_with_them_for_seeded_random_places_and_times():
    rng = random.Random(234)
    start = datetime(1950, 1, 1, tzinfo=UTC)
    span = (datetime(2100, 1, 1, tzinfo=UTC) - start).total_seconds()
    for _ in range(500):
        moment = start + timedelta(seconds=rng.uniform(0.0, span))
        lat = rng.uniform(-90.0, 90.0)
        lon = rng.uniform(-180.0, 180.0)
        position = sun.position(lat, lon, moment)
        assert 0.0 <= position.azimuth_deg < 360.0
        assert -90.0 <= position.elevation_deg <= 90.0
        east, up, minus_north = sun.godot_direction(position.azimuth_deg, position.elevation_deg)
        assert math.sqrt(east * east + up * up + minus_north * minus_north) == pytest.approx(1.0, abs=1e-12)
        assert up == pytest.approx(math.sin(math.radians(position.elevation_deg)), abs=1e-12)
        if math.cos(math.radians(position.elevation_deg)) > 1e-6:
            bearing = math.degrees(math.atan2(east, -minus_north)) % 360.0
            difference = (bearing - position.azimuth_deg + 180.0) % 360.0 - 180.0
            assert abs(difference) < 1e-6


def test_the_direction_points_towards_the_sun():
    # A sun due south at 30° elevation: towards the sun is south (negative Godot z) and up.
    east, up, minus_north = sun.godot_direction(180.0, 30.0)
    assert east == pytest.approx(0.0, abs=1e-12)
    assert up == pytest.approx(0.5)
    assert minus_north == pytest.approx(math.sqrt(3.0) / 2.0)
    # due east at the horizon: the +x axis
    east, up, minus_north = sun.godot_direction(90.0, 0.0)
    assert (east, up, minus_north) == pytest.approx((1.0, 0.0, 0.0), abs=1e-12)


def test_the_worked_example_of_the_solar_position_algorithm_report_of_reda_and_andreas():
    """Reda and Andreas, "Solar Position Algorithm for Solar Radiation Applications", NREL/TP-560-34302
    (Solar Energy 76, 2004): the worked example for Golden, Colorado, 2003-10-17 12:30:30 at UT-7, latitude
    39.742476 and longitude -105.1786. The elevation is compared with e0, the topocentric elevation without
    refraction, since the module applies none. The parallax of the report is under 0.0025 degrees, inside the
    0.01 degree tolerance."""
    local = timezone(timedelta(hours=-7))
    moment = datetime(2003, 10, 17, 12, 30, 30, tzinfo=local).astimezone(UTC)
    got = sun.position(39.742476, -105.1786, moment)
    right_ascension, declination = sun.apparent_equatorial(moment)
    assert got.azimuth_deg == pytest.approx(194.340241, abs=0.01)
    assert got.elevation_deg == pytest.approx(39.872046, abs=0.01)
    assert right_ascension == pytest.approx(202.227408, abs=0.01)
    assert declination == pytest.approx(-9.31434, abs=0.01)
