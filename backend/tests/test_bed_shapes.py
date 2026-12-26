"""The ballast bed's shape (T-320, contracts 5 to 7) against outlines worked out here with plane geometry: one
bed or two, two beds in cant, and the wider and raised bed of welded rail in a curve.

Nothing of the sweep judges itself: `Ends` turns the section's own numbers into corners by hand, and the
property test measures the laid sections with polygon geometry that shares nothing with the measurement."""

from __future__ import annotations

import math
import random
from collections import OrderedDict
from dataclasses import replace
from functools import cache

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, CurveCant, evaluate_full
from coypu_design.alignment.parallel import SpacingRule, derive_parallel_full
from coypu_design.sections import evaluate
from coypu_design.sections.evaluate import CorridorDesign, SectionRegion, section_at
from coypu_design.sections.sweep import sweep
from coypu_kernel.lrs import project_xy
from coypu_kernel.modes import Mode
from test_quantities_counted_once import area_of
from test_section_extend import in_the_arc, section_named
from test_section_overlaps import CASES, inside_both, polygons

DOUBLE = "cz_hr_double_60e2_b91s1"
SINGLE = "cz_hr_single_60e2_b91s1"
DOUBLES = ("heavy_rail_ballasted_double", DOUBLE, "cz_hr_double_49e1_b91s2")
BEDDED = tuple(name for load, name in CASES if any(a.code == "ballast" for a in load(name).areas))
LEVEL = 200.0


@cache
def arc(radius: float, hand: float, cant_mm: float) -> AlignmentDesign:
    """Two straights joined by a plain arc, or one straight at a radius of 0. The cant ramps beside it."""
    if radius == 0.0:
        pis = (PI(0.0, 0.0, None), PI(1200.0, 0.0, None))
    else:
        turn = min(0.6, 300.0 / radius)
        far = (600.0 + 600.0 * math.cos(turn), hand * 600.0 * math.sin(turn))
        pis = (PI(0.0, 0.0, None), PI(600.0, 0.0, radius), PI(*far, None))
    return AlignmentDesign(
        id="a",
        name="A",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=pis,
        vpis=(VPI(0.0, LEVEL), VPI(1000.0, LEVEL)),
        cant=(CurveCant(1, cant_mm),) if cant_mm and radius else (),
    )


@cache
def lines(radius: float, hand: float, cant_mm: float, spacing: float):
    main = arc(radius, hand, cant_mm)
    alignment = evaluate_full(main).alignment
    return alignment, derive_parallel_full(
        main, SpacingRule(abs(spacing)), 1 if spacing > 0 else -1
    ).alignment


def laid(name: str, radius=0.0, hand=1.0, cant=0.0, spacing=4.0, heights=None, **overrides) -> CorridorDesign:
    alignment, other = lines(radius, hand, cant, spacing)
    section = section_named(name)
    bindings = {"other_track": "o"} if section.roles else {}
    region = SectionRegion(alignment.station_start, alignment.station_end, section, bindings, overrides)
    targets = {"o": other} if section.roles else {}
    return CorridorDesign(alignment, (region,), targets=targets, heights=heights)


def cut(name: str, radius=0.0, hand=1.0, cant=0.0, spacing=4.0, **overrides):
    design = laid(name, radius, hand, cant, spacing, **overrides)
    return section_at(design, in_the_arc(design.alignment) if radius else 500.0)


def beds(name: str, section) -> float:
    shapes = polygons(section_named(name), section)
    return sum(area_of(shape) for code, shape in shapes.items() if code.startswith("ballast"))


# --- one bed or two (contract 5) ---------------------------------------------------------------------------


@pytest.mark.parametrize("spacing", [4.0, -4.0, 4.75, 5.5, 6.5, 9.0])
@pytest.mark.parametrize("split", [0.0, 0.25, 0.5, 0.8, 1.0])
def test_a_notch_opens_from_the_middle_as_the_bed_is_split(spacing, split):
    """Without cant the notch is a triangle, cut off by the formation once it reaches it: each crown's edge
    lies `split` of the way from the middle to 1.70 m, and falls 1:1.25 from there."""
    section = cut(DOUBLE, spacing=spacing, bed_split=str(split))
    whole = cut(DOUBLE, spacing=spacing, bed_split="0")
    mid = abs(spacing) / 2.0
    half = split * (mid - 1.7)
    rise = 0.05
    depth = 0.22 + 0.35 + (1.435 + 0.072) / 2.0 * rise - rise * (mid - half)  # of the bed at the crown's edge
    foot = min(half, depth / (0.8 + rise))  # where the slope ends, out from the edge
    below = 0.8 * foot**2 / 2.0 + (2.0 * depth - rise * (foot + half)) / 2.0 * (half - foot)
    notch = 2.0 * below
    assert beds(DOUBLE, whole) - beds(DOUBLE, section) == pytest.approx(notch, abs=1e-9)
    edges = sorted(
        abs(x - spacing / 2.0)
        for x, code in zip(section.offset, section.code, strict=True)
        if code.startswith("ballast_mid")
    )
    assert edges == pytest.approx([half, half], abs=1e-12)


@pytest.mark.parametrize("name", DOUBLES)
def test_the_default_keeps_one_bed_up_to_the_common_spacing(name):
    """What `bed_split` gives by itself is 0 up to `common_bed_to` and 1 beyond it."""
    for spacing, split in ((4.0, "0"), (4.8, "0"), (6.0, "1"), (10.0, "1")):
        plain, set_ = cut(name, spacing=spacing), cut(name, spacing=spacing, bed_split=split)
        assert plain.offset.tolist() == set_.offset.tolist() and plain.height.tolist() == set_.height.tolist()
        assert plain.link_key == set_.link_key


# --- two beds in cant (contract 6) -------------------------------------------------------------------------


@pytest.mark.parametrize("cant", [40.0, 100.0, 150.0])
@pytest.mark.parametrize("hand", [1.0, -1.0])
@pytest.mark.parametrize("spacing", [4.0, -4.0])
def test_the_higher_bed_runs_down_onto_the_lower_ones_crown(cant, hand, spacing):
    """In a wide curve both beds are basic: the inner track's outer edge lies in its plane, 1.70 m out, and
    from there the bed falls 1:1.25 to the level at which the outer track's crown runs on from its sleeper."""
    section = cut(DOUBLE, 3000.0, hand, cant, spacing)
    roll = -hand * math.asin(cant / 1500.0)
    height = LEVEL + cant / 2000.0

    def corner(track: float, x: float) -> tuple[float, float]:
        return (
            track + x * math.cos(roll) + 0.179 * math.sin(roll),
            height + x * math.sin(roll) - 0.179 * math.cos(roll),
        )

    low, high = sorted((0.0, spacing), key=lambda track: hand * track)
    # the track with its low side towards the other one, and the one whose high side is
    towards = 1.0 if low < high else -1.0
    if roll * towards < 0.0:
        low, high, towards = high, low, -towards
    level = corner(high, -1.3 * towards)[1]
    edge = corner(low, 1.7 * towards)
    landing = (edge[0] + towards * (edge[1] - level) * 1.25, level)
    points = {
        (round(float(x), 6), round(float(h), 6)) for x, h in zip(section.offset, section.height, strict=True)
    }
    for x, h in (edge, landing, corner(high, -1.3 * towards)):
        assert (round(x, 6), round(h, 6)) in points
    tops = [link for link, code in zip(section.links, section.link_code, strict=True) if code == "top"]
    for a, b in tops:
        run, step = np.abs(section.offset[a] - section.offset[b]), abs(section.height[a] - section.height[b])
        assert step <= 0.8 * run + 1e-9


# --- the bed in a curve (contract 7) -----------------------------------------------------------------------


def outline(section, side: int) -> list[tuple[float, float]]:
    """The crown and the slope of one side of a single track's bed, out from the axis."""
    mark = "L" if side > 0 else "R"
    keys = [f"ballast_{'l' if side > 0 else 'r'}.{mark}.{j}" for j in range(4)]
    return [section.point(key) for key in keys]


@pytest.mark.parametrize("hand", [1.0, -1.0])
@pytest.mark.parametrize(
    ("radius", "crown", "up"), [(481.0, 1.7, 0.0), (479.0, 1.75, 0.0), (429.0, 1.75, 0.1), (200.0, 1.75, 0.1)]
)
def test_the_outer_crown_of_welded_rail_is_wider_and_then_raised(hand, radius, crown, up):
    section = cut(SINGLE, radius, hand)
    outer, inner = outline(section, int(-hand)), outline(section, int(hand))
    assert abs(outer[2][0]) == pytest.approx(crown) and outer[2][1] == pytest.approx(LEVEL - 0.179 + up)
    assert abs(outer[1][0]) == pytest.approx(1.3) and outer[1][1] == pytest.approx(LEVEL - 0.179)
    assert abs(inner[2][0]) == pytest.approx(1.7) and inner[2][1] == pytest.approx(LEVEL - 0.179)
    for _axis, _end, edge, toe in (outer, inner):
        assert abs((edge[1] - toe[1]) / (edge[0] - toe[0])) == pytest.approx(0.8)
    # the path beside the toe is as wide as beside the basic bed
    assert _paths(section) == pytest.approx(_paths(cut(SINGLE, radius, hand, welded_rail="0")), abs=1e-9)
    assert min(_paths(section)) >= 0.55 - 1e-9


@pytest.mark.parametrize("hand", [1.0, -1.0])
@pytest.mark.parametrize("spacing", [7.0, -7.0])
@pytest.mark.parametrize("radius", [477.0, 484.0])
def test_each_track_of_a_double_section_is_bedded_by_its_own_radius(hand, spacing, radius):
    """The limits are 480 m and 430 m. The second track lies 7 m to the left or right of the first, so in a
    left curve a track on the left is 7 m tighter: near 480 m the one bed is wider and the other is not."""
    section = cut(DOUBLE, radius, hand, spacing=spacing)
    radii = {"ballast": (radius, 0.0), "ballast_2": (radius - hand * spacing, spacing)}
    shapes = polygons(section_named(DOUBLE), section)
    plain = polygons(section_named(DOUBLE), cut(DOUBLE, radius, hand, spacing=spacing, welded_rail="0"))
    for code, (own, axis) in radii.items():
        for side in (1.0, -1.0):
            grown = max(side * (shapes[code][:, 0] - axis)) - max(side * (plain[code][:, 0] - axis))
            if side == -hand:
                assert (grown > 0.04) == (own < 480.0)
            else:
                assert grown == pytest.approx(0.0, abs=1e-9)


WELDED = {  # the least radius of the basic bed and of the widened one, and the sides whose bed changes
    "heavy_rail_ballasted_single": (500.0, 450.0, "LR"),
    "heavy_rail_ballasted_double": (500.0, 450.0, "LR"),
    "cz_hr_single_60e2_b91s1": (480.0, 430.0, "LR"),
    "cz_hr_single_49e1_b91s2": (410.0, 360.0, "LR"),
    "cz_hr_single_49e1_sb8": (500.0, 450.0, "LR"),
    "cz_hr_single_49e1_b03": (600.0, 500.0, "LR"),
    "cz_hr_double_60e2_b91s1": (480.0, 430.0, "LR"),
    "cz_hr_double_49e1_b91s2": (410.0, 360.0, "LR"),
    "cz_hr_station_platform550_60e2_b91s1": (480.0, 430.0, "L"),
    "cz_hr_station_platform760_60e2_b91s1": (480.0, 430.0, "L"),
}


def test_every_shipped_section_with_a_welded_bed_has_its_row():
    held = {name for load, name in CASES if "bed_widening" in dict(load(name).parameters)}
    assert held == set(WELDED)


@pytest.mark.parametrize("hand", [1.0, -1.0])
@pytest.mark.parametrize("name", WELDED)
def test_each_section_widens_and_raises_its_bed_on_the_outside_of_the_curve_alone(name, hand):
    """Ten metres above each limit nothing has changed yet, ten below it has: the outer toe goes out by the
    50 mm of the crown, and by the slope's run for the 100 mm it is raised, on a formation that falls 4 or 5 %
    to either side; the inner side stays where jointed track has it."""
    basic, widened, sides = WELDED[name]
    outer = "R" if hand > 0 else "L"
    run = 1.5 if name.startswith("heavy") else 1.25
    for radius, wide, up in (
        (basic + 10.0, 0.0, 0.0),
        (basic - 10.0, 0.05, 0.0),
        (widened + 10.0, 0.05, 0.0),
        (widened - 10.0, 0.05, 0.1),
    ):
        ends = {}
        for welded in ("0", "1"):
            section = cut(name, radius, hand, welded_rail=welded)
            shapes = polygons(section_named(name), section)
            bed = np.vstack([shape for code, shape in shapes.items() if code.startswith("ballast")])
            axis = section.other_track[3] if section.other_track is not None else 0.0
            out_left, out_right = max(0.0, axis) + 1.3 - 1e-6, min(0.0, axis) - 1.3 + 1e-6
            ends[welded] = {
                "L": (bed[:, 0].max(), bed[bed[:, 0] >= out_left, 1].max()),
                "R": (-bed[:, 0].min(), bed[bed[:, 0] <= out_right, 1].max()),
            }
        for side in "LR":
            grown, raised = np.subtract(ends["1"][side], ends["0"][side])
            changes = side == outer and side in sides
            assert grown == pytest.approx((wide + run * up) if changes else 0.0, rel=0.08, abs=1e-9)
            assert raised == pytest.approx(up if changes else 0.0, abs=1e-9)


def _paths(section) -> list[float]:
    """The width between the bed's toe and the formation's edge, on the left and on the right."""
    edges = sorted(
        x for x, code in zip(section.offset, section.code, strict=True) if code == "formation_edge"
    )
    return [edges[1] - outline(section, 1)[3][0], outline(section, -1)[3][0] - edges[0]]


@pytest.mark.parametrize(
    "overrides", [{"welded_rail": "0"}, {"sleeper_type": "steel_y"}], ids=["jointed", "steel Y"]
)
def test_jointed_track_and_steel_y_sleepers_keep_the_basic_bed(overrides):
    section = cut(SINGLE, 200.0, 1.0, **overrides)
    assert [abs(outline(section, side)[2][0]) for side in (1, -1)] == pytest.approx([1.7, 1.7])
    assert [outline(section, side)[2][1] for side in (1, -1)] == pytest.approx([LEVEL - 0.179] * 2)


@pytest.mark.parametrize("hand", [1.0, -1.0])
@pytest.mark.parametrize("welded", ["1", "0"])
def test_in_cant_the_inner_crown_is_level_beyond_the_sleeper(hand, welded):
    section = cut(SINGLE, 1000.0, hand, 120.0, welded_rail=welded)
    slope = 120.0 / math.sqrt(1500.0**2 - 120.0**2)
    for side in (1, -1):
        _axis, end, edge, toe = outline(section, side)
        rise = (edge[1] - end[1]) / abs(edge[0] - end[0])
        outer = side == -hand
        assert rise == pytest.approx(slope if outer and welded == "1" else 0.0, abs=1e-9)
        assert abs((edge[1] - toe[1]) / (edge[0] - toe[0])) == pytest.approx(0.8)


def test_the_bed_changes_its_shape_over_its_run_out():
    """The wider crown comes in over the 5 m before the arc and goes over the 5 m after it."""
    corridor = sweep(laid(SINGLE, 450.0), spacing_m=1.0)
    s = np.array(corridor.stations)
    h = laid(SINGLE, 450.0).alignment.horizontal
    start, stop = float(h.stations[1]), float(h.stations[2])
    crown = np.array([abs(outline(section, -1)[2][0]) for section in corridor.sections])
    wanted = 1.7 + 0.05 * np.clip(np.minimum(s - (start - 5.0), stop + 5.0 - s) / 5.0, 0.0, 1.0)
    assert crown == pytest.approx(wanted, abs=1e-6)
    assert {round(start - 5.0, 3), round(start, 3)} <= {round(v, 3) for v in s.tolist()}


@pytest.mark.parametrize("hand", [1.0, -1.0])
def test_the_ramps_of_the_second_track_are_found_beside_its_own_curve_and_kept(hand, monkeypatch):
    """The search reads the other track's stations between nodes: its ramps start within 5 mm of where the
    section line really passes the ends of the other track's arc. A second design of the track, a section view
    for one, searches nothing."""
    design = laid(DOUBLE, 450.0, hand, 80.0, spacing=7.0)
    other, main = design.targets["o"], design.alignment
    ends = other.horizontal.point(np.array(other.horizontal.stations[1:3]))
    start, stop = project_xy(main, ends)[0].tolist()
    name = "wider_l" if hand < 0.0 else "wider_in_r"
    ramps = design.ramps[0][name]
    assert ramps.start.tolist() == pytest.approx([start - 5.0, stop], abs=0.005)
    assert ramps.stop.tolist() == pytest.approx([start, stop + 5.0], abs=0.005)
    monkeypatch.setattr(evaluate, "ramps_of", None)
    assert replace(design, heights=lambda e, n: None).ramps[0][name] is ramps
    region = replace(design.regions[0], parameter_overrides=(("bed_widening", "0.1 m"),))
    with pytest.raises(TypeError):  # another value of the region is another search
        assert replace(design, regions=(region,)).ramps


@pytest.mark.parametrize("name", [SINGLE, DOUBLE])
def test_a_section_asked_for_alone_finds_only_the_ramps_that_reach_it_and_is_the_same(name, monkeypatch):
    """The first section after an edit searches a few metres of the track, and gives what a build gives, to
    the bit, before, on and after both ends of each ramp."""
    design = laid(name, 440.0, 1.0, 80.0, spacing=7.0)
    monkeypatch.setattr(evaluate, "_KEPT", OrderedDict())
    fresh = [replace(design, regions=(replace(region),)) for region in design.regions]
    ends = {float(v) for ramps in design.ramps[0].values() for v in (*ramps.start, *ramps.stop)}
    assert len(ends) >= 4
    searched: list[int] = []
    search = evaluate.ramps_of
    monkeypatch.setattr(
        evaluate, "ramps_of", lambda raw, s, length: searched.append(len(s)) or search(raw, s, length)
    )
    for station in sorted(at + off for at in ends for off in (-2.5, -0.01, 0.0, 0.01, 2.5)):
        evaluate._KEPT.clear()
        alone = section_at(replace(fresh[0], pivot=design.pivot), station)
        built = section_at(design, station)
        assert dict(alone.parameters) == dict(built.parameters)
        assert alone.offset.tolist() == built.offset.tolist()
    assert searched and max(searched) < 60


@pytest.mark.parametrize("name", ["heavy_rail_ballasted_single", "heavy_rail_ballasted_double"])
def test_the_built_in_examples_keep_their_shape_until_their_rail_is_welded(name):
    plain, straight = cut(name, 200.0), cut(name)
    assert beds(name, plain) == pytest.approx(beds(name, straight), abs=1e-12)
    assert beds(name, cut(name, 200.0, welded_rail="1")) > beds(name, plain) + 0.05


# --- every shipped section, at any cant, spacing, split and radius -----------------------------------------


def _chain(section) -> list[tuple[float, float]]:
    """The surface between the formation's edges, joined from the laid links; it must be one line."""
    ends = {}
    for (a, b), code in zip(section.links, section.link_code, strict=True):
        if code == "top":
            pair = [(float(section.offset[k]), float(section.height[k])) for k in (a, b)]
            ends[min(pair)] = max(pair)
    chain = [min(ends)]
    for start in sorted(ends):
        assert start == pytest.approx(chain[-1], abs=1e-6), "a hole in the bed's surface"
        chain.append(ends[start])
    return chain


def _shape(name: str, case: tuple) -> tuple[float, object]:
    radius, hand, cant, spacing, split, welded = case
    overrides = {"welded_rail": f"{welded}"}
    if section_named(name).roles:
        overrides["bed_split"] = f"{split:.12f}"
    section = cut(name, radius, hand, cant, spacing, **overrides)
    return beds(name, section), section


def _some(name: str, count: int) -> list[tuple]:
    rng = random.Random(name)
    found = []
    for k in range(count):
        radius = 0.0 if k == 0 else float(rng.choice([150, 200, 260, 420, 455, 700, 2500]))
        spacing = rng.choice([-1, 1]) * rng.choice([3.5, 4.0, 4.6, 5.5, 5.8, 7.0, 9.0, 12.0])
        cant = 0.0 if radius == 0.0 else rng.choice([0.0, 60.0, 110.0, 150.0])
        case = (radius, rng.choice([1.0, -1.0]), cant, spacing)
        found.append((*case, rng.choice([0.0, 0.3, 0.7, 1.0, rng.random()]), rng.choice([1, 1, 0])))
    return found


@pytest.mark.parametrize("name", BEDDED)
def test_no_bed_has_a_gap_an_overlap_or_a_vertical_face(name):
    station = "station" in name
    for case in _some(name, 16):
        area, section = _shape(name, case)
        shapes = polygons(section_named(name), section)
        for code in shapes:
            for other in shapes:
                if code < other:
                    assert inside_both(shapes[code], shapes[other], 0.01) < 1e-4, (case, code, other)
        for (a, b), code in zip(section.links, section.link_code, strict=True):
            if code == "top":
                run = abs(section.offset[a] - section.offset[b])
                assert abs(section.height[a] - section.height[b]) < 2.0 * run + 1e-9, case
        if station:
            continue  # the platform's face ends the surface
        chain = _chain(section)
        ground = [
            (float(section.offset[k]), float(section.height[k]))
            for link, code in zip(section.links, section.link_code, strict=True)
            if code == "formation"
            for k in link
        ]
        between = _under(chain) - _under(sorted(set(ground)))
        assert area == pytest.approx(between, abs=1e-4), case


def _under(line: list[tuple[float, float]]) -> float:
    return sum(
        (b[0] - a[0]) * (a[1] + b[1] - 2.0 * (LEVEL - 5.0)) / 2.0
        for a, b in zip(line, line[1:], strict=False)
    )


@pytest.mark.parametrize("name", BEDDED)
def test_a_small_change_of_any_input_changes_the_bed_by_little(name):
    """1 mm of cant or spacing, a thousandth of the split and 0.1 m of radius each move less than 1 dm2. The
    radii stay off the limits, where the bed's change is spread along the track instead."""
    for case in _some(name, 8):
        area, _section = _shape(name, case)
        for k, step in ((0, 0.1), (2, 1.0), (3, 0.001), (4, 0.001)):
            if (k in (0, 2) and case[0] == 0.0) or (k == 4 and case[4] > 0.999):
                continue
            near = tuple(value + step if j == k else value for j, value in enumerate(case))
            assert abs(_shape(name, near)[0] - area) < 0.01, (case, k)
