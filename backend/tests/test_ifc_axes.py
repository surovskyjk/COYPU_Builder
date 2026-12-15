"""The IFC axes against the shared golden (T-222 acceptance 2): the model coordinates `(E-E0, N-N0, H-H0)` z
up, and Godot's `(E-E0, H-H0, -(N-N0))`, to 1e-9 m. A golden float is compared within a tolerance, never
with `==`.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from coypu_io_ifc.axes import to_godot, to_model
from coypu_kernel.crs import BasePoint

GOLDEN = Path(__file__).resolve().parents[2] / "shared" / "golden" / "ifc_axes.json"
TOLERANCE_M = 1e-9


@pytest.fixture(scope="module")
def golden() -> dict:
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


def _base(golden: dict) -> BasePoint:
    base = golden["base_point"]
    return BasePoint(base["easting"], base["northing"], base["height"])


def _columns(golden: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    points = golden["points"]
    return (
        np.array([p["e"] for p in points]),
        np.array([p["n"] for p in points]),
        np.array([p["h"] for p in points]),
    )


def test_the_model_coordinates_match_the_golden_to_a_nanometre(golden):
    east, north, height = _columns(golden)
    x, y, z = to_model(east, north, height, _base(golden))
    expected = np.array(golden["model"])
    np.testing.assert_allclose(np.column_stack([x, y, z]), expected, rtol=0.0, atol=TOLERANCE_M)


def test_the_godot_coordinates_match_the_golden_to_a_nanometre(golden):
    east, north, height = _columns(golden)
    x, y, z = to_godot(east, north, height, _base(golden))
    expected = np.array(golden["godot"])
    np.testing.assert_allclose(np.column_stack([x, y, z]), expected, rtol=0.0, atol=TOLERANCE_M)


def test_the_ifc_z_axis_is_the_height_and_godot_puts_the_height_on_y(golden):
    east, north, height = _columns(golden)
    base = _base(golden)
    x, y, z = to_model(east, north, height, base)
    np.testing.assert_allclose(z, height - base.height, rtol=0.0, atol=TOLERANCE_M)
    gx, gy, gz = to_godot(east, north, height, base)
    np.testing.assert_allclose(gy, height - base.height, rtol=0.0, atol=TOLERANCE_M)
    np.testing.assert_allclose(gz, -(north - base.northing), rtol=0.0, atol=TOLERANCE_M)
    np.testing.assert_allclose(gx, east - base.easting, rtol=0.0, atol=TOLERANCE_M)


def test_the_base_point_maps_to_the_origin(golden):
    base = _base(golden)
    x, y, z = to_model(base.easting, base.northing, base.height, base)
    assert float(x) == pytest.approx(0.0, abs=TOLERANCE_M)
    assert float(y) == pytest.approx(0.0, abs=TOLERANCE_M)
    assert float(z) == pytest.approx(0.0, abs=TOLERANCE_M)


def test_the_golden_holds_ten_points_including_one_thirty_kilometres_away(golden):
    assert len(golden["points"]) == 10
    east, north, _ = _columns(golden)
    base = golden["base_point"]
    far = np.hypot(east - base["easting"], north - base["northing"]).max()
    assert far == pytest.approx(30000.0 * np.sqrt(2.0), rel=1e-9)
