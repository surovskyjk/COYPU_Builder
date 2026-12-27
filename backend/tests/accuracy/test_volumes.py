"""The audit's volumes and corridor surface (T-309, contract 1): sections swept along arcs and transitions
against exact solids, and the surface's chords against the arc.

The ground slopes across the track by the same amount at every station, so the solid is one section swept
along the axis, and its volume is known exactly: `A - κ·∫ y dA` per metre of the axis (Pappus and Guldin)."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest

from accuracy.check import within
from accuracy.reference import area_and_moment, exact, swept_volume
from coypu_design.earthworks import FormationTemplate, ground_profile, station_grid
from coypu_design.quantities.measures_track import layer_pairs, pairs_volume
from coypu_design.quantities.records import Pairs
from coypu_design.sections.evaluate import CorridorDesign, SectionRegion
from coypu_design.sections.sweep import CHORD_ERROR_M, sweep, swept_areas
from coypu_design.sections.volumes import binned_volumes
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from test_corridor_sweep import flat_section
from test_sections import builtin, load

RAIL_H = 200.0
FORMATION_H = 199.2  # `flat_section` lays the formation 0.8 m under the rail
HALF_M = 3.0
RISE = 0.2  # of the ground, towards the left of the track
RUN = 1.5  # of the side slopes, horizontal per vertical
STRIP_M = 0.2  # of the topsoil, which is not dug as cut a second time
TOE_M = HALF_M / (1.0 - RISE * RUN)  # where a side slope meets the ground
RADII = (20.0, 60.0, 150.0, 300.0, 1000.0, -20.0, -300.0)


def arc(radius: float, length: float) -> Alignment:
    return Alignment.flat(HorizontalAlignment((CircularArc(0.0, 0.0, 0.0, length, 1.0 / radius),)), RAIL_H)


def tilted(radius: float):
    """Ground that rises to the left by RISE all along an arc: a cone about the arc's centre."""

    def heights(e, n):
        to_left = math.copysign(1.0, radius) * (abs(radius) - np.hypot(np.asarray(e), np.asarray(n) - radius))
        return FORMATION_H + RISE * to_left, np.zeros(np.shape(e), dtype=np.int16)

    return heights


def swept_exactly(radius: float, length: float) -> tuple[float, float, float]:
    """(cut, fill, topsoil) of the solid. The polygons hold (offset, ground above the section): moving the
    points of each offset up or down together changes no area and no moment."""
    depth = RISE * HALF_M
    cut = [(HALF_M * STRIP_M / depth, 0.0), (HALF_M, depth - STRIP_M)]
    cut.append((TOE_M - (TOE_M - HALF_M) * STRIP_M / depth, 0.0))
    fill = [(0.0, 0.0), (-HALF_M, depth), (-TOE_M, 0.0)]
    strip = [(-TOE_M, 0.0), (TOE_M, 0.0), (TOE_M, STRIP_M), (-TOE_M, STRIP_M)]
    return tuple(swept_volume(points, 1.0 / radius, length) for points in (cut, fill, strip))


@pytest.mark.parametrize("radius", RADII)
def test_the_earthworks_of_a_curve_are_the_solids(radius):
    length = min(1.2 * abs(radius), 200.0)
    line = arc(radius, length)
    region = SectionRegion(0.0, line.station_end, load(flat_section("arc", f"{HALF_M} m")))
    corridor = sweep(CorridorDesign(line, (region,), heights=tilted(radius)), uniform=False)
    cut, fill, topsoil = swept_exactly(radius, length)
    volumes = corridor.volumes
    for name, found, solid in (("cut", volumes.cut_m3, cut), ("fill", volumes.fill_m3, fill)):
        within(f"{name} in a curve of R {radius:g} m", 100.0 * abs(found / solid - 1.0), 0.01, "%")
    assert volumes.topsoil_m3 == pytest.approx(topsoil, rel=1e-6)
    flags = np.zeros(len(corridor.sections), dtype=int)
    ends = [swept_areas(corridor.sections, name) for name in ("cut_area", "fill_area")]
    bins = binned_volumes(corridor.stations, corridor.regions, *ends, flags, 10.0)
    assert math.fsum(item.cut_m3 for item in bins) == pytest.approx(volumes.cut_m3, rel=1e-12)


def test_the_formation_templates_volumes_follow_the_curve_too():
    line = arc(60.0, 72.0)
    template = FormationTemplate(
        formation_width_m=2.0 * HALF_M, formation_depth_m=RAIL_H - FORMATION_H, cut_slope=RUN, fill_slope=RUN
    )
    profile = ground_profile(line, tilted(60.0), station_grid(0.0, 72.0, 1.0), template)
    side = [(0.0, 0.0), (HALF_M, RISE * HALF_M), (TOE_M, 0.0)]
    assert profile.cut_volume_m3 == pytest.approx(swept_volume(side, 1 / 60.0, 72.0), rel=1e-4)
    outer = [(-x, h) for x, h in side]
    assert profile.fill_volume_m3 == pytest.approx(swept_volume(outer, 1 / 60.0, 72.0), rel=1e-4)


@pytest.mark.parametrize("radius", (25.0, -190.0, 500.0))
def test_a_ballast_bed_beside_the_axis_of_a_curve_is_its_solid(radius):
    line = arc(radius, min(abs(radius), 150.0))
    section = builtin("heavy_rail_ballasted_single")
    region = SectionRegion(0.0, line.station_end, section)
    corridor = sweep(CorridorDesign(line, (region,), heights=tilted(radius)))
    beside = [replace(item, offset=item.offset + 4.0) for item in corridor.sections]  # a second track's bed
    ballast = next(area for area in section.areas if area.code.startswith("ballast"))
    found = pairs_volume(layer_pairs(beside, ballast.points, ballast.code))
    solid = swept_volume(_corners(beside[0], ballast.points), 1.0 / radius, line.station_end)
    within(f"ballast in a curve of R {radius:g} m", 100.0 * abs(found / solid - 1.0), 0.01, "%")


def _corners(section, points) -> list[tuple[float, float]]:
    used: dict[str, int] = {}
    out = []
    for code in points:
        places = [k for k, held in enumerate(section.code) if held == code]
        k = places[used.get(code, 0)]
        used[code] = used.get(code, 0) + 1
        out.append((float(section.offset[k]), float(section.height[k])))
    return out


def test_an_area_that_reaches_the_centre_of_its_curve_never_counts_below_zero():
    pairs = Pairs(np.array([0.0, 1.0]), np.zeros((2, 2)), np.array([True]))
    assert pairs_volume(pairs) == 0.0
    area, moment = area_and_moment(exact([(19.0, 0.0), (23.0, 0.0), (23.0, 1.0), (19.0, 1.0)]))
    assert area - moment / 20 < 0  # the plain rule would give earth back


@pytest.mark.parametrize("radius", (20.0, 60.0, 190.0, 300.0, 700.0))
def test_a_surface_between_two_sections_stays_beside_the_arc(radius):
    line = arc(radius, min(1.2 * radius, 200.0))
    region = SectionRegion(0.0, line.station_end, load(flat_section("arc", f"{HALF_M} m")))
    corridor = sweep(CorridorDesign(line, (region,), heights=tilted(radius)), uniform=False)
    chord = float(np.diff(corridor.stations).max())
    rise = radius - math.sqrt(radius**2 - (radius * math.sin(chord / radius / 2.0)) ** 2)
    within(f"the surface beside the arc of R {radius:g} m", 1e3 * rise, 6.5)
    assert rise <= CHORD_ERROR_M * 1.001 or chord <= 1.0
