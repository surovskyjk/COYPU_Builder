"""What a cable route's stretches take to build (T-282, contract 7): the excavation, the sand, the tiles, the
tape, the pipes, the troughs and the poles, over a stretch's length."""

from __future__ import annotations

import math
from dataclasses import dataclass

from coypu_design.cables.path import Stretch
from coypu_design.cables.route_type import CABLE_RADIUS_M
from coypu_design.cables.schema import AERIAL, DUCT, TRENCH, TROUGH, UNDER_TRACK


@dataclass(frozen=True)
class Measure:
    """One quantity of a stretch: its code after `cable.`, its dimension and its value (SI)."""

    code: str
    dimension: str
    value: float


def measures_of(stretch: Stretch) -> tuple[Measure, ...]:
    """The measures of a stretch, those of zero left out. The sand is the trench's width by its height, less
    the pipes a duct holds; the cables' own volume is not taken out."""
    v, length, form = stretch.values, stretch.length, stretch.form
    out: list[Measure] = []
    if form in (TRENCH, DUCT):
        out.append(Measure("trench.excavation", "volume", v["width_m"] * v["depth_m"] * length))
        core = 2.0 * CABLE_RADIUS_M if form == TRENCH else v["pipe_diameter_m"]
        area = v["width_m"] * (v["bed_m"] + core + v["sand_cover_m"])
        if form == DUCT:
            area -= v["pipes"] * math.pi * (v["pipe_diameter_m"] / 2.0) ** 2
        out.append(Measure("trench.sand", "volume", area * length))
        if v.get("tile_m", 0.0) > 0.0:
            out.append(Measure("trench.tiles", "length", length))
        if v["tape_depth_m"] > 0.0:
            out.append(Measure("trench.tape", "length", length))
    if form in (DUCT, UNDER_TRACK):
        out.append(Measure("pipe", "length", v["pipes"] * length))
    if form == TROUGH:
        out.append(Measure("trough.excavation", "volume", v["width_m"] * v["depth_m"] * length))
        out.append(Measure("trough", "length", length))
    if form == AERIAL:
        out.append(Measure("pole", "count", float(math.floor(length / v["pole_spacing_m"]) + 1)))
    return tuple(measure for measure in out if measure.value > 0.0)
