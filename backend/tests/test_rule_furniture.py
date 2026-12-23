"""T-286, criterion 2: the furniture of a platform by rule.

On a 100 m platform every position follows `s_k = a + (k + 0.5) · L / n` with `n = max(1, round(L / every))`,
nothing lies nearer the edge than its limit, on the left and on the right, on a straight and on canted curved
track, and no two items stand in each other. The furniture runs again with its platform: longer, moved, on
the other side, wider, dragged, deleted, and each is one undo step."""

from __future__ import annotations

import math
from dataclasses import replace
from importlib import resources

import numpy as np
import pytest

from coypu_design.checks.clash import CLASH
from coypu_design.checks.clearance import GAUGE
from coypu_design.placement.item import load_item
from coypu_design.placement.pose import lrs_pose
from coypu_design.placement.primitives import item_mesh
from coypu_design.systems import RuleInputs, RuleSpec, TrackRange, layout, load_layout, run_rule
from coypu_design.systems.engine import Obstacle, PlatformRange, RoleShape
from coypu_design.systems.layout import RuleError
from coypu_kernel.lrs import frames
from coypu_model.anchor import LrsAnchor
from coypu_server import placement_scene
from coypu_server.platform_obstacles import merged
from fixtures.synthetic.placement import bend_design, bend_session, kralupy, ok, refused, saved
from fixtures.synthetic.systems import activate, by_role, objects, rule_params

NAME = "example_platform_furniture"
CLEARANCE = 1.0  # edge_clearance of the example
MARGIN = 3.0
EVERY = {"shelter": 50.0, "light": 25.0, "clock": 100.0, "display": 50.0, "bench": 25.0, "bin": 25.0}
OFFSET = {"shelter": 2.0, "light": 2.0, "clock": 2.4, "display": 2.0, "bench": 2.4, "bin": 2.4}
WIDTH = 4.0
EDGE = 1.7
HEIGHT = 0.5


def _layout(*changes: tuple[str, str]):
    text = (resources.files("coypu_design.systems") / "catalogue" / f"{NAME}.yaml").read_bytes().decode()
    for old, new in changes:
        assert old in text
        text = text.replace(old, new)
    return load_layout(text, source=NAME)


def _box(length: float, depth: float, y_from: float = 0.0, follows: str = "level") -> RoleShape:
    reach = (-length / 2, length / 2, y_from, y_from + depth)
    return RoleShape(follows, *reach, reach)


SMALL = {role: _box(0.4, 0.4) for role in layout.FURNITURE_ROLES}


def _all_near(values, wanted: float) -> bool:
    return len(values) > 0 and max(abs(value - wanted) for value in values) <= 1e-9


def _run(
    side: int = 1,
    width: float = WIDTH,
    shapes=None,
    rule=None,
    parameters=None,
    platform: tuple[float, float] = (100.0, 200.0),
    tracks=((100.0, 200.0),),
    standing=(),
):
    alignment = bend_design()[1].alignment
    spec = RuleSpec("r", tuple(TrackRange("d", a, b) for a, b in tracks), side)
    stands = PlatformRange("d", side, *platform, EDGE, HEIGHT, width)
    return alignment, run_rule(
        rule or _layout(),
        RuleInputs(
            spec,
            {"d": alignment},
            {"d": "heavy_rail"},
            {},
            parameters or {},
            platforms=(stands,),
            shapes=SMALL if shapes is None else shapes,
            standing=standing,
        ),
    )


def _only(role: str):
    """The example rule with one role."""
    text = (resources.files("coypu_design.systems") / "catalogue" / f"{NAME}.yaml").read_bytes().decode()
    head, tail = text.split("places:\n")
    places, end = tail.split("limits:")
    kept = "".join(line + "\n" for line in places.splitlines() if line.startswith(f"  {role}:"))
    return load_layout(f"{head}places:\n{kept}limits:{end}", source=role)


@pytest.mark.parametrize("role", layout.FURNITURE_ROLES)
def test_on_a_100_m_platform_each_role_stands_by_the_formula(role):
    """Mutant: `k / n` in place of `(k + 0.5) / n` puts the first item at the platform's end."""
    _alignment, run = _run(rule=_only(role))
    count = max(1, round(100.0 / EVERY[role]))
    assert not run.not_placed and len(run.slots) == count
    for k in range(count):
        anchor = run.slots[f"{role}@d:{k}"].placement
        assert anchor.s == pytest.approx(100.0 + (k + 0.5) * 100.0 / count, abs=1e-9)
        assert anchor.y == pytest.approx(EDGE + OFFSET[role], abs=1e-9)
        assert anchor.z == pytest.approx(HEIGHT, abs=1e-9)
        assert anchor.heading_offset == 0.0


def test_all_roles_together_keep_a_gap_and_the_first_of_each_keeps_its_place():
    _alignment, run = _run()
    assert not run.not_placed
    assert len(run.slots) == sum(round(100.0 / every) for every in EVERY.values())
    for k in range(2):
        assert run.slots[f"shelter@d:{k}"].placement.s == pytest.approx(125.0 + 50.0 * k)
    floor = [(item.placement.s, item.placement.y) for item in run.slots.values()]
    for i, (s, y) in enumerate(floor):
        for other_s, other_y in floor[i + 1 :]:
            assert abs(s - other_s) >= 0.7 - 1e-9 or abs(y - other_y) >= 0.7 - 1e-9


def test_an_offset_below_the_clearance_is_raised_to_it():
    """Mutant: the offset taken as it is lets the bench stand 0.2 m from the edge."""
    _alignment, run = _run(rule=_only("bench"), parameters={"bench_offset": 0.2})
    assert _all_near([item.placement.y for item in run.slots.values()], EDGE + CLEARANCE)


def test_the_reach_of_the_whole_item_keeps_the_distance_not_its_foot():
    lamp = RoleShape("level", -0.2, 0.2, -1.3, 0.2, (-0.2, 0.2, -0.2, 0.2))
    _alignment, run = _run(rule=_only("light"), shapes={"light": lamp})
    assert run.slots["light@d:0"].placement.y == pytest.approx(EDGE + 2.0 + 1.3)


def test_on_the_right_the_furniture_mirrors_and_faces_the_track():
    _alignment, left = _run()
    _alignment, right = _run(side=-1)
    assert set(left.slots) == set(right.slots)
    for key in ("shelter@d:0", "light@d:1", "clock@d:0"):
        a, b = left.slots[key].placement, right.slots[key].placement
        assert (b.y, b.heading_offset) == (pytest.approx(-a.y), math.pi)


def test_a_platform_too_narrow_for_an_item_leaves_it_out_with_the_reason():
    _alignment, run = _run(width=3.0, shapes={**SMALL, "shelter": _box(4.0, 1.6)})
    missed = {item.slot: item for item in run.not_placed}
    assert set(missed) == {"shelter@d:0", "shelter@d:1"}
    assert missed["shelter@d:0"].key == layout.PLATFORM_TOO_NARROW
    assert missed["shelter@d:0"].args["width"] == 3.0
    assert missed["shelter@d:0"].args["needed"] == pytest.approx(3.6)
    assert any(key.startswith("bench@") for key in run.slots)


def test_a_short_platform_gets_one_of_each_and_says_what_has_no_place():
    shapes = {**SMALL, "shelter": _box(4.0, 0.4)}
    _alignment, run = _run(platform=(100.0, 110.0), shapes=shapes)
    assert {key for key in run.slots if key.startswith("shelter")} == {"shelter@d:0"}
    reasons = {item.key for item in run.not_placed}
    assert reasons <= {layout.FURNITURE_BLOCKED}
    assert len(run.slots) + len(run.not_placed) == 6
    for item in run.slots.values():
        assert 100.0 + MARGIN <= item.placement.s - 0.2 + 1e-9
        assert item.placement.s + 0.2 <= 110.0 - MARGIN + 1e-9


def _beside(s_from: float, s_to: float, near: float = 0.0, far: float = WIDTH, side: int = 1) -> Obstacle:
    """What stands on the platform from `near` to `far` off its edge."""
    return Obstacle("d", s_from, s_to, side * (EDGE + near), side * (EDGE + far))


@pytest.mark.parametrize("side", [1, -1])
@pytest.mark.parametrize(
    ("low", "high", "want"),
    [
        (112.4, 112.5, 113.0),
        (112.4, 114.0, 111.9),
        (108.0, 117.0, 117.5),
        (108.0, 117.2, 107.5),
        (106.0, 118.0, 118.5),
    ],
)
def test_an_item_moves_along_past_what_stands_in_its_place(side, low, high, want):
    """A bench's first place is 112.5 m, 25 m apart from the next: it goes to the nearer free place, 0.3 m
    clear of the obstacle and half its own 0.4 m."""
    run = _run(rule=_only("bench"), side=side, standing=(_beside(low, high, side=side),))[1]
    assert not run.not_placed
    assert run.slots["bench@d:0"].placement.s == pytest.approx(want, abs=1e-9)
    assert run.slots["bench@d:1"].placement.s == pytest.approx(137.5, abs=1e-9)


def test_an_item_with_no_free_place_within_half_its_spacing_is_left_out_with_the_reason():
    """Mutant: without the limit the first bench goes to 126.5 m."""
    run = _run(rule=_only("bench"), standing=(_beside(100.0, 126.0),))[1]
    (missed,) = run.not_placed
    assert (missed.slot, missed.key) == ("bench@d:0", layout.FURNITURE_BLOCKED)
    assert missed.args == {"within": pytest.approx(12.5), "station": pytest.approx(112.5)}
    assert len(run.slots) == 3


def test_what_stands_clear_across_or_on_another_design_moves_nothing():
    clear = (_beside(100.0, 200.0, 0.0, 2.0), _beside(100.0, 200.0, 3.2, 4.0), _beside(100.0, 200.0, side=-1))
    other = (replace(_beside(100.0, 200.0), design="e"),)
    for standing in (clear, other):
        run = _run(rule=_only("bench"), standing=standing)[1]
        assert [item.placement.s for item in run.slots.values()] == pytest.approx(
            [112.5, 137.5, 162.5, 187.5]
        )


def test_the_parts_of_a_railing_are_one_obstacle_and_two_posts_of_a_canopy_are_two():
    bars = [(0.1 * k, 0.1 * k + 0.02, 1.0, 1.05) for k in range(20)]
    assert merged(bars) == [(0.0, pytest.approx(1.92), 1.0, 1.05)]
    posts = [(0.0, 0.2, 1.0, 1.2), (8.0, 8.2, 1.0, 1.2)]
    assert merged(posts[::-1]) == posts


@pytest.mark.parametrize(
    ("change", "key"),
    [
        ({"tracks": ((300.0, 400.0),)}, layout.PLATFORM_MISSING),
        ({"parameters": {"bench_every": 0.0}}, layout.PARAMETER),
        ({"parameters": {"bench_every": 0.01}}, layout.INPUTS),
        ({"shapes": {}}, layout.INPUTS),
        ({"tracks": ((100.0, 150.0), (150.0, 200.0))}, layout.INPUTS),
    ],
)
def test_a_run_refuses_with_its_key(change, key):
    with pytest.raises(RuleError) as caught:
        _run(**change)
    assert caught.value.key == key


def test_the_range_picks_the_platform_it_lies_on():
    alignment = bend_design()[1].alignment
    platforms = (
        PlatformRange("d", 1, 100.0, 200.0, EDGE, HEIGHT, WIDTH),
        PlatformRange("d", 1, 400.0, 460.0, EDGE, 0.3, WIDTH),
        PlatformRange("d", -1, 380.0, 500.0, EDGE, 0.9, WIDTH),
    )
    spec = RuleSpec("r", (TrackRange("d", 190.0, 450.0),), 1)
    inputs = RuleInputs(spec, {"d": alignment}, {"d": "heavy_rail"}, {}, platforms=platforms, shapes=SMALL)
    run = run_rule(_only("bench"), inputs)
    assert _all_near([item.placement.z for item in run.slots.values()], 0.3)
    with pytest.raises(RuleError) as caught:
        run_rule(_only("bench"), replace(inputs, platforms=platforms[2:]))
    assert caught.value.key == layout.PLATFORM_MISSING


# --- in a project -------------------------------------------------------------------------------------------


async def _furnished(session, design_id, s_from=100.0, s_to=200.0, side=1):
    platform = await ok(
        session,
        "generator.create",
        rule_params("example_platform", [(design_id, s_from, s_to)], side=side),
    )
    furniture = await ok(
        session, "generator.create", rule_params(NAME, [(design_id, s_from, s_to)], side=side)
    )
    return platform["generator_id"], furniture


def _points(session, generator_id):
    """Every point of each generated object, in project coordinates, by slot."""
    project = session.project
    pairs = [pair for pair in placement_scene.objects_of(project) if pair[1].generator == generator_id]
    shown = placement_scene.scene(project, pairs)
    library = placement_scene.Library(project)
    found = {}
    for index, (_row, record) in enumerate(pairs):
        item = library.parsed(library.record(record.ref))
        points = item_mesh(item.resolve({})).positions
        world = shown.worlds[index]
        found[record.slot] = points @ world[:3, :3].T + world[:3, 3]
    return found


def _plan_distance(alignment, point, s) -> float:
    fr = frames(alignment, np.array([s]))
    heading = float(fr.heading[0])
    d = point[:2] - fr.origin[0, :2]
    return float(-d[0] * math.sin(heading) + d[1] * math.cos(heading))


@pytest.mark.parametrize("side", [1, -1])
async def test_nothing_stands_nearer_the_edge_than_its_limit_on_a_canted_curve(tmp_path, side):
    """On Kralupy's 364 m curve with 100 mm of cant: every point of every item keeps its offset from the
    platform's edge in plan, and the feet stand on the platform's surface."""
    session, design_id = await kralupy(tmp_path / "curve.coypub")
    await activate(session, "heavy_rail")
    cant = {"kind": "set_cant", "pi_index": 4, "cant_mm": 100.0}
    await ok(session, "design.edit", {"design_id": design_id, "edit": cant})
    _platform, made = await _furnished(session, design_id, 3580.0, 3680.0, side)
    assert not made["not_placed"]
    alignment = placement_scene.alignment_of(session.project, design_id)
    stations = np.arange(3575.0, 3685.0, 0.05)
    fr = frames(alignment, stations)
    edge = fr.origin + side * EDGE * fr.left + HEIGHT * fr.up
    found = objects(session, made["generator_id"])
    for slot, points in _points(session, made["generator_id"]).items():
        role = slot.split("@")[0]
        s = found[slot]["placement"]["s"]
        plan = np.linalg.norm(points[:, None, :2] - edge[None, abs(stations - s) < 8.0, :2], axis=2)
        assert plan.min() >= OFFSET[role] - 2e-3, (slot, plan.min())
        assert plan.min() <= OFFSET[role] + 0.03
        assert all(side * _plan_distance(alignment, point, s) > EDGE for point in points[::50])
        place = found[slot]["placement"]
        anchor = LrsAnchor(design_id, s, place["y"], place["z"], place["heading_offset"])
        foot = lrs_pose(alignment, anchor, "level")[:3, 3]
        at = frames(alignment, np.array([s]))
        assert float((foot - at.origin[0]) @ at.up[0]) == pytest.approx(HEIGHT, abs=1e-5)


async def test_the_furniture_runs_again_with_its_platform_and_each_is_one_undo_step(tmp_path):
    path = tmp_path / "furniture.coypub"
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    platform, made = await _furnished(session, design_id)
    furniture = made["generator_id"]
    before = objects(session, furniture)
    assert len(by_role(before, "shelter")) == 2
    file = await saved(session, path)

    def spec(s_from, s_to, side=1):
        return {
            "id": platform,
            "spec": rule_params("example_platform", [(design_id, s_from, s_to)], side=side)["spec"],
        }

    # longer: more of each, the first keep their identity
    await ok(session, "generator.set", spec(100.0, 300.0))
    longer = objects(session, furniture)
    assert len(by_role(longer, "shelter")) == 4 and len(by_role(longer, "bench")) == 8
    assert longer["shelter@" + design_id + ":0"]["guid"] == before["shelter@" + design_id + ":0"]["guid"]
    await ok(session, "history.undo")
    assert await saved(session, path) == file

    # moved clear of its old place, to the other side, and higher
    await ok(session, "generator.set", {**spec(400.0, 500.0, -1), "parameters": {"height_above_rail": 0.3}})
    moved = by_role(objects(session, furniture), "shelter")
    assert [item["placement"]["s"] for item in moved] == [pytest.approx(425.0), pytest.approx(475.0)]
    assert all(item["placement"]["y"] < 0.0 for item in moved)
    assert _all_near([item["placement"]["z"] for item in moved], 0.3)
    await ok(session, "history.undo")
    assert await saved(session, path) == file

    # deleted: the furniture is kept and flagged, and comes back with the platform
    await ok(session, "generator.delete", {"id": platform})
    row, record = next(
        pair for pair in placement_scene.generators_of(session.project) if pair[0].id == furniture
    )
    assert record.flags == (layout.PLATFORM_MISSING,)
    assert set(objects(session, furniture)) == set(before)
    await ok(session, "history.undo")
    assert await saved(session, path) == file


async def test_a_dragged_bench_stays_on_its_track_and_a_dragged_platform_takes_its_furniture():
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    platform, made = await _furnished(session, design_id)
    furniture = made["generator_id"]
    bench = by_role(objects(session, furniture), "bench")[0]
    delta = {"kind": "lrs", "ds": 1.5}
    await ok(session, "object.move", {"ids": [bench["id"]], "delta": delta})
    dragged = by_role(objects(session, furniture), "bench")[0]
    assert dragged["placement"]["s"] == pytest.approx(bench["placement"]["s"] + 1.5)
    ((_slot, section),) = objects(session, platform).items()
    await ok(session, "object.move", {"ids": [section["id"]], "delta": {"kind": "lrs", "ds": 10.0}})
    found = objects(session, furniture)
    assert [item["placement"]["s"] for item in by_role(found, "shelter")] == [
        pytest.approx(135.0),
        pytest.approx(185.0),
    ]
    assert by_role(found, "bench")[0]["placement"]["s"] == dragged["placement"]["s"]


@pytest.mark.parametrize("side", [1, -1])
async def test_furniture_keeps_clear_of_what_stands_on_the_platform_already(side):
    """A mast, a railing, a sign and a chamber's cover on the platform before its furniture: none clashes with
    it, a tactile strip moves nothing, and a rerun changes nothing."""
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    params = rule_params("example_platform", [(design_id, 100.0, 200.0)], side=side)
    await ok(session, "generator.create", params)
    furniture = rule_params(NAME, [(design_id, 100.0, 200.0)], side=side)
    free = await ok(session, "generator.create", furniture)
    before = objects(session, free["generator_id"])
    await ok(session, "generator.delete", {"id": free["generator_id"]})
    turn = 0.0 if side == 1 else math.pi

    async def stand(ref, s, across, up=0.0):
        at = {"kind": "lrs", "alignment_id": design_id, "s": s, "y": side * (EDGE + across), "z": HEIGHT + up}
        reply = await ok(session, "object.place", {"ref": ref, "placement": {**at, "heading_offset": turn}})
        return reply["object_id"]

    await stand("tactile_strip", 150.0, 1.5, -HEIGHT)
    same = await ok(session, "generator.create", furniture)
    kept = objects(session, same["generator_id"])
    assert {k: v["placement"] for k, v in kept.items()} == {k: v["placement"] for k, v in before.items()}
    await ok(session, "generator.delete", {"id": same["generator_id"]})

    bench = before[f"bench@{design_id}:1"]["placement"]["s"]
    stood = {await stand("catenary_mast_h", 112.5, 2.6), await stand("railing", bench, 2.6)}
    stood |= {await stand("cable_chamber", 187.5, 2.6)}
    made = await ok(session, "generator.create", furniture)
    found = objects(session, made["generator_id"])
    moved = {key for key in found if found[key]["placement"]["s"] != before[key]["placement"]["s"]}
    assert {f"bench@{design_id}:0", f"bench@{design_id}:1", f"bench@{design_id}:3"} <= moved
    assert {item["key"] for item in made["not_placed"]} <= {layout.FURNITURE_BLOCKED}
    own = {item["id"] for item in found.values()}
    issues = made["checks"]["issues_in_span"]
    clashes = [set(issue["objects"]) for issue in issues if issue["check"] == CLASH.id]
    assert not [pair for pair in clashes if pair & own and pair & stood]
    again = await ok(session, "generator.set", {"id": made["generator_id"], "parameters": {}})
    assert (again["updated"], again["created"], again["deleted"]) == (0, 0, 0)


async def test_furniture_without_a_platform_is_refused_and_changes_nothing():
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    revision = session.project.revision
    error = await refused(session, "generator.create", rule_params(NAME, [(design_id, 100.0, 200.0)]))
    assert error.key == layout.PLATFORM_MISSING
    assert session.project.revision == revision


async def test_another_rule_still_refuses_a_definition_that_stands_in_the_world():
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    params = rule_params("example_platform", [(design_id, 100.0, 200.0)])
    params["spec"]["inputs"]["places"] = {"section": "bench"}
    error = await refused(session, "generator.create", params)
    assert error.key == "placement.anchoring"


def test_what_the_example_places_faces_the_track():
    """Each front is the item's −y: the bench's back and the shelter's rear wall lie on +y."""
    folder = resources.files("coypu_design.placement") / "catalogue"
    for name in ("bench_with_back", "platform_shelter"):
        mesh = item_mesh(load_item((folder / f"{name}.yaml").read_text("utf-8"), source=name).resolve())
        top = mesh.positions[(mesh.positions[:, 2] > 0.7) & (mesh.positions[:, 2] < 2.0)]
        assert top[:, 1].mean() > 0.05, name


async def test_the_furniture_and_the_default_trackside_items_raise_no_gauge_or_clash_issue():
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    _platform, furniture = await _furnished(session, design_id)
    replies = [furniture]
    for k, ref in enumerate(("point_machine", "hand_lever", "rail_lubricator", "fouling_point_marker")):
        placement = {"kind": "lrs", "alignment_id": design_id, "s": 230.0 + 15.0 * k}
        placement["y"] = 1.9 if ref == "fouling_point_marker" else 0.0
        replies.append(await ok(session, "object.place", {"ref": ref, "placement": placement}))
    for reply in replies:
        assert not [i for i in reply["checks"]["issues_in_span"] if i["check"] in (GAUGE.id, CLASH.id)]
