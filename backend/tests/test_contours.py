"""Terrain contours by marching squares (T-216 A, contract A6 and acceptance criterion 6): on a plane every
vertex
lies at the level within 1e-9 m, the contours are interval / |grad H| apart within 1e-6 m, a cone's contours
close, and a contour keeps its key and its vertices in two overlapping boxes."""

from __future__ import annotations

import math

import numpy as np
import pytest

from coypu_design.analysis.contours import contours, grid_nodes, node_count

A, B, C = 0.02, 0.01, 5.0
GRADIENT = math.hypot(A, B)


def plane(e: np.ndarray, n: np.ndarray) -> np.ndarray:
    return A * e + B * n + C


def cone(e: np.ndarray, n: np.ndarray) -> np.ndarray:
    return 50.0 - np.hypot(e - 20.0, n - 30.0)


def test_every_vertex_of_a_plane_lies_on_its_level_within_a_nanometre():
    found = contours(plane, (0.0, 0.0, 100.0, 100.0), interval_m=0.5, step_m=1.0)
    assert found
    for contour in found:
        e, n, h = contour.points[:, 0], contour.points[:, 1], contour.points[:, 2]
        assert np.allclose(h, contour.level, rtol=0.0, atol=1e-9)
        assert np.allclose(plane(e, n), contour.level, rtol=0.0, atol=1e-9)


def test_contours_of_a_plane_are_interval_over_gradient_apart_within_a_micrometre():
    interval = 0.5
    found = contours(plane, (0.0, 0.0, 100.0, 100.0), interval_m=interval, step_m=1.0)
    by_level: dict[float, list[np.ndarray]] = {}
    for contour in found:
        by_level.setdefault(contour.level, []).append(contour.points)
    levels = sorted(by_level)
    assert len(levels) >= 3
    # the signed distance of a point along the unit gradient: every vertex of one contour gives the same value
    distance = {
        level: np.concatenate([(A * p[:, 0] + B * p[:, 1]) / GRADIENT for p in by_level[level]])
        for level in levels
    }
    for level in levels:
        assert np.allclose(distance[level], distance[level][0], rtol=0.0, atol=1e-6)
    for low, high in zip(levels, levels[1:], strict=False):
        assert abs((distance[high][0] - distance[low][0]) - interval / GRADIENT) <= 1e-6


def test_a_cone_gives_closed_loops_around_its_top():
    found = contours(cone, (-40.0, -40.0, 80.0, 100.0), interval_m=10.0, step_m=0.5)
    closed = [c for c in found if c.closed]
    assert closed
    for contour in closed:
        assert np.allclose(contour.points[0], contour.points[-1], atol=1e-9)
        radius = np.hypot(contour.points[:, 0] - 20.0, contour.points[:, 1] - 30.0)
        assert np.allclose(radius, 50.0 - contour.level, atol=0.5 * 0.5 + 1e-9)


def test_a_contour_keeps_its_key_and_vertices_in_two_overlapping_boxes():
    wide = contours(cone, (-40.0, -40.0, 80.0, 100.0), interval_m=10.0, step_m=0.5)
    narrow = contours(cone, (-20.0, -20.0, 60.0, 80.0), interval_m=10.0, step_m=0.5)
    wide_by_key = {(c.level, c.key): c for c in wide}
    shared = [c for c in narrow if (c.level, c.key) in wide_by_key]
    assert shared
    for contour in shared:
        other = wide_by_key[(contour.level, contour.key)]
        assert np.array_equal(contour.points[0], other.points[0])


def test_the_grid_is_anchored_at_multiples_of_its_step():
    assert grid_nodes((1.2, 2.7, 9.9, 8.1), 2.0) == (0, 1, 5, 5)
    assert node_count((1.2, 2.7, 9.9, 8.1), 2.0) == 6 * 5


def test_nan_heights_leave_no_contour_across_them():
    def holed(e: np.ndarray, n: np.ndarray) -> np.ndarray:
        values = plane(e, n)
        return np.where((e > 40.0) & (e < 60.0), np.nan, values)

    found = contours(holed, (0.0, 0.0, 100.0, 100.0), interval_m=0.5, step_m=1.0)
    for contour in found:
        inside = (contour.points[:, 0] > 40.0) & (contour.points[:, 0] < 60.0)
        assert not inside.any()


@pytest.mark.parametrize("interval, step", [(0.0, 1.0), (1.0, 0.0)])
def test_a_non_positive_interval_or_step_is_refused(interval, step):
    with pytest.raises(ValueError) as refused:
        contours(plane, (0.0, 0.0, 10.0, 10.0), interval_m=interval, step_m=step)
    assert refused.value.key == "contours.step_not_positive"
    assert refused.value.message_args == {"interval": interval, "step": step}


# --- the numpy grid pass against the cell loop it replaced
# -----------------------------------------------------
# The reference below is the per-cell loop of T-216 A before it was vectorised, copied as it was. The
# grid pass
# must give the same segments in the same order, and so the same contours bit for bit, on three grids.

from coypu_design.analysis.contours import Contour, _chains, _edge_vertex, _grid_segments  # noqa: E402
from coypu_kernel.terrain_surface import TerrainStack, tin_from_points  # noqa: E402
from fixtures.synthetic.terrain import sample_irregular  # noqa: E402

REFERENCE_PAIRS = {"ab": ("a", "b"), "bc": ("b", "c"), "cd": ("c", "d"), "da": ("d", "a")}
REFERENCE_INCIDENT = {"a": ("ab", "da"), "b": ("ab", "bc"), "c": ("bc", "cd"), "d": ("cd", "da")}


def reference_cell_segments(i, j, level, values, origin):
    a_i, a_j = i - origin[0], j - origin[1]
    corner = {
        "a": float(values[a_j, a_i]),
        "b": float(values[a_j, a_i + 1]),
        "c": float(values[a_j + 1, a_i + 1]),
        "d": float(values[a_j + 1, a_i]),
    }
    if not all(math.isfinite(value) for value in corner.values()):
        return []
    edge = {"ab": (0, i, j), "bc": (1, i + 1, j), "cd": (0, i, j + 1), "da": (1, i, j)}
    above = {name: value > level for name, value in corner.items()}
    crossing = [name for name, (p, q) in REFERENCE_PAIRS.items() if above[p] != above[q]]
    if len(crossing) == 2:
        return [(edge[crossing[0]], edge[crossing[1]])]
    if len(crossing) != 4:
        return []
    centre_above = sum(corner.values()) / 4.0 > level
    out = []
    for name in ("a", "b", "c", "d"):
        if above[name] != centre_above:
            first, second = REFERENCE_INCIDENT[name]
            out.append((edge[first], edge[second]))
    return out


def reference_segments(level, values, origin):
    i0, j0 = origin
    out = []
    for j in range(j0, j0 + values.shape[0] - 1):
        for i in range(i0, i0 + values.shape[1] - 1):
            out.extend(reference_cell_segments(i, j, level, values, origin))
    return out


def reference_contours(heights, box, interval_m, step_m):
    i0, j0, i1, j1 = grid_nodes(box, step_m)
    e_nodes = np.arange(i0, i1 + 1, dtype=np.float64) * step_m
    n_nodes = np.arange(j0, j1 + 1, dtype=np.float64) * step_m
    grid_e, grid_n = np.meshgrid(e_nodes, n_nodes)
    values = np.asarray(heights(grid_e.ravel(), grid_n.ravel()), dtype=np.float64).reshape(grid_e.shape)
    finite = values[np.isfinite(values)]
    out = []
    for k in range(math.ceil(finite.min() / interval_m), math.floor(finite.max() / interval_m) + 1):
        level = k * interval_m
        for path, closed in _chains(reference_segments(level, values, (i0, j0))):
            points = np.array(
                [_edge_vertex(edge, level, values, e_nodes, n_nodes, (i0, j0)) for edge in path],
                dtype=np.float64,
            )
            out.append(Contour(level=level, points=points, closed=closed, key=path[0]))
    out.sort(key=lambda contour: (contour.level, contour.key))
    return out


def _grid_values(heights, box, step_m):
    i0, j0, i1, j1 = grid_nodes(box, step_m)
    e_nodes = np.arange(i0, i1 + 1, dtype=np.float64) * step_m
    n_nodes = np.arange(j0, j1 + 1, dtype=np.float64) * step_m
    grid_e, grid_n = np.meshgrid(e_nodes, n_nodes)
    return np.asarray(heights(grid_e.ravel(), grid_n.ravel()), dtype=np.float64).reshape(grid_e.shape), (
        i0,
        j0,
    )


KRALUPY_BOX = (-746400.0, -1025200.0, -746100.0, -1024900.0)
_KRALUPY_TIN = TerrainStack((tin_from_points(sample_irregular(KRALUPY_BOX, 6.0, seed=41)),))


def kralupy_heights(e, n):
    return _KRALUPY_TIN.heights(e, n)


def saddle_heights(e, n):
    return np.where((np.round(e / 2.0) + np.round(n / 2.0)) % 2 == 0, 0.0, 3.0)


def holed_heights(e, n):
    h = _KRALUPY_TIN.heights(e, n)
    hole = (e + 746250.0) ** 2 + (n + 1025050.0) ** 2 < 60.0**2
    return np.where(hole, np.nan, h)


GRIDS = [
    ("kralupy", kralupy_heights, KRALUPY_BOX, 2.0, [0.5 * k for k in range(-2, 4)]),
    ("saddle", saddle_heights, (0.0, 0.0, 20.0, 20.0), 2.0, [0.5, 1.0, 1.5, 2.0, 2.5]),
    ("holed", holed_heights, KRALUPY_BOX, 2.0, [0.5 * k for k in range(-2, 4)]),
]


@pytest.mark.parametrize("name, heights, box, step, levels", GRIDS, ids=[g[0] for g in GRIDS])
def test_the_grid_pass_gives_the_cell_loops_segments_in_the_same_order(name, heights, box, step, levels):
    values, origin = _grid_values(heights, box, step)
    assert np.isfinite(values).any()
    for level in levels:
        found = _grid_segments(level, values, origin)
        reference = reference_segments(level, values, origin)
        assert found == reference, (name, level)
        assert sorted(found) == sorted(reference)


def test_the_saddle_grid_has_both_saddle_cases_at_its_levels():
    values, origin = _grid_values(saddle_heights, (0.0, 0.0, 20.0, 20.0), 2.0)
    assert len(reference_segments(1.0, values, origin)) == 2 * 100
    assert len(reference_segments(2.0, values, origin)) == 2 * 100
    assert len(_grid_segments(1.0, values, origin)) == 200


@pytest.mark.parametrize("name, heights, box, step, levels", GRIDS, ids=[g[0] for g in GRIDS])
def test_the_contours_are_the_reference_contours_bit_for_bit(name, heights, box, step, levels):
    interval = 0.5
    found = contours(heights, box, interval_m=interval, step_m=step)
    reference = reference_contours(heights, box, interval, step)
    assert found, name
    assert len(found) == len(reference)
    for got, want in zip(found, reference, strict=True):
        assert (got.level, got.closed, got.key) == (want.level, want.closed, want.key)
        assert np.array_equal(got.points, want.points), (name, got.level)
