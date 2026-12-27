"""The path beside the track keeps its width in a canted curve (T-317, F478): where the cant carries the
ballast's toe outward, the formation's edge, the layers under it and the cable trough go with it, along the
formation."""

from __future__ import annotations

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, evaluate_full
from coypu_design.sections.drivers import link_parameters
from coypu_design.sections.evaluate import CorridorDesign, section_at, station_variables
from coypu_design.sections.schema import SectionError, check_transition
from coypu_design.sections.sweep import sweep
from coypu_drafting.views.cross_section import earthwork_lobes
from coypu_kernel.modes import Mode
from coypu_params import DefinitionError
from test_quantities_counted_once import area_of
from test_section_extend import DOUBLES, SINGLES, coded, curve, in_the_arc, section_named
from test_section_overlaps import swept
from test_sections import builtin, catalogue_text, load, whole

ON_BOTH_SIDES = SINGLES + DOUBLES
WITH_TROUGH = tuple(name for name in ON_BOTH_SIDES if name.startswith("cz"))


def paths(section) -> tuple[float, float]:
    """The path's width on the left and on the right: from the outermost toe to the formation's edge."""
    toes = [x for x, _h in coded(section, "ballast_toe")]
    edges = [x for x, _h in coded(section, "formation_edge")]
    return max(edges) - max(toes), min(toes) - min(edges)


def crossfalls(section) -> list[float]:
    found = []
    for (a, b), code in zip(section.links, section.link_code, strict=True):
        if code in ("formation", "subgrade"):
            run = section.offset[b] - section.offset[a]
            found.append((section.height[b] - section.height[a]) / run)
    return found


@pytest.mark.parametrize("name", ON_BOTH_SIDES)
@pytest.mark.parametrize("hand", [1.0, -1.0])
@pytest.mark.parametrize("cant", [40.0, 100.0, 150.0])
def test_the_path_is_as_wide_as_without_the_cant(name, hand, cant):
    section_def = section_named(name)
    level = swept(section_def, 0.0, hand, 4.0)
    canted = swept(section_def, cant, hand, 4.0)
    before, after = paths(level), paths(canted)
    outer = 1 if hand > 0.0 else 0
    assert after[outer] == pytest.approx(before[outer], abs=1e-9)
    assert after[1 - outer] >= before[1 - outer]
    assert crossfalls(canted) == pytest.approx(crossfalls(level), abs=1e-9)
    # the inner edge stays, the outer one moves out
    edges = [sorted(x for x, _h in coded(s, "formation_edge")) for s in (level, canted)]
    inner = -1 if hand > 0.0 else 0
    assert edges[1][inner] == pytest.approx(edges[0][inner], abs=1e-9)
    assert abs(edges[1][-1 - inner]) > abs(edges[0][-1 - inner]) + 0.05


@pytest.mark.parametrize("name", WITH_TROUGH)
def test_the_cable_trough_keeps_its_gap_to_the_toe_and_its_shape(name):
    section_def = section_named(name)
    level, canted = swept(section_def, 0.0, 1.0, 4.0), swept(section_def, 150.0, 1.0, 4.0)
    gaps = []
    for section in (level, canted):
        toe = min(x for x, _h in coded(section, "ballast_toe"))
        trough = coded(section, "trough")
        gaps.append([toe - x for x, _h in trough])
        x0, h0 = trough[0]
        shape = np.array([(0.0, 0.0), (0.0, -0.25), (-0.4, -0.25), (-0.4, 0.0)])
        assert np.array(trough) - (x0, h0) == pytest.approx(shape, abs=1e-9)
    assert gaps[1] == pytest.approx(gaps[0], abs=1e-9)


def test_the_formation_widens_gradually_along_the_transition_with_no_step():
    alignment = curve(150.0, 1.0)
    design = CorridorDesign(alignment, (whole(alignment, section_named("heavy_rail_ballasted_single")),))
    sections = sweep(design, spacing_m=1.0).sections
    edges = [min(x for x, _h in coded(s, "formation_edge")) for s in sections]
    steps = [abs(b - a) for a, b in zip(edges[:-1], edges[1:], strict=True)]
    assert max(steps) < 0.02
    assert min(edges) < -4.2 and max(edges) == pytest.approx(-3.5, abs=1e-9)
    assert station_variables(alignment, [0.0])[0][2] == 0.0


def test_the_daylight_and_its_ditch_start_at_the_moved_edge():
    alignment = curve(150.0, 1.0)
    heights = lambda e, n: (0.0 * e + 205.0, (0.0 * e).astype("int16"))  # noqa: E731
    design = CorridorDesign(
        alignment, (whole(alignment, section_named("heavy_rail_ballasted_single")),), heights=heights
    )
    section = section_at(design, in_the_arc(alignment))
    edge = min(x for x, _h in coded(section, "formation_edge"))
    links = zip(section.links, section.link_code, strict=True)
    ditch = [section.offset[k] for ends, code in links if code == "ditch" for k in ends]
    assert edge < -4.2
    assert min(abs(x - edge) for x in ditch) == pytest.approx(0.0, abs=1e-9)


@pytest.mark.parametrize("offset", [4.0, -4.0])
def test_the_built_in_double_section_meets_its_other_track_on_either_side(offset):
    section = swept(builtin("heavy_rail_ballasted_double"), 0.0, 1.0, offset)
    (x, h), (x2, h2) = coded(section, "ballast_mid")
    assert (x, h) == pytest.approx((offset / 2.0, h2), abs=1e-6)
    assert x2 == pytest.approx(x, abs=1e-6)
    ridges = coded(section, "formation_ridge")
    assert ridges[0] == pytest.approx(ridges[1], abs=1e-6)
    role, sign, declared, real = section.other_track
    assert (role, sign, declared) == ("other_track", 1 if offset > 0.0 else -1, 4.0)
    assert real == pytest.approx(offset, abs=1e-9)


TEXT = """\
schema: coypu/section/1
name: path
mode: heavy_rail
components:
  - id: ground
    side: both
    plane: level
    points:
      - {code: g0, dx: 0 m, dy: -1 m}
      - {code: g1, dx: 4 m, dy: -1 m, moves_with: {component: bank, point: 1}}
    links:
      - {from: 0, to: 1, code: formation}
  - id: bank
    side: both
    plane: track
    points:
      - {code: a, dx: 1 m, dy: 0 m}
      - {code: b, dx: 2 m, dy: -0.5 m, extend_to: {component: ground, link: 0}}
    links:
      - {from: 0, to: 1, code: top}
"""


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        ("{component: bank, point: 1}", "{component: ground, point: 1}", "no other component"),
        ("{component: bank, point: 1}", "{component: missing, point: 1}", "no other component"),
        ("{component: bank, point: 1}", "{component: bank, point: 0}", "no such point"),
        ("{component: bank, point: 1}", "{component: bank, point: 2}", "no such point"),
        ("side: both\n    plane: track", "side: left\n    plane: track", "only on the left"),
        ("moves_with:", "target_level: {to: t}, moves_with:", "write one"),
        (
            "  - id: bank\n    side: both",
            "  - {id: c, side: both, plane: level, attach: g1, points: [{dx: 1 m, dy: 0 m}]}\n"
            "  - id: bank\n    side: both",
            "write 'c' after 'bank'",
        ),
    ],
)
def test_a_point_no_point_can_move_with_is_refused(old, new, said):
    assert load(TEXT).components[0].points[1].moves_with is not None
    with pytest.raises(DefinitionError, match=said):
        load(TEXT.replace(old, new))


def test_a_section_whose_edge_moves_does_not_blend_into_one_whose_edge_stays():
    still = load(TEXT.replace(", moves_with: {component: bank, point: 1}", ""))
    with pytest.raises(SectionError, match="built differently"):
        check_transition(still, load(TEXT))


def test_the_edges_parameters_include_those_of_the_toe_it_moves_with():
    section = builtin("heavy_rail_ballasted_single")
    assert {"formation_half_width", "ballast_run"} <= set(
        link_parameters(section, "formation_l.L.0", "formation")
    )


def parallel_tracks(name: str, rise: float, offset: float = 4.0):
    """The section of two straight tracks `offset` apart, the other `rise` above this one, on low ground."""

    def track(design_id: str, north: float, height: float):
        return evaluate_full(
            AlignmentDesign(
                design_id,
                design_id,
                Mode.HEAVY_RAIL,
                0.0,
                (PI(0.0, north, None), PI(200.0, north, None)),
                (VPI(0.0, height), VPI(200.0, height)),
            )
        ).alignment

    main, other = track("d", 0.0, 200.0), track("t", offset, 200.0 + rise)
    region = whole(main, section_named(name), bindings={"other_track": "t"})
    low = lambda e, n: (np.full(len(e), 190.0), np.zeros(len(e), dtype=np.int16))  # noqa: E731
    return section_at(CorridorDesign(main, (region,), targets={"t": other}, heights=low), 100.0)


@pytest.mark.parametrize("name", DOUBLES)
@pytest.mark.parametrize("rise", [-0.1, 0.002, 0.1])
def test_two_tracks_at_two_levels_share_one_ridge_and_the_fill_is_the_drawn_area(name, rise):
    section = parallel_tracks(name, rise)
    ridge, ridge_2 = coded(section, "formation_ridge")
    assert ridge == ridge_2
    (_, level), (_, other) = coded(section, "formation_axis")
    assert other - level == pytest.approx(rise, abs=1e-9)
    _cut, fill = earthwork_lobes(section)
    assert section.fill_area == pytest.approx(sum(map(area_of, fill)), rel=1e-9)


@pytest.mark.parametrize(
    "written",
    [
        "{component: formation_in, point: 7}",
        "{component: rails, point: 0}",
        "{component: ballast_in_2, point: 0}",
    ],
)
def test_a_point_that_is_not_there_to_meet_is_refused(written):
    text = catalogue_text("heavy_rail_ballasted_double")
    held = "meets: {component: formation_in, point: 1}"
    assert text.count(held) == 3
    with pytest.raises((SectionError, DefinitionError)):
        load(text.replace(held, f"meets: {written}", 1))
