"""Synthetic helpers shared by the mesh builders' tests (buildings, vegetation, water): test surfaces,
footprints and the geometry checks. Written in code, never read from a data folder."""

from __future__ import annotations

import math

import numpy as np

CENTRE = (15.0, 15.0)  # the base point's plan position in the buildings and water tests


class Flat:
    """A height surface over the whole plane, or over a box (NaN outside it)."""

    def __init__(self, height: float, box: tuple[float, float, float, float] | None = None):
        self.height = height
        self.box = box

    def heights(self, e, n):
        e = np.asarray(e, dtype=np.float64)
        n = np.asarray(n, dtype=np.float64)
        out = np.full(e.shape, self.height, dtype=np.float64)
        if self.box is not None:
            min_e, min_n, max_e, max_n = self.box
            outside = (e < min_e) | (e > max_e) | (n < min_n) | (n > max_n)
            out[outside] = np.nan
        return out

    def bounds(self):
        return (-1e9, -1e9, 1e9, 1e9)


class Ramp:
    """Ground that rises 10 cm per metre eastwards."""

    def heights(self, e, n):
        return 100.0 + 0.1 * np.asarray(e, dtype=np.float64)

    def bounds(self):
        return (-1e9, -1e9, 1e9, 1e9)


def _star(n: int, radius: float = 50.0, centre: tuple[float, float] = CENTRE) -> np.ndarray:
    """The star polygon {n/(n//2 - 1)} as an open (n, 2) ring: self-crossing, so invalid."""
    k = n // 2 - 1
    angle = 2.0 * np.pi * (np.arange(n) * k % n) / n
    return np.column_stack([centre[0] + radius * np.cos(angle), centre[1] + radius * np.sin(angle)])


def _comb(teeth: int, per_side: int) -> np.ndarray:
    """A valid comb of `teeth` teeth, 1 m wide and 50 m tall, 1 m apart, each vertical edge split into
    `per_side + 1` points: 2 * teeth * (per_side + 1) + 2 open vertices on one simple outline."""
    ring = [(0.0, -5.0)]
    for index in range(teeth):
        x = 2.0 * index
        ring += [(x, 50.0 * step / per_side) for step in range(per_side + 1)]
        ring += [(x + 1.0, 50.0 * step / per_side) for step in range(per_side, -1, -1)]
    ring.append((2.0 * teeth - 1.0, -5.0))
    return np.array(ring, dtype=np.float64)


def _circle(count: int, radius: float) -> np.ndarray:
    angles = np.arange(count) * 2.0 * np.pi / count
    return np.column_stack([radius * np.cos(angles), radius * np.sin(angles)])


def _holed_square(count: int) -> list[np.ndarray]:
    """A square with `count` small square holes on a grid: 5 + 5 * count closed coordinates, all valid."""
    side = math.ceil(math.sqrt(count))
    outer = np.array([(-1.0, -1.0), (side + 1.0, -1.0), (side + 1.0, side + 1.0), (-1.0, side + 1.0)])
    holes = []
    for index in range(count):
        x, y = float(index % side), float(index // side)
        holes.append(np.array([(x, y), (x + 0.4, y), (x + 0.4, y + 0.4), (x, y + 0.4)]))
    return [outer, *holes]


def _ring_area(ring: np.ndarray) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return abs(0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)))


def _vertices(polygons) -> int:
    return sum(len(ring) for rings in polygons for ring in rings)
