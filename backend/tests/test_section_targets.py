"""T-260: a region's daylight to a chosen surface, a point's offset and level targets, the parameters that
drive a link, and another corridor's finished surface.

The references are closed forms: the polylines and profiles are straight, so the target offset and level at
a station are linear in the station, and the fill on flat ground is `2 * w * h + 1.5 * h**2`.
"""

from __future__ import annotations

import math
from importlib import resources

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    CurveCant,
    TransitionSpec,
    evaluate_full,
)
from coypu_design.earthworks import FLAG_NO_GROUND
from coypu_design.sections.drivers import link_parameters
from coypu_design.sections.evaluate import (
    FLAG_POINT_TARGET_MISSING,
    STACK,
    CorridorDesign,
    SectionRegion,
    frames_at,
    section_at,
)
from coypu_design.sections.schema import SCHEMA_FILE, SectionLoader
from coypu_design.sections.sweep import sweep
from coypu_design.sections.targets import AlignmentLine, PolylineLine, corridor_heights
from coypu_kernel.lrs import frames
from coypu_kernel.modes import Mode
from coypu_kernel.terrain_surface import TerrainStack
from coypu_params import DefinitionError
from test_sections import BUILT_IN, builtin

LOADER = SectionLoader(
    resources.files("coypu_design.sections").joinpath(SCHEMA_FILE).read_text(encoding="utf-8")
)
ELEVATION = 200.0
EXACT_M = 1e-9


def load(text: str):
    return LOADER.load(text, source="test.yaml")


def straight(length: float = 1000.0, elevation: float = ELEVATION, north: float = 0.0, rise: float = 0.0):
    design = AlignmentDesign(
        id="straight",
        name="Straight",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=(PI(0.0, north, None), PI(length, north, None)),
        vpis=(VPI(0.0, elevation), VPI(length, elevation + rise)),
    )
    return evaluate_full(design).alignment


def canted():
    design = AlignmentDesign(
        id="canted",
        name="Canted",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=(
            PI(0.0, 0.0, None),
            PI(1000.0, 0.0, 500.0, TransitionSpec("clothoid", 100.0), TransitionSpec("clothoid", 100.0)),
            PI(1600.0, 700.0, None),
        ),
        vpis=(VPI(0.0, ELEVATION), VPI(1500.0, ELEVATION)),
        cant=(CurveCant(1, 150.0),),
    )
    return evaluate_full(design).alignment


def whole(alignment, section, **kw) -> SectionRegion:
    return SectionRegion(alignment.station_start, alignment.station_end, section, **kw)


# --- contract 1: the daylight surface -----------------------------------------------------------------------

DAYLIGHT = """\
schema: coypu/section/1
name: daylit
mode: heavy_rail
parameters:
  half_width: 3 m
  fill_slope: "1:1.5"
components:
  - id: formation
    side: both
    plane: level
    points:
      - {dx: 0 m, dy: -0.8 m}
      - {code: formation_edge, dx: half_width, dy: -0.8 m}
    links:
      - {from: 0, to: 1, code: formation}
      - {from: 0, to: 1, code: top}
daylight:
  from: formation_edge
  max_reach_m: 60
  sample_spacing_m: 0.5
  cut: {slope: "1:1.5"}
  fill: {slope: fill_slope}
"""


class Plane:
    """A synthetic terrain surface: a level plane at `height` where `lo <= E < hi`, no data elsewhere."""

    def __init__(
        self,
        height: float,
        lo: float = -math.inf,
        hi: float = math.inf,
        step_at: float = math.inf,
        step_to: float = math.nan,
    ) -> None:
        self.height, self.lo, self.hi, self.step_at, self.step_to = height, lo, hi, step_at, step_to

    def heights(self, e, n) -> np.ndarray:
        e = np.asarray(e, dtype=np.float64)
        h = np.where(e >= self.step_at, self.step_to, self.height)
        return np.where((e >= self.lo) & (e < self.hi), h, np.nan)

    def bounds(self):
        return (self.lo, -1e6, self.hi, 1e6)


def two_sources() -> TerrainStack:
    """Source `a` (first in precedence) covers E < 500 at 190 m, but 185 m from E = 250; source `b` is 190 m
    everywhere. So `a` and `b` agree on E < 250 and differ on 250 <= E < 500; beyond, the stack is `b`."""
    return TerrainStack((Plane(190.0, hi=500.0, step_at=250.0, step_to=185.0), Plane(190.0)), ("a", "b"))


def _bare(stack: TerrainStack):
    return lambda e, n: stack.heights_and_source(e, n, bare_ground=True)


def test_a_region_daylighting_to_one_source_differs_where_the_sources_differ_and_matches_where_they_agree():
    """Acceptance criterion 1."""
    alignment = straight()
    section = load(DAYLIGHT)
    stack = two_sources()
    only_b = stack.only("b")
    assert only_b is not None and only_b.source_ids == ("b",)
    on_stack = CorridorDesign(alignment, (whole(alignment, section),), heights=_bare(stack))
    on_b = CorridorDesign(
        alignment,
        (whole(alignment, section, daylight_surface="b"),),
        heights=_bare(stack),
        surfaces={"b": _bare(only_b)},
    )
    fill = 2 * 3.0 * 9.2 + 1.5 * 9.2**2  # 190 m ground under a formation at 199.2 m
    for s in (10.0, 120.0, 240.0, 600.0, 900.0):  # a and b agree, or the stack is b
        a, b = section_at(on_stack, s), section_at(on_b, s)
        assert np.array_equal(a.offset, b.offset) and np.array_equal(a.height, b.height, equal_nan=True)
        assert a.fill_area == b.fill_area
        assert b.fill_area == pytest.approx(fill, rel=1e-6)
    for s in (260.0, 400.0, 490.0):  # a is 5 m lower than b: the stack daylights to a, the region to b
        a, b = section_at(on_stack, s), section_at(on_b, s)
        assert a.fill_area == pytest.approx(2 * 3.0 * 14.2 + 1.5 * 14.2**2, rel=1e-6)
        assert b.fill_area == pytest.approx(fill, rel=1e-6)
        assert not np.isclose(a.daylight_offset[0], b.daylight_offset[0])


def test_a_region_daylighting_to_a_surface_with_no_data_finds_no_ground():
    alignment = straight()
    section = load(DAYLIGHT)
    stack = two_sources()
    design = CorridorDesign(
        alignment, (whole(alignment, section, daylight_surface="gone"),), heights=_bare(stack), surfaces={}
    )
    found = section_at(design, 100.0)
    assert found.flags & FLAG_NO_GROUND
    assert found.fill_area == 0.0 and found.cut_area == 0.0


def test_the_stack_is_the_default():
    alignment = straight()
    assert whole(alignment, load(DAYLIGHT)).daylight_surface == STACK


# --- contract 2: a point's offset and level targets ---------------------------------------------------------

SHOULDER = """\
schema: coypu/section/1
name: shoulder
mode: road_service
parameters:
  width: 3 m
  narrowest: 4 m
  widest: 12 m
components:
  - id: deck
    side: {side}
    plane: {plane}
    points:
      - code: shoulder
        dx: width
        dy: 0 m
        target_offset: {{to: edge, side: {target_side}, min: narrowest, max: widest}}
    links:
      - {{from: attach, to: 0, code: top}}
  - id: verge
    side: {side}
    attach: shoulder
    plane: level
    points:
      - {{dx: 0.5 m, dy: -0.2 m}}
    links:
      - {{from: attach, to: 0, code: top}}
"""


def shoulder(side: str = "left", plane: str = "level", target_side: str | None = None):
    return load(SHOULDER.format(side=side, plane=plane, target_side=target_side or side))


def edge_line(north0: float, north1: float, length: float = 1000.0, z: float = math.nan) -> PolylineLine:
    return PolylineLine((np.array([[0.0, north0, z], [length, north1, z]]),))


def _clamp(value: float) -> float:
    return min(12.0, max(4.0, value))


def test_a_shoulder_follows_a_polyline_at_a_varying_offset_clamped_by_its_min_and_max():
    """Acceptance criterion 2, the offset: the polyline runs from N = 2 to N = 16, so its offset at station s
    is `2 + 0.014 s`; the shoulder's dx is that clamped to [4, 12], and the verge hangs from the shoulder."""
    alignment = straight()
    design = CorridorDesign(
        alignment,
        (whole(alignment, shoulder(), bindings={"edge": "line-1"}),),
        lines={"line-1": edge_line(2.0, 16.0)},
    )
    for s in (0.0, 100.0, 300.0, 500.0, 714.0, 900.0, 1000.0):
        found = section_at(design, s)
        offset, height = found.point("deck.L.0")
        assert offset == pytest.approx(_clamp(2.0 + 0.014 * s), abs=EXACT_M)
        assert height == pytest.approx(ELEVATION, abs=EXACT_M)
        verge = found.point("verge.L.0")
        assert verge[0] == pytest.approx(offset + 0.5, abs=EXACT_M)
        assert not found.flags & FLAG_POINT_TARGET_MISSING


def test_a_right_side_target_is_found_on_the_right_and_a_both_component_moves_only_that_side():
    alignment = straight()
    section = shoulder(side="both", target_side="right")
    design = CorridorDesign(
        alignment,
        (whole(alignment, section),),
        lines={"edge": edge_line(-6.0, -10.0), "other": edge_line(7.0, 7.0)},
    )
    found = section_at(design, 500.0)
    assert found.point("deck.R.0")[0] == pytest.approx(-8.0, abs=EXACT_M)
    assert found.point("deck.L.0")[0] == pytest.approx(3.0, abs=EXACT_M)  # the left instance keeps its dx


def test_the_crossing_nearest_the_axis_on_the_side_is_taken():
    lines = PolylineLine(
        (
            np.array([[0.0, 9.0, 0.0], [1000.0, 9.0, 0.0]]),
            np.array([[0.0, 6.0, 0.0], [1000.0, 6.0, 0.0]]),
            np.array([[0.0, -5.0, 0.0], [1000.0, -5.0, 0.0]]),
        )
    )
    offset, _level = lines.crossing(np.array([[100.0, 0.0]]), np.array([[0.0, 1.0]]), 1)
    assert offset[0] == pytest.approx(6.0, abs=EXACT_M)
    offset, _level = lines.crossing(np.array([[100.0, 0.0]]), np.array([[0.0, 1.0]]), -1)
    assert offset[0] == pytest.approx(-5.0, abs=EXACT_M)


def test_where_the_line_is_missing_the_point_keeps_its_value_and_the_section_is_flagged():
    alignment = straight()
    design = CorridorDesign(
        alignment, (whole(alignment, shoulder()),), lines={"edge": edge_line(8.0, 8.0, length=500.0)}
    )
    inside, outside = section_at(design, 250.0), section_at(design, 750.0)
    assert inside.point("deck.L.0")[0] == pytest.approx(8.0, abs=EXACT_M)
    assert not inside.flags & FLAG_POINT_TARGET_MISSING
    assert outside.point("deck.L.0")[0] == pytest.approx(3.0, abs=EXACT_M)
    assert outside.flags & FLAG_POINT_TARGET_MISSING
    unbound = CorridorDesign(alignment, (whole(alignment, shoulder()),))
    assert section_at(unbound, 250.0).flags & FLAG_POINT_TARGET_MISSING


def test_a_track_plane_point_lands_on_the_line_and_stays_on_the_rolled_plane():
    alignment = canted()
    section = shoulder(plane="track")
    s = 1000.0  # on the arc: full cant
    fr = frames(alignment, np.array([s]))
    roll = float(fr.roll[0])
    assert abs(roll) > 0.05
    across = np.array([-math.sin(fr.heading[0]), math.cos(fr.heading[0])])
    centre = fr.origin[0, :2]
    tangent = np.array([math.cos(fr.heading[0]), math.sin(fr.heading[0])])
    target = centre + 7.5 * across
    line = PolylineLine((np.array([[*(target - 50.0 * tangent), 0.0], [*(target + 50.0 * tangent), 0.0]]),))
    design = CorridorDesign(alignment, (whole(alignment, section),), lines={"edge": line})
    found = section_at(design, s)
    offset, height = found.point("deck.L.0")
    assert offset == pytest.approx(7.5, abs=1e-6)
    centre_h = float(fr.origin[0, 2])
    local_dy = -math.sin(roll) * offset + math.cos(roll) * (height - centre_h)
    assert local_dy == pytest.approx(0.0, abs=1e-9)


LEVEL = """\
schema: coypu/section/1
name: platform
mode: light_rail_tram
components:
  - id: platform
    side: left
    plane: level
    points:
      - {dx: 2 m, dy: 0.3 m}
      - {code: platform_edge, dx: 4 m, dy: 0.3 m, target_level: {to: platform_profile}}
    links:
      - {from: 0, to: 1, code: top}
"""


def test_a_platform_edge_with_a_level_target_follows_that_profile():
    """Acceptance criterion 2, the level: the target alignment runs 6 m to the left with a profile rising from
    201 m to 211 m, so the edge's height at station s is `201 + 0.01 s`; its offset is its own."""
    alignment = straight()
    profile = straight(north=6.0, elevation=201.0, rise=10.0)
    design = CorridorDesign(
        alignment,
        (whole(alignment, load(LEVEL), bindings={"platform_profile": "p1"}),),
        lines={"p1": AlignmentLine(profile)},
    )
    for s in (0.0, 250.0, 600.0, 1000.0):
        found = section_at(design, s)
        assert found.point("platform.L.1") == pytest.approx((4.0, 201.0 + 0.01 * s), abs=EXACT_M)
        assert found.point("platform.L.0") == pytest.approx((2.0, ELEVATION + 0.3), abs=EXACT_M)


def test_a_level_target_on_a_line_without_levels_is_missing():
    alignment = straight()
    design = CorridorDesign(
        alignment, (whole(alignment, load(LEVEL)),), lines={"platform_profile": edge_line(6.0, 6.0)}
    )
    found = section_at(design, 500.0)
    assert found.point("platform.L.1") == pytest.approx((4.0, ELEVATION + 0.3), abs=EXACT_M)
    assert found.flags & FLAG_POINT_TARGET_MISSING
    three_d = CorridorDesign(
        alignment, (whole(alignment, load(LEVEL)),), lines={"platform_profile": edge_line(6.0, 6.0, z=203.5)}
    )
    assert section_at(three_d, 500.0).point("platform.L.1")[1] == pytest.approx(203.5, abs=EXACT_M)


def test_a_section_without_targets_keeps_its_fingerprint_and_lines_join_it():
    alignment = straight()
    plain = CorridorDesign(alignment, (whole(alignment, load(DAYLIGHT)),))
    stations = np.array([0.0, 10.0, 20.0])
    assert frames_at(plain, stations).shape == (3, 8)
    aimed = CorridorDesign(alignment, (whole(alignment, shoulder()),), lines={"edge": edge_line(5.0, 5.0)})
    assert frames_at(aimed, stations).shape == (3, 10)


@pytest.mark.parametrize(
    ("text", "key"),
    [
        (SHOULDER.format(side="left", plane="level", target_side="right"), "section.target_side"),
        (
            SHOULDER.format(side="left", plane="level", target_side="left").replace(
                "min: narrowest", "min: 20 m"
            ),
            "section.target_bounds",
        ),
    ],
)
def test_a_target_on_a_side_the_component_lacks_or_bounds_in_the_wrong_order_are_refused(text, key):
    with pytest.raises(DefinitionError) as caught:
        load(text)
    assert caught.value.key == key


# --- contract 4: the parameters that drive a link -----------------------------------------------------------

DRIVEN = """\
schema: coypu/section/1
name: driven
mode: heavy_rail
parameters:
  half: 3 m
  shoulder: half + 0.5 m
  cut_slope: "1:2"
  fill_slope: "1:1.5"
  berm: 2 m
components:
  - id: formation
    side: both
    plane: level
    points:
      - {dx: 0 m, dy: -0.8 m}
      - {code: formation_edge, dx: shoulder, dy: -0.8 m}
    links:
      - {from: 0, to: 1, code: formation}
  - id: cess
    side: both
    attach: formation_edge
    plane: level
    points:
      - {dx: 0.5 m, dy: 0 m}
    links:
      - {from: attach, to: 0, code: top}
daylight:
  from: formation_edge
  max_reach_m: 60
  cut: {slope: cut_slope}
  fill: {slope: fill_slope, berm_every_m: 6, berm_width: berm}
"""


def test_a_link_is_driven_by_its_points_and_the_points_it_hangs_from_and_a_slope_by_its_rule():
    section = load(DRIVEN)
    assert link_parameters(section, "formation.L.0", "formation") == ("half", "shoulder")
    assert link_parameters(section, "cess.R.0", "top") == ("half", "shoulder")
    assert link_parameters(section, "daylight.L.fill.0", "slope") == ("fill_slope",)
    assert link_parameters(section, "daylight.R.cut.0", "slope") == ("cut_slope",)
    assert link_parameters(section, "daylight.L.fill.1", "berm") == ("fill_slope", "berm")
    assert link_parameters(section, "daylight.L.wall.0", "wall") == ()
    assert link_parameters(section, "nothing.L.0", "top") == ()


DRIVEN_SIDES = """\
schema: coypu/section/1
name: driven_sides
mode: heavy_rail
parameters:
  cut_slope: "1:2"
  fill_slope: "1:1.5"
  left_cut_slope: "1:1"
  bench: 2 m
  bench_fall: "1:20"
  toe_width: 0.5 m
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
  cut: {slope: cut_slope}
  fill:
    slope: fill_slope
    toe_ditch: {width: toe_width, depth: 0.5 m, slope_in: "1:1", slope_out: "1:1"}
  left:
    cut: {slope: left_cut_slope, bench_every_m: 6, bench_width: bench, bench_slope: bench_fall}
"""


def test_a_daylight_link_is_driven_by_its_sides_own_rule_and_by_the_shared_rule_where_the_side_has_none():
    """T-257's per-side rules (seam of T-260's drivers): the left cut is the left block's, the right cut and
    both fills the shared ones."""
    section = load(DRIVEN_SIDES)
    assert link_parameters(section, "daylight.L.cut.0", "slope") == ("left_cut_slope",)
    assert link_parameters(section, "daylight.R.cut.0", "slope") == ("cut_slope",)
    assert link_parameters(section, "daylight.L.fill.0", "slope") == ("fill_slope",)
    assert link_parameters(section, "daylight.L.cut.1", "berm") == ("left_cut_slope", "bench", "bench_fall")
    assert link_parameters(section, "daylight.R.cut.1", "berm") == ("cut_slope",)
    assert link_parameters(section, "daylight.R.fill.1", "ditch") == ("toe_width",)
    assert link_parameters(section, "daylight.R.cut.1", "ditch") == ()


@pytest.mark.parametrize("name", BUILT_IN)
def test_a_built_in_sections_slopes_are_driven_by_its_cut_slope_and_fill_slope(name):
    """T-257's built-ins give their slopes as parameters, so the Inspector offers them for a picked slope."""
    section = builtin(name)
    for mark in ("L", "R"):
        assert link_parameters(section, f"daylight.{mark}.cut.1", "slope") == ("cut_slope",)
        assert link_parameters(section, f"daylight.{mark}.fill.0", "slope") == ("fill_slope",)
    if section.daylight.cut.ditch is not None:
        ditch = ("ditch_width", "ditch_depth", "ditch_slope_in", "ditch_slope_out")
        assert set(link_parameters(section, "daylight.L.cut.0", "ditch")) == set(ditch)


# --- contract 1: another corridor's finished surface --------------------------------------------------------


def test_another_corridors_finished_surface_is_read_across_its_sections_and_a_corridor_daylights_to_it():
    first = straight()
    section = load(DAYLIGHT)
    built = sweep(
        CorridorDesign(
            first,
            (whole(first, section),),
            heights=lambda e, n: (np.full(len(e), 190.0), np.zeros(len(e), np.int16)),
        ),
        spacing_m=10.0,
    )
    surface = corridor_heights(built.sections, first)
    h, _ = surface(np.array([105.0, 105.0, 105.0, 2000.0]), np.array([0.0, 2.0, 200.0, 0.0]))
    assert h[0] == pytest.approx(ELEVATION - 0.8, abs=EXACT_M)  # on the formation top
    assert h[1] == pytest.approx(ELEVATION - 0.8, abs=EXACT_M)
    assert math.isnan(h[2]) and math.isnan(h[3])  # beyond its edges, beyond its stations
    beside = straight(north=1.0, elevation=ELEVATION + 2.0)
    design = CorridorDesign(
        beside, (whole(beside, section, daylight_surface="first"),), surfaces={"first": surface}
    )
    found = section_at(design, 500.0)
    assert found.fill_area > 0.0
    assert not found.flags & FLAG_NO_GROUND
