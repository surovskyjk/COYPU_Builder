"""T-224 A, round 2 item 2: the ear clipping of a corridor's outline closes every body.

A strip whose ground line has near-collinear points (as a flat ground sampled every 0.5 m does) must
triangulate with every boundary edge in the triangulation, or the cap of its body is open.
"""

from __future__ import annotations

from collections import Counter

import numpy as np
import pytest

from coypu_io_mesh.corridor_solids import ear_clip, signed_area


def _strip() -> np.ndarray:
    x = np.arange(-60.0, 60.0 + 1e-9, 0.5)
    wobble = 2e-7 * np.sin(7.0 * x) + 1e-7 * np.cos(31.0 * x)
    top = np.column_stack([x, 174.7 + wobble])
    bottom = np.column_stack([x[::-1], 174.5 + wobble[::-1]])
    return np.vstack([top, bottom])


def _boundary_edges_are_all_in(triangles: np.ndarray, n: int) -> bool:
    directed = Counter()
    for a, b, c in triangles:
        for u, v in ((a, b), (b, c), (c, a)):
            directed[(int(u), int(v))] += 1
    return all(directed.get((i, (i + 1) % n), 0) == 1 for i in range(n)) or all(
        directed.get(((i + 1) % n, i), 0) == 1 for i in range(n)
    )


def test_a_flat_strip_triangulates_into_n_minus_two_triangles_covering_its_area():
    poly = _strip()
    tris = ear_clip(poly)
    assert len(tris) == len(poly) - 2
    covered = sum(abs(signed_area(poly[list(t)])) for t in tris)
    assert covered == pytest.approx(abs(signed_area(poly)), rel=1e-9)


def test_every_boundary_edge_of_a_flat_strip_is_in_the_triangulation():
    poly = _strip()
    tris = ear_clip(poly)
    assert _boundary_edges_are_all_in(tris, len(poly))


@pytest.mark.parametrize("seed", range(20))
def test_a_noisy_strip_always_has_n_minus_two_triangles_closing_its_boundary(seed):
    rng = np.random.default_rng(seed)
    x = np.arange(-60.0, 60.0 + 1e-9, 0.5)
    wobble = rng.uniform(1e-7, 1e-3) * rng.standard_normal(len(x))
    top = np.column_stack([x, 174.7 + wobble])
    bottom = np.column_stack([x[::-1], 174.5 + wobble[::-1]])
    poly = np.vstack([top, bottom])
    tris = ear_clip(poly)
    assert len(tris) == len(poly) - 2
    assert _boundary_edges_are_all_in(tris, len(poly))
    covered = sum(abs(signed_area(poly[list(t)])) for t in tris)
    assert covered == pytest.approx(abs(signed_area(poly)), rel=1e-6)
