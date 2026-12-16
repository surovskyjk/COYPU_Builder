"""T-224 A, round 4: a strip zips two rings by position (their lower and upper chains, walked by parameter),
so rings with different vertex counts loft to the volume of the ruled solid between them. Each ring is
planar; the ruled solid between two planar sections is prismoidal, so its volume is Simpson's rule on the
cross-section at the middle station, which is the polygon of the zipper's rung midpoints. The cross-section
area is quadratic in the station fraction, so Simpson is exact.
"""

from __future__ import annotations

import numpy as np
import pytest

from coypu_io_mesh.corridor_solids import Ring, _zipper, loft, pair_by_overlap, signed_area

STATION_A = 0.0
STATION_B = 10.0
# 7 vertices, the lowest point on the left (offset 0)
SEVEN = [(0.0, 0.0), (3.0, 0.2), (5.0, 1.0), (4.0, 2.5), (2.0, 3.0), (0.5, 2.2), (0.0, 1.0)]
# 11 vertices, the lowest point on the right (offset 5.5)
ELEVEN = [
    (0.2, 1.5),
    (1.0, 0.8),
    (2.0, 0.6),
    (3.0, 0.4),
    (4.0, 0.1),
    (5.5, 0.0),
    (6.0, 0.6),
    (5.8, 1.6),
    (4.5, 2.8),
    (2.5, 3.2),
    (0.8, 2.6),
]


def _ring(station: float, points: list[tuple[float, float]]) -> Ring:
    outline = np.array(points, dtype=np.float64)
    if signed_area(outline) < 0.0:
        outline = outline[::-1]
    world = np.column_stack([np.full(len(outline), station), outline[:, 0], outline[:, 1]])
    return Ring(world=world, lo=float(outline[:, 0].min()), hi=float(outline[:, 0].max()), outline=outline)


def _rungs(ta: np.ndarray, tb: np.ndarray) -> list[tuple[int, int]]:
    """The pairs the zipper visits, walked by hand: always the side whose next parameter is smaller."""
    i = j = 0
    path = [(0, 0)]
    while i < len(ta) - 1 or j < len(tb) - 1:
        if i < len(ta) - 1 and (j == len(tb) - 1 or ta[i + 1] <= tb[j + 1]):
            i += 1
        else:
            j += 1
        path.append((i, j))
    return path


def _shoelace(xy: np.ndarray) -> float:
    x, y = xy[:, 0], xy[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _mid_section_area(a: Ring, b: Ring) -> float:
    """The area at the middle station: the rung midpoints of the lower chains (left to right), then those of
    the upper chains (right to left)."""
    points = []
    for side in (0, 1):
        ia, ta = a.chains[side]
        ib, tb = b.chains[side]
        path = _rungs(ta, tb)
        mids = np.array([0.5 * (a.outline[ia[i]] + b.outline[ib[j]]) for i, j in path])
        points.append(mids if side == 0 else mids[::-1])
    polygon = np.vstack([points[0], points[1]])
    return abs(_shoelace(polygon))


def test_a_strip_of_seven_and_eleven_vertices_zips_every_vertex_of_both_chains() -> None:
    a, b = _ring(STATION_A, SEVEN), _ring(STATION_B, ELEVEN)
    for side in (0, 1):
        ia, ta = a.chains[side]
        ib, tb = b.chains[side]
        assert np.all(np.diff(ta) >= 0.0) and np.all(np.diff(tb) >= 0.0)
        tris = _zipper(ia, ta, ib, tb)
        assert len(tris) == len(ia) + len(ib) - 2
        assert set(tris.ravel()) == set(ia) | set(ib)


def test_the_chains_run_from_the_leftmost_point_to_the_rightmost_point() -> None:
    ring = _ring(STATION_B, ELEVEN)
    lower, upper = ring.chains
    assert tuple(ring.outline[lower[0][0]]) == (0.2, 1.5)
    assert tuple(ring.outline[lower[0][-1]]) == (6.0, 0.6)
    assert tuple(ring.outline[upper[0][0]]) == (0.2, 1.5)
    assert tuple(ring.outline[upper[0][-1]]) == (6.0, 0.6)
    assert np.all(np.diff(lower[1]) >= 0.0) and np.all(np.diff(upper[1]) >= 0.0)


def test_two_rings_of_seven_and_eleven_vertices_loft_to_the_prismoidal_volume() -> None:
    a, b = _ring(STATION_A, SEVEN), _ring(STATION_B, ELEVEN)
    body = loft([[a], [b]], pair_by_overlap)
    length = STATION_B - STATION_A
    a0 = abs(_shoelace(a.outline))
    a1 = abs(_shoelace(b.outline))
    am = _mid_section_area(a, b)
    expected = length / 6.0 * (a0 + 4.0 * am + a1)
    assert abs(body.volume()) == pytest.approx(expected, rel=1e-9)
    assert len(body.triangles) == 2 * (len(SEVEN) + len(ELEVEN) - 2)
