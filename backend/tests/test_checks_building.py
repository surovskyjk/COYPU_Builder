"""T-285, the design checks from the building rules, against the limits of the bundled Czech packs.

Each check is quiet at its limit and gives one issue a millimetre (or the value's last digit) beyond it, at
the place it happens and with the severity its source gives: an error for a value of the decree, a warning for
a typical one. A pack without these limits, and no pack, run none of them and name none.

Every geometry here is made up; the limits are read from the packs, never repeated from memory.
"""

from __future__ import annotations

import dataclasses
import datetime
import math
from functools import lru_cache
from importlib import resources

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, Evaluation, evaluate_full
from coypu_design.checks import CheckObject, CrossingRecord, StaticView, WidthSpan, run
from coypu_design.checks.objects import BARRIERS, CROSSES, LIGHTS, with_stations
from coypu_design.checks.registry import checks
from coypu_design.rules import RulePack, load_pack
from coypu_design.sections.evaluate import CorridorDesign
from coypu_design.sections.sweep import sweep
from coypu_kernel.modes import Mode
from fixtures.synthetic.check_objects import boxed, example_pack, of, plan_frame, platform, upright
from test_checks_earthworks import ground
from test_sections import load, whole

PACKS = resources.files("coypu_design") / "packs"
BEFORE = datetime.date(2026, 12, 31)
FROM = datetime.date(2027, 1, 1)
MM = 0.001


@lru_cache(maxsize=8)
def packs(day: datetime.date = BEFORE) -> dict[str, RulePack]:
    """The three bundled rule packs by mode, as they stand on `day`."""
    found: dict[str, RulePack] = {}
    for path in ("cz_rail/rules/cz_heavy_rail", "cz_tram/rules/cz_tram", "cz_trolleybus/rules/cz_trolleybus"):
        pack = load_pack((PACKS / f"{path}.yaml").read_bytes().decode("utf-8"), source=path).at(day)
        found.update(dict.fromkeys(pack.modes, pack))
    return found


HEAVY = packs()["heavy_rail"].common


def line(
    design_id: str = "d",
    *,
    n: float = 0.0,
    length: float = 1000.0,
    grade: float = 0.0,
    mode: Mode = Mode.HEAVY_RAIL,
    start: tuple[float, float] | None = None,
    heading_deg: float = 0.0,
    level: float = 100.0,
) -> Evaluation:
    """A straight from `start` along `heading_deg`, rising `grade` ‰ from `level`."""
    e0, n0 = start or (0.0, n)
    turn = math.radians(heading_deg)
    design = AlignmentDesign(
        design_id,
        design_id,
        mode,
        0.0,
        (PI(e0, n0, None), PI(e0 + length * math.cos(turn), n0 + length * math.sin(turn), None)),
        (VPI(0.0, level), VPI(length, level + grade * length / 1000.0)),
    )
    return evaluate_full(design)


def bend(radius: float, design_id: str = "d", mode: Mode = Mode.HEAVY_RAIL) -> Evaluation:
    """1000 m east, a left arc of `radius` through 40°, 1000 m on; the arc spans both sides of 1000 m."""
    turn = math.radians(40.0)
    design = AlignmentDesign(
        design_id,
        design_id,
        mode,
        0.0,
        (
            PI(0.0, 0.0, None),
            PI(1000.0, 0.0, radius),
            PI(1000.0 + 1000.0 * math.cos(turn), 1000.0 * math.sin(turn), None),
        ),
        (VPI(0.0, 100.0), VPI(1.0, 100.0)),
    )
    return evaluate_full(design)


def view_of(*evaluations: Evaluation, objects: tuple[CheckObject, ...] = (), **fields) -> StaticView:
    by_id = {ev.design.id: ev for ev in evaluations}
    alignments = {design_id: ev.alignment for design_id, ev in by_id.items()}
    return StaticView(by_id, objects=with_stations(objects, alignments, sorted(by_id)), **fields)


def across(object_id: str, ev: Evaluation, s: float, size, base: float = 0.0, **fields) -> CheckObject:
    """A box centred on the axis at `s`, `size` along, across and up, its bottom `base` above the rail."""
    origin, tangent, left = plan_frame(ev.alignment, s)
    half = np.array(size) / 2.0
    centre = origin + np.array([0.0, 0.0, base + half[2]])
    return boxed(object_id, centre, (tangent, left, (0.0, 0.0, 1.0)), half, **fields)


def found(view: StaticView, check: str, day: datetime.date = BEFORE) -> list:
    return of(run(view, packs(day)), check)


def one(view: StaticView, check: str, severity: str, day: datetime.date = BEFORE):
    (issue,) = found(view, check, day)
    assert issue.severity == severity
    assert issue.typical is (severity == "warning")
    assert issue.source or issue.source_note
    assert issue.args["design"] in issue.objects
    return issue


# --- stations -------------------------------------------------------------------------------------------


@pytest.mark.parametrize("tracks", ["a", "b", "ab"])
@pytest.mark.parametrize("beyond", [False, True])
def test_the_track_spacing_in_a_station_of_either_track(tracks, beyond):
    limit = HEAVY["track_spacing.station_min"]
    view = view_of(
        line("a"), line("b", n=limit - MM * beyond), stations=dict.fromkeys(tracks, ((200.0, 600.0),))
    )
    if not beyond:
        assert found(view, "track_spacing.station_min") == []
        return
    issue = one(view, "track_spacing.station_min", "error")
    assert issue.value == pytest.approx(limit - MM, abs=1e-9) and issue.limit == limit
    assert (issue.s_from, issue.s_to) == pytest.approx((200.0, 600.0))
    assert issue.objects == ("a", "b")


def test_a_track_spacing_below_the_stations_is_no_issue_outside_a_station():
    view = view_of(line("a"), line("b", n=4.2))
    assert found(view, "track_spacing.station_min") == [] and found(view, "track_spacing.min") == []


@pytest.mark.parametrize("beyond", [False, True])
def test_the_gradient_in_a_station(beyond):
    limit = HEAVY["gradient.station.max"]
    view = view_of(line(grade=limit + MM * beyond), stations={"d": ((300.0, 500.0),)})
    if not beyond:
        assert found(view, "gradient.station.max") == []
        return
    issue = one(view, "gradient.station.max", "error")
    assert issue.value == pytest.approx(limit + MM) and issue.unit == "‰"
    assert (issue.s_from, issue.s_to) == pytest.approx((300.0, 500.0))


@pytest.mark.parametrize("beyond", [False, True])
def test_the_radius_in_a_station(beyond):
    radius = HEAVY["radius.station.min"] - MM * beyond
    ev = bend(radius)
    view = view_of(ev, stations={"d": ((700.0, 1300.0),)})
    if not beyond:
        assert found(view, "radius.station.min") == []
        return
    issue = one(view, "radius.station.min", "error")
    assert issue.value == pytest.approx(radius, abs=1e-6)
    stations = ev.alignment.horizontal.stations
    assert (issue.s_from, issue.s_to) == pytest.approx((stations[1], stations[2]), abs=1e-3)


def test_a_station_range_beside_the_arc_does_not_see_it():
    assert found(view_of(bend(400.0), stations={"d": ((0.0, 700.0),)}), "radius.station.min") == []


# --- the radius by speed and category -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("speed", "category", "limit"), [(50.0, "", 190.0), (60.0, "", 300.0), (60.0, "siding", 190.0)]
)
def test_the_radius_by_speed_and_by_category(speed, category, limit):
    fields = {"line_speeds": {"d": speed}, "categories": {"d": category}}
    assert found(view_of(bend(limit), **fields), "radius.min") == []
    issue = one(view_of(bend(limit - MM), **fields), "radius.min", "error")
    assert issue.limit == pytest.approx(limit) and issue.value == pytest.approx(limit - MM)
    expected = f"categories.{category}.radius.min" if category else f"bands.{'50' if speed <= 50 else '200'}"
    assert issue.rule.startswith(expected)


# --- platforms ------------------------------------------------------------------------------------------


def _platform(edge: float = 1.7, height: float = 0.55, a: float = 200.0, b: float = 400.0):
    return platform("p", "d", a, b, edge, height)


@pytest.mark.parametrize("beyond", [False, True])
def test_the_height_of_a_platform_edge(beyond):
    limit = HEAVY["platform.edge_height.min"]
    view = view_of(line(), objects=(_platform(height=limit - MM * beyond),))
    if not beyond:
        assert found(view, "platform.edge_height") == []
        return
    issue = one(view, "platform.edge_height", "error")
    assert issue.value == pytest.approx(limit - MM) and issue.objects == ("p", "d")
    assert (issue.s_from, issue.s_to) == pytest.approx((200.0, 400.0))


@pytest.mark.parametrize("curved", [False, True])
@pytest.mark.parametrize("beyond", [False, True])
def test_the_distance_of_a_platform_edge_on_a_straight_and_in_a_curve(curved, beyond):
    limit = HEAVY["platform.edge_offset.min_curve" if curved else "platform.edge_offset.min"]
    ev = bend(700.0) if curved else line()
    place = (950.0, 1050.0) if curved else (200.0, 400.0)
    view = view_of(ev, objects=(_platform(limit - MM * beyond, 0.55, *place),))
    if not beyond:
        assert found(view, "platform.edge_offset") == []
        return
    issue = one(view, "platform.edge_offset", "warning")
    assert issue.value == pytest.approx(limit - MM) and issue.limit == limit
    assert issue.args["bound"] == ("curve" if curved else "straight")
    assert (issue.s_from, issue.s_to) == pytest.approx(place)


def test_an_island_platform_is_held_against_the_track_on_its_far_side():
    other = line("e", n=1.7 + 3.0 + 1.6)
    issues = found(view_of(line(), other, objects=(_platform(),)), "platform.edge_offset")
    assert [(issue.objects, round(issue.value, 6)) for issue in issues] == [(("p", "e"), 1.6)]


@pytest.mark.parametrize(("length", "limit"), [(150.0, 600.0), (100.0, 300.0)])
def test_the_radius_along_a_long_and_a_short_platform(length, limit):
    item = _platform(1.7, 0.55, 1000.0 - length / 2, 1000.0 + length / 2)
    assert found(view_of(bend(limit), objects=(item,)), "radius.at_platform.min") == []
    issue = one(view_of(bend(limit - MM), objects=(item,)), "radius.at_platform.min", "error")
    assert issue.limit == limit and issue.objects == ("p", "d")
    assert issue.rule == ("radius.at_platform.min" if length > 100.0 else "radius.at_short_platform.min")


def test_the_gradient_along_a_platform_where_a_pack_limits_it():
    text = "schema: coypu/rules/1\nname: t\nmodes: [heavy_rail]\ncommon:\n  gradient.at_platform.max: 2 ‰\n"
    pack = load_pack(text)
    assert of(run(view_of(line(grade=2.0), objects=(_platform(),)), pack), "gradient.at_platform.max") == []
    result = run(view_of(line(grade=2.001), objects=(_platform(),)), pack)
    (issue,) = of(result, "gradient.at_platform.max")
    assert issue.severity == "error" and (issue.s_from, issue.s_to) == pytest.approx((200.0, 400.0))


# --- the ballast bed ------------------------------------------------------------------------------------


def _bed(edits: dict[str, str], name: str = "cz_hr_single_60e2_b91s1"):
    text = (PACKS / f"cz_rail/sections/{name}.yaml").read_bytes().decode("utf-8")
    for old, new in edits.items():
        assert old in text
        text = text.replace(old, new)
    ev = line()
    design = CorridorDesign(ev.alignment, (whole(ev.alignment, load(text)),), heights=ground(99.0))
    corridor = sweep(design, stations=np.array([100.0, 200.0, 300.0]))
    return view_of(ev, corridors={"d": corridor})


CONCRETE = "sleeper_type: concrete_mono"
BEDS = [
    ("ballast.depth", {}, {"ballast_min_depth: 350 mm": "ballast_min_depth: 349 mm"}, 0.349),
    (
        "ballast.depth",
        {"ballast_min_depth: 350 mm": "ballast_min_depth: 300 mm", CONCRETE: "sleeper_type: timber"},
        {"ballast_min_depth: 350 mm": "ballast_min_depth: 299 mm", CONCRETE: "sleeper_type: timber"},
        0.299,
    ),
    ("ballast.crown", {}, {"ballast_crown: 1.7 m": "ballast_crown: 1.6995 m"}, 3.399),
]


@pytest.mark.parametrize(("check", "at", "beyond", "value"), BEDS, ids=["concrete", "timber", "crown"])
def test_the_ballast_under_a_sleeper_and_the_crown(check, at, beyond, value):
    assert found(_bed(at), check) == []
    issue = one(_bed(beyond), check, "error")
    assert issue.value == pytest.approx(value, abs=1e-9) and issue.unit == "m"
    assert (issue.s_from, issue.s_to) == pytest.approx((100.0, 300.0))


@pytest.mark.parametrize(
    ("sleeper", "kg", "limit"),
    [
        ("concrete_mono", 90, 0.35),
        ("concrete_twin", 90, 0.35),
        ("slab_block", 90, 0.35),
        ("timber", 310, 0.3),
        ("steel_trough", 310, 0.3),
        ("steel_y", 310, 0.3),
        ("none", 310, 0.35),
        ("none", 90, 0.3),
    ],
)
def test_the_sleepers_type_chooses_the_ballasts_limit_and_its_mass_only_without_one(sleeper, kg, limit):
    depth = {"ballast_min_depth: 350 mm": "ballast_min_depth: 200 mm"}
    edits = {**depth, CONCRETE: f"sleeper_type: {sleeper}", "310 kg": f"{kg} kg"}
    assert one(_bed(edits), "ballast.depth", "error").limit == limit


def test_the_ballast_under_the_sleepers_of_a_siding():
    view = _bed({"ballast_min_depth: 350 mm": "ballast_min_depth: 250 mm"})
    siding = StaticView(view.evaluations, corridors=view.corridors, categories={"d": "siding"})
    assert found(siding, "ballast.depth") == [] and len(found(view, "ballast.depth")) == 1


@pytest.mark.parametrize(
    "name", sorted(p.name[:-5] for p in (PACKS / "cz_rail" / "sections").iterdir() if "double" not in p.name)
)
def test_the_packs_own_sections_meet_its_limits(name):
    for check in ("ballast.depth", "ballast.crown", "platform.edge_height", "platform.edge_offset"):
        assert found(_bed({}, name), check) == []


def test_the_edge_of_a_platform_that_a_section_draws():
    station = "cz_hr_station_platform550_60e2_b91s1"
    assert found(_bed({}, station), "platform.edge_offset") == []
    view = _bed({"platform_edge: 1.69 m": "platform_edge: 1.669 m"}, station)
    issue = one(view, "platform.edge_offset", "warning")
    assert issue.value == pytest.approx(1.669) and issue.objects == ("d",)
    assert (issue.s_from, issue.s_to) == pytest.approx((100.0, 300.0))


# --- the free space and the end of a track --------------------------------------------------------------


@pytest.mark.parametrize("station", [False, True])
@pytest.mark.parametrize("side", [1.0, -1.0])
def test_an_object_in_the_free_space_beside_the_track(station, side):
    limit = HEAVY["free_space.station_half_width" if station else "free_space.half_width"]
    fields = {"stations": {"d": ((400.0, 600.0),)}} if station else {}
    ev = line()

    def mast(face: float) -> StaticView:
        return view_of(ev, objects=(upright("m", ev.alignment, 500.0, side * face, base=-0.5),), **fields)

    assert found(mast(limit), "free_space.obstacle") == []
    issue = one(mast(limit - MM), "free_space.obstacle", "warning")
    assert issue.value == pytest.approx(limit - MM) and issue.limit == limit
    assert issue.objects == ("m", "d")
    assert issue.args["at"] == pytest.approx(500.0, abs=0.2)


@pytest.mark.parametrize(
    ("size", "base", "face"),
    [((0.3, 0.3, 0.7), 0.0, 2.0), ((0.3, 0.3, 1.0), 3.1, 1.0)],
    ids=["low enough to step over", "above the space"],
)
def test_an_object_the_free_space_leaves_out(size, base, face):
    ev = line()
    obj = upright("m", ev.alignment, 500.0, face, size=size, base=base)
    assert found(view_of(ev, objects=(obj,)), "free_space.obstacle") == []


def test_an_object_across_the_axis_is_no_obstacle_beside_it():
    ev = line()
    assert found(view_of(ev, objects=(across("m", ev, 500.0, (4.0, 4.0, 0.9)),)), "free_space.obstacle") == []


def _siding(*objects: CheckObject) -> StaticView:
    """`s` continues from the leg `leg` at 0 m and ends free at 300 m."""
    leg = line("leg", length=50.0, start=(-50.0, 0.0))
    return view_of(
        leg,
        line("s", length=300.0),
        objects=objects,
        legs={"leg": "j"},
        continuations={"s": "leg"},
    )


def test_a_siding_that_ends_without_a_buffer_stop():
    issue = one(_siding(), "track_end.buffer_stop", "warning")
    assert (issue.s_from, issue.s_to) == pytest.approx((300.0, 300.0)) and issue.objects == ("s",)
    axis = line("s", length=300.0)
    reach = HEAVY["track_end.buffer_stop_reach"]
    size = (0.0, 2.4, 1.0)
    at_reach = across("b", axis, 300.0 - reach, size)
    assert found(_siding(at_reach), "track_end.buffer_stop") == []
    beyond = across("b", axis, 300.0 - reach - MM, size)
    assert len(found(_siding(beyond), "track_end.buffer_stop")) == 1
    beside = upright("b", axis.alignment, 300.0, 1.0, size=size)
    assert len(found(_siding(beside), "track_end.buffer_stop")) == 1


def test_a_line_the_model_cuts_off_needs_no_buffer_stop_unless_it_is_a_siding():
    assert found(view_of(line()), "track_end.buffer_stop") == []
    assert len(found(view_of(line(), categories={"d": "siding"}), "track_end.buffer_stop")) == 2


# --- level crossings ------------------------------------------------------------------------------------


def _crossing(
    *,
    angle: float = 90.0,
    grade: float = 0.0,
    speed: float | None = 50.0,
    protection: str | None = BARRIERS,
    width: float | None = 6.0,
    level: float = 100.0,
    objects=None,
    **fields,
) -> StaticView:
    """A 1000 m rail east and a road across it at 500 m, 200 m on each side, under `angle`."""
    turn = math.radians(angle)
    start = (500.0 - 200.0 * math.cos(turn), -200.0 * math.sin(turn))
    rail = line()
    road = line(
        "road",
        length=400.0,
        start=start,
        heading_deg=angle,
        grade=grade,
        level=level - grade * 0.2,
        mode=Mode.ROAD_SERVICE,
    )
    records = () if protection is None else (CrossingRecord("x", "d", "road", protection, width),)
    return view_of(
        rail,
        road,
        objects=() if objects is None else objects(rail),
        line_speeds={} if speed is None else {"d": speed},
        crossing_records=records,
        **fields,
    )


CROSSINGS = [
    ("crossing.speed", {"speed": 160.0}, {"speed": 161.0}, 161.0, "error"),
    (
        "crossing.protection",
        {"speed": 60.0, "protection": CROSSES},
        {"speed": 61.0, "protection": CROSSES},
        61.0,
        "error",
    ),
    ("crossing.angle", {"angle": 75.0}, {"angle": 74.99}, 74.99, "warning"),
    ("crossing.angle", {"angle": 105.0}, {"angle": 105.01}, 74.99, "warning"),
    ("crossing.road_width", {"width": 5.0}, {"width": 4.999}, 4.999, "warning"),
    ("crossing.road_gradient", {"grade": 30.0}, {"grade": -30.001}, 30.001, "warning"),
]


@pytest.mark.parametrize(("check", "at", "beyond", "value", "severity"), CROSSINGS)
def test_a_level_crossing_at_and_beyond_each_limit(check, at, beyond, value, severity):
    assert found(_crossing(**at), check) == []
    issue = one(_crossing(**beyond), check, severity)
    assert issue.value == pytest.approx(value, abs=1e-6)
    assert (issue.s_from, issue.s_to) == pytest.approx((500.0, 500.0), abs=1e-6)
    assert issue.objects == ("road", "d") and issue.args["road"] == "road"


@pytest.mark.parametrize(
    ("role", "held"),
    [("", 1), ("cross_multi", 1), ("light", 1), ("barrier_arm", 1), ("gate", 1), ("ramp", 0)],
)
def test_only_what_protects_a_crossing_is_held_to_the_distance(role, held):
    def objects(rail: Evaluation) -> tuple[CheckObject, ...]:
        part = upright("part", rail.alignment, 505.0, -1.8, size=(1.0, 0.2, 1.0), group="x")
        return (dataclasses.replace(part, role=role),)

    assert len(found(_crossing(objects=objects), "crossing.equipment_distance")) == held


@pytest.mark.parametrize("beyond", [False, True])
def test_the_distance_of_a_crossings_equipment_from_the_track(beyond):
    limit = HEAVY["crossing.equipment_distance.min"]

    def objects(rail: Evaluation) -> tuple[CheckObject, ...]:
        deck = across("deck", rail, 500.0, (6.0, 6.0, 0.2), base=-0.2, group="x")
        arm = upright("arm", rail.alignment, 505.0, -(limit - MM * beyond), size=(6.0, 0.2, 1.0), group="x")
        stranger = upright("mast", rail.alignment, 520.0, 3.0)
        return (deck, arm, stranger)

    view = _crossing(objects=objects)
    if not beyond:
        assert found(view, "crossing.equipment_distance") == []
        return
    issue = one(view, "crossing.equipment_distance", "warning")
    assert issue.objects == ("arm", "d") and issue.value == pytest.approx(limit - MM)


@pytest.mark.parametrize(
    ("protection", "count"), [(None, 1), ("", 1), (CROSSES, 1), (LIGHTS, 0), (BARRIERS, 0)]
)
def test_the_protection_a_fast_line_needs(protection, count):
    issues = found(_crossing(speed=100.0, protection=protection), "crossing.protection")
    assert len(issues) == count


def test_a_crossing_without_a_line_speed_is_not_held_to_a_speed():
    view = _crossing(speed=None, protection=None)
    assert found(view, "crossing.speed") == [] and found(view, "crossing.protection") == []


def test_a_road_that_bridges_the_track_is_no_level_crossing():
    assert found(_crossing(speed=200.0, level=106.0), "crossing.speed") == []


def test_a_crossing_no_rule_placed_takes_the_width_of_its_roads_section():
    widths = {"road": (WidthSpan(0.0, 150.0, 7.0), WidthSpan(150.0, 400.0, 4.5))}
    issue = one(_crossing(protection=None, widths=widths), "crossing.road_width", "warning")
    assert issue.value == 4.5
    assert found(_crossing(protection=None), "crossing.road_width") == []


# --- trams and trolleybuses -----------------------------------------------------------------------------

TRAM = Mode.LIGHT_RAIL_TRAM


@pytest.mark.parametrize(
    ("mode", "day", "limit"),
    [
        (TRAM, BEFORE, 80.0),
        (TRAM, FROM, 90.0),
        (Mode.TROLLEYBUS, BEFORE, 120.0),
        (Mode.TROLLEYBUS, FROM, 120.0),
    ],
)
def test_the_gradient_of_trams_and_trolleybuses_on_either_side_of_its_date(mode, day, limit):
    assert found(view_of(line(grade=limit, mode=mode)), "gradient.max", day) == []
    issue = one(view_of(line(grade=limit + MM, mode=mode)), "gradient.max", "error", day)
    assert issue.limit == pytest.approx(limit)
    dated = mode is TRAM and day == FROM
    assert issue.rule == ("dated.2027-01-01.gradient.max" if dated else "gradient.max")


def test_the_spacing_the_radius_and_the_platforms_of_trams():
    def pair(n: float) -> StaticView:
        return view_of(line("a", mode=TRAM), line("b", n=n, mode=TRAM))

    assert found(pair(3.0), "track_spacing.min") == []
    assert one(pair(2.998), "track_spacing.min", "error").value == pytest.approx(2.998)
    assert found(view_of(bend(25.0, mode=TRAM)), "radius.min") == []
    assert one(view_of(bend(24.999, mode=TRAM)), "radius.min", "warning").limit == 25.0
    ev = line(mode=TRAM)
    for check, good, bad in (
        ("platform.edge_height", (1.35, 0.24), (1.35, 0.241)),
        ("platform.edge_height", (1.35, 0.16), (1.35, 0.159)),
        ("platform.edge_offset", (1.35, 0.2), (1.349, 0.2)),
    ):
        assert found(view_of(ev, objects=(_platform(*good),)), check) == []
        one(view_of(ev, objects=(_platform(*bad),)), check, "warning")


# --- without the limits ---------------------------------------------------------------------------------


def _busy() -> StaticView:
    """A document that breaks every rule here at once."""

    def objects(rail: Evaluation) -> tuple[CheckObject, ...]:
        waiting = upright("f", rail.alignment, 250.0, 1.1, base=0.1)
        return (_platform(1.0, 0.1), waiting, upright("m", rail.alignment, 700.0, 1.0))

    return _crossing(
        angle=40.0, grade=70.0, speed=170.0, protection=CROSSES, width=2.0, objects=objects,
        stations={"d": ((0.0, 1000.0),)}, categories={"d": "siding"},
    )  # fmt: skip


@pytest.mark.parametrize("pack", [None, example_pack()], ids=["no pack", "an example pack"])
def test_a_pack_without_the_limits_runs_none_of_the_checks_and_names_none(pack):
    optional = {check.id for check in checks() if check.optional}
    assert len(optional) == 34  # 18 of a building, 7 of the cables (T-317), 9 of the drainage (T-330)
    result = run(_busy(), pack)
    assert not {issue.check for issue in result.issues} & optional
    assert not {entry.check for entry in result.not_checked} & optional


def test_the_same_document_breaks_most_of_them_with_the_czech_pack():
    broken = {issue.check for issue in run(_busy(), packs()).issues}
    assert {
        "crossing.speed",
        "crossing.protection",
        "crossing.angle",
        "crossing.road_width",
        "crossing.road_gradient",
        "platform.edge_height",
        "platform.edge_offset",
        "platform.safe_strip",
        "free_space.obstacle",
        "track_end.buffer_stop",
    } <= broken
