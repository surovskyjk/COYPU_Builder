"""A slope that ends on another link (T-303): the ballast's toes lie on the formation at every cant, although
the bed tilts with the track and the formation does not."""

from __future__ import annotations

import math

import pytest

from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    CurveCant,
    TransitionSpec,
    evaluate_full,
)
from coypu_design.alignment.parallel import SpacingRule, derive_parallel_full
from coypu_design.sections.drivers import link_parameters
from coypu_design.sections.evaluate import CorridorDesign, SectionRegion, section_at
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.modes import Mode
from coypu_params import DefinitionError
from test_quantities_counted_once import area_of, pack_section
from test_sections import builtin, load, whole

SINGLES = (
    "heavy_rail_ballasted_single",
    "cz_hr_single_60e2_b91s1",
    "cz_hr_single_49e1_b91s2",
    "cz_hr_single_49e1_b03",
    "cz_hr_single_49e1_sb8",
)
DOUBLES = ("heavy_rail_ballasted_double", "cz_hr_double_60e2_b91s1", "cz_hr_double_49e1_b91s2")
CANTS_MM = (0.0, 50.0, 100.0, 150.0)
HANDS = (1.0, -1.0)
"""The curve's side: +1 left, -1 right."""


def curve(cant_mm: float, hand: float):
    return evaluate_full(curve_design(cant_mm, hand)).alignment


def curve_design(cant_mm: float, hand: float) -> AlignmentDesign:
    """A curve of 500 m to the left (`hand` +1) or the right, with `cant_mm` of cant in its arc."""
    clothoid = TransitionSpec("clothoid", 100.0)
    return AlignmentDesign(
        id="c",
        name="C",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=(PI(0.0, 0.0, None), PI(1000.0, 0.0, 500.0, clothoid, clothoid), PI(1600.0, hand * 700.0, None)),
        vpis=(VPI(0.0, 200.0), VPI(1500.0, 200.0)),
        cant=(CurveCant(1, cant_mm),) if cant_mm else (),
    )


def in_the_arc(alignment) -> float:
    h = alignment.horizontal
    return max(
        (
            (b - a, (a + b) / 2.0)
            for a, b, seg in zip(h.stations[:-1], h.stations[1:], h.segments, strict=True)
            if isinstance(seg, CircularArc)
        )
    )[1]


def section_named(name: str):
    return builtin(name) if name.startswith("heavy") else pack_section(name)


def coded(section, prefix: str) -> list[tuple[float, float]]:
    return [
        (float(section.offset[k]), float(section.height[k]))
        for k, code in enumerate(section.code)
        if code.startswith(prefix)
    ]


def formation_at(section, x: float) -> float:
    """The formation's height at `x`, from its own points: its axis and its edge on that side."""
    ax, ah = coded(section, "formation_axis")[0]
    ex, eh = next(p for p in coded(section, "formation_edge") if (p[0] > 0.0) == (x > 0.0))
    return ah + (x - ax) / (ex - ax) * (eh - ah)


@pytest.mark.parametrize("name", SINGLES)
@pytest.mark.parametrize("hand", HANDS)
@pytest.mark.parametrize("cant", CANTS_MM)
def test_both_toes_lie_on_the_formation(name, hand, cant):
    alignment = curve(cant, hand)
    section_def = section_named(name)
    station = in_the_arc(alignment)
    design = CorridorDesign(alignment, (whole(alignment, section_def),))
    section = section_at(design, station)
    toes = coded(section, "ballast_toe")
    assert len(toes) == 2
    for x, h in toes:
        assert h == pytest.approx(formation_at(section, x), abs=1e-9)

    # the area by formula: the crown and each side's slope run down to the formation. The example turns whole
    # with the track. The Czech crown lies level beyond the sleeper on the inner side, its slopes keep their
    # angle against the level, and the sleepers of one section take a crown 50 mm wider at 500 m (T-320)
    p = section.parameters
    whole_turns = name.startswith("heavy")
    sleeper = p["sleeper_half_length"] if whole_turns else p["sleeper_length"] / 2.0
    wider = 0.05 if name == "cz_hr_single_49e1_b03" else 0.0
    crown = p["ballast_crown"] if "ballast_crown" in p else p["sleeper_half_length"] + p["ballast_shoulder"]
    top = p["sleeper_top_depth"] if "sleeper_top_depth" in p else p["ballast_top_depth"]
    slope = p["ballast_slope"] if "ballast_slope" in p else 1.0 / p["ballast_run"]
    roll = -hand * math.asin(cant / 1500.0)
    rail = 200.0 + cant / 2000.0  # the cant lifts the outer rail, and the track's middle by half of it
    expected = []
    for side in (1.0, -1.0):
        outer = side == -hand
        xe = side * sleeper * math.cos(roll) + top * math.sin(roll)
        he = rail + side * sleeper * math.sin(roll) - top * math.cos(roll)
        tilt = roll if whole_turns or outer else 0.0
        reach = side * (crown - sleeper + (wider if outer else 0.0))
        x0, h0 = xe + reach * math.cos(tilt), he + reach * math.sin(tilt)
        fall = math.tan((roll if whole_turns else 0.0) - side * math.atan(slope))
        ax, ah = coded(section, "formation_axis")[0]
        ex, eh = next(q for q in coded(section, "formation_edge") if q[0] * side > 0.0)
        rise = (eh - ah) / (ex - ax)
        x = (ah - rise * ax - h0 + fall * x0) / (fall - rise)
        expected.append(((xe, he), (x0, h0), (x, h0 + fall * (x - x0))))
    (el, sl, tl), (er, sr, tr) = expected
    area = area_of([el, sl, tl, coded(section, "formation_axis")[0], tr, sr, er])
    ends, shoulders = coded(section, "ballast_end"), coded(section, "ballast_shoulder")
    axis = coded(section, "formation_axis")[0]
    order = [ends[0], shoulders[0], toes[0], axis, toes[1], shoulders[1], ends[1]]
    assert area_of(order) == pytest.approx(area, abs=2e-3)
    assert toes[0] == pytest.approx(tl, abs=2e-3)
    assert toes[1] == pytest.approx(tr, abs=2e-3)


@pytest.mark.parametrize("hand", HANDS)
@pytest.mark.parametrize("cant", [0.0, 150.0])
def test_the_cess_runs_from_the_toe_to_the_edge_of_the_formation(hand, cant):
    alignment = curve(cant, hand)
    design = CorridorDesign(alignment, (whole(alignment, pack_section(SINGLES[1])),))
    section = section_at(design, in_the_arc(alignment))
    for key in ("cess_l.L", "cess_r.R"):
        ends = section.links[section.link_key.index(f"{key}.0")]
        (x0, h0), (x1, h1) = ((section.offset[k], section.height[k]) for k in ends)
        assert min(math.hypot(x0 - x, h0 - h) for x, h in coded(section, "ballast_toe")) < 1e-9
        assert min(math.hypot(x1 - x, h1 - h) for x, h in coded(section, "formation_edge")) < 1e-9
        assert abs(x1) > abs(x0) + 0.15


@pytest.mark.parametrize(
    "name", ["heavy_rail_ballasted_double", "cz_hr_double_60e2_b91s1", "cz_hr_double_49e1_b91s2"]
)
@pytest.mark.parametrize("cant", CANTS_MM)
def test_every_toe_of_a_double_track_lies_on_a_formation(name, cant):
    main = curve(cant, 1.0)
    other = derive_parallel_full(curve_design(cant, 1.0), SpacingRule(4.0), 1).alignment
    region = SectionRegion(main.station_start, main.station_end, section_named(name), {"other_track": "o"})
    section = section_at(CorridorDesign(main, (region,), targets={"o": other}), in_the_arc(main))
    links = [
        (section.offset[list(ends)], section.height[list(ends)])
        for ends, code in zip(section.links, section.link_code, strict=True)
        if code == "formation"
    ]
    toes = coded(section, "ballast_toe")
    assert len(toes) == 2  # the two beds meet between the tracks (T-317)
    for x, h in toes:
        gaps = [
            abs(h - (hs[0] + (x - xs[0]) / (xs[1] - xs[0]) * (hs[1] - hs[0])))
            for xs, hs in links
            if min(xs) - 1e-9 <= x <= max(xs) + 1e-9
        ]
        assert gaps and min(gaps) < 1e-9


TEXT = """\
schema: coypu/section/1
name: bank
mode: heavy_rail
components:
  - id: ground
    side: both
    plane: level
    points:
      - {code: g0, dx: 0 m, dy: -1 m}
      - {code: g1, dx: 2 m, dy: -1 m}
    links:
      - {from: 0, to: 1, code: formation}
      - {from: attach, to: 1, code: other}
  - id: bank
    side: right
    plane: level
    points:
      - {code: a, dx: 1 m, dy: 0 m}
      - {code: b, dx: 2 m, dy: -0.5 m, extend_to: {component: ground, link: 0}}
    links:
      - {from: 0, to: 1, code: top}
"""


def test_a_point_follows_its_line_past_its_offsets_and_past_the_links_end():
    alignment = curve(0.0, 1.0)
    for dx, x in (("2 m", 3.0), ("1.25 m", 1.5), ("4 m", 7.0)):
        text = TEXT.replace("code: b, dx: 2 m", f"code: b, dx: {dx}")
        section = section_at(CorridorDesign(alignment, (whole(alignment, load(text)),)), 10.0)
        ((found, height),) = coded(section, "b")
        assert found == pytest.approx(-x, abs=1e-12)
        assert height == pytest.approx(section.height[section.code.index("g0")], abs=1e-12)
    # a line that rises from the link never meets it ahead: the point stays
    section = section_at(
        CorridorDesign(alignment, (whole(alignment, load(TEXT.replace("dy: -0.5 m", "dy: 0.5 m"))),)), 10.0
    )
    assert coded(section, "b")[0][0] == pytest.approx(-2.0, abs=1e-12)


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        ("component: ground", "component: bank", "no earlier component"),
        ("component: ground", "component: missing", "no earlier component"),
        ("link: 0}", "link: 1}", "no such link"),
        ("link: 0}", "link: 2}", "no such link"),
        ("side: both", "side: left", "only on the left"),
        ("dy: -0.5 m,", "dy: -0.5 m, target_level: {to: t},", "write one"),
    ],
)
def test_a_link_no_point_can_end_on_is_refused(old, new, said):
    with pytest.raises(DefinitionError, match=said):
        load(TEXT.replace(old, new))


def test_the_slopes_parameters_include_the_formations():
    section = builtin("heavy_rail_ballasted_single")
    found = link_parameters(section, "ballast_l.L.2", "top")
    assert {"ballast_run", "ballast_depth", "formation_crossfall"} <= set(found)


def test_the_slope_between_two_beds_names_the_split_the_lower_bed_and_the_run_out():
    """T-320: the higher bed's slope is driven by the crown it falls to as well, and a crown that changes
    along the track by the length it changes over."""
    section = pack_section("cz_hr_double_60e2_b91s1")
    slope = set(link_parameters(section, "ballast_in.L.2", "top"))
    assert {"ballast_slope", "bed_widening", "bed_heaping", "bed_run_out", "welded_rail"} <= slope
    crown = set(link_parameters(section, "ballast_in.L.3", "top"))
    assert {"bed_split", "common_bed_to", "track_spacing"} <= crown
