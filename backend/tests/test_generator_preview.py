"""T-193's additions to the placement reads: `generator.preview` shows exactly the instances
`generator.create` makes for the same inputs and writes nothing; it is coalesced like `object.preview`;
`object.preview` turns and holds a track placement for the gizmo; and `catalogue.list` carries what a
thumbnail draws."""

from __future__ import annotations

import math

import numpy as np
import pytest

from coypu_design.placement.errors import GENERATOR_KIND
from coypu_design.placement.snap import Track
from coypu_kernel.lrs import frames
from coypu_protocol.messages import ErrorCode
from coypu_server import placement_scene
from fixtures.synthetic.placement import bend_session, call, ok, refused, rows_of
from fixtures.synthetic.systems import rule_params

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
        rows_of(instance_blobs),
    )
    shown = _by_slot(preview["groups"], {slot: slot for slot in preview["slots"]}, rows_of(preview_blobs))
    assert len(shown) == len(drawn) > 0
    assert shown.keys() == drawn.keys()
    for key, row in shown.items():
        assert np.array_equal(row, drawn[key]), key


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


async def test_a_rule_generator_preview_is_refused_with_its_key_and_writes_nothing():
    """Integration 7: `generator.preview` shows an array or a scatter (T-193). A rule generator's spec (T-197)
    is refused with `placement.generator_kind`, not an internal error, and nothing is written."""
    session, design_id = await bend_session()
    revision = session.project.revision
    params = {**rule_params("example_catenary", [(design_id, 100.0, 900.0)]), "seq": 1}
    error = await refused(session, "generator.preview", params)
    assert (error.code, error.key) == (ErrorCode.BAD_PARAMS, GENERATOR_KIND)
    assert session.project.revision == revision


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
    row = rows_of(blobs)[group["first"] + group["object_ids"].index(placed["object_id"])]
    assert np.array_equal(row, rows_of(held_blobs)[0])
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
