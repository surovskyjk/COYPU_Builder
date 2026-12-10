"""T-165: cant ramp shapes. A Bloss ramp is a smoothstep per interval; no shapes means the old profile."""

from __future__ import annotations

import numpy as np
import pytest

from coypu_builder.domain.design import cant_design
from coypu_builder.domain.geometry.alignment import Alignment
from coypu_builder.domain.geometry.bloss import BlossCurve
from coypu_builder.domain.geometry.cant import CantProfile, RampShape, RotationPivot
from coypu_builder.domain.geometry.cubic_parabola import CubicParabola
from coypu_builder.domain.geometry.horizontal import HorizontalAlignment
from coypu_builder.domain.geometry.line import Line
from coypu_builder.domain.lrs import frames
from coypu_builder.io.project import codec

STATIONS = np.array([0.0, 100.0, 300.0])
VALUES = np.array([0.0, 120.0, 40.0])


def _bloss_profile(shapes=(RampShape.BLOSS, RampShape.LINEAR)) -> CantProfile:
    return CantProfile(STATIONS, VALUES, ramp_shapes=shapes)


def test_bloss_ramp_has_zero_slope_at_both_stations_of_its_interval():
    c = _bloss_profile()
    h = 1e-6
    scale = 120.0 / 100.0
    slope_start = (c.cant(h)[0] - c.cant(0.0)[0]) / h
    slope_end = (c.cant(100.0)[0] - c.cant(100.0 - h)[0]) / h
    assert abs(slope_start) < 1e-4 * scale
    assert abs(slope_end) < 1e-4 * scale


def test_bloss_ramp_passes_through_the_midpoint_of_its_end_values():
    c = _bloss_profile()
    assert c.cant(50.0)[0] == pytest.approx((0.0 + 120.0) / 2.0, abs=1e-12)


def test_bloss_ramp_values_follow_the_smoothstep_formula():
    c = _bloss_profile()
    s = np.linspace(0.0, 100.0, 11)
    t = s / 100.0
    expected = 120.0 * (3.0 * t**2 - 2.0 * t**3)
    assert np.allclose(c.cant(s), expected, atol=1e-12, rtol=0.0)


def test_linear_interval_next_to_a_bloss_interval_is_unchanged():
    c = _bloss_profile()
    s = np.linspace(100.0, 300.0, 9)
    assert np.array_equal(c.cant(s), np.interp(s, STATIONS, VALUES))


def test_bloss_ramp_differs_from_a_linear_ramp_inside_its_interval():
    s = np.array([25.0, 75.0])
    shaped = _bloss_profile().cant(s)
    linear = CantProfile(STATIONS, VALUES).cant(s)
    assert np.all(np.abs(shaped - linear) > 1.0)


def test_profile_without_shapes_is_bit_identical_to_the_linear_interpolation():
    c = CantProfile(STATIONS, VALUES)
    s = np.linspace(-50.0, 400.0, 317)
    assert c.ramp_shapes is None
    assert np.array_equal(c.cant(s), np.interp(s, STATIONS, VALUES))


def test_all_linear_shapes_are_bit_identical_to_the_default():
    s = np.linspace(-50.0, 400.0, 317)
    shaped = CantProfile(STATIONS, VALUES, ramp_shapes=(RampShape.LINEAR, RampShape.LINEAR))
    assert np.array_equal(shaped.cant(s), CantProfile(STATIONS, VALUES).cant(s))


def test_values_outside_the_stations_are_clamped():
    c = _bloss_profile()
    assert c.cant(-10.0)[0] == 0.0
    assert c.cant(500.0)[0] == 40.0


def test_string_shapes_are_accepted_and_stored_as_enumerations():
    c = CantProfile(STATIONS, VALUES, ramp_shapes=("bloss", "linear"))
    assert c.ramp_shapes == (RampShape.BLOSS, RampShape.LINEAR)


@pytest.mark.parametrize(
    ("stations", "shapes"),
    [
        (STATIONS, (RampShape.BLOSS,)),
        (STATIONS, (RampShape.BLOSS, RampShape.LINEAR, RampShape.LINEAR)),
        (np.array([300.0, 100.0, 0.0]), (RampShape.BLOSS, RampShape.LINEAR)),
        (np.array([0.0, 100.0, 100.0]), (RampShape.BLOSS, RampShape.LINEAR)),
        (STATIONS, ("cosine", "linear")),
    ],
)
def test_bad_ramp_shapes_are_refused(stations, shapes):
    with pytest.raises(ValueError):
        CantProfile(stations, np.zeros(len(stations)), ramp_shapes=shapes)


def test_roll_follows_the_bloss_ramp():
    c = _bloss_profile()
    s = np.array([50.0])
    roll = c.roll(s, np.array([1.0]))
    assert roll[0] == pytest.approx(-np.arcsin(60.0 / c.superelevation_base_mm), abs=1e-12)


def test_frames_carry_the_bloss_ramp_into_the_cant_column():
    line = Line(0.0, 0.0, 0.0, 300.0)
    horizontal = HorizontalAlignment((line,))
    profile = CantProfile(np.array([0.0, 300.0]), np.array([0.0, 120.0]), ramp_shapes=(RampShape.BLOSS,))
    aln = Alignment(horizontal, Alignment.flat(horizontal).vertical, profile)
    fr = frames(aln, np.array([75.0, 150.0]))
    assert fr.cant_mm.tolist() == pytest.approx([120.0 * (3 * 0.25**2 - 2 * 0.25**3), 60.0], abs=1e-12)


def test_bloss_ramp_survives_a_codec_round_trip():
    c = _bloss_profile()
    encoded, blobs = codec.encode(c)
    decoded = codec.decode(CantProfile, encoded, blobs)
    assert decoded.ramp_shapes == c.ramp_shapes
    assert np.array_equal(decoded.cant(np.linspace(0.0, 300.0, 31)), c.cant(np.linspace(0.0, 300.0, 31)))


def test_a_profile_saved_without_shapes_still_loads_without_them():
    c = CantProfile(STATIONS, VALUES, pivot=RotationPivot.CENTERLINE)
    encoded, blobs = codec.encode(c)
    encoded.pop("ramp_shapes")
    decoded = codec.decode(CantProfile, encoded, blobs)
    assert decoded.ramp_shapes is None
    assert decoded.pivot is RotationPivot.CENTERLINE


def test_new_transition_elements_survive_a_codec_round_trip():
    bloss = BlossCurve(1.0, 2.0, 0.1, 120.0, 0.0, 1 / 300)
    cubic = CubicParabola(3.0, 4.0, -0.2, 110.0, 260.0, -1.0, True)
    for value, cls in ((bloss, BlossCurve), (cubic, CubicParabola)):
        encoded, blobs = codec.encode(value)
        decoded = codec.decode(cls, encoded, blobs)
        assert decoded == value


def _windows(count: int, shape: str):
    """`count` curves 1000 m apart, each with a 100 m entry ramp, a 100 m exit ramp and a 40 mm cant."""
    windows, shapes = [], {}
    for i in range(count):
        base = 1000.0 * i
        windows.append((i, 40.0, base + 100.0, base + 200.0, base + 500.0, base + 600.0))
        shapes[i] = (shape, shape)
    return windows, shapes


def test_no_bloss_ramp_needs_no_interval_work_and_leaves_the_profile_all_linear():
    windows, shapes = _windows(600, "linear")
    stations = sorted({s for w in windows for s in w[2:6]} | {0.0, 600000.0})
    assert cant_design._interval_shapes(stations, windows, shapes) == (None, 0)
    profile, issues = cant_design.build_cant(
        windows, 0.0, 600000.0, 1435.0, 1500.0, RotationPivot.LOW_RAIL, shapes
    )
    assert issues == [] and profile.ramp_shapes is None


@pytest.mark.parametrize("count", [200, 600])
def test_marking_bloss_intervals_visits_each_interval_once_not_once_per_window(count):
    windows, shapes = _windows(count, "bloss")
    stations = sorted({s for w in windows for s in w[2:6]} | {0.0, 1000.0 * count + 100.0})
    marked, visits = cant_design._interval_shapes(stations, windows, shapes)
    intervals = len(stations) - 1
    bloss_intervals = 2 * count
    assert marked.count("bloss") == bloss_intervals
    assert visits == intervals + bloss_intervals
    assert visits < intervals * count / 10


def test_a_bloss_ramp_marks_exactly_the_intervals_whose_midpoints_lie_in_it():
    windows = [(1, 50.0, 0.0, 100.0, 200.0, 300.0)]
    stations = [0.0, 50.0, 100.0, 150.0, 200.0, 250.0, 300.0]
    marked, _ = cant_design._interval_shapes(stations, windows, {1: ("bloss", "linear")})
    assert marked == ["bloss", "bloss", "linear", "linear", "linear", "linear"]
