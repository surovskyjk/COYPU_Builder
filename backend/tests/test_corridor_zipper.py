"""T-224 A, round 4: a strip zips two rings by position (their lower and upper chains, walked by parameter),
so rings with different vertex counts loft to the volume of the ruled solid between them. Each ring is
planar; the ruled solid between two planar sections is prismoidal, so its volume is Simpson's rule on the
cross-section at the middle station, which is the polygon of the zipper's rung midpoints. The cross-section
area is quadratic in the station fraction, so Simpson is exact.

T-247: the chains of a whole chain of rings and the strips between them are computed together. Each ring's
chains are the ones walked by hand around it, and each strip the one zipped alone.
"""

from __future__ import annotations

import numpy as np
import pytest

from coypu_io_mesh.corridor_solids import (
    _RUN_SCALE,
    Ring,
    _chain_tables,
    _lerp,
    _zip_strips,
    _zipper,
    loft,
    pair_by_overlap,
    signed_area,
)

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


def _walked(outline: np.ndarray) -> list[tuple[list[int], list[float]]]:
    """The lower and the upper chain of a ring walked by hand: indices around the ring from its leftmost
    point to its rightmost, each with its offset fraction, plus `_RUN_SCALE` times its fraction of a vertical
    face."""
    n = len(outline)
    by_offset = sorted(range(n), key=lambda k: (outline[k, 0], outline[k, 1], k))
    left, right = by_offset[0], by_offset[-1]
    lower = [left]
    while lower[-1] != right:
        lower.append((lower[-1] + 1) % n)
    upper = [right]
    while upper[-1] != left:
        upper.append((upper[-1] + 1) % n)
    upper.reverse()
    x_min, span = outline[left, 0], outline[right, 0] - outline[left, 0]
    chains = []
    for chain in (lower, upper):
        t = [(outline[k, 0] - x_min) / span for k in chain]
        start = 0
        while start < len(chain):
            end = start
            while end + 1 < len(chain) and outline[chain[end + 1], 0] == outline[chain[end], 0]:
                end += 1
            steps = [float(np.hypot(*(outline[chain[k + 1]] - outline[chain[k]]))) for k in range(start, end)]
            total = sum(steps)
            run = 0.0
            for k in range(start + 1, end + 1):
                run += steps[k - start - 1]
                t[k] += _RUN_SCALE * run / total
            start = end + 1
        chains.append((chain, t))
    return chains


def test_the_chains_of_several_rings_together_are_each_rings_chains_walked_by_hand() -> None:
    walls = [(0.0, 0.0), (2.0, 0.0), (2.0, 1.0), (2.0, 3.0), (0.0, 3.0), (0.0, 2.0), (0.0, 1.0)]
    rings = [_ring(0.0, SEVEN), _ring(1.0, ELEVEN), _ring(2.0, walls), _ring(3.0, SEVEN[::-1])]
    tables = _chain_tables([ring.outline for ring in rings])
    assert len(tables) == len(rings)
    for ring, table in zip(rings, tables, strict=True):
        for (chain, t), (index, parameters) in zip(_walked(ring.outline), table, strict=True):
            assert index.tolist() == chain
            assert np.allclose(parameters, t, rtol=0.0, atol=1e-15)


def test_strips_zipped_together_are_each_strip_zipped_alone_and_every_other_one_turned() -> None:
    a, b, c = _ring(0.0, SEVEN), _ring(1.0, ELEVEN), _ring(2.0, SEVEN)
    strips = []
    for first, second, shift in ((a, b, 0), (b, c, 7)):
        for side in (0, 1):
            ia, ta = first.chains[side]
            ib, tb = second.chains[side]
            strips.append((ia + shift, ta, ib + shift + 11, tb))
    alone = [_zipper(*strip) for strip in strips]
    expected = np.vstack([tris if k % 2 == 0 else tris[:, [0, 2, 1]] for k, tris in enumerate(alone)])
    assert np.array_equal(_zip_strips(strips, flip_odd=True), expected)
    assert np.array_equal(_zip_strips(strips), np.vstack(alone))


def _on_outline(point: np.ndarray, outline: np.ndarray) -> float:
    """The distance from `point` to the closed outline."""
    start = outline
    end = np.roll(outline, -1, axis=0)
    edge = end - start
    t = np.clip(np.sum((point - start) * edge, axis=1) / np.sum(edge * edge, axis=1), 0.0, 1.0)
    return float(np.min(np.hypot(*(start + t[:, None] * edge - point).T)))


def test_a_ring_between_rings_of_seven_and_eleven_vertices_follows_both_outlines() -> None:
    """T-241: a piece that ends between two sections whose lobes have different vertex counts (a lobe that
    gains a ground point) takes its end ring at the larger count, each point at the same place along both
    outlines, instead of failing. At the ends it lies on each ring's own outline."""
    a, b = _ring(STATION_A, SEVEN), _ring(STATION_B, ELEVEN)
    for t in (0.0, 0.3, 1.0):
        ring = _lerp(a, b, t)
        assert ring.world.shape == (len(ELEVEN), 3) and ring.outline.shape == (len(ELEVEN), 2)
        assert np.allclose(ring.world[:, 0], STATION_A + t * (STATION_B - STATION_A), rtol=0.0, atol=1e-12)
        assert ring.lo == pytest.approx((1.0 - t) * a.lo + t * b.lo)
        assert ring.hi == pytest.approx((1.0 - t) * a.hi + t * b.hi)
    assert np.allclose(_lerp(a, b, 1.0).world, b.world, rtol=0.0, atol=1e-12)
    start = _lerp(a, b, 0.0)
    assert max(_on_outline(point, a.outline) for point in start.world[:, 1:]) <= 1e-12
    assert max(_on_outline(point, a.outline) for point in start.outline) <= 1e-12
    same = _lerp(a, _ring(STATION_B, SEVEN), 0.5)
    assert same.world.shape == (len(SEVEN), 3) and same.outline is a.outline
