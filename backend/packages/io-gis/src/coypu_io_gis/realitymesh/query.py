"""The surface of a photogrammetric mesh under the pointer (T-319), searched in the finest tiles: what the
measure tool snaps to. All in the project's coordinates, float64."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from coypu_io_gis.realitymesh.store import TileStore


@dataclass(frozen=True)
class Hit:
    mesh: int  # which of the stores
    t: float  # metres along the ray
    xyz: tuple[float, float, float]


def _entries(
    low: np.ndarray, high: np.ndarray, origin: np.ndarray, way: np.ndarray, reach: float
) -> np.ndarray:
    """Where the ray enters each box, infinite where it misses it."""
    with np.errstate(divide="ignore", invalid="ignore"):
        a, b = (low - origin) / way, (high - origin) / way
    level = way == 0.0
    inside = (low <= origin) & (origin <= high)
    near = np.where(level, np.where(inside, -np.inf, np.inf), np.minimum(a, b)).max(axis=1)
    far = np.where(level, np.where(inside, np.inf, -np.inf), np.maximum(a, b)).min(axis=1)
    return np.where((near <= far) & (far >= 0.0) & (near <= reach), np.maximum(near, 0.0), np.inf)


def _first_triangle(corners: np.ndarray, origin: np.ndarray, way: np.ndarray) -> float:
    """The distance to the first of the triangles (t, 3, 3) the ray meets, infinite when it meets none."""
    one, two = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
    p = np.cross(way, two)
    size = (one * p).sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        inverse = 1.0 / size
        from_corner = origin - corners[:, 0]
        u = (from_corner * p).sum(axis=1) * inverse
        q = np.cross(from_corner, one)
        v = (q * way).sum(axis=1) * inverse
        t = (two * q).sum(axis=1) * inverse
        met = (np.abs(size) > 1e-15) & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1.0 + 1e-9) & (t > 0.0)
    return float(t[met].min()) if met.any() else np.inf


def pick(
    stores: Sequence[TileStore], origin: Sequence[float], direction: Sequence[float], reach: float
) -> Hit | None:
    """The first point of the meshes' surfaces on the ray, within `reach` metres."""
    start = np.asarray(origin, dtype=np.float64)
    way = np.asarray(direction, dtype=np.float64)
    way = way / np.linalg.norm(way)
    best: Hit | None = None
    for number, store in enumerate(stores):
        entries = _entries(*store.bounds(), start, way, reach)
        entries[store.table["step"] != 0.0] = np.inf
        for tile in np.argsort(entries, kind="stable").tolist():
            nearest = reach if best is None else best.t
            if entries[tile] > nearest:
                break
            held = store.read(tile)
            t = _first_triangle(held.positions[held.triangles].astype(np.float64), start - held.origin, way)
            if t <= nearest:
                best = Hit(number, t, tuple((start + t * way).tolist()))  # type: ignore[arg-type]
    return best
