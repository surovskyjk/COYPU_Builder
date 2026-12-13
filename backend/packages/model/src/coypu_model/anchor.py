"""Placements (ADR 0006, amended by ADR 0022): an offset into an alignment's LRS, or a fixed world position.

`LrsAnchor` follows its track: its world pose comes from `lrs.frames` at its station, so an edit of the track
moves it. `WorldAnchor` is float64 in the project CRS and never moves when a track changes.
"""

from __future__ import annotations

from dataclasses import dataclass

from coypu_kernel.ids import EntityId


@dataclass(frozen=True, slots=True)
class LrsAnchor:
    alignment_id: EntityId
    s: float
    y: float = 0.0
    z: float = 0.0
    heading_offset: float = 0.0


@dataclass(frozen=True, slots=True)
class WorldAnchor:
    """A world position: easting, northing and height in the project CRS, and `yaw`, the heading of the
    placed item's local x axis in radians, counter-clockwise from +E."""

    e: float
    n: float
    h: float
    yaw: float = 0.0


Placement = LrsAnchor | WorldAnchor
