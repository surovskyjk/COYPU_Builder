"""T-257 contract 3 and criteria 3 and 4: daylight rules per side, benches in cut, a ditch at a fill's toe,
and the built-in sections' daylight values as parameters.

The references are independent of the engine: each side's daylight is found by walking a closed-form list of
the rule's breaks and solving the ground line against each piece by hand, and the areas are the shoelace areas
of the polygons between the ground and the formation and daylight, or a dense trapezoid sum for the toe ditch.
The built-ins are compared with the files they replaced (`fixtures/sections_t179`, the T-179 texts with their
slopes and ditch values written as literals) bit for bit.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, evaluate_full
from coypu_design.sections.evaluate import CorridorDesign, SectionRegion, section_at
from coypu_design.sections.schema import SectionError, resolve
from coypu_design.sections.sweep import sweep
from coypu_kernel.modes import Mode
from coypu_params import DefinitionError
from test_sections import BUILT_IN, builtin, canted, load, straight, whole

LEGACY = Path(__file__).parent / "fixtures" / "sections_t179"
EDGE_X = 3.0
EDGE_H = 199.2  # the formation edge: 0.8 m below the 200 m rail, 3 m out
EXACT = 1e-9

SIDED = """\
schema: coypu/section/1
name: sided
mode: heavy_rail
parameters:
  bench_height: 6 m
components:
  - id: formation
    side: both
    plane: level
    points:
      - {dx: 0 m, dy: -0.8 m}
      - {code: formation_edge, dx: 3 m, dy: -0.8 m}
    links:
      - {from: 0, to: 1, code: formation}
daylight:
  from: formation_edge
  max_reach_m: 60
  sample_spacing_m: 0.5
  cut: {slope: "1:1"}
  fill:
    slope: "1:1.5"
    toe_ditch: {width: 0.5 m, depth: 0.5 m, slope_in: "1:1", slope_out: "1:1"}
  left:
    cut: {slope: "1:1.5", bench_every_m: 6, bench_width: 2 m}
  right:
    cut: {slope: "1:2", bench_every_m: bench_height, bench_width: 2 m}
"""


def heights_of(h0: float, cross: float = 0.0):
    """Ground `h0 + cross * n`: on the east-going straight, `n` is the offset, left positive."""

    def heights(e, n):
        n = np.asarray(n, dtype=np.float64)
        return h0 + cross * n, np.zeros(len(n), dtype=np.int32)

    return heights


def design_of(text: str, h0: float, cross: float = 0.0, length: float = 100.0) -> CorridorDesign:
    line = straight(length)
    return CorridorDesign(line, (whole(line, load(text)),), heights=heights_of(h0, cross))


def cut_breaks(slope: float, every: float, width: float, reach: float = 120.0) -> list[tuple[float, float]]:
    """The cut rule's breaks `(run, rise)` from the edge, by hand: a slope rising `every` at `slope`, then a
    level bench `width` wide, repeated."""
    breaks = [(0.0, 0.0)]
    r = h = 0.0
    while r < reach:
        r, h = r + every / slope, h + every
        breaks.append((r, h))
        r = r + width
        breaks.append((r, h))
    return breaks


def walk(breaks: list[tuple[float, float]], ground) -> tuple[float, float]:
    """The first point `(run, rise)` where the polyline through `breaks` meets `ground(run)` (a linear rise
    over the edge), solved on each piece in closed form."""
    for (r0, h0), (r1, h1) in zip(breaks[:-1], breaks[1:], strict=True):
        g0, g1 = ground(r0), ground(r1)
        d0, d1 = h0 - g0, h1 - g1
        if d0 <= 0.0 <= d1 and d1 != d0:
            t = -d0 / (d1 - d0)
            return r0 + t * (r1 - r0), h0 + t * (h1 - h0)
    raise AssertionError("no daylight")


def assert_points(obtained, expected, tol: float) -> None:
    a = np.asarray(obtained, dtype=np.float64).reshape(-1, 2)
    b = np.asarray(expected, dtype=np.float64).reshape(-1, 2)
    assert a.shape == b.shape
    assert np.max(np.abs(a - b), initial=0.0) <= tol


def shoelace(points: list[tuple[float, float]]) -> float:
    xs = np.array([p[0] for p in points])
    hs = np.array([p[1] for p in points])
    return 0.5 * abs(float(np.dot(xs, np.roll(hs, -1)) - np.dot(hs, np.roll(xs, -1))))


def side_points(section, mark: str) -> list[tuple[float, float]]:
    found = sorted(
        (int(key.rsplit(".", 1)[1]), (float(section.offset[k]), float(section.height[k])))
        for k, key in enumerate(section.key)
        if key.startswith(f"daylight.{mark}.")
    )
    return [point for _, point in found]


# --- criterion 3: per-side cut slopes with benches ----------------------------------------------------------


@pytest.mark.parametrize("cross", [0.0, 0.1, -0.08])
def test_each_side_cuts_at_its_own_slope_with_a_bench_every_6_m_of_height(cross):
    h0 = EDGE_H + 15.0
    section = section_at(design_of(SIDED, h0, cross), 50.0)
    assert section.daylight_kind == ("cut", "cut")
    expected = {}
    for mark, side, slope in (("L", 1.0, 1.0 / 1.5), ("R", -1.0, 0.5)):
        breaks = cut_breaks(slope, 6.0, 2.0)

        def ground(run, side=side):
            return h0 + cross * side * (EDGE_X + run) - EDGE_H

        run, rise = walk(breaks, ground)
        expected[mark] = (side * (EDGE_X + run), EDGE_H + rise)
        bends = [(side * (EDGE_X + r), EDGE_H + h) for r, h in breaks if 0.0 < r < run]
        assert_points(side_points(section, mark), [(side * EDGE_X, EDGE_H), *bends, expected[mark]], EXACT)
    left, right = expected["L"], expected["R"]
    assert section.daylight_offset[0] == pytest.approx(left[0], abs=EXACT)
    assert section.daylight_offset[1] == pytest.approx(right[0], abs=EXACT)
    for mark in ("L", "R"):
        points = side_points(section, mark)
        by_hand = [
            "berm" if abs(b[1] - a[1]) < EXACT else "slope"
            for a, b in zip(points[:-1], points[1:], strict=True)
        ]
        codes = [
            c
            for c, k in zip(section.link_code, section.link_key, strict=True)
            if k[:11] == f"daylight.{mark}."
        ]
        assert codes == by_hand and "berm" in codes
    # the cut area: the polygon between the ground line and the formation and both daylight paths
    datum = [*reversed(side_points(section, "R")), *side_points(section, "L")]
    polygon = [*datum, (left[0], h0 + cross * left[0]), (right[0], h0 + cross * right[0])]
    assert section.cut_area == pytest.approx(shoelace(polygon), rel=1e-12)
    assert section.fill_area == pytest.approx(0.0, abs=1e-12)


def test_on_flat_ground_the_benched_cut_daylights_by_the_closed_form_and_its_volume_is_area_by_length():
    h0 = EDGE_H + 15.0
    result = sweep(design_of(SIDED, h0, length=100.0), stations=np.arange(0.0, 100.0 + 1e-9, 10.0))
    section = result.sections[5]
    # left: 1:1.5, runs 9 and 2 m per 6 m step, the last 3 m in 4.5 m; right: 1:2, runs 12 and 2 m, then 6 m
    assert (section.daylight_offset[0], section.daylight_offset[1]) == pytest.approx((29.5, -37.0), abs=EXACT)
    # 6 m x 15 m over the formation, 192.75 m² left and 249 m² right, each piece's mean depth times its run
    area = (
        90.0
        + (12.0 * 9 + 9.0 * 2 + 6.0 * 9 + 3.0 * 2 + 1.5 * 4.5)
        + (12.0 * 12 + 9.0 * 2 + 6.0 * 12 + 3.0 * 2 + 1.5 * 6)
    )
    assert section.cut_area == pytest.approx(area, rel=1e-12)
    assert result.volumes.cut_m3 == pytest.approx(area * 100.0, rel=1e-12)


# --- criterion 3: a ditch at the fill's toe ----------------------------------------------------------------


def toe_ditch_by_hand(
    toe_run: float, toe_rise: float, cross: float, side: float
) -> tuple[float, float, float]:
    """The toe ditch's outer end (run from the toe), its height, and its area below a ground rising `cross`
    per metre outward on that side, by a dense trapezoid sum."""
    a, b = 0.5, 1.0  # 0.5 m down at 1:1, then 0.5 m of bottom
    h_toe = EDGE_H + toe_rise
    slope = cross * side

    def ditch(u):
        return np.where(u <= a, h_toe - u, np.where(u <= b, h_toe - 0.5, h_toe - 0.5 + (u - b)))

    end = (b + 0.5) / (
        1.0 - slope
    )  # the outer face rises at 1 from 0.5 m down to meet a ground rising at `slope`
    u = np.linspace(0.0, end, 400_001)
    area = float(np.trapezoid(h_toe + slope * u - ditch(u), u))
    return end, float(ditch(np.array([end]))[0]), area


@pytest.mark.parametrize("cross", [0.0, 0.1])
def test_a_fill_toe_ditch_runs_from_the_toe_to_the_ground_and_its_cut_is_counted(cross):
    h0 = EDGE_H - 4.0
    section = section_at(design_of(SIDED, h0, cross), 50.0)
    assert section.daylight_kind == ("fill", "fill")
    cut = 0.0
    fill_polygon = []
    for slot, (mark, side) in enumerate((("L", 1.0), ("R", -1.0))):

        def ground(run, side=side):
            return -(h0 + cross * side * (EDGE_X + run) - EDGE_H)

        run, drop = walk([(0.0, 0.0), (200.0, 200.0 / 1.5)], ground)
        toe = (side * (EDGE_X + run), EDGE_H - drop)
        end, end_h, area = toe_ditch_by_hand(run, -drop, cross, side)
        points = side_points(section, mark)
        assert_points(points[0], (side * EDGE_X, EDGE_H), EXACT)
        assert_points(points[1], toe, EXACT)
        assert_points(points[-1], (toe[0] + side * end, end_h), EXACT)
        assert len(points) == 5  # the edge, the toe, the ditch's two bottom corners and its outer end
        assert_points((section.daylight_offset[slot], section.daylight_height[slot]), points[-1], 0.0)
        cut += area
        fill_polygon.append(toe)
    left_toe, right_toe = fill_polygon
    fill = shoelace([(-EDGE_X, EDGE_H), (EDGE_X, EDGE_H), left_toe, right_toe])
    assert section.cut_area == pytest.approx(cut, rel=1e-6)
    assert section.fill_area == pytest.approx(fill, rel=1e-12)
    codes = [
        c for c, k in zip(section.link_code, section.link_key, strict=True) if k.startswith("daylight.L.")
    ]
    assert codes == ["slope", "ditch", "ditch", "ditch"]


def test_a_side_with_no_block_of_its_own_uses_the_shared_rule():
    text = SIDED.replace('  left:\n    cut: {slope: "1:1.5", bench_every_m: 6, bench_width: 2 m}\n', "")
    values = resolve(load(text)).daylight
    assert values.left is None and values.side(1).cut == values.cut
    assert values.side(-1).cut.slope == 0.5 and values.side(-1).fill == values.fill
    section = section_at(design_of(text, EDGE_H + 3.0), 50.0)
    assert section.daylight_offset[0] == pytest.approx(EDGE_X + 3.0, abs=EXACT)  # 1:1 up 3 m


def test_a_bench_needs_its_width_and_a_transition_needs_the_same_rule_shape():
    with pytest.raises(DefinitionError):
        load(SIDED.replace(", bench_width: 2 m}", "}", 1))
    line = straight(200.0)
    plain = load(SIDED.replace("name: sided", "name: plain").split("  left:\n")[0])
    sided = load(SIDED)
    regions = (SectionRegion(0.0, 100.0, plain), SectionRegion(100.0, 200.0, sided, transition_m=50.0))
    with pytest.raises(SectionError, match="built differently"):
        section_at(CorridorDesign(line, regions, heights=heights_of(EDGE_H)), 150.0)


# --- criterion 4: the built-ins, bit for bit ---------------------------------------------------------------


def rolling(e, n):
    e = np.asarray(e, dtype=np.float64)
    n = np.asarray(n, dtype=np.float64)
    return 200.0 + 9.0 * np.sin(e / 70.0) + 0.06 * n, np.zeros(len(e), dtype=np.int32)


def target_line():
    design = AlignmentDesign(
        "t2",
        "t2",
        Mode.HEAVY_RAIL,
        0.0,
        (PI(0.0, 4.0, None), PI(1000.0, 4.0, None)),
        (VPI(0.0, 200.0), VPI(1000.0, 200.0)),
    )
    return evaluate_full(design).alignment


@pytest.mark.parametrize("name", BUILT_IN)
@pytest.mark.parametrize("terrain", ["cut", "fill", "rolling"])
def test_the_built_ins_build_the_corridor_they_built_with_literal_slopes_bit_for_bit(name, terrain):
    before = load((LEGACY / f"{name}.yaml").read_bytes().decode("utf-8"), source=f"{name}.yaml")
    now = builtin(name)
    assert now.sha256 != before.sha256
    assert {"cut_slope", "fill_slope"} <= {parameter for parameter, _ in now.parameters}
    heights = {"cut": heights_of(212.0), "fill": heights_of(185.0), "rolling": rolling}[terrain]
    bedded = name.startswith("heavy_rail_ballasted")
    # T-303 laid their ballast on the formation, and T-317 widens it under cant: compared on a straight
    line = straight(1000.0) if bedded else canted()
    targets = {"t2": target_line()} if name == "heavy_rail_ballasted_double" else {}
    bindings = {"other_track": "t2"} if targets else {}
    stations = np.arange(line.station_start, line.station_end, 7.5)
    corridors = [
        sweep(
            CorridorDesign(line, (whole(line, item, bindings=bindings),), targets, heights), stations=stations
        )
        for item in (now, before)
    ]
    for a, b in zip(corridors[0].sections, corridors[1].sections, strict=True):
        if bedded:
            for code in ("formation_edge", "rail_head"):
                held = [
                    [(s.offset[k], s.height[k]) for k, c in enumerate(s.code) if c == code] for s in (a, b)
                ]
                if name == "heavy_rail_ballasted_double" and code == "formation_edge":
                    held[1] = [min(held[1]), max(held[1])]  # the edges between the beds are gone (T-317)
                    held[0] = sorted(held[0])
                assert held[0] == held[1]
        assert bedded or (a.key, a.link_key, a.link_code, a.daylight_kind) == (
            b.key,
            b.link_key,
            b.link_code,
            b.daylight_kind,
        )
        assert bedded or np.array_equal(a.links, b.links)
        assert bedded or (np.array_equal(a.offset, b.offset) and np.array_equal(a.height, b.height))
        assert np.array_equal(a.daylight_offset, b.daylight_offset, equal_nan=True)
        assert np.array_equal(a.daylight_height, b.daylight_height, equal_nan=True)
        assert (a.topsoil_area, a.flags) == (b.topsoil_area, b.flags)
        if name == "heavy_rail_ballasted_double":  # one ridge in place of two edges crossed over (T-317)
            more = (a.fill_area - a.cut_area) - (b.fill_area - b.cut_area)
            if terrain == "rolling":  # less where the ridge lies in the topsoil
                assert 0.0 < more <= 0.32 + 1e-9
            else:
                assert more == pytest.approx(0.32, abs=1e-9)
        else:
            assert (a.cut_area, a.fill_area) == (b.cut_area, b.fill_area)
    assert name == "heavy_rail_ballasted_double" or corridors[0].volumes == corridors[1].volumes
    assert any(math.isfinite(s.daylight_offset[0]) for s in corridors[0].sections)


def test_the_built_ins_berms_and_ditches_appear_in_the_cases_the_comparison_runs():
    line = canted()
    single = builtin("heavy_rail_ballasted_single")
    stations = np.arange(line.station_start, line.station_end, 50.0)
    codes = set()
    for heights in (heights_of(212.0), heights_of(185.0)):
        for section in sweep(
            CorridorDesign(line, (whole(line, single),), heights=heights), stations=stations
        ).sections:
            codes |= {
                c
                for c, k in zip(section.link_code, section.link_key, strict=True)
                if k.startswith("daylight.")
            }
    assert codes == {"ditch", "slope", "berm"}
