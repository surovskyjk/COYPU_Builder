"""T-193's additions to the placement reads: `generator.preview` shows exactly the instances
`generator.create` makes for the same inputs and writes nothing; it is coalesced like `object.preview`;
`object.preview` turns and holds a track placement for the gizmo; and `catalogue.list` carries what a
thumbnail draws."""

from __future__ import annotations

import math

import msgspec
import numpy as np
import pytest

from coypu_design.placement.errors import GENERATOR_KIND
from coypu_design.placement.snap import Track
from coypu_design.systems.layout import LIMIT_MISSING, SIGNAL_BEFORE_START, STATION_RANGE
from coypu_kernel.lrs import frames
from coypu_protocol.messages import ErrorCode
from coypu_server import placement_scene
from fixtures.synthetic.junctions import place
from fixtures.synthetic.placement import bend_session, call, instance_rows, ok, refused, rows_of
from fixtures.synthetic.systems import activate, design, new_project, objects, rule_params
from test_network_derived import TURNOUT

TABLE = [{"radius_min_m": 0.0, "spacing_m": 45.0}, {"radius_min_m": 2000.0, "spacing_m": 60.0}]


def _array(design_id: str) -> dict:
    return {
        "kind": "array",
        "alignment": design_id,
        "s_from": 100.0,
        "s_to": 1500.0,
        "spacing": TABLE,
        "side": -1,
        "offset_y": 3.2,
    }


def _scatter() -> dict:
    e0, n0 = -740000.0, -1040000.0
    square = [
        [e0 + 100.0, n0 - 300.0],
        [e0 + 220.0, n0 - 300.0],
        [e0 + 220.0, n0 - 180.0],
        [e0 + 100.0, n0 - 180.0],
    ]
    return {"kind": "scatter", "polygon": square, "density_per_ha": 40.0, "min_distance_m": 4.0, "seed": 7}


def _assert_same_transforms(row: np.ndarray, other: np.ndarray) -> None:
    """The rotations are the same bits; a translation agrees to 0.5 mm, two float32 half-ULPs at 4 km."""
    assert np.array_equal(row[:, :3], other[:, :3])
    assert np.allclose(row[:, 3], other[:, 3], rtol=0.0, atol=5e-4)


def _by_slot(
    groups: list[dict], slot_of: dict[str, str], rows: np.ndarray
) -> dict[tuple[str, str], np.ndarray]:
    """Each row of `rows` by (slot, mesh key). `slot_of` maps a group's member to its slot."""
    found: dict[tuple[str, str], np.ndarray] = {}
    for group in groups:
        members = group.get("slots") or group.get("object_ids")
        for offset, member in enumerate(members):
            found[(slot_of[member], group["mesh_key"])] = rows[group["first"] + offset]
    return found


async def _preview_then_create(session, kind: str, ref: str, spec: dict) -> None:
    preview, preview_blobs = await call(
        session, "generator.preview", {"kind": kind, "ref": ref, "spec": spec, "seq": 1}
    )
    assert preview["superseded"] is False
    created = await ok(session, "generator.create", {"kind": kind, "ref": ref, "spec": spec})
    listed = await ok(session, "object.list", {"generator": created["generator_id"]})
    slot_of = {entry["id"]: entry["slot"] for entry in listed["objects"]}
    assert sorted(slot_of.values()) == sorted(preview["slots"])
    instances, instance_blobs = await call(session, "object.instances", {})
    drawn = _by_slot(
        [
            {**group, "object_ids": [i for i in group["object_ids"] if i in slot_of]}
            for group in instances["groups"]
        ],
        slot_of,
        instance_rows(instances, instance_blobs),
    )
    shown = _by_slot(preview["groups"], {slot: slot for slot in preview["slots"]}, rows_of(preview_blobs))
    assert len(shown) == len(drawn) > 0
    assert shown.keys() == drawn.keys()
    for key, row in shown.items():
        _assert_same_transforms(row, drawn[key])


async def test_an_array_preview_is_exactly_what_the_create_makes():
    """The array with a spacing table: every slot's transforms of the preview equal `object.instances` of the
    objects `generator.create` made, bit for bit, and the preview wrote nothing."""
    session, design_id = await bend_session()
    await _preview_then_create(session, "array", "catenary_mast_assembly", _array(design_id))


async def test_a_scatter_preview_is_exactly_what_the_create_makes():
    session, _design_id = await bend_session()
    await _preview_then_create(session, "scatter", "tree_simple", _scatter())


async def test_a_preview_writes_nothing():
    session, design_id = await bend_session()
    revision = session.project.revision
    rows = dict(session.project.design)
    await ok(
        session,
        "generator.preview",
        {"kind": "array", "ref": "signal_post", "spec": _array(design_id), "seq": 4},
    )
    assert session.project.revision == revision
    assert dict(session.project.design) == rows


async def test_a_superseded_generator_preview_is_answered_without_work():
    session, design_id = await bend_session()
    session.project.placement.generator_seq = 9
    reply, blobs = await call(
        session,
        "generator.preview",
        {"kind": "array", "ref": "signal_post", "spec": _array(design_id), "seq": 3},
    )
    assert reply["superseded"] is True and not blobs
    newest, newest_blobs = await call(
        session,
        "generator.preview",
        {"kind": "array", "ref": "signal_post", "spec": _array(design_id), "seq": 9},
    )
    assert newest["superseded"] is False and len(rows_of(newest_blobs)) == len(newest["slots"])


async def test_a_generator_preview_is_refused_as_the_create_is():
    session, _design_id = await bend_session()
    error = await refused(
        session,
        "generator.preview",
        {"kind": "array", "ref": "signal_post", "spec": _array("nope"), "seq": 1},
    )
    assert error.code == ErrorCode.NOT_FOUND


async def test_a_rule_preview_is_exactly_what_the_create_makes():
    """T-198: `generator.preview` runs a rule spec as `generator.create` does. Every slot's transforms of the
    preview equal `object.instances` of the objects the create made, bit for bit, masts and wires alike."""
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    params = rule_params("example_catenary", [(design_id, 100.0, 1400.0)])
    await _preview_then_create(session, "rule", "", params["spec"])


async def test_a_rule_preview_writes_nothing_and_names_what_it_could_not_place():
    """A crossing whose barrier would fall off the road: the preview names the slot in `not_placed`, exactly
    as the create's reply does, and nothing is written."""
    session = await new_project()
    rail = await design(session, "Rail", [(0.0, 0.0, None), (600.0, 0.0, None)], "heavy_rail")
    road = await design(session, "Road", [(300.0, -3.0, None), (300.0, 200.0, None)], "road_service")
    await activate(session, "heavy_rail")
    params = rule_params("example_crossing", [(rail, 0.0, 600.0)], road=road)
    revision, rows = session.project.revision, dict(session.project.design)
    preview = await ok(session, "generator.preview", {**params, "seq": 1})
    assert session.project.revision == revision and dict(session.project.design) == rows
    created = await ok(session, "generator.create", params)
    (missing,) = preview["not_placed"]
    assert missing["key"] == STATION_RANGE and missing["slot"] == f"barrier@{rail}+{road}:before"
    assert [msgspec.to_builtins(item) for item in preview["not_placed"]] == [
        msgspec.to_builtins(item) for item in created["not_placed"]
    ]
    assert sorted(preview["slots"]) == sorted(objects(session, created["generator_id"]))


async def test_a_rule_preview_is_refused_with_the_key_the_create_gets():
    """Without an active pack the rule lacks its limits: the preview is refused with `rule.limit_missing` and
    its arguments, as the create is, and a parallel road with `rule.no_intersection`. Nothing is written."""
    session, design_id = await bend_session()
    params = rule_params("example_catenary", [(design_id, 100.0, 900.0)])
    revision = session.project.revision
    previewed = await refused(session, "generator.preview", {**params, "seq": 1})
    created = await refused(session, "generator.create", params)
    assert previewed.key == created.key == LIMIT_MISSING
    assert previewed.message_args == created.message_args and previewed.message_args["mode"] == "heavy_rail"
    wrong_kind = await refused(session, "generator.preview", {**params, "kind": "array", "seq": 2})
    assert wrong_kind.key == GENERATOR_KIND
    assert session.project.revision == revision


async def test_a_superseded_rule_preview_is_answered_without_work():
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    session.project.placement.generator_seq = 9
    params = rule_params("example_catenary", [(design_id, 100.0, 900.0)])
    reply, blobs = await call(session, "generator.preview", {**params, "seq": 3})
    assert reply["superseded"] is True and not blobs


async def test_a_signals_rule_spec_previews_its_posts_and_names_the_signals_it_could_not_place():
    """Integration 8: T-197 Part B's signals rule through T-198's rule-spec preview. On a 600 m straight, a
    turnout whose toe lies 300 m in gets a post per route 200 m back from the toe; one 100 m in would put
    them before the track's start, so the preview names both in `not_placed` with `rule.signal_before_start`
    and the station they would have had. Nothing is written, and the create makes exactly the previewed
    posts."""
    session = await new_project()
    rail = await design(session, "Rail", [(0.0, 0.0, None), (600.0, 0.0, None)], "heavy_rail")
    signalled = await place(session, TURNOUT, rail, 300.0, hand="left")
    early = await place(session, TURNOUT, rail, 100.0, hand="left")
    await activate(session, "heavy_rail")
    params = rule_params("example_signals", [(rail, 0.0, 600.0)])
    revision, rows = session.project.revision, dict(session.project.design)
    preview, blobs = await call(session, "generator.preview", {**params, "seq": 1})
    assert session.project.revision == revision and dict(session.project.design) == rows
    posts = sorted(f"signal@{signalled['junction_id']}/turnout:{k}" for k in (0, 1))
    assert sorted(preview["slots"]) == posts
    assert len(rows_of(blobs)) == len(posts)
    missing = sorted(preview["not_placed"], key=lambda item: item["slot"])
    assert [(item["slot"], item["key"]) for item in missing] == [
        (f"signal@{early['junction_id']}/turnout:{k}", SIGNAL_BEFORE_START) for k in (0, 1)
    ]
    for item in missing:
        assert item["args"]["design"] == rail
        assert abs(item["args"]["station"] - (100.0 - 200.0)) <= 1e-9
    created = await ok(session, "generator.create", params)
    found = objects(session, created["generator_id"])
    assert sorted(found) == posts
    assert all(abs(found[slot]["placement"]["s"] - (300.0 - 200.0)) <= 1e-9 for slot in posts)
    assert [msgspec.to_builtins(item) for item in missing] == sorted(
        (msgspec.to_builtins(item) for item in created["not_placed"]), key=lambda item: item["slot"]
    )


async def test_the_preview_turns_and_holds_a_track_placement():
    """`heading` turns the snapped placement; `keep_y` and `keep_z` hold the offset and height while the
    station follows the pointer, and the ghost is posed at the held values."""
    session, design_id = await bend_session()
    alignment = placement_scene.alignment_of(session.project, design_id)
    track = Track(design_id, alignment)
    fr = frames(track.alignment, np.array([800.0]))
    heading, origin = float(fr.heading[0]), fr.origin[0]
    pointer = {
        "e": float(origin[0]) - 6.0 * math.sin(heading),
        "n": float(origin[1]) + 6.0 * math.cos(heading),
    }
    params = {"ref": "catenary_mast_h", "pointer": {**pointer, "h": 0.0}, "seq": 1}
    plain, plain_blobs = await call(session, "object.preview", params)
    held, held_blobs = await call(
        session, "object.preview", {**params, "seq": 2, "heading": 0.25, "keep_y": 3.0, "keep_z": 0.5}
    )
    assert plain["placement"]["y"] == pytest.approx(6.0, abs=1e-6)
    assert held["placement"]["s"] == plain["placement"]["s"]
    assert held["placement"]["y"] == 3.0 and held["placement"]["z"] == 0.5
    assert held["placement"]["heading_offset"] == pytest.approx(plain["placement"]["heading_offset"] + 0.25)
    assert held["y"] == plain["y"]
    placed = await ok(session, "object.place", {"ref": "catenary_mast_h", "placement": held["placement"]})
    instances, blobs = await call(session, "object.instances", {})
    group = next(g for g in instances["groups"] if placed["object_id"] in g["object_ids"])
    row = instance_rows(instances, blobs)[group["first"] + group["object_ids"].index(placed["object_id"])]
    _assert_same_transforms(row, rows_of(held_blobs)[0])
    assert not np.array_equal(row, rows_of(plain_blobs)[0])


async def test_the_preview_keeps_a_station_and_turns_a_world_item():
    session, design_id = await bend_session()
    alignment = placement_scene.alignment_of(session.project, design_id)
    fr = frames(alignment, np.array([600.0]))
    origin = fr.origin[0]
    pointer = {"e": float(origin[0]) + 1.0, "n": float(origin[1]) + 1.0, "h": 0.0}
    kept = await ok(
        session, "object.preview", {"ref": "signal_post", "pointer": pointer, "keep_s": 612.5, "seq": 1}
    )
    assert kept["placement"]["s"] == 612.5
    free = {"e": -739000.0, "n": -1041000.0, "h": 5.0}
    world = await ok(
        session,
        "object.preview",
        {"ref": "fence_panel", "pointer": free, "snap": {"track": False}, "heading": 0.5, "seq": 2},
    )
    assert world["placement"]["kind"] == "world"
    assert world["placement"]["yaw"] == pytest.approx(0.5)
    error = await refused(
        session, "object.preview", {"ref": "fence_panel", "pointer": free, "heading": math.inf, "seq": 3}
    )
    assert error.code == ErrorCode.BAD_PARAMS


async def test_the_catalogue_carries_what_a_thumbnail_draws():
    """Each entry: one mesh key per flattened instance, each served by `object.mesh`, and one 12-number
    transform per key in Godot axes about the entry's origin; an assembly's parts are stacked up its y."""
    session, _design_id = await bend_session()
    listed = await ok(session, "catalogue.list", {})
    entries = {entry["name"]: entry for entry in listed["entries"]}
    for entry in entries.values():
        assert len(entry["mesh_keys"]) == len(entry["instance_transforms"]) > 0, entry["name"]
        assert all(len(row) == 12 for row in entry["instance_transforms"])
    single = entries["bollard"]
    assert single["instance_transforms"][0] == pytest.approx([1, 0, 0, 0, 0, 0, 1, 0, 0, -1, 0, 0])
    mesh = await ok(session, "object.mesh", {"key": single["mesh_keys"][0]})
    assert mesh["vertex_count"] > 0
    mast = entries["catenary_mast_assembly"]
    assert len(mast["mesh_keys"]) >= 2
    heights = [row[7] for row in mast["instance_transforms"]]
    assert max(heights) > min(heights)
