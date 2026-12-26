"""T-322 contracts 2 and 4: the fill from the stripped ground, and the zones of a fill.

The references are plane polygons cut with shapely: the earth between the section's surface and the ground, or
the ground lowered by its topsoil, cut by strips of the line the fill begins at. The engine integrates pieces
of the width and never builds a polygon. The strip along a cut's crest, and along the outer face of a toe
ditch, is no fill: only topsoil was taken there.
"""

from __future__ import annotations

import math

import numpy as np
import pytest
from shapely import box
from shapely.geometry import Polygon

from coypu_design.sections.evaluate import (
    CorridorDesign,
    SectionRegion,
    check_regions,
    earthwork_surface,
    section_at,
)
from coypu_design.sections.schema import SectionDefinitionError, SectionError, check_transition, resolve
from coypu_design.sections.sweep import fill_areas, fill_zone_areas, sweep
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from test_quantities_counted_once import pack_section
from test_section_fill_break import arc_middles, canted_both
from test_sections import load, straight, whole

STRIP_M = 0.3
DEEP = -1000.0
EDGE = "formation_edge"
TOL = 1e-9

BASE = """\
schema: coypu/section/1
name: zoned
mode: heavy_rail
parameters:
  frost: 0.7 m
components:
  - id: formation
    side: both
    plane: PLANE
    points:
      - {dx: 0 m, dy: -0.8 m}
      - {code: formation_edge, dx: 3 m, dy: -0.95 m}
    links:
      - {from: 0, to: 1, code: formation}
SUBdaylight:
  from: formation_edge
  max_reach_m: 80
  sample_spacing_m: 0.5
  topsoil_depth: 0.3 m
  cut:
    slope: "1:1.5"
    ditch: {width: 0.4 m, depth: 0.4 m, slope_in: "1:1.5", slope_out: "1:1.5"}
  fill:
    slope: "1:1.5"
EXTRA    zones:
      - {code: capping, depth: frost / 2, title: Capping layer, material: crushed rock}
      - {code: core, depth: 2 m, material: gravel}
      - {code: rest}
"""
SUBGRADE = """\
  - id: subgrade
    side: both
    plane: PLANE
    points:
      - {dx: 0 m, dy: -1.1 m}
      - {code: subgrade_edge, dx: 3 m, dy: -1.25 m}
    links:
      - {from: 0, to: 1, code: subgrade}
"""
TOE_DITCH = '    toe_ditch: {width: 0.5 m, depth: DEPTH, slope_in: "1:1", slope_out: "1:1"}\n'
SHAPES = {
    "one slope": "",
    "berms": "    berm_every_m: 1.5\n    berm_width: 1 m\n",
    "a broken slope": '    break_height: 1.5 m\n    lower_slope: "1:2"\n',
    "a toe ditch": TOE_DITCH.replace("DEPTH", "0.8 m"),
    "a ditch in the topsoil": TOE_DITCH.replace("DEPTH", "0.2 m"),
}


def text(shape: str = "one slope", plane: str = "level", subgrade: bool = False) -> str:
    found = BASE.replace("EXTRA", SHAPES[shape]).replace("SUB", SUBGRADE if subgrade else "")
    return found.replace("PLANE", plane)


def ground(level: float, cross: float, wave: float = 0.35):
    """Ground at `level` that rises to the north by `cross`, with waves along and across."""

    def heights(e, n):
        e, n = np.asarray(e, dtype=np.float64), np.asarray(n, dtype=np.float64)
        z = level + cross * n + wave * np.sin(n / 2.3 + e / 40.0)
        return z, np.zeros(len(n), dtype=np.int32)

    return heights


def under(x: np.ndarray, h: np.ndarray) -> Polygon:
    points = [(float(x[0]), DEEP), *zip(x.tolist(), h.tolist(), strict=True), (float(x[-1]), DEEP)]
    return Polygon(points).buffer(0)


def measured(shape) -> tuple[float, float]:
    """The area of a shape and its first moment about the axis."""
    return (0.0, 0.0) if shape.is_empty else (shape.area, shape.area * shape.centroid.x)


def by_polygons(section, strip: float) -> tuple[Polygon, list[Polygon]]:
    """The fill of a section from the ground lowered by `strip`, and its zones to 0.35 m, to 2 m and on."""
    sx, sh = earthwork_surface(section)
    gx, gh = section.ground_offset, section.ground_height
    known = np.isfinite(gh)
    gx, gh = gx[known], gh[known]
    x0, x1 = float(sx[0]), float(sx[-1])
    gh = np.append(gh, gh[-1])  # past the daylight the line only closes the polygon
    gx = np.append(gx, gx[-1] + 1.0)
    gx, gh = np.insert(gx, 0, gx[0] - 1.0), np.insert(gh, 0, gh[0])
    surface, bare = under(sx, sh), under(gx, gh - strip)
    fill = surface.difference(bare).intersection(box(x0, DEEP, x1, 1000.0))
    if strip > 0.0:
        cut = bare.difference(surface).intersection(box(x0, DEEP, x1, 1000.0))
        for side in (1, -1):
            fill = fill.difference(crest(section, cut, side, (x0, x1)))
    zones, above = [], None
    fx, fh = top_of_fill(section)
    for depth in (0.35, 2.0, None):
        reach = None if depth is None else under(fx, fh - depth)
        part = fill if above is None else fill.intersection(above)
        zones.append(part if reach is None else part.difference(reach))
        above = reach
    return fill, zones


def top_of_fill(section) -> tuple[np.ndarray, np.ndarray]:
    """The line the fill begins at, the bottom of the sub-ballast where there is one, else the formation,
    carried on 200 m to both sides at the slope it ends with."""
    line = "subgrade" if "subgrade" in section.link_code else "formation"
    held = {
        round(float(section.offset[j]), 9): float(section.height[j])
        for link, code in zip(section.links, section.link_code, strict=True)
        if code == line
        for j in link
    }
    x = np.array(sorted(held))
    h = np.array([held[item] for item in x])
    left, right = (h[1] - h[0]) / (x[1] - x[0]), (h[-1] - h[-2]) / (x[-1] - x[-2])
    return (
        np.array([x[0] - 200.0, *x, x[-1] + 200.0]),
        np.array([h[0] - 200.0 * left, *h, h[-1] + 200.0 * right]),
    )


def crest(section, cut, side: int, reach: tuple[float, float]):
    """The part of the width past the last place a cut face, or the outer face of a toe ditch, lies under the
    topsoil: from there on only topsoil was taken."""
    slot = 0 if side > 0 else 1
    end = reach[1] if side > 0 else reach[0]
    edges = sorted(float(x) for x, code in zip(section.offset, section.code, strict=True) if code == EDGE)
    edge = edges[-1] if side > 0 else edges[0]
    if section.daylight_kind[slot] == "cut":
        start = edge
    else:
        mark = "L" if side > 0 else "R"
        ditch = [
            float(section.offset[j])
            for link, code, key in zip(section.links, section.link_code, section.link_key, strict=True)
            if code == "ditch" and mark in str(key)
            for j in link
        ]
        if not ditch:
            return Polygon()
        start = min(ditch) if side > 0 else max(ditch)
    beyond = cut.intersection(box(min(start, end), DEEP, max(start, end), 1000.0))
    parts = [part.bounds for part in getattr(beyond, "geoms", [beyond]) if part.area > 1e-9]
    last = start
    if parts:
        last = max(part[2] for part in parts) if side > 0 else min(part[0] for part in parts)
    return box(min(last, end), DEEP, max(last, end), 1000.0)


CASES = [
    (level, cross, shape, subgrade)
    for level, cross in ((195.0, 0.1), (198.9, 0.12), (199.0, 0.0), (196.5, -0.15), (201.5, 0.05))
    for shape in SHAPES
    for subgrade in (False, True)
]


def check(section) -> None:
    for strip, held, column in (
        (0.0, (section.fill_area, section.moments[1]), 1),
        (STRIP_M, section.stripped_fill, 3),
    ):
        fill, zones = by_polygons(section, strip)
        assert held == pytest.approx(measured(fill), abs=1e-6)
        assert [zone.code for zone in section.fill_zones] == ["capping", "core", "rest"]
        for zone, reference in zip(section.fill_zones, zones, strict=True):
            assert (zone[column], zone[column + 1]) == pytest.approx(measured(reference), abs=1e-6), zone.code
        assert math.fsum(zone[column] for zone in section.fill_zones) == pytest.approx(held[0], abs=TOL)


@pytest.mark.parametrize(("level", "cross", "shape", "subgrade"), CASES)
def test_both_fills_and_the_zones_are_the_polygons(level, cross, shape, subgrade):
    line = straight(100.0)
    section = load(text(shape, "level", subgrade))
    design = CorridorDesign(line, (whole(line, section),), heights=ground(level, cross))
    for station in (10.0, 60.0):
        check(section_at(design, station))


@pytest.mark.parametrize("shape", ["one slope", "a toe ditch"])
@pytest.mark.parametrize("subgrade", [False, True])
def test_at_cant_the_depths_follow_the_tilted_top_of_the_fill(shape, subgrade):
    line = canted_both()
    design = CorridorDesign(
        line, (whole(line, load(text(shape, "track", subgrade))),), heights=ground(196.0, 0.0)
    )
    for station in arc_middles(line):
        section = section_at(design, station)
        fx, fh = top_of_fill(section)
        assert abs(fh[-1] - fh[0]) > 20.0  # the line leans by the cant, carried on to both sides
        check(section)


def test_the_cases_hold_cut_and_fill_and_a_section_with_both():
    line = straight(100.0)
    kinds = set()
    for level, cross in ((195.0, 0.1), (198.9, 0.12), (201.5, 0.05)):
        design = CorridorDesign(line, (whole(line, load(text())),), heights=ground(level, cross))
        kinds.add(tuple(section_at(design, 10.0).daylight_kind))
    assert ("fill", "fill") in kinds
    assert ("cut", "cut") in kinds
    assert ("cut", "fill") in kinds


def test_a_level_bank_by_hand():
    """A formation 6 m wide and 3 m above level ground, slopes 1:1.5, topsoil 0.3 m: the bank is
    6·3 + 1.5·3² m², and the strip under it adds 0.3 m over its foot of 15 m."""
    level = text().replace("dy: -0.95 m", "dy: -0.8 m")
    line = straight(100.0)
    design = CorridorDesign(line, (whole(line, load(level)),), heights=ground(196.2, 0.0, 0.0))
    section = section_at(design, 50.0)
    assert section.fill_area == pytest.approx(31.5, abs=TOL)
    assert section.stripped_fill[0] == pytest.approx(31.5 + 0.3 * 15.0, abs=TOL)
    to = {depth: 6.0 * depth + 1.5 * depth**2 for depth in (0.35, 2.0, 3.0)}
    assert [zone.area for zone in section.fill_zones] == pytest.approx(
        [to[0.35], to[2.0] - to[0.35], to[3.0] - to[2.0]], abs=TOL
    )
    assert [zone.stripped_area for zone in section.fill_zones] == pytest.approx(
        [to[0.35], to[2.0] - to[0.35], to[3.0] - to[2.0] + 4.5], abs=TOL
    )


def test_a_plain_fill_holds_what_it_held_and_has_no_zone():
    line = straight(200.0)
    plain = text()[: text().index("    zones:")]
    for shape in (text(), plain):
        assert "zones" in shape or shape is plain
    with_zones, without = (
        sweep(CorridorDesign(line, (whole(line, load(item)),), heights=ground(198.0, 0.1)), spacing_m=5.0)
        for item in (text(), plain)
    )
    assert without.volumes.zones == ()
    for a, b in zip(with_zones.sections, without.sections, strict=True):
        assert (a.cut_area, a.fill_area, a.topsoil_area) == (b.cut_area, b.fill_area, b.topsoil_area)
        assert a.moments == b.moments
        assert a.stripped_fill == b.stripped_fill


def test_without_topsoil_the_two_fills_are_the_same_to_the_bit():
    line = straight(100.0)
    section = load(text("berms").replace("topsoil_depth: 0.3 m", "topsoil_depth: 0 m"))
    corridor = sweep(CorridorDesign(line, (whole(line, section),), heights=ground(197.0, 0.1)))
    assert corridor.volumes.fill_stripped_m3 == corridor.volumes.fill_m3
    assert all(item.stripped_fill == (item.fill_area, item.moments[1]) for item in corridor.sections)


@pytest.mark.parametrize("radius", [60.0, -300.0])
def test_the_volumes_along_a_curve_follow_the_centroid_and_the_zones_sum(radius):
    length = 60.0
    arc = CircularArc(0.0, 0.0, 0.0, length, 1.0 / radius)
    line = Alignment.flat(HorizontalAlignment((arc,)), 200.0)

    def tilted(e, n):
        side = math.copysign(1.0, radius) * (abs(radius) - np.hypot(np.asarray(e), np.asarray(n) - radius))
        return 197.0 + 0.1 * side, np.zeros(np.shape(e), dtype=np.int16)

    corridor = sweep(CorridorDesign(line, (whole(line, load(text())),), heights=tilted))
    volumes = corridor.volumes
    first = corridor.sections[len(corridor.sections) // 2]
    for strip, total, zones in (
        (0.0, volumes.fill_m3, [zone.fill_m3 for zone in volumes.zones]),
        (STRIP_M, volumes.fill_stripped_m3, [zone.fill_stripped_m3 for zone in volumes.zones]),
    ):
        fill, parts = by_polygons(first, strip)
        for found, shape in ((total, fill), *zip(zones, parts, strict=True)):
            area, moment = measured(shape)
            assert found == pytest.approx((area - moment / radius) * length, rel=2e-4)
        assert math.fsum(zones) == pytest.approx(total, abs=TOL)
    assert volumes.regions[0].zones == volumes.zones


def test_zones_past_the_centre_of_a_tight_curve_still_sum_to_the_fill():
    line = straight(20.0)
    section = section_at(CorridorDesign(line, (whole(line, load(text())),), heights=ground(195.0, 0.1)), 5.0)
    from dataclasses import replace

    bent = [replace(section, bends=(0.2, -0.2)), replace(section, station=6.0, bends=(0.2, -0.2))]
    for name in ("original_ground", "stripped_ground"):
        zones = fill_zone_areas(bent, name)
        assert all((areas >= 0.0).all() for areas in zones.values())
        assert np.allclose(sum(zones.values()), fill_areas(bent, name), rtol=0.0, atol=TOL)


def test_a_depth_is_an_expression_an_override_moves():
    line = straight(20.0)
    region = whole(line, load(text()), parameter_overrides={"frost": "2 m"})
    section = section_at(CorridorDesign(line, (region,), heights=ground(195.0, 0.0, 0.0)), 5.0)
    assert section.fill_zones[0].area == pytest.approx(6.0 + 1.5 * 1.0**2, abs=0.25)
    with pytest.raises(SectionError, match="'core' is not deeper"):
        resolve(load(text()), {"frost": "4 m"})


@pytest.mark.parametrize(
    ("old", "new", "key"),
    [
        ("{code: rest}", "{code: core}", "section.fill_zone_twice"),
        ("{code: rest}", "{code: rest, depth: 3 m}", "section.fill_zone_depth"),
        ("{code: core, depth: 2 m, material: gravel}", "{code: core}", "section.fill_zone_depth"),
        ("depth: 2 m", "depth: 0.3 m", "section.fill_zone_order"),
    ],
)
def test_zones_out_of_order_are_refused(old, new, key):
    with pytest.raises(SectionDefinitionError) as caught:
        load(text().replace(old, new))
    assert caught.value.key == key


def test_a_side_rule_has_no_zones_of_its_own():
    own = text() + '  left:\n    fill: {slope: "1:2", zones: [{code: rest}]}\n'
    with pytest.raises(SectionDefinitionError) as caught:
        load(own)
    assert caught.value.key == "section.fill_zones_side"


def test_a_transition_moves_the_depths_and_needs_the_same_zones():
    line = straight(100.0)
    here = load(text())
    other = load(text().replace("code: core", "code: middle"))
    with pytest.raises(SectionError, match="cannot blend"):
        check_transition(here, other)
    regions = (
        SectionRegion(0.0, 40.0, here),
        SectionRegion(40.0, 100.0, here, parameter_overrides={"frost": "2 m"}, transition_m=20.0),
    )
    design = CorridorDesign(line, regions, heights=ground(190.0, 0.0, 0.0))
    areas = [section_at(design, station).fill_zones[0].area for station in (30.0, 50.0, 80.0)]
    to = [6.0 * depth + 1.5 * depth**2 for depth in (0.35, (0.35 + 1.0) / 2.0, 1.0)]
    assert areas == pytest.approx(to, abs=0.25)
    assert areas[0] < areas[1] < areas[2]


def test_a_depth_follows_a_table_along_the_track_and_is_refused_where_it_passes_the_next():
    """T-320 with T-322: `frost` runs from 0.7 m to 2 m, so the capping layer from 0.35 m to 1 m."""
    line = straight(100.0)
    table = {"frost": ((0.0, "0.7 m"), (100.0, "2 m"))}
    heights = ground(190.0, 0.0, 0.0)
    varying = CorridorDesign(line, (whole(line, load(text()), parameter_profiles=table),), heights=heights)
    for station, frost in ((0.0, 0.7), (50.0, 1.35), (100.0, 2.0)):
        fixed = whole(line, load(text()), parameter_overrides={"frost": f"{frost} m"})
        held = section_at(CorridorDesign(line, (fixed,), heights=heights), station)
        found = section_at(varying, station)
        assert found.fill_zones[0].area == pytest.approx(held.fill_zones[0].area, abs=TOL)
        assert found.fill_zones[1].area == pytest.approx(held.fill_zones[1].area, abs=TOL)
    swept = sweep(varying).sections
    areas = [item.fill_zones[0].area for item in swept]
    assert areas == sorted(areas)
    for item in swept:
        assert sum(zone.area for zone in item.fill_zones) == pytest.approx(item.fill_area, abs=TOL)
    deep = {"frost": ((0.0, "0.7 m"), (100.0, "5 m"))}  # past the 2 m of the next zone
    with pytest.raises(SectionError, match="'core' is not deeper"):
        check_regions(CorridorDesign(line, (whole(line, load(text()), parameter_profiles=deep),)))


def test_the_depths_count_from_the_bottom_of_the_sub_ballast():
    """Under a bed of 0.3 m the fill, and so its first zone, begins 0.3 m lower: the layer is as thick as
    ever, wider by the slope it has come down, and holds the slope beside the bed."""
    line = straight(20.0)
    layers = []
    for subgrade in (False, True):
        design = CorridorDesign(
            line, (whole(line, load(text(subgrade=subgrade))),), heights=ground(195.0, 0.0, 0.0)
        )
        layers.append(section_at(design, 5.0).fill_zones[0].area)
    assert layers[0] == pytest.approx(6.0 * 0.35 + 1.5 * 0.35**2, abs=0.05)
    slope = 2.0 * 0.3 * 1.5
    assert layers[1] - layers[0] == pytest.approx(slope * 0.35 + slope * 0.3 / 2.0, abs=0.05)


def test_a_capping_layer_of_a_pack_section_is_as_thick_as_it_says():
    """Half a metre under the sub-ballast of a bank about 6.9 m wide there. Counted from the formation it
    was 1.62 m², the sub-ballast's own depth taken off it."""
    parsed = pack_section("cz_hr_single_60e2_b91s1")
    zones = "    zones:\n      - {code: capping, depth: 0.5 m}\n      - {code: core}\n"
    line = "    lower_slope: fill_lower_slope\n"
    assert parsed.text.count(line) == 1
    section = load(parsed.text.replace(line, line + zones))
    track = straight(20.0)
    design = CorridorDesign(track, (whole(track, section),), heights=ground(195.0, 0.0, 0.0))
    assert section_at(design, 5.0).fill_zones[0].area == pytest.approx(4.07, abs=0.01)
