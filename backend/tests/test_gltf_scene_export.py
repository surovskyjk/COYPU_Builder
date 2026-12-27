"""The glTF scene export through the server (ADR 0028 §6, T-228): a bend with a mast and a 50-mast array
read back, the entities' identity against the IFC mapping, a track chunk and a mast against the wire meshes
to a millimetre, a track 15 km from the base point, determinism across undo and redo, the refusals with
their keys, and the drift check of `shared/materials.json` against the client's material definitions."""

from __future__ import annotations

import asyncio
import fnmatch
import json
import math
import os
import re
import statistics
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from scipy.spatial import cKDTree
from websockets.asyncio.client import connect

from coypu_io_mesh import gltf_scene as gltf
from coypu_io_model.gltf import read_bytes
from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import decode_frame, encode_frame
from coypu_protocol.messages import Envelope, ErrorCode
from coypu_server.app import serve
from fixtures.synthetic.placement import kralupy, ok
from fixtures.synthetic.project_wire import KRALUPY_COYPU, LAS_BOX, _write_las
from fixtures.synthetic.systems import activate, rule_params
from fixtures.synthetic.terrain import sample_irregular
from test_document_edits import Wire
from test_gltf_writer import _accessor_data, _check_structure, _parse
from timing_budget import assert_within_budget, measuring

REPO = Path(__file__).resolve().parents[2]
MATERIALS = REPO / "shared" / "materials.json"
CLIENT = REPO / "client" / "addons"
MM = 1e-3
BEND_PIS = (
    (0.0, 0.0, None),
    (1000.0, 0.0, 2000.0),
    (2000.0, 500.0, 2000.0),
    (3000.0, 500.0, 500.0),
    (3700.0, 1200.0, None),
)
BEND_VPIS = [{"station": 0.0, "height": 200.0}, {"station": 3000.0, "height": 200.0}]
MAST = "catenary_mast_assembly"


async def _bend(origin: tuple[float, float] = (-740000.0, -1040000.0)) -> tuple[Wire, str]:
    """A project whose base point is `origin`, with the synthetic bend as a design at `origin`."""
    wire = Wire()
    e0, n0 = origin
    await wire.ok(
        "project.new", {"crs": "EPSG:5514", "base_point": {"easting": e0, "northing": n0, "height": 200.0}}
    )
    created = await wire.ok(
        "design.create",
        {
            "name": "Bend",
            "pis": [{"e": e0 + e, "n": n0 + n, "radius": r} for e, n, r in BEND_PIS],
            "vpis": BEND_VPIS,
        },
    )
    return wire, created["design_id"]


def _lrs(design_id: str, s: float, y: float = 3.0) -> dict[str, Any]:
    return {"kind": "lrs", "alignment_id": design_id, "s": s, "y": y}


def _nearest_gap(points: np.ndarray, reference: np.ndarray) -> float:
    """The largest distance from a reference point to the nearest point of `points`."""
    distances, _ = cKDTree(points).query(reference)
    return float(np.max(distances))


async def _export(wire: Wire, path: Path, **params: Any) -> dict[str, Any]:
    return await wire.ok("gltf.export", {"path": str(path), **params})


def _part_meshes(document: dict[str, Any], index: int) -> list[int]:
    """The mesh indices under node `index`, in order: its own and its children's."""
    node = document["nodes"][index]
    own = [node["mesh"]] if "mesh" in node else []
    for child in node.get("children", []):
        own += _part_meshes(document, child)
    return own


def _normals_agreement(document: dict[str, Any], binary: bytes) -> tuple[int, int]:
    """The triangles of every mesh with normals whose geometric normal agrees with the vertex normals, and the
    number of such triangles with a usable normal: a clockwise-wound layer would count against this."""
    agree = total = 0
    for mesh in document["meshes"]:
        primitive = mesh["primitives"][0]
        if "NORMAL" not in primitive["attributes"]:
            continue
        positions = _accessor_data(document, binary, primitive["attributes"]["POSITION"]).astype(np.float64)
        normals = _accessor_data(document, binary, primitive["attributes"]["NORMAL"]).astype(np.float64)
        triangles = _accessor_data(document, binary, primitive["indices"]).reshape(-1, 3).astype(np.int64)
        a, b, c = positions[triangles[:, 0]], positions[triangles[:, 1]], positions[triangles[:, 2]]
        face = np.cross(b - a, c - a)
        vertex = normals[triangles].sum(axis=1)
        keep = np.linalg.norm(face, axis=1) * np.linalg.norm(vertex, axis=1) > 1e-12
        agree += int(np.sum(np.einsum("ij,ij->i", face[keep], vertex[keep]) > 0.0))
        total += int(np.count_nonzero(keep))
    return agree, total


async def _track_chunk_zero(wire: Wire, design_id: str) -> tuple[np.ndarray, np.ndarray]:
    """The wire's chunk 0 of the design: its tile origin, and its vertices in Godot axes relative to the base
    point."""
    reply, blobs, _events = await wire.call(
        "alignment.track_mesh", {"alignment_id": design_id, "chunk_index": 0}
    )
    assert reply.type == "res", reply.error
    origin = np.asarray(reply.result["chunks"][0]["tile_origin"], dtype=np.float64)
    vertices = [
        np.asarray(blobs[name], dtype=np.float64).reshape(-1, 3)
        for name in blobs
        if name.startswith("vertices_0_")
    ]
    return origin, np.concatenate(vertices) + origin


def _rotation_of(quaternion: list[float]) -> np.ndarray:
    x, y, z, w = quaternion
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )


async def test_a_bend_with_a_mast_and_a_fifty_mast_array_is_a_valid_glb(tmp_path):
    wire, design_id = await _bend()
    await wire.ok("object.place", {"ref": MAST, "placement": _lrs(design_id, 100.0)})
    await wire.ok(
        "generator.create",
        {
            "kind": "array",
            "ref": MAST,
            "spec": {
                "kind": "array",
                "alignment": design_id,
                "s_from": 200.0,
                "s_to": 3200.0,
                "spacing": 60.0,
                "offset_y": 3.0,
            },
        },
    )
    out = tmp_path / "bend.glb"
    result = await _export(wire, out)
    assert result["bytes"] == out.stat().st_size
    assert {"tracks", "objects"} <= set(result["layers"])
    document = _check_structure(out.read_bytes())
    groups = [document["nodes"][index]["name"] for index in document["nodes"][0]["children"]]
    assert groups.index("tracks") < groups.index("objects")
    masts = [node for node in document["nodes"] if node.get("extras", {}).get("item") == MAST]
    assert len(masts) >= 51, f"the placed mast and the array's 50, got {len(masts)}"
    parts_meshes = {
        frozenset(
            document["nodes"][i]["mesh"] for i in node.get("children", []) if "mesh" in document["nodes"][i]
        )
        for node in masts
    }
    assert len(parts_meshes) == 1, "every mast is built from the same item meshes"
    assert result["meshes"] == len(document["meshes"])
    extras = masts[0]["extras"]
    assert set(extras) >= {"id", "global_id", "kind", "status", "stage", "wbs", "lineage", "item", "ref"}
    asset = document["asset"]["extras"]
    assert set(asset) >= {"crs", "base_point", "project", "variant", "revision", "exporter"}
    assert asset["crs"] == "EPSG:5514"
    assert asset["exporter"]["name"] == "COYPU Builder"
    stored = [
        sum(document["accessors"][primitive["indices"]]["count"] // 3 for primitive in mesh["primitives"])
        for mesh in document["meshes"]
    ]
    assert result["triangles"] == sum(stored), "the stat counts each stored triangle once"
    instanced = sum(stored[node["mesh"]] for node in document["nodes"] if "mesh" in node)
    assert read_bytes(out.read_bytes()).triangle_count == instanced, "the reader counts each instance"


async def test_entity_global_ids_equal_the_ifc_mapping(tmp_path):
    wire, design_id = await _bend()
    await wire.ok("object.place", {"ref": MAST, "placement": _lrs(design_id, 100.0)})
    out = tmp_path / "ids.glb"
    await _export(wire, out)
    document, _binary = _parse(out.read_bytes())
    entities = [node["extras"] for node in document["nodes"] if node.get("extras", {}).get("global_id")]
    assert len(entities) >= 2, "the track and the mast"
    mapping = await wire.ok("ifc.mapping", {"ids": [entity["id"] for entity in entities]})
    by_id = {entry["id"]: entry["global_id"] for entry in mapping["entries"]}
    for entity in entities:
        assert entity["global_id"] == by_id[entity["id"]]


async def test_a_track_chunk_matches_the_wire_mesh_to_a_millimetre(tmp_path):
    wire, design_id = await _bend()
    out = tmp_path / "track.glb"
    await _export(wire, out)
    data = out.read_bytes()
    document = _check_structure(data)
    track = next(
        node for node in document["nodes"] if node.get("extras", {}).get("id") == str(uuid.UUID(design_id))
    )
    chunk_node = document["nodes"][track["children"][0]]
    assert chunk_node["extras"]["kind"] == "track_chunk" and chunk_node["extras"]["chunk"] == 0
    origin, wire_points = await _track_chunk_zero(wire, design_id)
    assert np.allclose(np.asarray(chunk_node["translation"]), origin, rtol=0, atol=MM)
    assert _nearest_gap(read_bytes(data).positions, wire_points) <= MM


async def test_a_mast_matches_its_wire_instance_to_a_millimetre(tmp_path):
    wire, design_id = await _bend()
    placed = await wire.ok("object.place", {"ref": MAST, "placement": _lrs(design_id, 500.0)})
    out = tmp_path / "mast.glb"
    await _export(wire, out)
    document = _check_structure(out.read_bytes())
    object_id = str(uuid.UUID(placed["object_id"]))
    node = next(n for n in document["nodes"] if n.get("extras", {}).get("id") == object_id)
    parts = [document["nodes"][i] for i in node["children"]] if node.get("children") else [node]
    reply, blobs, _events = await wire.call("object.instances", {})
    assert reply.type == "res", reply.error
    rows = np.frombuffer(blobs["transforms"], dtype="<f4").reshape(-1, 3, 4).astype(np.float64)
    wire_parts = []
    for group in reply.result["groups"]:
        origin = np.asarray(group["origin"], dtype=np.float64)
        for offset, oid in enumerate(group["object_ids"]):
            if oid == object_id:
                row = rows[group["first"] + offset]
                wire_parts.append((row[:, :3], row[:, 3] + origin))
    assert len(wire_parts) == len(parts) > 0
    for part in parts:
        translation = np.asarray(part["translation"], dtype=np.float64)
        rotation = _rotation_of(part.get("rotation", [0.0, 0.0, 0.0, 1.0]))
        assert any(
            np.allclose(translation, t, rtol=0, atol=MM) and np.allclose(rotation, r, rtol=0, atol=1e-6)
            for r, t in wire_parts
        ), "a part of the mast is not at its wire instance"


async def test_a_track_far_from_the_base_point_keeps_its_vertices_under_1024_m(tmp_path):
    wire = Wire()
    await wire.ok(
        "project.new",
        {"crs": "EPSG:5514", "base_point": {"easting": -740000.0, "northing": -1040000.0, "height": 200.0}},
    )
    e0, n0 = -740000.0 - 15000.0, -1040000.0
    created = await wire.ok(
        "design.create",
        {
            "name": "Far",
            "pis": [{"e": e0 + e, "n": n0 + n, "radius": r} for e, n, r in BEND_PIS],
            "vpis": BEND_VPIS,
        },
    )
    out = tmp_path / "far.glb"
    await _export(wire, out)
    document = _check_structure(out.read_bytes())
    for accessor in document["accessors"]:
        if accessor["type"] == "VEC3" and "min" in accessor:
            assert max(abs(v) for v in accessor["max"] + accessor["min"]) <= gltf.MAX_LOCAL_M
    origin, wire_points = await _track_chunk_zero(wire, created["design_id"])
    assert np.max(np.abs(origin)) > 10000.0, "the track is about 15 km from the base point"
    assert _nearest_gap(read_bytes(out.read_bytes()).positions, wire_points) <= MM


async def test_the_export_is_byte_identical_twice_and_after_an_undo_and_redo(tmp_path):
    wire, design_id = await _bend()
    await wire.ok("object.place", {"ref": MAST, "placement": _lrs(design_id, 100.0)})
    first, second = tmp_path / "a.glb", tmp_path / "b.glb"
    await _export(wire, first)
    await _export(wire, second)
    assert first.read_bytes() == second.read_bytes()
    await wire.ok("object.place", {"ref": MAST, "placement": _lrs(design_id, 900.0)})
    placed = tmp_path / "placed.glb"
    await _export(wire, placed)
    await wire.ok("history.undo")
    undone = tmp_path / "undone.glb"
    await _export(wire, undone)
    await wire.ok("history.redo")
    redone = tmp_path / "redone.glb"
    await _export(wire, redone)
    assert undone.read_bytes() == first.read_bytes(), "undo restores the export before the edit"
    assert redone.read_bytes() == placed.read_bytes(), "redo repeats the export after the edit"
    assert placed.read_bytes() != first.read_bytes()


@pytest.mark.parametrize("length_m", [250.0, 250.0 + 1e-10, 251.0])
async def test_a_track_a_hair_longer_than_a_chunk_exports_with_no_empty_mesh(tmp_path, length_m):
    """T-254 contract 9 (F279): a straight 250 m, 250 m + 1e-10 m and 251 m long exports, and every mesh of
    the file has triangles. The chunker folds a remainder shorter than its sampling step (`TRACK_SPACING_M`,
    1 m) into the last chunk."""
    wire = Wire()
    e0, n0 = -1000.0, -1000.0
    await wire.ok(
        "project.new", {"crs": "EPSG:5514", "base_point": {"easting": e0, "northing": n0, "height": 200.0}}
    )
    created = await wire.ok(
        "design.create",
        {
            "name": "Straight",
            "pis": [{"e": e0, "n": n0, "radius": None}, {"e": e0 + length_m, "n": n0, "radius": None}],
            "vpis": [{"station": 0.0, "height": 200.0}, {"station": length_m, "height": 200.0}],
        },
    )
    design_id = created["design_id"]
    out = tmp_path / "straight.glb"
    await _export(wire, out)
    document = _check_structure(out.read_bytes())
    chunks = [node for node in document["nodes"] if node.get("extras", {}).get("kind") == "track_chunk"]
    assert len(chunks) == (2 if length_m > 250.0 + 0.5 else 1), design_id
    counts = [
        document["accessors"][primitive["indices"]]["count"]
        for mesh in document["meshes"]
        for primitive in mesh["primitives"]
    ]
    assert counts and min(counts) >= 3, counts


async def test_refusals_carry_their_keys(tmp_path):
    wire, _design_id = await _bend()
    good = tmp_path / "good.glb"
    await _export(wire, good)
    cases = [
        ({"path": str(tmp_path / "notes.txt")}, ErrorCode.BAD_PARAMS, "gltf.path_suffix"),
        ({"path": str(good)}, ErrorCode.BAD_PARAMS, "gltf.overwrite_refused"),
        (
            {"path": str(tmp_path / "x.glb"), "layers": ["no-such-layer"]},
            ErrorCode.BAD_PARAMS,
            "gltf.unsupported_layer",
        ),
        (
            {"path": str(tmp_path / "y.glb"), "variant": "no-such-variant"},
            ErrorCode.NOT_FOUND,
            "gltf.unknown_variant",
        ),
        (
            {"path": str(tmp_path / "z.glb"), "extent": {"box": [10.0, 0.0, 0.0, 10.0]}},
            ErrorCode.BAD_PARAMS,
            "gltf.bad_extent",
        ),
        (
            {"path": str(tmp_path / "s.glb"), "sun": {"direction": [0.0, 0.0, 0.0], "illuminance_lux": 1.0}},
            ErrorCode.BAD_PARAMS,
            "gltf.bad_sun",
        ),
        ({"path": "relative.glb"}, ErrorCode.BAD_PARAMS, "output.path_not_absolute"),
    ]
    for params, code, key in cases:
        reply, _blobs, _events = await wire.call("gltf.export", params)
        assert (reply.type, reply.error.code, reply.error.key) == ("err", code, key), params
    assert not (tmp_path / "x.glb").exists()


def _floats(text: str) -> list[float]:
    return [float(value) for value in text.split(",")]


def _wire_layer_drift(table: dict[str, Any]) -> list[str]:
    """The corridor surfaces' colours and the context and water constants against the table's entries."""

    def check(name: str, colour: str, roughness: float) -> list[str]:
        entry = table.get(name)
        if (
            entry is None
            or not colour
            or not np.allclose(entry["base_colour"][:3], _floats(colour), atol=1e-9)
        ):
            return [name]
        return [] if entry["roughness"] == roughness else [name]

    corridor = (CLIENT / "coypu_viewport/scene/corridor/corridor_surfaces.gd").read_text(encoding="utf-8")
    block = re.search(r"const _COLOURS := \{(.*?)\}", corridor, re.S)
    problems: list[str] = []
    for code, colour in re.findall(r'"([a-z_]+)": Color\(([^)]*)\)', block.group(1) if block else ""):
        problems += check(f"CorridorMaterial_{code}_Current", colour, 1.0)
    default = re.search(r"const _DEFAULT_COLOUR := Color\(([^)]*)\)", corridor)
    problems += check("CorridorMaterial_Default_Current", default.group(1) if default else "", 1.0)
    context = (CLIENT / "coypu_viewport/scene/context/context_materials.gd").read_text(encoding="utf-8")
    for const, key in (
        ("WALL_COLOUR", "building_wall"),
        ("ROOF_COLOUR", "building_roof"),
        ("CANOPY_COLOUR", "canopy"),
        ("CANOPY_EDGE_COLOUR", "canopy_edge"),
    ):
        found = re.search(rf"const {const} := Color\(([^)]*)\)", context)
        problems += check(key, found.group(1) if found else "", 0.9)
    water = (CLIENT / "coypu_viewport/scene/context/water_material.gd").read_text(encoding="utf-8")
    for const, key in (("WATER_COLOUR", "water"), ("WATERCOURSE_COLOUR", "watercourse")):
        found = re.search(rf"const {const} := Color\(([^)]*)\)", water)
        problems += check(key, found.group(1) if found else "", 0.2)
    if "ROUGHNESS = 0.2;" not in water:
        problems.append("water")
    return problems


def _drift_problems(table_doc: dict[str, Any]) -> list[str]:
    """Each material of the shared table that differs from the client definition it names."""
    table = {m["name"]: m for m in table_doc["materials"]}
    problems: list[str] = []
    track = (CLIENT / "coypu_viewport/scene/track/track_materials.gd").read_text(encoding="utf-8")
    for name, colour, metallic, roughness in re.findall(
        r'_build\("([A-Za-z_]+)",\s*Color\(([^)]*)\),\s*([\d.]+),\s*([\d.]+)\)', track
    ):
        entry = table.get(name)
        if entry is None or not np.allclose(entry["base_colour"][:3], _floats(colour), atol=1e-9):
            problems.append(name)
        elif entry["metallic"] != float(metallic) or entry["roughness"] != float(roughness):
            problems.append(name)
    terrain = (CLIENT / "coypu_viewport/scene/terrain/terrain_material.gd").read_text(encoding="utf-8")
    colour = re.search(r"const NEUTRAL_COLOUR := Color\(([^)]*)\)", terrain)
    entry = table.get("TerrainMaterial_Neutral")
    if colour is None or entry is None or not np.allclose(entry["base_colour"][:3], _floats(colour.group(1))):
        problems.append("TerrainMaterial_Neutral")
    elif "ROUGHNESS = 1.0" not in terrain or entry["roughness"] != 1.0:
        problems.append("TerrainMaterial_Neutral")
    objects = (CLIENT / "coypu_library/object_meshes.gd").read_text(encoding="utf-8")
    surfaces = {
        name: _floats(values) for name, values in re.findall(r'"([a-z_]+)": Vector3\(([^)]*)\)', objects)
    }
    for name, colour in re.findall(r'"([a-z_]+)": Color\(([^)]*)\)', objects):
        entry = table.get(f"ObjectMaterial_{name}")
        rgba = [*_floats(colour), 1.0][:4]
        metallic, roughness, emission = surfaces.pop(name, (0.0, 0.85, 0.0))
        light = [value * min(emission, 1.0) for value in rgba[:3]]
        if (
            entry is None
            or not np.allclose(entry["base_colour"], rgba, atol=1e-9)
            or not np.allclose([entry["metallic"], entry["roughness"]], [metallic, roughness], atol=1e-9)
            or not np.allclose(entry.get("emissive", (0.0, 0.0, 0.0)), light, atol=1e-6)
            or entry.get("emissive_strength", 1.0) != max(emission, 1.0)
        ):
            problems.append(f"ObjectMaterial_{name}")
    problems.extend(f"ObjectMaterial_{name}" for name in surfaces)  # a surface without a colour
    default = re.search(r"const DEFAULT_COLOUR := Color\(([^)]*)\)", objects)
    entry = table.get("ObjectMaterial_Default")
    if (
        default is None
        or entry is None
        or not np.allclose(entry["base_colour"][:3], _floats(default.group(1)))
    ):
        problems.append("ObjectMaterial_Default")
    return problems + _wire_layer_drift(table)


def test_shared_materials_match_the_client_definitions():
    table_doc = json.loads(MATERIALS.read_text(encoding="utf-8"))
    assert _drift_problems(table_doc) == []


PALETTE = (
    *(
        f"paint_{colour}"
        for colour in "white black red blue yellow green orange grey dark_grey brown".split(" ")
    ),
    *(f"retro_{colour}" for colour in "white yellow red blue".split(" ")),
    *("galvanised", "cast_iron", "aluminium", "glass", "plastic_black", "porcelain", "rubber"),
    *(f"lamp_{colour}" for colour in "red yellow green blue white off".split(" ")),
)


def test_the_palette_of_the_items_is_in_every_table():
    """T-273, contract 4: each documented name is in the shared table, has a family or stands on the fallback
    list of the look and of the render, and is listed in the placement contract. A lamp glows, `lamp_off` does
    not, and glass is see-through in the export."""
    table = {m["name"]: m for m in json.loads(MATERIALS.read_text(encoding="utf-8"))["materials"]}
    look = json.loads((CLIENT / "coypu_viewport/view_looks/presentation_materials.json").read_bytes())
    documented = (REPO / "docs" / "data-contracts" / "placement.md").read_text(encoding="utf-8")
    patterns = [p for entry in look["families"].values() for p in entry["patterns"]] + look["fallback"]
    for name in PALETTE:
        assert f"ObjectMaterial_{name}" in table, name
        assert any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns), name
        assert f"`{name}`" in documented, name
    glowing = {name for name in PALETTE if max(table[f"ObjectMaterial_{name}"].get("emissive", [0.0])) >= 0.5}
    assert glowing == {f"lamp_{colour}" for colour in ("red", "yellow", "green", "blue", "white")}
    read = {m.name: m for m in gltf.read_materials(list(table.values()))}
    glass = gltf._material(read["ObjectMaterial_glass"])
    assert glass["alphaMode"] == "BLEND" and glass["pbrMetallicRoughness"]["baseColorFactor"][3] < 1.0
    assert gltf._material(read["ObjectMaterial_lamp_red"])["emissiveFactor"][0] == pytest.approx(1.0)
    assert set(gltf._material(read["ObjectMaterial_steel"])) == {"name", "pbrMetallicRoughness"}


def test_the_drift_check_catches_an_edited_value():
    table_doc = json.loads(MATERIALS.read_text(encoding="utf-8"))
    table_doc["materials"][0]["roughness"] = 0.9
    lamp = next(m for m in table_doc["materials"] if m["name"] == "ObjectMaterial_lamp_red")
    lamp["emissive_strength"] = 1.0
    assert _drift_problems(table_doc) == ["TrackMaterial_Rail_Placeholder", "ObjectMaterial_lamp_red"]


async def test_the_bend_export_is_timed_and_reported(tmp_path):
    """Criterion 7's budget is measured on the scenario-1 model in the exit gate. This times the bend with
    four masts and asserts only the spec's ceiling."""
    wire, design_id = await _bend()
    for s in (100.0, 900.0, 1700.0, 2500.0):
        await wire.ok("object.place", {"ref": MAST, "placement": _lrs(design_id, s)})
    out = tmp_path / "timed.glb"
    started = time.perf_counter()
    result = await _export(wire, out)
    elapsed = time.perf_counter() - started
    assert elapsed <= 60.0
    assert result["bytes"] > 0


async def test_object_triangles_face_the_way_their_normals_say(tmp_path):
    """The item meshes arrive clockwise from outside, like the wire's, and the export turns them
    counter-clockwise. Each exported triangle's right-hand normal must agree with the item's own vertex
    normals: a winding that disagrees would be drawn from inside."""
    wire, design_id = await _bend()
    await wire.ok("object.place", {"ref": MAST, "placement": _lrs(design_id, 500.0)})
    out = tmp_path / "winding.glb"
    await _export(wire, out)
    document, binary = _parse(out.read_bytes())
    node = next(n for n in document["nodes"] if n.get("extras", {}).get("item") == MAST)
    checked = 0
    for index in {document["nodes"][i]["mesh"] for i in node["children"]}:
        primitive = document["meshes"][index]["primitives"][0]
        positions = _accessor_data(document, binary, primitive["attributes"]["POSITION"]).astype(np.float64)
        normals = _accessor_data(document, binary, primitive["attributes"]["NORMAL"]).astype(np.float64)
        triangles = _accessor_data(document, binary, primitive["indices"]).reshape(-1, 3).astype(np.int64)
        a, b, c = positions[triangles[:, 0]], positions[triangles[:, 1]], positions[triangles[:, 2]]
        face = np.cross(b - a, c - a)
        vertex = normals[triangles].sum(axis=1)
        length = np.linalg.norm(face, axis=1) * np.linalg.norm(vertex, axis=1)
        keep = length > 1e-12
        agree = np.sum(np.einsum("ij,ij->i", face[keep], vertex[keep]) > 0.0)
        assert agree == np.count_nonzero(keep), (
            f"mesh {index}: {agree} of {np.count_nonzero(keep)} face the normals"
        )
        checked += int(np.count_nonzero(keep))
    assert checked > 0


async def test_terrain_tiles_match_the_wire_origins_and_keys(tmp_path):
    """The terrain tiles of a synthetic LAS survey: one node per wire tile at level 0, placed at the tile
    origin the wire reports, with finite vertices, and the scene structure valid."""
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    wire = Wire()
    await wire.ok(
        "project.new",
        {"crs": "EPSG:5514", "base_point": {"easting": -746400.0, "northing": -1025200.0, "height": 178.5}},
    )
    await wire.ok(
        "import.run",
        {
            "paths": [str(las)],
            "kind": "terrain",
            "settings": {"horizontal_crs": "EPSG:5514"},
            "name": "terrain",
        },
    )
    listed = await wire.ok("terrain.tiles", {"level": 0})
    tiles = {(t["ix"], t["iy"]): t for t in listed["tiles"] if t["level"] == 0}
    assert tiles, "the survey has tiles"
    out = tmp_path / "terrain.glb"
    result = await _export(wire, out, extent={"box": list(LAS_BOX)}, terrain=True, layers=["terrain"])
    assert result["layers"] == ["terrain"]
    data = out.read_bytes()
    document = _check_structure(data)
    nodes = {
        node["name"].removeprefix("terrain "): node
        for node in document["nodes"]
        if str(node.get("name", "")).startswith("terrain ")
    }
    assert len(nodes) == len(tiles), "one node per terrain tile at the finest level"
    for (ix, iy), tile in tiles.items():
        node = nodes[f"0/{ix}/{iy}"]
        assert np.allclose(np.asarray(node["translation"]), tile["tile_origin"], rtol=0, atol=MM)
    positions = read_bytes(data).positions
    assert np.all(np.isfinite(positions))


# --- the Kralupy project: the criteria 1 and 2 of the spec -----------------------------------

MAST_ARRAY = {"kind": "array", "ref": MAST}
# The Kralupy track chunks span E -747977..-733113 and N -1026028..-1023177: this box covers them with the
# 200 m margin of the export extent, so the terrain covers the whole extent (criterion 7).
KRALUPY_SURVEY_BOX = (-748700.0, -1026700.0, -731900.0, -1022300.0)
CONTEXT_E, CONTEXT_N = -740200.0, -1024600.0  # a synthetic building and a wood inside the survey


def _world_meshes(
    document: dict[str, Any], binary: bytes, index: int = 0, parent: np.ndarray | None = None, out=None
):
    """Every mesh of the scene under node `index`, as (name, world positions) in float64: each node's
    translation, rotation and scale applied down the tree, so the result is what a reader of the file sees."""
    parent = np.eye(4) if parent is None else parent
    out = [] if out is None else out
    node = document["nodes"][index]
    local = np.eye(4)
    local[:3, 3] = node.get("translation", [0.0, 0.0, 0.0])
    local[:3, :3] = _rotation_of(node.get("rotation", [0.0, 0.0, 0.0, 1.0])) @ np.diag(
        node.get("scale", [1.0, 1.0, 1.0])
    )
    matrix = parent @ local
    if "mesh" in node:
        primitive = document["meshes"][node["mesh"]]["primitives"][0]
        positions = _accessor_data(document, binary, primitive["attributes"]["POSITION"]).astype(np.float64)
        out.append((node.get("name", ""), positions @ matrix[:3, :3].T + matrix[:3, 3]))
    for child in node.get("children", []):
        _world_meshes(document, binary, child, matrix, out)
    return out


def _find_nodes(document: dict[str, Any], predicate) -> list[int]:
    return [index for index, node in enumerate(document["nodes"]) if predicate(node)]


def _same_surface(export_points: np.ndarray, wire_points: np.ndarray) -> float:
    """The largest distance of a point of either set to the other: 0 when the two are the same geometry."""
    return max(_nearest_gap(export_points, wire_points), _nearest_gap(wire_points, export_points))


async def _kralupy_wire(
    tmp_path: Path, *, terrain: bool = True, box=LAS_BOX, spacing: float = 8.0
) -> tuple[Wire, str]:
    """The Kralupy project as the app opens it: a terrain survey over `box` and the derived design."""
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    if terrain:
        las = _write_las(tmp_path / "terrain.las", sample_irregular(box, spacing, seed=3), scale=1e-3)
        await wire.ok(
            "import.run",
            {
                "paths": [str(las)],
                "kind": "terrain",
                "settings": {"horizontal_crs": "EPSG:5514"},
                "name": "terrain",
            },
        )
    await wire.ok("import.coypu", {"path": str(KRALUPY_COYPU), "profile_idealised": False})
    alignment_id = (await wire.ok("project.get"))["alignments"][0]["alignment_id"]
    derived = await wire.ok("design.derive", {"alignment_id": alignment_id})
    assert derived["stored"] is True, derived["report"]
    return wire, derived["design_id"]


async def test_kralupy_with_terrain_design_and_catenary_array_is_a_valid_glb(tmp_path):
    wire, design_id = await _kralupy_wire(tmp_path, box=KRALUPY_SURVEY_BOX, spacing=20.0)
    created = await wire.ok(
        "generator.create",
        {
            "kind": "array",
            "ref": MAST,
            "spec": {
                "kind": "array",
                "alignment": design_id,
                "s_from": 200.0,
                "s_to": 1000.0,
                "spacing": 60.0,
                "offset_y": 3.0,
            },
        },
    )
    members = (await wire.ok("object.list", {"generator": created["generator_id"]}))["objects"]
    out = tmp_path / "kralupy.glb"
    result = await _export(wire, out, terrain=True)
    assert {"terrain", "tracks", "objects", "systems"} <= set(result["layers"])
    assert not [item for item in result["skipped"] if item["reason"].startswith("system_refused")], result[
        "skipped"
    ]
    document = _check_structure(out.read_bytes())
    assert any(node.get("name", "").startswith("terrain ") for node in document["nodes"])
    assert read_bytes(out.read_bytes()).triangle_count > 0
    masts = _find_nodes(document, lambda n: n.get("extras", {}).get("item") == MAST)
    assert len(masts) == len(members) > 0, "one object node per mast of the array"
    part_meshes = {tuple(_part_meshes(document, index)) for index in masts}
    assert len(part_meshes) == 1 and part_meshes.pop(), "every mast node draws the one shared mast mesh"


@pytest.mark.skipif(
    not os.environ.get("COYPU_GLTF_VALIDATOR"),
    reason="COYPU_GLTF_VALIDATOR is not set: name a glTF validator executable to run this check",
)
async def test_the_reference_validator_reports_no_errors_on_kralupy(tmp_path):
    wire, design_id = await _kralupy_wire(tmp_path)
    await wire.ok(
        "generator.create",
        {
            "kind": "array",
            "ref": MAST,
            "spec": {
                "kind": "array",
                "alignment": design_id,
                "s_from": 200.0,
                "s_to": 1000.0,
                "spacing": 60.0,
                "offset_y": 3.0,
            },
        },
    )
    out = tmp_path / "validated.glb"
    await _export(wire, out, terrain=True)
    completed = subprocess.run(
        [os.environ["COYPU_GLTF_VALIDATOR"], str(out)], capture_output=True, text=True, timeout=300
    )
    assert completed.returncode == 0, completed.stdout[-2000:] + completed.stderr[-2000:]


async def test_five_sampled_entities_match_the_wire_meshes_to_a_millimetre(tmp_path):
    """Criterion 2: a track tile, a corridor tile, a turnout, a mast and a bridge deck of one Kralupy export,
    each compared with the wire mesh of the same revision in float64, both ways, within 1 mm."""
    wire, design_id = await _kralupy_wire(tmp_path)
    placed_mast = await wire.ok("object.place", {"ref": MAST, "placement": _lrs(design_id, 500.0)})
    sections = (await wire.ok("section.list", {}))["sections"]
    ballasted = next(
        item["section_ref"] for item in sections if item["name"] == "heavy_rail_ballasted_single"
    )
    info = {a["alignment_id"]: a for a in (await wire.ok("project.get"))["alignments"]}[design_id]
    region = {
        "station_from": info["station_start"],
        "station_to": info["station_end"],
        "section_ref": ballasted,
    }
    await wire.ok("section.assign", {"design_id": design_id, "regions": [region]})
    await wire.ok("corridor.build", {"design_id": design_id, "spacing_m": 5.0})
    families = (await wire.ok("junction.families"))["families"]
    turnout = next(family for family in families if family["kind"] == "turnout")
    junction = await wire.ok(
        "junction.place",
        {"family": turnout["name"], "placement": {"main": design_id, "station": 2000.0, "hand": "left"}},
    )
    await wire.ok(
        "structure.place",
        {"alignment_id": design_id, "s_from": 600.0, "s_to": 700.0, "family": "bridge_beam_spans_max30"},
    )
    structures = (await wire.ok("structure.list", {"alignment_id": design_id}))["structures"]
    assert structures, "the bridge is listed"
    structure_id = structures[0]["id"]
    out = tmp_path / "five.glb"
    await _export(wire, out, terrain=True)
    data = out.read_bytes()
    document, binary = _parse(data)
    worlds = _world_meshes(document, binary)

    def named(prefix: str) -> np.ndarray:
        found = [points for name, points in worlds if name.startswith(prefix)]
        assert found, f"no export node starts with {prefix!r}"
        return np.concatenate(found)

    # 1. a track tile: chunk 0 of the design
    origin, wire_points = await _track_chunk_zero(wire, design_id)
    assert _same_surface(named(f"track {design_id} chunk 0"), wire_points) <= MM

    # 2. a corridor tile: chunk 0 of the first surface the export writes for the corridor
    code_node = next(
        n
        for n in document["nodes"]
        if n.get("name", "").startswith(f"corridor {design_id} ") and n.get("name", "").endswith(" chunk 0")
    )
    code = code_node["extras"]["surface"]
    reply, blobs, _events = await wire.call("corridor.surface_mesh", {"design_id": design_id, "code": code})
    assert reply.type == "res", reply.error
    tile = np.asarray(reply.result["chunks"][0]["tile_origin"], dtype=np.float64)
    corridor_wire = np.asarray(blobs["vertices_0"], dtype=np.float64).reshape(-1, 3) + tile
    assert _same_surface(named(f"corridor {design_id} {code} chunk 0"), corridor_wire) <= MM

    # 3. a turnout: its one part, against the junction's own mesh
    junction_id = junction["junction_id"]
    reply, blobs, _events = await wire.call("junction.mesh", {"id": junction_id})
    assert reply.type == "res", reply.error
    tile = np.asarray(reply.result["chunks"][0]["tile_origin"], dtype=np.float64)
    turnout_wire = np.asarray(blobs["vertices_0"], dtype=np.float64).reshape(-1, 3) + tile
    assert _same_surface(named(f"junction {junction_id} part"), turnout_wire) <= MM

    # 4. a mast: every part of the placed object, against each instance of its item mesh
    object_id = str(uuid.UUID(placed_mast["object_id"]))
    reply, blobs, _events = await wire.call("object.instances", {})
    assert reply.type == "res", reply.error
    rows = np.frombuffer(blobs["transforms"], dtype="<f4").reshape(-1, 3, 4).astype(np.float64)
    mast_wire: list[np.ndarray] = []
    for group in reply.result["groups"]:
        if object_id not in group["object_ids"]:
            continue
        item, item_blobs, _ = await wire.call("object.mesh", {"key": group["mesh_key"]})
        assert item.type == "res", item.error
        local = np.asarray(item_blobs["positions"], dtype=np.float64).reshape(-1, 3)
        origin_g = np.asarray(group["origin"], dtype=np.float64)
        for offset, oid in enumerate(group["object_ids"]):
            if oid == object_id:
                row = rows[group["first"] + offset]
                mast_wire.append(local @ row[:, :3].T + row[:, 3] + origin_g)
    mast_export = [
        points for name, points in worlds if name.startswith(MAST) or name.startswith(f"{MAST} part")
    ]
    assert mast_export and mast_wire
    for wire_part in mast_wire:
        assert min(_same_surface(part, wire_part) for part in mast_export) <= MM, (
            "a mast part is not in the export"
        )

    # 5. a bridge deck: the structure's own mesh
    reply, blobs, _events = await wire.call("structure.mesh", {"id": structure_id})
    assert reply.type == "res", reply.error
    mesh_info = reply.result["mesh"]
    deck = np.asarray(blobs["vertices"], dtype=np.float64).reshape(-1, 3) + np.asarray(
        mesh_info["origin"], dtype=np.float64
    )
    deck_nodes = _find_nodes(
        document,
        lambda n: (
            n.get("extras", {}).get("id") == str(uuid.UUID(structure_id))
            and "structure_kind" in n.get("extras", {})
        ),
    )
    assert deck_nodes, "the bridge deck is in the export"
    deck_export = np.concatenate(
        [points for index in deck_nodes for _name, points in _world_meshes(document, binary, index)]
    )
    assert _same_surface(deck_export, deck) <= MM

    # 6. every mesh of the export with normals faces them: the winding of each layer, as the wire sends it
    agree, total = _normals_agreement(document, binary)
    assert total > 0 and agree == total, f"{agree} of {total} triangles face their normals"


# --- the job over a real connection: progress and cancel belong to its owner (T-163 Part B) ----------

HELLO = {"client": "pytest", "client_version": "0"}


@pytest.fixture
async def export_url():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


async def _send(ws, request_id: str, method: str, params: dict[str, Any] | None = None) -> None:
    await ws.send(
        encode_frame(Envelope(v=PROTOCOL_VERSION, id=request_id, type="req", method=method, params=params))
    )


async def _await_reply(ws, request_id: str, events: list, timeout: float = 120.0) -> Envelope:
    """The reply to `request_id`; the frames before it that are job progress events go into `events`."""
    async with asyncio.timeout(timeout):
        while True:
            envelope, _tail = decode_frame(await ws.recv_unfiltered())
            if envelope.id == request_id:
                return envelope
            if envelope.type == "evt" and envelope.method == "job.progress":
                events.append(envelope)


async def _ok_ws(ws, request_id: str, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    await _send(ws, request_id, method, params)
    reply = await _await_reply(ws, request_id, [])
    assert reply.type == "res", reply.error
    return reply.result


async def _kralupy_ws(ws, tmp_path: Path, *, terrain: bool) -> str:
    await _ok_ws(ws, "hello", "session.hello", HELLO)
    await _ok_ws(ws, "new", "project.new", {"crs": "EPSG:5514"})
    if terrain:
        las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
        await _ok_ws(
            ws,
            "survey",
            "import.run",
            {
                "paths": [str(las)],
                "kind": "terrain",
                "settings": {"horizontal_crs": "EPSG:5514"},
                "name": "terrain",
            },
        )
    await _ok_ws(ws, "coypu", "import.coypu", {"path": str(KRALUPY_COYPU), "profile_idealised": False})
    alignment_id = (await _ok_ws(ws, "project", "project.get"))["alignments"][0]["alignment_id"]
    derived = await _ok_ws(ws, "derive", "design.derive", {"alignment_id": alignment_id})
    return derived["design_id"]


async def test_the_export_reports_its_collect_and_write_phases_in_order(export_url, tmp_path):
    out = tmp_path / "phases.glb"
    async with connect(export_url) as ws:
        await _kralupy_ws(ws, tmp_path, terrain=False)
        await _send(ws, "export", "gltf.export", {"path": str(out), "job_id": "phases-1"})
        events: list[Envelope] = []
        reply = await _await_reply(ws, "export", events)
    assert reply.type == "res", reply.error
    phases = [event.result["phase"] for event in events if event.result.get("job_id") == "phases-1"]
    assert "collect" in phases and "write" in phases, (
        phases,
        [(e.type, e.method, str(e.result)[:80]) for e in events],
    )
    assert phases.index("collect") < phases.index("write")


async def test_a_cancel_during_the_write_ends_within_half_a_second_and_leaves_no_file(
    export_url, tmp_path, monkeypatch
):
    """ADR 0010: a cancel during the write of the Kralupy export, sent on the export's own connection, ends
    it within 0.5 s and leaves no file. The write is held inside the GLB encoding, which checks the token."""
    out = tmp_path / "cancelled.glb"
    held = threading.Event()
    encode = gltf.build_glb

    def held_encode(scene, cancel=None):
        held.set()
        for _ in range(20_000):
            if cancel is not None:
                cancel.check()
            time.sleep(0.001)
        return encode(scene, cancel)

    monkeypatch.setattr(gltf, "build_glb", held_encode)
    async with connect(export_url) as ws:
        await _kralupy_ws(ws, tmp_path, terrain=True)
        await _send(
            ws, "export", "gltf.export", {"path": str(out), "terrain": True, "job_id": "cancel-write"}
        )
        assert await asyncio.to_thread(held.wait, 120), "the write was never reached"
        started = time.perf_counter()
        await _send(ws, "cancel", "job.cancel", {"job_id": "cancel-write"})
        cancelled = await _await_reply(ws, "cancel", [])
        reply = await _await_reply(ws, "export", [])
        elapsed = time.perf_counter() - started
    assert cancelled.type == "res", cancelled.error
    assert reply.type == "err" and reply.error.code == ErrorCode.CANCELLED, reply.error
    assert elapsed <= 0.5, f"the cancel took {elapsed:.3f} s"
    assert not out.exists()
    assert not list(tmp_path.glob(".cancelled.glb.*")), "no temporary file is left"


async def test_a_platform_swept_along_kralupy_faces_its_normals(tmp_path):
    """The systems layer: a platform rule's swept mesh, drawn through the wire, is wound so its triangles face
    their normals, and it is written (no `system_refused` count)."""
    from coypu_server.gltf_views import handle_gltf_export

    session, design_id = await kralupy(tmp_path / "platform.coypub")
    await activate(session, "heavy_rail")
    created = await ok(
        session, "generator.create", rule_params("example_platform", [(design_id, 3540.0, 3740.0)])
    )
    assert created["generator_id"]
    out = tmp_path / "systems.glb"
    reply, _blobs = await handle_gltf_export(session, {"path": str(out), "layers": ["systems"]})
    assert "systems" in reply["layers"]
    assert not [item for item in reply["skipped"] if item["reason"].startswith("system_refused")], reply[
        "skipped"
    ]
    document, binary = _parse(out.read_bytes())
    assert any(node.get("name", "").startswith("system ") for node in document["nodes"]), "no system node"
    agree, total = _normals_agreement(document, binary)
    assert total > 0 and agree == total, f"{agree} of {total} system triangles face their normals"


def _polygon(ring: list[tuple[float, float]], properties: dict[str, Any], identifier: str) -> dict[str, Any]:
    closed = [list(point) for point in ring] + [list(ring[0])]
    return {
        "type": "Feature",
        "id": identifier,
        "geometry": {"type": "Polygon", "coordinates": [closed]},
        "properties": properties,
    }


async def _import_context(wire: Wire, tmp_path: Path) -> None:
    """A building and a wood, each a polygon inside the survey: the buildings and vegetation context kinds."""
    e, n = CONTEXT_E, CONTEXT_N
    buildings = tmp_path / "context_buildings.geojson"
    buildings.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    _polygon(
                        [(e, n), (e + 30, n), (e + 30, n + 20), (e, n + 20)],
                        {"building": "yes", "height": "8"},
                        "b1",
                    )
                ],
            }
        ),
        encoding="utf-8",
    )
    vegetation = tmp_path / "context_wood.geojson"
    vegetation.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    _polygon(
                        [(e + 100, n + 100), (e + 200, n + 100), (e + 200, n + 200), (e + 100, n + 200)],
                        {"natural": "wood"},
                        "w1",
                    )
                ],
            }
        ),
        encoding="utf-8",
    )
    for kind, path in (("buildings", buildings), ("vegetation", vegetation)):
        await wire.ok(
            "import.run",
            {"settings": {"horizontal_crs": "EPSG:5514"}, "kind": kind, "path": str(path)},
        )


async def scenario_wire(tmp_path: Path) -> tuple[Wire, str]:
    """The scenario-sized model of criterion 7: the Kralupy design with a terrain survey over the synthetic
    box that covers its stretch, a catenary array, a ballasted corridor, a turnout and a bridge deck."""
    wire, design_id = await _kralupy_wire(tmp_path, terrain=True, box=KRALUPY_SURVEY_BOX, spacing=20.0)
    await _import_context(wire, tmp_path)
    sections = (await wire.ok("section.list", {}))["sections"]
    ballasted = next(
        item["section_ref"] for item in sections if item["name"] == "heavy_rail_ballasted_single"
    )
    info = {a["alignment_id"]: a for a in (await wire.ok("project.get"))["alignments"]}[design_id]
    region = {
        "station_from": info["station_start"],
        "station_to": info["station_end"],
        "section_ref": ballasted,
    }
    await wire.ok("section.assign", {"design_id": design_id, "regions": [region]})
    await wire.ok("corridor.build", {"design_id": design_id, "spacing_m": 5.0})
    await wire.ok(
        "generator.create",
        {
            "kind": "array",
            "ref": MAST,
            "spec": {
                "kind": "array",
                "alignment": design_id,
                "s_from": 200.0,
                "s_to": 1000.0,
                "spacing": 60.0,
                "offset_y": 3.0,
            },
        },
    )
    families = (await wire.ok("junction.families"))["families"]
    turnout = next(family for family in families if family["kind"] == "turnout")
    await wire.ok(
        "junction.place",
        {"family": turnout["name"], "placement": {"main": design_id, "station": 2000.0, "hand": "left"}},
    )
    await wire.ok(
        "structure.place",
        {"alignment_id": design_id, "s_from": 600.0, "s_to": 700.0, "family": "bridge_beam_spans_max30"},
    )
    return wire, design_id


async def test_the_scenario_sized_export_meets_its_budget(tmp_path):
    """Criterion 7: the scenario-sized model with terrain over its extent is exported at most 60 s, judged by
    `timing_budget` over three exports of the same state (each to a new file), inside `measuring()`."""
    wire, _design_id = await scenario_wire(tmp_path)
    times: list[float] = []
    with measuring():
        for attempt in range(3):
            started = time.perf_counter()
            result = await _export(wire, tmp_path / f"budget_{attempt}.glb", terrain=True)
            times.append((time.perf_counter() - started) * 1000.0)
    assert "terrain" in result["layers"]
    document, binary = _parse((tmp_path / "budget_2.glb").read_bytes())

    def covered(prefix: str) -> tuple[float, float, float, float]:
        """The world extent (x min, x max, z min, z max) of the vertices of the nodes named `prefix`."""
        points = [
            points
            for index, node in enumerate(document["nodes"])
            if node.get("name", "").startswith(prefix) and "mesh" in node
            for _name, points in _world_meshes(document, binary, index)
        ]
        stacked = np.concatenate(points)
        return stacked[:, 0].min(), stacked[:, 0].max(), stacked[:, 2].min(), stacked[:, 2].max()

    terrain, track = covered("terrain "), covered("track ")
    assert terrain[0] <= track[0] and terrain[1] >= track[1], (terrain, track)
    assert terrain[2] <= track[2] and terrain[3] >= track[3], (terrain, track)
    ordered = sorted(times)
    share = ordered[min(len(ordered) - 1, math.ceil(0.9 * len(ordered)) - 1)]
    print(
        f"\nscenario export ms: samples {[round(t) for t in times]}, median {statistics.median(times):.0f}, "
        f"90 percent {share:.0f}"
    )
    assert_within_budget(times, 60_000.0, "the scenario-sized glTF export", inclusive=True)


async def test_every_material_of_the_wire_layers_is_named_in_the_table_and_the_winding_agrees(tmp_path):
    """Contract 5: the corridor and context surfaces of the scenario take the named material of their key,
    every material of the file is an entry of `shared/materials.json`, and none of those surfaces takes
    `ObjectMaterial_Default`, since the wire names a key for each. Every triangle faces its normals."""
    wire, _design_id = await scenario_wire(tmp_path)
    out = tmp_path / "materials.glb"
    await _export(wire, out, terrain=True)
    document, binary = _parse(out.read_bytes())
    table = {entry["name"] for entry in json.loads(MATERIALS.read_text(encoding="utf-8"))["materials"]}
    names = [material["name"] for material in document["materials"]]
    assert set(names) <= table, sorted(set(names) - table)

    def material_of(node: dict[str, Any]) -> str:
        primitive = document["meshes"][node["mesh"]]["primitives"][0]
        return document["materials"][primitive["material"]]["name"]

    corridors = _find_nodes(document, lambda n: n.get("extras", {}).get("kind") == "corridor_chunk")
    surfaces = _find_nodes(document, lambda n: n.get("extras", {}).get("kind") == "context_surface")
    assert corridors and surfaces, "the scenario has corridor chunks and context surfaces"
    for index in corridors:
        node = document["nodes"][index]
        assert material_of(node) == f"CorridorMaterial_{node['extras']['surface']}_Current"
    for index in surfaces:
        node = document["nodes"][index]
        assert material_of(node) == node["extras"]["material"], node["name"]
    assert "ObjectMaterial_Default" not in {material_of(document["nodes"][i]) for i in corridors + surfaces}
    agree, total = _normals_agreement(document, binary)
    assert total > 0 and agree == total, f"{agree} of {total} triangles face their normals"
