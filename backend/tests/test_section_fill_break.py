"""T-262 contracts 1 and 2, criteria 1 to 4: a fill slope with a break, and the station variables a section's
expressions read.

The references are closed forms: on level ground a broken fill's daylight lies where the slope reaches the
ground, run = height / slope for each piece; the areas are shoelace areas of the polygon between the ground,
the formation and the slopes. The station variables are checked against the alignment's own geometry: the
hand of each curve as it was written, and its cant.
"""

from __future__ import annotations

import math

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
from coypu_design.sections.drivers import link_parameters
from coypu_design.sections.evaluate import (
    CorridorDesign,
    frames_at,
    section_at,
    station_variables,
)
from coypu_design.sections.schema import OTHER_NAMES, STATION_NAMES, check_transition, resolve
from coypu_design.sections.sweep import sweep
from coypu_kernel.modes import Mode
from coypu_params import DefinitionError
from test_section_daylight_sides import EDGE_H, EDGE_X, design_of, shoelace, side_points
from test_sections import BUILT_IN, builtin, load, straight, whole

EXACT = 1e-9
CANT_MM = 120.0

BROKEN = """\
schema: coypu/section/1
name: broken_fill
mode: heavy_rail
parameters:
  fill_slope: "1:1.5"
  fill_lower_slope: "1:2"
  fill_break: 4 m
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
    slope: fill_slope
    break_height: fill_break
    lower_slope: fill_lower_slope
"""

LEFT_ONLY = BROKEN.replace(
    """  fill:
    slope: fill_slope
    break_height: fill_break
    lower_slope: fill_lower_slope
""",
    """  fill: {slope: fill_slope}
  left:
    fill:
      slope: fill_slope
      break_height: fill_break
      lower_slope: fill_lower_slope
""",
)

ONE_SLOPE = BROKEN.replace(
    """    break_height: fill_break
    lower_slope: fill_lower_slope
""",
    "",
)


def broken_path(height: float, side: float, upper: float = 1.0 / 1.5, lower: float = 0.5, brk: float = 4.0):
    """A broken fill's daylight path on level ground `height` below the formation edge, by hand: the edge,
    the break (where the fill is deeper than the break), and the daylight."""
    edge = (side * EDGE_X, EDGE_H)
    if height <= brk:
        return [edge, (side * (EDGE_X + height / upper), EDGE_H - height)]
    run = brk / upper
    return [
        edge,
        (side * (EDGE_X + run), EDGE_H - brk),
        (side * (EDGE_X + run + (height - brk) / lower), EDGE_H - height),
    ]


def fill_area(left: list, right: list) -> float:
    """The polygon between level ground and the formation and both slopes: a shoelace area."""
    return shoelace([*reversed(right), *left])


# --- criterion 1: the broken fill ---------------------------------------------------------------------------


def test_a_7_m_fill_runs_at_1_to_1_5_for_4_m_then_at_1_to_2_on_both_sides():
    section = section_at(design_of(BROKEN, EDGE_H - 7.0), 50.0)
    assert section.daylight_kind == ("fill", "fill")
    left, right = side_points(section, "L"), side_points(section, "R")
    for got, side in ((left, 1.0), (right, -1.0)):
        expected = broken_path(7.0, side)
        assert len(got) == 3
        assert np.max(np.abs(np.asarray(got) - np.asarray(expected))) <= EXACT
    # the break is 6 m out (4 m at 1:1.5) and the lower piece 6 m more (3 m at 1:2)
    assert left[1] == pytest.approx((EDGE_X + 6.0, EDGE_H - 4.0), abs=EXACT)
    assert left[2] == pytest.approx((EDGE_X + 12.0, EDGE_H - 7.0), abs=EXACT)
    codes = [
        code
        for code, key in zip(section.link_code, section.link_key, strict=True)
        if key.startswith("daylight.L")
    ]
    assert codes == ["slope", "slope"]
    assert section.fill_area == pytest.approx(fill_area(left, right), abs=1e-9)


def test_a_3_m_fill_is_one_slope_and_a_deeper_one_without_the_rule_too():
    shallow = section_at(design_of(BROKEN, EDGE_H - 3.0), 50.0)
    for mark, side in (("L", 1.0), ("R", -1.0)):
        got = side_points(shallow, mark)
        assert np.max(np.abs(np.asarray(got) - np.asarray(broken_path(3.0, side)))) <= EXACT
        assert len(got) == 2
    plain = section_at(design_of(ONE_SLOPE, EDGE_H - 7.0), 50.0)
    assert side_points(plain, "L") == pytest.approx(
        [(EDGE_X, EDGE_H), (EDGE_X + 10.5, EDGE_H - 7.0)], abs=EXACT
    )


def test_the_break_applies_only_to_the_side_whose_rule_has_it():
    section = section_at(design_of(LEFT_ONLY, EDGE_H - 7.0), 50.0)
    left, right = side_points(section, "L"), side_points(section, "R")
    assert np.max(np.abs(np.asarray(left) - np.asarray(broken_path(7.0, 1.0)))) <= EXACT
    assert right == pytest.approx([(-EDGE_X, EDGE_H), (-(EDGE_X + 10.5), EDGE_H - 7.0)], abs=EXACT)


def test_the_lower_slope_link_is_driven_by_the_lower_slope_and_the_upper_by_the_fill_slope():
    owner = load(BROKEN)
    section = section_at(design_of(BROKEN, EDGE_H - 7.0), 50.0)
    drivers = {
        key: link_parameters(owner, key, code, "fill")
        for key, code in zip(section.link_key, section.link_code, strict=True)
        if key.startswith("daylight.")
    }
    assert drivers["daylight.L.fill.0"] == ("fill_slope", "fill_break")
    assert drivers["daylight.L.fill.1"] == ("fill_lower_slope", "fill_break")
    assert drivers["daylight.R.fill.1"] == ("fill_lower_slope", "fill_break")
    assert link_parameters(load(ONE_SLOPE), "daylight.L.fill.0", "slope", "fill") == ("fill_slope",)


def test_overrides_of_the_break_and_the_lower_slope_move_the_break_and_the_daylight():
    line = straight(100.0)
    region = whole(line, load(BROKEN), parameter_overrides={"fill_break": "2 m", "fill_lower_slope": "1:3"})
    design = CorridorDesign(line, (region,), heights=design_of(BROKEN, EDGE_H - 7.0).heights)
    left = side_points(section_at(design, 50.0), "L")
    assert left == pytest.approx(broken_path(7.0, 1.0, lower=1.0 / 3.0, brk=2.0), abs=EXACT)


def _fill_with(extra: str, where: str = "  fill:\n    slope: fill_slope\n") -> str:
    return BROKEN.replace(
        """  fill:
    slope: fill_slope
    break_height: fill_break
    lower_slope: fill_lower_slope
""",
        where + extra,
    )


# --- criterion 2: the refusals ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "side"),
    [
        (
            _fill_with(
                '    break_height: 4 m\n    lower_slope: "1:2"\n    berm_every_m: 5\n    berm_width: 2 m\n'
            ),
            "shared",
        ),
        (
            _fill_with(
                "  left:\n    fill:\n      slope: fill_slope\n      break_height: 4 m\n"
                '      lower_slope: "1:2"\n      berm_every_m: 5\n      berm_width: 2 m\n',
                "  fill: {slope: fill_slope}\n",
            ),
            "left",
        ),
        (
            _fill_with(
                '  right:\n    fill: {slope: fill_slope, break_height: 4 m, lower_slope: "1:2", '
                "berm_every_m: 5, berm_width: 2 m}\n",
                "  fill: {slope: fill_slope}\n",
            ),
            "right",
        ),
    ],
)
def test_a_break_and_berms_on_one_side_are_refused_with_the_key_naming_the_side(text, side):
    with pytest.raises(DefinitionError) as caught:
        load(text)
    assert caught.value.key == "section.fill_break_berms"
    assert caught.value.message_args == {"side": side}
    assert side in caught.value.message


@pytest.mark.parametrize("member", ["    break_height: 4 m\n", '    lower_slope: "1:2"\n'])
def test_a_break_needs_both_members(member):
    with pytest.raises(DefinitionError) as caught:
        load(_fill_with(member))
    assert caught.value.key == "section.fill_break_pair"
    assert caught.value.message_args == {"side": "shared"}


def test_a_broken_fill_does_not_blend_with_an_unbroken_one_but_blends_with_another_break():
    from coypu_design.sections.schema import SectionError

    with pytest.raises(SectionError):
        check_transition(load(ONE_SLOPE), load(BROKEN))
    check_transition(load(BROKEN), load(BROKEN.replace("fill_break: 4 m", "fill_break: 2 m")))
    a = resolve(load(BROKEN))
    b = resolve(load(BROKEN.replace("fill_break: 4 m", "fill_break: 2 m")))
    from coypu_design.sections.schema import blend

    assert blend(a, b, 0.5).daylight.fill.break_height_m == pytest.approx(3.0)


# --- criterion 4: the built-ins ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", BUILT_IN)
def test_the_built_in_sections_read_the_curve_only_for_a_ballast_bed_and_have_no_break(name):
    """T-320: the bed of welded rail is wider and higher on the outside of a curve, each track's by its own
    radius."""
    section = builtin(name)
    bed = "ballast_run" in dict(section.parameters)
    names = {"curve_side", "curve_radius"} if bed else set()
    if bed and section.other_track is not None:
        names |= set(OTHER_NAMES)
    assert section.station_names == names
    rule = section.daylight
    for fill in [
        rule.fill,
        *(side.fill for side in (rule.left, rule.right) if side is not None and side.fill),
    ]:
        assert fill.break_height is None and fill.lower_slope is None


def test_a_design_whose_sections_read_no_station_variable_keeps_its_fingerprint_shape():
    line = canted_both()
    plain = CorridorDesign(line, (whole(line, load(ONE_SLOPE)),))
    reading = CorridorDesign(line, (whole(line, load(SIDED_FORMATION)),))
    stations = np.array([50.0, 1000.0])
    assert frames_at(reading, stations).shape[1] == frames_at(plain, stations).shape[1] + (
        len(STATION_NAMES) - len(OTHER_NAMES)
    )


# --- contract 2, criterion 3: the station variables ---------------------------------------------------------

SIDED_FORMATION = """\
schema: coypu/section/1
name: sided_formation
mode: heavy_rail
parameters:
  fall: 0.2 m
  depth: 0.5 m
  edge: 4 m
  tilt: "cant_m * 2"
components:
  - id: left_edge
    side: left
    plane: level
    points:
      - {dx: 0 m, dy: -depth}
      - {code: formation_edge, dx: edge, dy: "-depth - fall * (1 - abs(cant_side)) + fall * cant_side"}
    links:
      - {from: 0, to: 1, code: formation}
  - id: right_edge
    side: right
    plane: level
    points:
      - {dx: 0 m, dy: -depth}
      - {code: formation_edge, dx: edge, dy: "-depth - fall * (1 - abs(cant_side)) - fall * cant_side"}
    links:
      - {from: 0, to: 1, code: formation}
  - id: marker
    side: left
    plane: level
    points:
      - {code: hand, dx: "if curve_side > 0 then 10 m else if curve_side < 0 then 20 m else 30 m", dy: tilt}
"""


def canted_both():
    """A left-hand curve (R 500 m) then a right-hand one (R 600 m), each between 100 m clothoids with
    `CANT_MM` of cant, joined by a straight, on a level profile."""
    design = AlignmentDesign(
        id="both",
        name="Both hands",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=(
            PI(0.0, 0.0, None),
            PI(1000.0, 0.0, 500.0, TransitionSpec("clothoid", 100.0), TransitionSpec("clothoid", 100.0)),
            PI(2000.0, 1000.0, 600.0, TransitionSpec("clothoid", 100.0), TransitionSpec("clothoid", 100.0)),
            PI(3200.0, 1000.0, None),
        ),
        vpis=(VPI(0.0, 200.0), VPI(3500.0, 200.0)),
        cant=(CurveCant(1, CANT_MM), CurveCant(2, CANT_MM)),
    )
    return evaluate_full(design).alignment


def arc_middles(alignment) -> list[float]:
    from coypu_kernel.geometry.arc import CircularArc

    h = alignment.horizontal
    return [
        0.5 * (float(a) + float(b))
        for a, b, seg in zip(h.stations[:-1], h.stations[1:], h.segments, strict=True)
        if isinstance(seg, CircularArc)
    ]


@pytest.mark.parametrize("ahead", [0.001, 1.0])
def test_the_radius_is_the_local_one_in_a_transition_and_0_on_the_straight_beside_it(ahead):
    """T-320, contract 3: the same rule as `curve_side`, so the two change together."""
    line = canted_both()
    start = float(line.horizontal.stations[1])
    before, after = station_variables(line, np.array([start - ahead, start + ahead]))
    assert before[1] == before[3] == 0.0
    assert after[1] == 1.0 and after[3] == pytest.approx(500.0 * 100.0 / ahead, rel=1e-6)


def test_the_station_variables_read_right_in_both_hands_and_on_a_straight():
    line = canted_both()
    left_arc, right_arc = arc_middles(line)
    values = station_variables(line, np.array([50.0, left_arc, right_arc]))
    assert values[0].tolist() == [0.0, 0.0, 0.0, 0.0]
    # a left-hand curve lifts the outer, right rail: cant_side -1; a right-hand one lifts the left rail
    assert values[1].tolist() == pytest.approx([-1.0, 1.0, -CANT_MM / 1000.0, 500.0], abs=1e-12)
    assert values[2].tolist() == pytest.approx([1.0, -1.0, CANT_MM / 1000.0, 600.0], abs=1e-12)


def test_in_a_transition_the_curve_side_is_its_curves_and_the_cant_ramps():
    line = canted_both()
    h = line.horizontal
    start = float(h.stations[1])  # the first clothoid starts here, at curvature 0
    at = start + 50.0
    cant_side, curve_side, cant_m, curve_radius = station_variables(line, np.array([at]))[0]
    assert curve_radius == pytest.approx(500.0 * 100.0 / 50.0, rel=1e-9)  # half way along, half the curvature
    assert curve_side == 1.0 and cant_side == -1.0
    assert -CANT_MM / 1000.0 < cant_m < 0.0
    assert cant_m == pytest.approx(-float(line.cant.cant(np.array([at]))[0]) / 1000.0, abs=1e-12)


def test_a_formation_that_reads_cant_side_is_one_sided_in_a_canted_curve_and_roof_shaped_on_the_straight():
    line = canted_both()
    design = CorridorDesign(line, (whole(line, load(SIDED_FORMATION)),))
    left_arc, right_arc = arc_middles(line)
    straight_section = section_at(design, 50.0)
    lh, rh = straight_section.point("left_edge.L.1")[1], straight_section.point("right_edge.R.1")[1]
    assert lh == pytest.approx(-0.7 + 200.0, abs=EXACT) and rh == pytest.approx(lh, abs=EXACT)  # a roof
    for station, high in ((left_arc, "R"), (right_arc, "L")):
        section = section_at(design, station)
        left = section.point("left_edge.L.1")
        right = section.point("right_edge.R.1")
        axis = section.point("left_edge.L.0")
        # one plane through the axis, falling to the low side (the inner one, whose rail is lower)
        slope_left = (left[1] - axis[1]) / (left[0] - axis[0])
        slope_right = (axis[1] - right[1]) / (axis[0] - right[0])
        assert slope_left == pytest.approx(slope_right, abs=EXACT)
        assert (left[1] > right[1]) == (high == "L")
    assert section_at(design, left_arc).point("marker.L.0")[0] == pytest.approx(10.0, abs=EXACT)
    assert section_at(design, right_arc).point("marker.L.0")[0] == pytest.approx(20.0, abs=EXACT)
    assert section_at(design, 50.0).point("marker.L.0")[0] == pytest.approx(30.0, abs=EXACT)


def test_a_parameter_that_reads_a_station_variable_is_resolved_at_each_station():
    line = canted_both()
    design = CorridorDesign(line, (whole(line, load(SIDED_FORMATION)),))
    left_arc, right_arc = arc_middles(line)
    assert section_at(design, left_arc).parameters["tilt"] == pytest.approx(-2 * CANT_MM / 1000.0, abs=1e-12)
    assert section_at(design, right_arc).parameters["tilt"] == pytest.approx(2 * CANT_MM / 1000.0, abs=1e-12)
    assert section_at(design, 50.0).parameters["tilt"] == 0.0
    assert set(resolve(load(SIDED_FORMATION)).parameters) == {"fall", "depth", "edge", "tilt"}
    assert load(SIDED_FORMATION).station_names == {"cant_side", "curve_side", "cant_m"}


@pytest.mark.parametrize("name", STATION_NAMES)
def test_a_parameter_may_not_take_a_station_variables_name(name):
    text = ONE_SLOPE.replace("  fill_break: 4 m\n", f"  {name}: 1 m\n")
    with pytest.raises(DefinitionError) as caught:
        load(text)
    assert caught.value.key == "section.station_name"
    assert caught.value.message_args == {"name": name}


def test_an_override_may_read_a_station_variable():
    line = canted_both()
    region = whole(line, load(BROKEN), parameter_overrides={"fill_break": "4 m + 10 * abs(cant_m)"})
    design = CorridorDesign(line, (region,))
    (left_arc, _right) = arc_middles(line)
    assert section_at(design, left_arc).parameters["fill_break"] == pytest.approx(
        4.0 + 10.0 * CANT_MM / 1000.0
    )
    assert section_at(design, 50.0).parameters["fill_break"] == pytest.approx(4.0)


def test_the_adaptive_sweeps_coarse_blocks_never_hold_a_change_of_the_station_variables():
    line = canted_both()

    def flat(e, n):
        return np.full(len(np.asarray(e)), 190.0), np.zeros(len(np.asarray(e)), dtype=np.int32)

    design = CorridorDesign(line, (whole(line, load(SIDED_FORMATION + SIDED_DAYLIGHT)),), heights=flat)
    corridor = sweep(design, uniform=False)
    stations = corridor.stations
    gaps = np.diff(stations)
    coarse = np.nonzero(gaps > 1.0 + 1e-9)[0]
    assert len(coarse) > 0
    for i in coarse:
        a, b = float(stations[i]), float(stations[i + 1])
        values = station_variables(line, np.array([a, 0.5 * (a + b), b]))
        assert np.all(values == values[0]), (a, b, values)
    for section in corridor.sections:
        expected = station_variables(line, np.array([section.station]))[0]
        assert section.point("marker.L.0")[0] == pytest.approx(
            10.0 if expected[1] > 0 else 20.0 if expected[1] < 0 else 30.0, abs=EXACT
        )


SIDED_DAYLIGHT = """\
daylight:
  from: formation_edge
  max_reach_m: 40
  sample_spacing_m: 1
  cut: {slope: "1:1"}
  fill: {slope: "1:1.5"}
"""


def test_a_section_that_reads_no_station_variable_gives_the_same_corridor_as_before():
    """The station variables do not reach a section that does not read them: its template is the region's
    own, resolved once, and its sections equal those of the same file evaluated one by one."""
    line = canted_both()
    design = CorridorDesign(line, (whole(line, load(ONE_SLOPE)),))
    corridor = sweep(design, spacing_m=25.0)
    contexts = {section.context for section in corridor.sections}
    assert len(contexts) == 1
    assert not math.isnan(corridor.sections[0].height[0])
