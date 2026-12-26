"""The double-track sections against polygons worked out here (T-317, second repair): the other track on
either hand, at any spacing, canted or not, in cut and in fill, and missing over a part of the region.

`Bed` holds the numbers of a section as this file reads them from its text, and the outlines are built from
them with plane geometry alone: none of the sweep's own functions takes part."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from functools import cache

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, evaluate_full
from coypu_design.alignment.parallel import ParallelExtent, SpacingRule, derive_parallel_full
from coypu_design.quantities.measures_track import polygon_areas
from coypu_design.sections.evaluate import (
    FLAG_TARGET_MISSING,
    CorridorDesign,
    SectionRegion,
    section_at,
)
from coypu_design.sections.sweep import sweep
from coypu_kernel.modes import Mode
from test_quantities_counted_once import area_of, flat, values_of, view_of
from test_section_extend import curve_design, in_the_arc, section_named
from test_section_overlaps import CASES

LEVEL = 200.0
LENGTH = 1600.0
Point = tuple[float, float]


@dataclass(frozen=True)
class Bed:
    """A double-track section in numbers, one track's half of it, metres below the rail."""

    top: float  # the bed's top
    axis: float  # the formation on the axis
    fall: float
    crown: float
    side: float  # the bed's slope, rise over run
    sub: float  # the sub-ballast
    edge: float
    ditch: tuple[float, float, float]  # bottom width, depth, slope
    strip: float
    common_to: float  # the widest spacing of one common bed
    trough: bool
    lies_level: bool  # the crown beyond the sleeper's end on a cant's low side, and the bed's slopes (T-320)

    @property
    def toe(self) -> float:
        return (self.axis - self.top + self.crown * self.side) / (self.side - self.fall)


def _built_in() -> Bed:
    apart = 2.0 * (0.6 + 1.7 / 1.5) / (1.0 / 1.5 + 0.04)
    return Bed(0.2, 0.8, 0.04, 1.7, 1.0 / 1.5, 0.0, 3.5, (0.4, 0.5, 1.0), 0.2, apart, False, False)


def _czech(rail: float, head: float) -> Bed:
    top = rail + 0.007
    axis = top + 0.22 + 0.35 + (1.435 + head) / 2.0 * 0.05
    return Bed(top, axis, 0.05, 1.7, 0.8, 0.3, 3.2, (0.4, 0.45, 1.0 / 1.5), 0.15, 5.5, True, True)


BEDS = {
    "heavy_rail_ballasted_double": _built_in(),
    "cz_hr_double_60e2_b91s1": _czech(0.172, 0.072),
    "cz_hr_double_49e1_b91s2": _czech(0.149, 0.067),
}


def test_every_double_section_that_ships_is_judged_here():
    """A section that follows another track stands in `BEDS`, and names it on either side: without that its
    spacing would stay the declared one, and its other track on the left."""
    found = {name: load(name) for load, name in CASES if load(name).roles}
    assert set(found) == set(BEDS)
    for section in found.values():
        assert section.other_track is not None and section.other_track.side == "either"


# --- the outlines, worked out here -------------------------------------------------------------------------


def _turned(centre: float, roll: float, cant_mm: float, x: float, y: float) -> Point:
    """A point of the track plane: the low rail stays at the profile's height."""
    height = cant_mm / 2000.0
    return centre + x * math.cos(roll) - y * math.sin(roll), height + x * math.sin(roll) + y * math.cos(roll)


def _crown(bed: Bed, centre: float, roll: float, cant_mm: float, side: int) -> tuple[Point, Point]:
    """The crown's edge at `side`, and one metre further out on the bed's slope. A crown that `lies_level`
    leaves the track's plane at the sleeper's end where the plane falls outward, and its slope is 1:1.25
    against the level (T-320)."""
    edge = _turned(centre, roll, cant_mm, side * bed.crown, -bed.top)
    if not bed.lies_level:
        return edge, _turned(centre, roll, cant_mm, side * (bed.crown + 1.0), -bed.top - bed.side)
    if side * roll < 0.0:
        end = _turned(centre, roll, cant_mm, side * 1.3, -bed.top)
        edge = (end[0] + side * (bed.crown - 1.3), end[1])
    return edge, (edge[0] + side, edge[1] - bed.side)


def _toe(bed: Bed, centre: float, roll: float, cant_mm: float, side: int, fall: float) -> Point:
    """Where the slope from the crown's edge meets the formation, which falls by `fall` outward."""
    (ax, ay), (bx, by) = _crown(bed, centre, roll, cant_mm, side)
    slope = side * (by - ay) / (bx - ax)  # rise per metre outward
    u0 = side * (ax - centre)
    u = (-bed.axis - ay + slope * u0) / (slope + fall)
    return centre + side * u, -bed.axis - fall * u


def _ballast(bed: Bed, centres: dict[int, float], roll: float, cant_mm: float, mid: float) -> float:
    """The area between the surface of both beds and the formation, on a grid of 0.5 mm (every line is
    straight, so its error is far below a square centimetre). The surface is the highest of each bed's own
    line and, up to the common spacing, of the ballast between the two crowns, which fills up to the lower
    crown's edge."""
    reach = max(centres.values()) + 5.0
    x = np.arange(min(centres.values()) - 5.0, reach, 0.0005)
    middle = sum(centres.values()) / 2.0
    ground = -bed.axis - bed.fall * (np.abs(x - middle) - mid)  # outside the two axes
    inside = np.abs(x - middle) <= mid
    ground = np.where(inside, -bed.axis + bed.fall * (mid - np.abs(x - middle)), ground)
    surface = np.full(len(x), -np.inf)
    inner = []
    for outer, centre in centres.items():
        end = [_turned(centre, roll, cant_mm, side * 1.3, -bed.top) for side in (-1, 1)]
        crowns = [_crown(bed, centre, roll, cant_mm, side) for side in (-1, 1)]
        feet = [
            (edge[0] + 6.0 * (out[0] - edge[0]), edge[1] + 6.0 * (out[1] - edge[1])) for edge, out in crowns
        ]
        line = [feet[0], crowns[0][0], *end, crowns[1][0], feet[1]]
        surface = np.maximum(surface, np.interp(x, *zip(*line, strict=True), left=-np.inf, right=-np.inf))
        inner.append(crowns[0 if outer > 0 else 1][0])
    if mid and 2.0 * mid <= bed.common_to:
        a, b = sorted(inner)
        between = (x >= a[0]) & (x <= b[0])
        surface = np.where(between, np.maximum(surface, min(a[1], b[1])), surface)
    return float(np.sum(np.maximum(surface - ground, 0.0)) * 0.0005)


def _out(bed: Bed, centre: float, roll: float, cant_mm: float, outer: int) -> float:
    """How far the cant moves a toe outward: the formation's edge goes with it, never inward."""
    toe = _toe(bed, centre, roll, cant_mm, outer, bed.fall)
    return max(0.0, outer * (toe[0] - centre) - bed.toe) if cant_mm else 0.0


def _earth(bed: Bed, line: list[Point], ground: float) -> tuple[float, float]:
    """(cut, fill) between level ground and the datum `line`, from left to right, with each side's slope: the
    cut is dug from the stripped ground."""
    ends = []
    for (x, y), side in ((line[0], -1), (line[-1], 1)):
        path = [(x, y)]
        if ground >= y:
            width, depth, slope = bed.ditch
            run = depth / slope
            path += [
                (x + side * run, y - depth),
                (x + side * (run + width), y - depth),
                (x + side * (2.0 * run + width), y),
            ]
            path.append((path[-1][0] + side * (ground - y) * 1.5, ground))
        else:
            path.append((x + side * (y - ground) * 1.5, ground))
        ends.append(path)
    # the start points lie at the formation's edge, the datum beside them at the sub-grade's
    datum = [(x, y - bed.sub) for x, y in line]
    whole = [*reversed(ends[0]), *datum, *ends[1]]
    return _between(whole, ground - bed.strip, 1.0), _between(whole, ground, -1.0)


def _between(line: list[Point], level: float, sign: float) -> float:
    total = 0.0
    for (ax, ay), (bx, by) in zip(line[:-1], line[1:], strict=True):
        a, b = sign * (level - ay), sign * (level - by)
        if a >= 0.0 and b >= 0.0:
            total += (a + b) / 2.0 * (bx - ax)
        elif a > 0.0 or b > 0.0:
            total += max(a, b) ** 2 / abs(a - b) / 2.0 * (bx - ax)
    return total


@dataclass(frozen=True)
class Wanted:
    ballast: float
    sub_ballast: float
    cut: float
    fill: float


def wanted(bed: Bed, side: int, spacing: float, cant_mm: float, hand: int, ground: float) -> Wanted:
    """The areas of two tracks, the other one `spacing` to the `side`; of one track at a spacing of 0."""
    roll = -hand * math.asin(cant_mm / 1500.0)
    mid = spacing / 2.0
    centres = {-side: 0.0, side: side * spacing}
    edges = {}
    for outer, centre in centres.items():
        reach = bed.edge + _out(bed, centre, roll, cant_mm, outer)
        edges[outer] = (centre + outer * reach, -bed.axis - bed.fall * reach)
    ridge = (side * mid, -bed.axis + bed.fall * mid)
    inner = sorted([(0.0, -bed.axis), ridge, (side * spacing, -bed.axis)])
    line = [edges[-1], *inner, edges[1]]
    layer = [*line, *((x, y - bed.sub) for x, y in reversed(line))]
    cut, fill = _earth(bed, line, ground)
    # the trough takes its place in the layer, but for the corner its level top has above the formation
    trough = 0.4 * 0.25 - 0.4 * 0.4 * bed.fall / 2.0 if bed.trough else 0.0
    ballast = _ballast(bed, centres, roll, cant_mm, mid)
    return Wanted(ballast, area_of(layer) - trough if bed.sub else 0.0, cut, fill)


# --- every spacing, side, cant and height ------------------------------------------------------------------


def straight_line() -> AlignmentDesign:
    return AlignmentDesign(
        id="s",
        name="S",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=(PI(0.0, 0.0, None), PI(LENGTH, 0.0, None)),
        vpis=(VPI(0.0, LEVEL), VPI(LENGTH, LEVEL)),
    )


@cache
def tracks(side: int, spacing: float, cant_mm: float, hand: int):
    main = curve_design(cant_mm, float(hand)) if cant_mm else straight_line()
    alignment = evaluate_full(main).alignment
    return alignment, derive_parallel_full(main, SpacingRule(spacing), side).alignment


def laid(name: str, alignment, other, ground: float) -> CorridorDesign:
    region = SectionRegion(
        alignment.station_start, alignment.station_end, section_named(name), {"other_track": "o"}
    )
    return CorridorDesign(alignment, (region,), targets={"o": other}, heights=flat(LEVEL + ground))


def areas(name: str, section) -> dict[str, float]:
    return {
        area.code: float(polygon_areas([section], area.points, area.code)[0])
        for area in section_named(name).areas
    }


@pytest.mark.parametrize("name", BEDS)
@pytest.mark.parametrize("side", [1, -1], ids=["left", "right"])
@pytest.mark.parametrize("spacing", [4.0, 4.75, 5.2, 6.0, 10.0])
@pytest.mark.parametrize(("cant", "hand"), [(0.0, 1), (100.0, 1), (100.0, -1)])
@pytest.mark.parametrize("ground", [-3.0, 2.5], ids=["fill", "cut"])
def test_the_areas_are_those_of_the_outlines(name, side, spacing, cant, hand, ground):
    alignment, other = tracks(side, spacing, cant, hand)
    at = in_the_arc(alignment) if cant else LENGTH / 2.0
    section = section_at(laid(name, alignment, other, ground), at)
    want = wanted(BEDS[name], side, spacing, cant, hand, ground)
    held = areas(name, section)
    assert held["ballast"] + held["ballast_2"] == pytest.approx(want.ballast, rel=1e-5)
    assert held.get("sub_ballast", 0.0) == pytest.approx(want.sub_ballast, rel=5e-4)
    assert section.cut_area == pytest.approx(want.cut, rel=1e-5, abs=1e-6)
    assert section.fill_area == pytest.approx(want.fill, rel=1e-5, abs=1e-6)
    assert section.flags == 0


@pytest.mark.parametrize("name", [name for name, bed in BEDS.items() if bed.trough])
@pytest.mark.parametrize("side", [1, -1], ids=["left", "right"])
def test_the_cable_trough_lies_away_from_the_other_track(name, side):
    section = section_at(laid(name, *tracks(side, 4.0, 0.0, 1), -3.0), 800.0)
    trough = [x for x, code in zip(section.offset, section.code, strict=True) if code.startswith("trough")]
    assert len(trough) == 4 and all(side * x < -2.35 for x in trough)


@pytest.mark.parametrize("name", BEDS)
def test_the_beds_touch_up_to_the_common_spacing_and_part_beyond_it(name):
    """On the ridge the two beds meet in one line, or each ends at its own slope's foot with the path
    between."""
    for spacing in (4.0, 4.75, 5.2, 6.0, 10.0):
        section = section_at(laid(name, *tracks(1, spacing, 0.0, 1), -3.0), 800.0)
        ends = [section.point("ballast_in.L.5"), section.point("ballast_in_2.R.5")]
        gap = ends[1][0] - ends[0][0]
        links = [key for key in section.link_key if key.startswith("path_in")]
        if spacing <= BEDS[name].common_to:
            assert gap == pytest.approx(0.0, abs=1e-9) and links == []
        else:
            assert gap > 0.1 and len(links) == 2
            path = sum(
                abs(section.offset[a] - section.offset[b])
                for (a, b), key in zip(section.links, section.link_key, strict=True)
                if key in links
            )
            assert path == pytest.approx(gap, abs=1e-9)


# --- the other track over a part of the region -------------------------------------------------------------

PARTS = {"start": (0.0, 500.0), "middle": (400.0, 800.0), "end": (1100.0, LENGTH)}


def partial(name: str, side: int, part: str, ground: float, spacing: float = 4.0) -> CorridorDesign:
    main = straight_line()
    lo, hi = PARTS[part]
    other = derive_parallel_full(main, SpacingRule(spacing), side, extent=ParallelExtent(lo, hi)).alignment
    return laid(name, evaluate_full(main).alignment, other, ground)


@pytest.mark.parametrize("name", BEDS)
@pytest.mark.parametrize("side", [1, -1], ids=["left", "right"])
@pytest.mark.parametrize("part", PARTS)
@pytest.mark.parametrize("ground", [-3.0, 2.5], ids=["fill", "cut"])
@pytest.mark.parametrize("uniform", [True, False])
def test_the_volumes_are_double_where_both_are_and_single_where_one_is(name, side, part, ground, uniform):
    """Within 0.05 % of the outlines, in the quantities as in the build; one track's rails and sleepers are
    counted where one is laid."""
    design = partial(name, side, part, ground)
    lo, hi = PARTS[part]
    both, one = hi - lo, LENGTH - (hi - lo)
    bed = BEDS[name]
    double = wanted(bed, side, 4.0, 0.0, 1, ground)
    alone = wanted(bed, side, 0.0, 0.0, 1, ground)
    volumes = sweep(design, uniform=uniform).volumes
    assert volumes.cut_m3 == pytest.approx(double.cut * both + alone.cut * one, rel=5e-4, abs=1e-6)
    assert volumes.fill_m3 == pytest.approx(double.fill * both + alone.fill * one, rel=5e-4, abs=1e-6)
    held = values_of(view_of(("t", design, ()), ("o", replace(design, regions=()), ())), "t")
    ballast = held["layer.ballast.volume"] + held["layer.ballast_2.volume"]
    assert ballast == pytest.approx(double.ballast * both + alone.ballast * one, rel=5e-4)
    if bed.sub:
        want = double.sub_ballast * both + alone.sub_ballast * one
        assert held["layer.sub_ballast.volume"] == pytest.approx(want, rel=5e-4)
        assert held["section.cable_trough_length"] == pytest.approx(LENGTH)
    assert held["section.rail_length"] == pytest.approx(4.0 * both + 2.0 * one, rel=1e-6)
    assert held["section.sleepers"] == pytest.approx((2.0 * both + one) / 0.6, abs=1.0)


@pytest.mark.parametrize("ground", [-3.0, 2.5], ids=["fill", "cut"])
def test_where_the_other_track_is_missing_the_built_in_section_is_the_single_ones(ground):
    """The built-in single section on the same line gives the same areas."""
    section = section_at(partial("heavy_rail_ballasted_double", -1, "end", ground), 300.0)
    alignment = evaluate_full(straight_line()).alignment
    name = "heavy_rail_ballasted_single"
    region = SectionRegion(0.0, LENGTH, section_named(name), {})
    single = section_at(CorridorDesign(alignment, (region,), heights=flat(LEVEL + ground)), 300.0)
    assert section.cut_area == pytest.approx(single.cut_area, rel=1e-9, abs=1e-9)
    assert section.fill_area == pytest.approx(single.fill_area, rel=1e-9, abs=1e-9)
    both = areas("heavy_rail_ballasted_double", section)
    assert both["ballast"] + both["ballast_2"] == pytest.approx(areas(name, single)["ballast"], rel=1e-9)


@pytest.mark.parametrize("name", [name for name, bed in BEDS.items() if bed.trough])
@pytest.mark.parametrize("side", [1, -1], ids=["left", "right"])
def test_the_cable_trough_stays_on_its_side_where_the_other_track_is_missing(name, side):
    """Before, beside and after a passing loop, the trough lies away from the loop's track."""
    design = partial(name, side, "middle", -3.0)
    for station, flags in ((100.0, FLAG_TARGET_MISSING), (600.0, 0), (1500.0, FLAG_TARGET_MISSING)):
        section = section_at(design, station)
        codes = zip(section.offset, section.code, strict=True)
        trough = [x for x, code in codes if code.startswith("trough")]
        assert section.flags == flags
        assert len(trough) == 4 and all(side * x < -2.35 for x in trough)


@pytest.mark.parametrize("name", BEDS)
@pytest.mark.parametrize("side", [1, -1])
def test_a_canted_track_left_alone_keeps_its_outline(name, side):
    main = curve_design(100.0, 1.0)
    alignment = evaluate_full(main).alignment
    at = in_the_arc(alignment)
    other = derive_parallel_full(main, SpacingRule(4.0), side, extent=ParallelExtent(0.0, 700.0)).alignment
    section = section_at(laid(name, alignment, other, -3.0), at)
    want = wanted(BEDS[name], side, 0.0, 100.0, 1, -3.0)
    held = areas(name, section)
    assert section.fill_area == pytest.approx(want.fill, rel=1e-5)
    assert held["ballast"] + held["ballast_2"] == pytest.approx(want.ballast, rel=1e-5)
