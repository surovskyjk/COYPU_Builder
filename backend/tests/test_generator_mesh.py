"""T-198, criterion 2 (the backend half): `generator.mesh` draws a platform swept along its edge.

A platform over a curved, canted range of Kralupy's design is swept from its section's extrusion profile
along `platform.edge`: at 50 stations the swept edge equals `platform.edge` to 1e-9 in float64, on the left
and on the right (where the section is turned by π and its profile mirrored). The reply has `junction.mesh`'s
blob layout: each chunk tile-local in Godot axes, its triangles clockwise from outside. Any other generator is
refused with `generator.no_swept_mesh`."""

from __future__ import annotations

import numpy as np
import pytest

from coypu_design.systems import platform
from coypu_kernel.crs import points_to_godot
from coypu_kernel.lrs import frames
from coypu_model.anchor import LrsAnchor
from coypu_protocol.messages import ErrorCode
from coypu_server import placement_scene, rule_meshes
from coypu_server.placement_scene import Library
from fixtures.synthetic.placement import bend_session, call, kralupy, ok, refused
from fixtures.synthetic.systems import activate, objects, rule_params

EDITED_PI = 4  # a Kralupy curve of R about 364 m: its arc runs from about 3521 to 3751 m
CANT_MM = 100.0
RANGE = (3540.0, 3740.0)
STATIONS = 50


async def _platform(tmp_path, side: int):
    """Kralupy with cant on the curve of `EDITED_PI` and a platform over `RANGE` on `side`: the session, the
    design's id, the generator's id and its one section object."""
    session, design_id = await kralupy(tmp_path / "platform.coypub")
    await activate(session, "heavy_rail")
    edit = {"kind": "set_cant", "pi_index": EDITED_PI, "cant_mm": CANT_MM}
    await ok(session, "design.edit", {"design_id": design_id, "edit": edit})
    created = await ok(
        session, "generator.create", rule_params("example_platform", [(design_id, *RANGE)], side=side)
    )
    ((_key, section),) = objects(session, created["generator_id"]).items()
    return session, design_id, created["generator_id"], section


def _anchor(design_id: str, section: dict) -> LrsAnchor:
    place = section["placement"]
    return LrsAnchor(design_id, place["s"], place["y"], place["z"], place["heading_offset"])


def _profile(session) -> np.ndarray:
    item = Library(session.project).parsed(Library(session.project).named(("item",), "platform_section"))
    (extrusion,) = item.resolve({"width": 4.0}).primitives
    return np.asarray(extrusion.profile, dtype=np.float64)


@pytest.mark.parametrize("side", [1, -1])
async def test_the_swept_edge_equals_the_platform_edge_at_50_stations(tmp_path, side):
    """Criterion 2: the section swept at 50 stations of a curved, canted range holds, at each station, a
    vertex equal to `platform.edge` there to 1e-9 in float64 (it is exactly that point)."""
    session, design_id, _generator_id, section = await _platform(tmp_path, side)
    alignment = placement_scene.alignment_of(session.project, design_id)
    anchor = _anchor(design_id, section)
    length = section["parameters"]["length"]
    low, high = platform.extent(anchor, length)
    assert (low, high) == pytest.approx(RANGE, abs=1e-9)
    stations = np.linspace(low, high, STATIONS)
    cant = frames(alignment, stations).cant_mm
    assert cant.max() == pytest.approx(CANT_MM) and np.abs(frames(alignment, stations).curvature).min() > 0.0
    vertices, _normals, _uvs, _indices = rule_meshes.swept_section(
        alignment, anchor, length, _profile(session), (0.0, 0.0), stations
    )
    edge = platform.edge(alignment, anchor, length, stations)
    k = 2 * len(_profile(session))  # every corner is sharp, so it stands twice in a ring
    rings = vertices[: STATIONS * k].reshape(STATIONS, k, 3)
    nearest = np.min(np.linalg.norm(rings - edge[:, None, :], axis=2), axis=1)
    assert np.max(nearest) <= 1e-9
    # the edge is the same profile point of every ring, and the section lies away from the track
    column = int(np.argmin(np.linalg.norm(rings[0] - edge[0], axis=1)))
    assert np.max(np.linalg.norm(rings[:, column] - edge, axis=1)) <= 1e-9
    fr = frames(alignment, stations)
    across = np.einsum("ijk,ik->ij", rings - fr.origin[:, None, :], fr.left)
    assert np.all(side * across >= side * anchor.y - 1e-9)


@pytest.mark.parametrize("side", [1, -1])
async def test_the_mesh_reply_is_tile_local_and_wound_clockwise_from_outside(tmp_path, side):
    """The reply: one chunk naming the section's object; its vertices, moved by `tile_origin`, hold the edge
    at every swept station in Godot axes (float32); every triangle faces the way its vertex normals do when
    read clockwise (Godot's front face)."""
    session, design_id, generator_id, section = await _platform(tmp_path, side)
    reply, blobs = await call(session, "generator.mesh", {"id": generator_id})
    (chunk,) = reply["chunks"]
    assert chunk["object_id"] == section["id"] and chunk["slot"] == f"platform@{design_id}"
    assert list(reply["materials"]) == ["concrete"]
    vertices = np.asarray(blobs["vertices_0"], dtype=np.float64).reshape(-1, 3)
    normals = np.asarray(blobs["normals_0"], dtype=np.float64).reshape(-1, 3)
    indices = np.asarray(blobs["indices_0"]).reshape(-1, 3)
    assert len(vertices) == chunk["vertex_count"] and indices.size == chunk["index_count"]
    assert np.asarray(blobs["material_0"]).shape == (len(indices),)
    assert np.asarray(blobs["uvs_0"]).reshape(-1, 2).shape == (len(vertices), 2)
    assert np.max(np.abs(vertices)) < 1000.0  # tile-local

    alignment = placement_scene.alignment_of(session.project, design_id)
    anchor = _anchor(design_id, section)
    length = section["parameters"]["length"]
    stations = rule_meshes.section_stations(alignment, *platform.extent(anchor, length))
    edge = points_to_godot(platform.edge(alignment, anchor, length, stations), session.project.base_point)
    shown = vertices + np.asarray(chunk["tile_origin"])
    nearest = np.min(np.linalg.norm(shown[None, :, :] - edge[:, None, :], axis=2), axis=1)
    assert np.max(nearest) <= 2e-3

    a, b, c = vertices[indices[:, 0]], vertices[indices[:, 1]], vertices[indices[:, 2]]
    facing = -np.cross(b - a, c - a)  # clockwise as seen from outside: the right-hand normal points in
    mean = normals[indices].sum(axis=1)
    assert np.all(np.einsum("ij,ij->i", facing, mean) > 0.0)


async def test_a_platforms_faces_are_flat(tmp_path):
    """T-300: every vertex normal of the drawn platform is the normal of each triangle it belongs to, so the
    top meets the wall in a sharp edge, however the track turns and rolls under it."""
    session, _design_id, generator_id, _section = await _platform(tmp_path, 1)
    _reply, blobs = await call(session, "generator.mesh", {"id": generator_id})
    vertices = np.asarray(blobs["vertices_0"], dtype=np.float64).reshape(-1, 3)
    normals = np.asarray(blobs["normals_0"], dtype=np.float64).reshape(-1, 3)
    indices = np.asarray(blobs["indices_0"]).reshape(-1, 3)
    a, b, c = vertices[indices[:, 0]], vertices[indices[:, 1]], vertices[indices[:, 2]]
    facing = -np.cross(b - a, c - a)
    facing /= np.linalg.norm(facing, axis=1, keepdims=True)
    cosine = np.einsum("ijk,ik->ij", normals[indices], facing)
    assert cosine.min() > 0.999


async def test_another_generator_has_no_swept_mesh():
    """A catenary generator and an array are refused with `generator.no_swept_mesh`; an unknown id is not
    found."""
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    catenary = await ok(
        session, "generator.create", rule_params("example_catenary", [(design_id, 100.0, 900.0)])
    )
    array = await ok(
        session,
        "generator.create",
        {
            "kind": "array",
            "ref": "signal_post",
            "spec": {
                "kind": "array",
                "alignment": design_id,
                "s_from": 100.0,
                "s_to": 400.0,
                "spacing": 50.0,
            },
        },
    )
    for generator_id in (catenary["generator_id"], array["generator_id"]):
        error = await refused(session, "generator.mesh", {"id": generator_id})
        assert (error.code, error.key) == (ErrorCode.BAD_PARAMS, rule_meshes.NO_SWEPT_MESH)
    missing = await refused(session, "generator.mesh", {"id": "nope"})
    assert missing.code == ErrorCode.NOT_FOUND


async def test_a_platform_on_a_deleted_design_draws_nothing_and_the_mesh_follows_an_edit(tmp_path):
    """The swept mesh is read again after an edit: a PI drag through the range moves the drawn edge with the
    track. A platform whose design was deleted has no chunk."""
    session, design_id, generator_id, _section = await _platform(tmp_path, 1)
    _before, blobs = await call(session, "generator.mesh", {"id": generator_id})
    design = await ok(session, "design.get", {"design_id": design_id})
    pi = design["pis"][EDITED_PI]
    edit = {"kind": "move_pi", "index": EDITED_PI, "e": pi["e"] - 40.0, "n": pi["n"]}
    await ok(session, "design.edit", {"design_id": design_id, "edit": edit})
    after, moved = await call(session, "generator.mesh", {"id": generator_id})
    assert len(after["chunks"]) == 1
    assert not np.array_equal(np.asarray(blobs["vertices_0"]), np.asarray(moved["vertices_0"]))
    ((_key, section),) = objects(session, generator_id).items()
    alignment = placement_scene.alignment_of(session.project, design_id)
    anchor = _anchor(design_id, section)
    length = section["parameters"]["length"]
    stations = rule_meshes.section_stations(alignment, *platform.extent(anchor, length))
    edge = points_to_godot(platform.edge(alignment, anchor, length, stations), session.project.base_point)
    shown = np.asarray(moved["vertices_0"], dtype=np.float64).reshape(-1, 3) + np.asarray(
        after["chunks"][0]["tile_origin"]
    )
    assert np.max(np.min(np.linalg.norm(shown[None] - edge[:, None], axis=2), axis=1)) <= 2e-3
    await ok(session, "design.delete", {"design_id": design_id})
    gone, gone_blobs = await call(session, "generator.mesh", {"id": generator_id})
    assert len(gone["chunks"]) == 0 and not gone_blobs
