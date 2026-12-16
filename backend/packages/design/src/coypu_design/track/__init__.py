"""Track elements shared by the client and the IFC export (T-224 A): the sleeper stations and their size."""

from coypu_design.track.sleepers import (
    DEFAULT_SPACING_M,
    RAIL_FOOT_DEPTH_M,
    SLEEPER_DROP_M,
    SLEEPER_HEIGHT_M,
    SLEEPER_LENGTH_M,
    SLEEPER_TOP_ABOVE_BALLAST_M,
    SLEEPER_WIDTH_M,
    in_chunk,
    sleeper_grid,
    sleeper_stations,
)

__all__ = [
    "DEFAULT_SPACING_M",
    "RAIL_FOOT_DEPTH_M",
    "SLEEPER_DROP_M",
    "SLEEPER_HEIGHT_M",
    "SLEEPER_LENGTH_M",
    "SLEEPER_TOP_ABOVE_BALLAST_M",
    "SLEEPER_WIDTH_M",
    "in_chunk",
    "sleeper_grid",
    "sleeper_stations",
]
