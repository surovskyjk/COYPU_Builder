"""T-320: the three rules a section file may give a line, on a made-up section whose corners are worked out
by hand: a share of the cant's roll (`tilt`), a fall to another point's level (`falls_to`, with `back`) and an
end where it meets another component (`ends_at`); and the surfaces of a link that opens along the track."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest

from coypu_design.sections.evaluate import CorridorDesign, section_at
from coypu_design.sections.schema import SectionError, check_transition
from coypu_design.sections.surfaces import surface_chunks
from coypu_design.sections.sweep import sweep
from coypu_params import DefinitionError
from test_section_extend import curve, in_the_arc
from test_sections import load, straight, whole

TEXT = """\
schema: coypu/section/1
name: lines
mode: road_service
parameters:
  low: 2 m
  back: "0"
components:
  - id: hill
    side: left
    plane: track
    ends_at: [ground]
    points:
      - {code: top, dx: 0 m, dy: 0 m}
      - {code: edge, dx: 1 m, dy: 0 m, tilt: {rising: "0.5", falling: "0"}}
      - code: land
        dx: 11 m
        dy: -5 m
        tilt: {rising: "0", falling: "0"}
        falls_to: {component: mark, point: 0, back: back}
      - {code: shelf, dx: 6 m, dy: -9 m}
      - {code: foot, dx: 16 m, dy: -14 m, tilt: {rising: "0", falling: "0"}}
    links:
      - {from: 0, to: 1, code: top}
      - {from: 1, to: 2, code: top}
      - {from: 2, to: 3, code: top}
      - {from: 3, to: 4, code: top}
  - id: mark
    side: left
    plane: level
    points:
      - {code: m, dx: 20 m, dy: -low}
  - id: ground
    side: left
    plane: level
    points:
      - {code: g0, dx: 0 m, dy: -4 m}
      - {code: g1, dx: 30 m, dy: -4 m}
    links:
      - {from: 0, to: 1, code: ground}
"""


def points(section) -> dict[str, tuple[float, float]]:
    return {
        code: (float(x), float(h) - 200.0)
        for code, x, h in zip(section.code, section.offset, section.height, strict=True)
        if code
    }


def laid(alignment, station: float, text: str = TEXT, **overrides) -> dict[str, tuple[float, float]]:
    region = whole(alignment, load(text), parameter_overrides=overrides)
    return points(section_at(CorridorDesign(alignment, (region,)), station))


def test_the_line_falls_to_the_named_level_runs_on_level_and_ends_on_the_ground():
    """1 in 2 down to 2 m, 4 m out; level to the shelf's own 6 m; from there 1 in 2 to the ground at 4 m."""
    found = laid(straight(100.0), 50.0)
    assert found["edge"] == pytest.approx((1.0, 0.0))
    assert found["land"] == pytest.approx((5.0, -2.0))
    assert found["shelf"] == pytest.approx((6.0, -2.0))
    assert found["foot"] == pytest.approx((10.0, -4.0))


@pytest.mark.parametrize(("back", "shelf"), [("0.1", 5.5), ("0.5", 5.0), ("1", 5.0)])
def test_the_shelf_moves_back_and_never_behind_the_landing(back, shelf):
    found = laid(straight(100.0), 50.0, back=back)
    assert found["land"] == pytest.approx((5.0, -2.0))
    assert found["shelf"] == pytest.approx((shelf, -2.0))
    assert found["foot"] == pytest.approx((shelf + 4.0, -4.0))


def test_a_line_that_starts_below_the_level_stays_where_it_starts():
    found = laid(straight(100.0), 50.0, low="-1 m")
    assert found["land"] == pytest.approx((1.0, 0.0))
    assert found["shelf"] == pytest.approx((6.0, 0.0))
    assert found["foot"] == pytest.approx((14.0, -4.0))


@pytest.mark.parametrize("hand", [1.0, -1.0])
def test_a_line_turns_with_the_track_by_its_share(hand):
    """150 mm of cant: on the raised left side of a curve to the right the crown takes half the angle, on the
    lowered one none; the slope beyond keeps 1 in 2 on both."""
    alignment = curve(150.0, hand)
    found = laid(alignment, in_the_arc(alignment))
    roll = -hand * math.asin(0.1)
    angle = 0.5 * roll if roll > 0.0 else 0.0
    assert found["top"] == pytest.approx((0.0, 0.075))
    assert found["edge"] == pytest.approx((math.cos(angle), 0.075 + math.sin(angle)))
    run = found["land"][0] - found["edge"][0]
    assert (found["edge"][1] - found["land"][1]) / run == pytest.approx(0.5)


@pytest.mark.parametrize(
    ("old", "new", "key"),
    [
        ("plane: track\n    ends_at", "plane: level\n    ends_at", "section.tilt_place"),
        ("ends_at: [ground]", "ends_at: [sky]", "section.ends_at_unknown"),
        ("ends_at: [ground]", "ends_at: [hill]", "section.ends_at_unknown"),
        ("component: mark, point: 0", "component: mark, point: 3", "section.falls_to_unknown"),
        ("falls_to: {component: mark", "falls_to: {component: hill", "section.falls_to_unknown"),
        ("falls_to: {component: mark", "falls_to: {component: sky", "section.falls_to_unknown"),
        ("dx: 6 m, dy: -9 m", "dx: 6 m, dy: -9 m, target_level: {to: t}", "section.falls_to_place"),
        (
            "{code: foot, dx: 16 m, dy: -14 m,",
            "{code: foot, dx: 16 m, dy: -14 m, falls_to: {component: mark, point: 0},",
            "section.falls_to_place",
        ),
    ],
)
def test_a_rule_that_cannot_stand_is_refused_at_its_line(old, new, key):
    assert old in TEXT
    text = TEXT.replace(old, new)
    with pytest.raises(DefinitionError) as caught:
        load(text)
    assert caught.value.key == key and caught.value.line > 1


def test_sections_whose_lines_follow_other_rules_do_not_blend():
    for old, new in (
        (', tilt: {rising: "0.5", falling: "0"}', ""),
        ("ends_at: [ground]", "ends_at: [mark]"),
        ("falls_to: {component: mark, point: 0", "falls_to: {component: ground, point: 0"),
    ):
        with pytest.raises(SectionError, match="built differently"):
            check_transition(load(TEXT.replace(old, new)), load(TEXT))


def test_a_link_that_opens_along_the_track_is_closed_at_its_tip():
    """The level piece between landing and shelf is 1 m wide at the start and shrinks to nothing halfway: its
    surface ends in one triangle, and all of `top` still covers its plan without a hole."""
    alignment = straight(100.0)
    region = whole(alignment, load(TEXT))
    table = {"back": ((0.0, "0"), (50.0, "0.2"), (100.0, "0.2"))}
    design = CorridorDesign(alignment, (replace(region, parameter_profiles=table),))
    corridor = sweep(design, stations=np.array([0.0, 50.0, 100.0]))
    wide = [points(section)["foot"][0] for section in corridor.sections]
    assert wide == pytest.approx([10.0, 9.0, 9.0])
    area = 0.0
    for chunk in surface_chunks(corridor.sections, "top"):
        x, y = np.asarray(chunk.vertices)[:, :2].T
        a, b, c = np.asarray(chunk.indices).reshape(-1, 3).T
        area += float(np.sum(np.abs((x[b] - x[a]) * (y[c] - y[a]) - (x[c] - x[a]) * (y[b] - y[a])) / 2.0))
    assert area == pytest.approx(9.5 * 50.0 + 9.0 * 50.0)
