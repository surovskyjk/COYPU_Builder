"""T-234 (ADR 0025 §2): `scene.sun`, the sun of the project's place. A read: it changes no project and no
revision.

The place is the base point through the project CRS; the time is the request's `utc`, else the project setting
`sun.utc`, else the default of `kernel.sun.default_utc`. The azimuth is turned onto the grid by the meridian
convergence at the base point, and the direction is in Godot axes.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime

import pytest
from pyproj import CRS, Proj

from coypu_document import settings as project_settings
from coypu_kernel import sun
from coypu_kernel.crs import ProjectCRS
from coypu_server.inproc import InProcessError, InProcessSession

KRALUPY_BASE = (-733000.0, -1024800.0, 0.0)


@pytest.fixture
def kralupy_session():
    session = InProcessSession()
    try:
        session.new_project(crs="EPSG:5514", base_point=KRALUPY_BASE)
        yield session
    finally:
        session.close()


def _refused(session, method, params=None, key=None, code=None):
    with pytest.raises(InProcessError) as refused:
        session.call(method, params)
    if key is not None:
        assert refused.value.key == key, refused.value.key
    if code is not None:
        assert refused.value.code == code
    return refused.value


def test_the_default_time_is_used_and_its_elevation_is_between_50_and_60_degrees(kralupy_session):
    result = kralupy_session.call("scene.sun")
    assert result["utc"] == "2026-06-21T13:00:00Z"
    assert 50.0 < result["elevation_deg"] < 60.0
    assert result["below_horizon"] is False


def test_the_grid_azimuth_is_the_true_azimuth_less_the_convergence_at_the_base_point(kralupy_session):
    result = kralupy_session.call("scene.sun")
    e, n = KRALUPY_BASE[0], KRALUPY_BASE[1]
    crs = ProjectCRS("EPSG:5514")
    lon, lat = crs.to_wgs84(e, n)
    convergence = (
        Proj(CRS.from_user_input("EPSG:5514")).get_factors(float(lon), float(lat)).meridian_convergence
    )
    assert result["lat_deg"] == pytest.approx(float(lat))
    assert result["lon_deg"] == pytest.approx(float(lon))
    assert result["grid_azimuth_deg"] == pytest.approx(
        (result["azimuth_deg"] - convergence) % 360.0, abs=1e-3
    )
    assert result["grid_azimuth_deg"] != pytest.approx(result["azimuth_deg"], abs=0.5)


def test_the_direction_is_the_unit_vector_towards_the_sun_in_godot_axes(kralupy_session):
    result = kralupy_session.call("scene.sun")
    x, y, z = result["direction"]
    assert math.sqrt(x * x + y * y + z * z) == pytest.approx(1.0, abs=1e-9)
    assert y == pytest.approx(math.sin(math.radians(result["elevation_deg"])), abs=1e-9)
    grid = math.radians(result["grid_azimuth_deg"])
    elevation = math.radians(result["elevation_deg"])
    assert x == pytest.approx(math.sin(grid) * math.cos(elevation), abs=1e-9)
    assert z == pytest.approx(-math.cos(grid) * math.cos(elevation), abs=1e-9)


def test_an_explicit_utc_with_an_offset_is_taken_in_utc(kralupy_session):
    result = kralupy_session.call("scene.sun", {"utc": "2026-06-21T10:00:00+02:00"})
    assert result["utc"] == "2026-06-21T08:00:00Z"
    direct = sun.position(result["lat_deg"], result["lon_deg"], datetime(2026, 6, 21, 8, tzinfo=UTC))
    assert result["elevation_deg"] == pytest.approx(direct.elevation_deg)


def test_a_naive_time_is_refused_with_its_key(kralupy_session):
    _refused(kralupy_session, "scene.sun", {"utc": "2026-06-21T13:00:00"}, key="scene.sun.naive_time")


def test_a_time_that_is_not_a_date_is_refused_with_its_key(kralupy_session):
    _refused(kralupy_session, "scene.sun", {"utc": "midsummer"}, key="scene.sun.bad_time")


def test_a_project_without_a_location_is_refused_with_its_key():
    session = InProcessSession()
    try:
        session.new_project()
        _refused(session, "scene.sun", key="scene.sun.no_location", code="E_CRS_REQUIRED")
    finally:
        session.close()


def test_the_project_setting_sets_the_time_and_is_normalised_to_utc(kralupy_session):
    kralupy_session.call(
        "project.set_setting", {"key": project_settings.SUN_UTC, "value": "2026-12-21T10:30:00+01:00"}
    )
    result = kralupy_session.call("scene.sun")
    assert result["utc"] == "2026-12-21T09:30:00Z"


def test_a_setting_with_no_zone_is_refused(kralupy_session):
    _refused(
        kralupy_session,
        "project.set_setting",
        {"key": project_settings.SUN_UTC, "value": "2026-12-21T10:30:00"},
        key="setting.bad_value",
    )


def test_clearing_the_setting_restores_the_default(kralupy_session):
    kralupy_session.call(
        "project.set_setting", {"key": project_settings.SUN_UTC, "value": "2026-12-21T10:30:00Z"}
    )
    kralupy_session.call("project.set_setting", {"key": project_settings.SUN_UTC, "value": None})
    assert kralupy_session.call("scene.sun")["utc"] == "2026-06-21T13:00:00Z"


def test_the_sun_is_read_only(kralupy_session):
    kralupy_session.call("scene.sun")
    assert kralupy_session.last_change is None
