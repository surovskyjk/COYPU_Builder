"""Every layer of a section is measured once (T-317, F477): no two areas of a built-in or pack section
overlap, at any cant and whichever side the other track lies on."""

from __future__ import annotations

from importlib import resources
from itertools import combinations

import numpy as np
import pytest

from coypu_design.alignment.parallel import SpacingRule, derive_parallel_full
from coypu_design.quantities.measures_track import slots
from coypu_design.sections.evaluate import CorridorDesign, SectionRegion, section_at
from test_quantities_counted_once import pack_section
from test_section_extend import curve, curve_design, in_the_arc
from test_sections import builtin

SMALLEST_M2 = 1e-4
CANTS_MM = (0.0, 25.0, 75.0, 120.0, 150.0)


def names_in(*path: str) -> list[str]:
    folder = resources.files("coypu_design").joinpath(*path)
    return sorted(item.name.removesuffix(".yaml") for item in folder.iterdir() if item.name.endswith(".yaml"))


BUILT_IN = names_in("sections", "catalogue")
CASES = [(builtin, name) for name in BUILT_IN] + [
    (pack_section, name) for name in names_in("packs", "cz_rail", "sections")
]


def inside_both(a: np.ndarray, b: np.ndarray, step: float = 0.0005) -> float:
    """The area two polygons share: along vertical lines `step` apart, the length inside both. Written for the
    test, so it shares nothing with the measurement it judges."""
    lo, hi = max(a[:, 0].min(), b[:, 0].min()), min(a[:, 0].max(), b[:, 0].max())
    if hi <= lo:
        return 0.0
    lines = np.arange(lo + step / 2.0, hi, step)
    return float(sum(_shared(_spans(a, x), _spans(b, x)) for x in lines)) * step


def _spans(polygon: np.ndarray, x: float) -> list[tuple[float, float]]:
    ends = np.roll(polygon, -1, axis=0)
    crossed = (polygon[:, 0] <= x) != (ends[:, 0] <= x)
    p, q = polygon[crossed], ends[crossed]
    heights = np.sort(p[:, 1] + (x - p[:, 0]) / (q[:, 0] - p[:, 0]) * (q[:, 1] - p[:, 1]))
    return list(zip(heights[::2], heights[1::2], strict=True))


def _shared(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> float:
    return sum(max(0.0, min(p[1], q[1]) - max(p[0], q[0])) for p in a for q in b)


def polygons(section_def, section) -> dict[str, np.ndarray]:
    points = np.column_stack([section.offset, section.height])
    return {area.code: points[slots(section.code, area.points, area.code)] for area in section_def.areas}


def swept(section_def, cant_mm: float, hand: float, spacing_m: float):
    """The section in the arc of a canted curve, its other track (when it has one) `spacing_m` to the left."""
    alignment = curve(cant_mm, hand)
    targets, bindings = {}, {}
    if section_def.roles:
        other = derive_parallel_full(
            curve_design(cant_mm, hand), SpacingRule(abs(spacing_m)), int(np.sign(spacing_m))
        )
        targets, bindings = {"o": other.alignment}, {role: "o" for role in section_def.roles}
    region = SectionRegion(alignment.station_start, alignment.station_end, section_def, bindings)
    return section_at(CorridorDesign(alignment, (region,), targets=targets), in_the_arc(alignment))


@pytest.mark.parametrize(("load", "name"), CASES, ids=[name for _load, name in CASES])
@pytest.mark.parametrize("hand", [1.0, -1.0])
@pytest.mark.parametrize("cant", CANTS_MM)
def test_no_two_areas_of_a_section_overlap(load, name, hand, cant):
    section_def = load(name)
    spacings = (4.0,) if section_def.other_track is None else (4.0, -4.0, 4.75)
    if section_def.other_track is not None and section_def.other_track.side != "either":
        spacings = (4.0, 4.75)
    for spacing in spacings:
        section = swept(section_def, cant, hand, spacing)
        for (a, one), (b, two) in combinations(polygons(section_def, section).items(), 2):
            assert inside_both(one, two) < SMALLEST_M2, (a, b, spacing)
