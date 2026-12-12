"""Base-map payloads: the drawn lines, points and texts of a DXF drawing (T-183, D18).

Pure: numpy arrays and strings only. A base map is context, not terrain: its objects are read by `io/gis`, one
record per DXF entity (keyed by the entity's handle), and one record per DXF layer for the layer's colour. The
server prepares them for the client (`coypu_server/basemap.py`); the client never sees these types.

Colours are sRGB triples of integers 0 to 255. Positions are float64 in the project CRS (E, N, H); heights are
metres. A layer's name is the DXF layer name as the file gives it.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

MAX_TEXT_CHARS = 2000  # a text longer than this is cut when it is read: a label of a drawing is not a page
MAX_LABEL_CHARS = 200  # a point's label, read from an attribute, at most this long


def _colour(value: tuple[int, int, int]) -> tuple[int, int, int]:
    if len(value) != 3 or not all(isinstance(c, int) and 0 <= c <= 255 for c in value):
        raise ValueError(f"a colour is three integers from 0 to 255, got {value!r}")
    return (int(value[0]), int(value[1]), int(value[2]))


@dataclass(frozen=True, eq=False)
class BaseMapLayer:
    """A DXF layer: its name and its colour (the layer table's colour, or its true colour)."""

    name: str
    colour: tuple[int, int, int]

    def __post_init__(self) -> None:
        if not isinstance(self.name, str):
            raise ValueError("a layer's name is a string")
        object.__setattr__(self, "colour", _colour(self.colour))


@dataclass(frozen=True, eq=False)
class BaseMapPolyline:
    """A line: a LINE, a polyline, an arc or a circle after flattening, or a spline. `points` is (n, 3),
    n >= 2, float64 in the project CRS."""

    layer: str
    colour: tuple[int, int, int]
    points: np.ndarray

    def __post_init__(self) -> None:
        pts = self.points
        if pts.dtype != np.float64 or pts.ndim != 2 or pts.shape[1] != 3 or len(pts) < 2:
            raise ValueError(
                f"a polyline is an (n, 3) float64 array with n >= 2, got {pts.dtype} {pts.shape}"
            )
        object.__setattr__(self, "colour", _colour(self.colour))


@dataclass(frozen=True, eq=False)
class BaseMapPoint:
    """A point: a POINT entity, or a block whose label attribute is set. `point` is (3,) float64; `label` is
    None or the attribute's value, at most MAX_LABEL_CHARS long."""

    layer: str
    colour: tuple[int, int, int]
    point: np.ndarray
    label: str | None = None

    def __post_init__(self) -> None:
        if self.point.dtype != np.float64 or self.point.shape != (3,):
            raise ValueError(f"a point is a (3,) float64 array, got {self.point.dtype} {self.point.shape}")
        if self.label is not None and len(self.label) > MAX_LABEL_CHARS:
            raise ValueError(f"a label is at most {MAX_LABEL_CHARS} characters")
        object.__setattr__(self, "colour", _colour(self.colour))


@dataclass(frozen=True, eq=False)
class BaseMapText:
    """A text: TEXT, MTEXT or ATTRIB, read as its anchor, its string, its height in metres and its rotation in
    degrees counter-clockwise from the east axis (the plan's x axis)."""

    layer: str
    colour: tuple[int, int, int]
    anchor: np.ndarray
    text: str
    height_m: float
    rotation_deg: float

    def __post_init__(self) -> None:
        if self.anchor.dtype != np.float64 or self.anchor.shape != (3,):
            raise ValueError(
                f"a text anchor is a (3,) float64 array, got {self.anchor.dtype} {self.anchor.shape}"
            )
        if len(self.text) > MAX_TEXT_CHARS:
            raise ValueError(f"a text is at most {MAX_TEXT_CHARS} characters")
        if not (self.height_m > 0.0 and np.isfinite(self.height_m) and np.isfinite(self.rotation_deg)):
            raise ValueError("a text's height is positive and its rotation finite")
        object.__setattr__(self, "colour", _colour(self.colour))


BaseMapItem = BaseMapPolyline | BaseMapPoint | BaseMapText
