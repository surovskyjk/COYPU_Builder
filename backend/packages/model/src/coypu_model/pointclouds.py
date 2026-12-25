"""A point cloud as a project holds it (T-314): one record per file of a `pointcloud` source.

The record says what the cloud is: its number of points, its bounds, its classes and what each point carries.
The points themselves are never here. They are in the source's file, and in the display tiles of this
computer's cache, which `tiles_key` names (`coypu_io_gis.pointcloud`). Pure: numbers and small arrays only.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

KEY_BYTES = 32  # a tiles key is a SHA-256


class BadPointCloud(ValueError):
    """The numbers do not describe a point cloud; the argument is the field at fault. A reader never makes
    one, so only a damaged or hostile payload raises it."""


@dataclass(frozen=True, eq=False)
class PointCloud:
    """One cloud. Coordinates are the project's (E, N, H) in metres, float64."""

    points: float  # a whole number, up to 2^53
    min_e: float
    min_n: float
    min_h: float
    max_e: float
    max_n: float
    max_h: float
    colour: float  # 1.0 when the points have a colour of their own
    intensity_low: float  # the intensity (0 to 65535) that 2 % of the points are below
    intensity_high: float  # and that 98 % are below; both 0 for a cloud without intensities
    tiles_key: np.ndarray  # |u1 (32,): the SHA-256 that names its display tiles in the cache
    class_codes: np.ndarray  # |u1 (k,): the classification codes present, ascending
    class_counts: np.ndarray  # <i8 (k,): the points of each

    def __post_init__(self) -> None:
        numbers = (
            self.points,
            *self.bounds,
            self.colour,
            self.intensity_low,
            self.intensity_high,
        )
        if not all(math.isfinite(value) for value in numbers):
            raise BadPointCloud("numbers")
        if self.points < 1 or self.points != math.floor(self.points):
            raise BadPointCloud("points")
        low, high = self.bounds[:3], self.bounds[3:]
        if any(a > b for a, b in zip(low, high, strict=True)):
            raise BadPointCloud("bounds")
        if self.tiles_key.shape != (KEY_BYTES,):
            raise BadPointCloud("tiles_key")
        if self.class_codes.shape != self.class_counts.shape or self.class_codes.ndim != 1:
            raise BadPointCloud("class_codes")
        if int(self.class_counts.sum()) != int(self.points):
            raise BadPointCloud("class_counts")

    @property
    def bounds(self) -> tuple[float, float, float, float, float, float]:
        """(min E, min N, min H, max E, max N, max H)."""
        return (self.min_e, self.min_n, self.min_h, self.max_e, self.max_n, self.max_h)

    @property
    def key(self) -> str:
        """The tiles key as 64 hex digits."""
        return self.tiles_key.tobytes().hex()

    @property
    def classes(self) -> dict[int, int]:
        """The points of each classification code."""
        return {
            int(code): int(count) for code, count in zip(self.class_codes, self.class_counts, strict=True)
        }
