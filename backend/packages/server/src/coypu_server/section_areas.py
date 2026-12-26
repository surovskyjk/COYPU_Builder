"""What the cross-section panel says about one section besides its lines (T-321): the polygon of each area its
section file names (`areas`: the ballast bed, the sub-ballast, the cable trough) with its size, as the
quantities measure it at that station, and the axis's radius there. The client draws and names them; it
measures nothing (ADR 0001).
"""

from __future__ import annotations

import numpy as np

from coypu_design.quantities.measures_track import held_slots, polygon_areas
from coypu_design.sections.evaluate import CorridorDesign, CrossSection
from coypu_kernel.geometry._common import CURVATURE_EPS
from coypu_kernel.messages import MessageError
from coypu_protocol import messages as wire


def curve_radius(section: CrossSection) -> float:
    """The axis's radius at the section [m], the smaller one where two curves meet there; 0 on a straight."""
    bend = max(abs(value) for value in section.bends)
    return 0.0 if bend < CURVATURE_EPS else 1.0 / bend


def section_areas(design: CorridorDesign, section: CrossSection) -> tuple[wire.SectionAreaDTO, ...]:
    """Each area of the section at its station, in the file's order. One the section holds no polygon of
    (its track is missing there, or it has no width) is left out."""
    found = []
    for area in design.regions[section.region].section.areas:
        try:
            held = held_slots(section, area.points, area.code)
            size = float(polygon_areas([section], area.points, area.code)[0])
        except MessageError:
            continue
        if not held or not np.isfinite(size) or size <= 0.0:
            continue
        found.append(
            wire.SectionAreaDTO(
                code=area.code,
                area_m2=size,
                polygon=tuple((float(section.offset[i]), float(section.height[i])) for i in held),
            )
        )
    return tuple(found)
