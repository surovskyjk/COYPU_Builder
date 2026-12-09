"""The near-track band and the clearance are unions of the buffers of the chords (T-155 Part C, F6).

The old band buffered the union of the centrelines, which takes seconds on a self-overlapping loop. The new
band unions the chords' buffers instead, and must equal the old one to a relative symmetric difference of
1e-6.
"""

from __future__ import annotations

import math

from shapely import LineString, Polygon, box, union_all

from coypu_builder.domain import vegetation as veg
from coypu_builder.domain.corridor import plan_centreline
from coypu_builder.domain.geometry.alignment import Alignment
from coypu_builder.domain.geometry.horizontal import HorizontalAlignment
from coypu_builder.domain.geometry.line import Line
from coypu_builder.io.mesh import vegetation as vegetation_mesh
from test_vegetation_mesh import _context, _straight_alignment

RELATIVE_TOLERANCE = 1e-6
BAND_M = 150.0
LOOP_CHORD_M = 10.0


def _loop(laps: float, radius: float = 1000.0, chord_m: float = LOOP_CHORD_M) -> Alignment:
    """A loop of `laps` turns of one circle, as one alignment: every turn overlaps the others exactly."""
    per_lap = round(2.0 * math.pi * radius / chord_m)
    count = round(laps * per_lap)
    points = []
    for i in range(count + 1):
        angle = 2.0 * math.pi * (i % per_lap) / per_lap
        points.append((radius * math.cos(angle), radius * math.sin(angle)))
    segments = tuple(Line.from_points(points[i], points[i + 1]) for i in range(count))
    return Alignment.flat(HorizontalAlignment(segments))


def _old_buffer(alignments: list[Alignment], width: float):
    """The band as it was built before T-155 Part C: the union of the centrelines, buffered once."""
    return union_all([LineString(plan_centreline(alignment)) for alignment in alignments]).buffer(width)


def _relative_difference(found, expected) -> float:
    return found.symmetric_difference(expected).area / expected.area


def test_the_band_of_a_20_km_self_overlapping_loop_equals_the_old_band_within_1e_6():
    alignment = _loop(3.2)
    assert 19_000.0 < alignment.station_end - alignment.station_start < 21_000.0
    band = vegetation_mesh._Bake(_context(alignments=[alignment]))._band(BAND_M)
    assert _relative_difference(band, _old_buffer([alignment], BAND_M)) <= RELATIVE_TOLERANCE


def test_the_track_clearance_of_the_same_loop_equals_the_old_clearance_within_1e_6():
    alignment = _loop(3.2)
    clearance = vegetation_mesh._Bake(_context(alignments=[alignment]))._buffered(veg.TRACK_CLEARANCE_M)
    old = _old_buffer([alignment], veg.TRACK_CLEARANCE_M)
    assert _relative_difference(clearance, old) <= RELATIVE_TOLERANCE


def test_the_clearance_the_band_uses_is_the_track_clearance_within_1e_6():
    alignment = _loop(3.2)
    bake = vegetation_mesh._Bake(_context(alignments=[alignment]))
    min_e, min_n, max_e, max_n = union_all([LineString(plan_centreline(alignment))]).bounds
    bake._clear_of_track(box(min_e - 500.0, min_n - 500.0, max_e + 500.0, max_n + 500.0))
    expected = _old_buffer([alignment], veg.TRACK_CLEARANCE_M)
    assert _relative_difference(bake.clearance, expected) <= RELATIVE_TOLERANCE


def test_two_centrelines_give_the_union_of_their_own_bands():
    first = _straight_alignment()
    second = Alignment.flat(HorizontalAlignment((Line(-200.0, 340.0, 0.0, 1000.0),)))
    band = vegetation_mesh._Bake(_context(alignments=[first, second]))._band(BAND_M)
    own = union_all([LineString(plan_centreline(alignment)).buffer(BAND_M) for alignment in (first, second)])
    assert _relative_difference(band, own) <= RELATIVE_TOLERANCE


def test_with_no_alignment_there_is_no_band_and_the_clearance_leaves_the_footprint_as_it_is():
    bake = vegetation_mesh._Bake(_context(alignments=[]))
    assert bake._band(BAND_M) is None
    footprint = Polygon([(0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)])
    assert bake._clear_of_track(footprint).equals(footprint)


def test_a_band_of_zero_metres_is_none_and_a_band_is_never_narrower_than_the_clearance():
    bake = vegetation_mesh._Bake(_context(alignments=[_straight_alignment()]))
    assert bake._band(0.0) is None
    narrow = bake._band(1.0)
    assert narrow is not None
    assert math.isclose(narrow.bounds[3] - 300.0, veg.TRACK_CLEARANCE_M, abs_tol=1e-6)
