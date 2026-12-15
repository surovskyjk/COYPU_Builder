"""The model coordinates of an IFC export (ADR 0024 §2, T-222 contract 2).

A position is `(E, N, H)` in the project CRS. Its model coordinates are metres from the Project Base Point, z
up:
`(E - E0, N - N0, H - H0)`, in float64. This is the axis order of IFC, not Godot's: `to_godot` gives Godot's
`(x, y, z) = (E - E0, H - H0, -(N - N0))` for the same point, so BCF viewpoints convert with the same numbers
(ADR 0004, ADR 0028). Arrays and scalars both work; the result is a float64 array of the input's shape.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from coypu_kernel.crs import BasePoint


def to_model(e: Any, n: Any, h: Any, base: BasePoint) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The model coordinates `(x, y, z)` = `(E - E0, N - N0, H - H0)`, z up."""
    east = np.asarray(e, dtype=np.float64) - base.easting
    north = np.asarray(n, dtype=np.float64) - base.northing
    height = np.asarray(h, dtype=np.float64) - base.height
    return east, north, height


def to_godot(e: Any, n: Any, h: Any, base: BasePoint) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Godot's `(x, y, z)` = `(E - E0, H - H0, -(N - N0))` of the same position."""
    east, north, height = to_model(e, n, h, base)
    return east, height, -north
