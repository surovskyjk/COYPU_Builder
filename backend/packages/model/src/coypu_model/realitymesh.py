"""A photogrammetric mesh as a project holds it (T-319): one record per file of a `reality_mesh` source.

The record says what the mesh is: its number of triangles, its bounds and the sizes of its pictures. The
triangles themselves are never here. They are in the source's file, and in the display tiles of this
computer's cache, which `tiles_key` names (`coypu_io_gis.realitymesh`). Pure: numbers and small arrays only.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

KEY_BYTES = 32  # a tiles key is a SHA-256


class BadRealityMesh(ValueError):
    """The numbers do not describe a mesh; the argument is the field at fault. A reader never makes one, so
    only a damaged or hostile payload raises it."""


@dataclass(frozen=True, eq=False)
class RealityMesh:
    """One mesh. Coordinates are the project's (E, N, H) in metres, float64."""

    triangles: float  # a whole number, up to 2^53
    min_e: float
    min_n: float
    min_h: float
    max_e: float
    max_n: float
    max_h: float
    tiles_key: np.ndarray  # |u1 (32,): the SHA-256 that names its display tiles in the cache
    picture_sizes: np.ndarray  # <i4 (k, 2): the width and the height of each picture, in pixels

    def __post_init__(self) -> None:
        if not all(math.isfinite(value) for value in (self.triangles, *self.bounds)):
            raise BadRealityMesh("numbers")
        if self.triangles < 1 or self.triangles != math.floor(self.triangles):
            raise BadRealityMesh("triangles")
        if any(a > b for a, b in zip(self.bounds[:3], self.bounds[3:], strict=True)):
            raise BadRealityMesh("bounds")
        if self.tiles_key.shape != (KEY_BYTES,):
            raise BadRealityMesh("tiles_key")
        sizes = self.picture_sizes
        if sizes.ndim != 2 or sizes.shape[1] != 2 or bool((sizes < 1).any()):
            raise BadRealityMesh("picture_sizes")

    @property
    def bounds(self) -> tuple[float, float, float, float, float, float]:
        """(min E, min N, min H, max E, max N, max H)."""
        return (self.min_e, self.min_n, self.min_h, self.max_e, self.max_n, self.max_h)

    @property
    def key(self) -> str:
        """The tiles key as 64 hex digits."""
        return self.tiles_key.tobytes().hex()
