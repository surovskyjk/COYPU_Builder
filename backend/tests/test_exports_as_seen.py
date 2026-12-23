"""T-291: an export shows the project as the app does, and says what it leaves out.

The colours of `shared/materials.json` are sRGB, as the client draws them; a glTF factor and the offline
renderer's base colour are linear (F422). A lamp's strength goes with it (F402). A swept system wears its
object's own material (F423). The issues of an export name the entities (F315), and a stretch of an alignment
is an extent (F308)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from coypu_document import placement_rows
from coypu_io_mesh import gltf_scene as gltf
from coypu_io_render import families
from coypu_protocol.messages import ErrorCode
from coypu_server.gltf_views import handle_gltf_export
from fixtures.synthetic.placement import kralupy, ok
from fixtures.synthetic.systems import activate, rule_params
from test_gltf_scene_export import MAST, _bend, _export, _lrs
from test_gltf_textures import _imported, _named
from test_gltf_writer import _check_structure, _parse
from test_materials_textures import CREDIT, png, write

MATERIALS = Path(__file__).resolve().parents[2] / "shared" / "materials.json"
E0, N0 = -740000.0, -1040000.0


def _table() -> dict[str, dict]:
    return {entry["name"]: entry for entry in json.loads(MATERIALS.read_text(encoding="utf-8"))["materials"]}


def _by_formula(value: float) -> float:
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


# --- colours and lamps ---


async def test_the_factors_written_are_the_linear_values_of_the_client_colours(tmp_path):
    wire, design_id = await _bend()
    await wire.ok("object.place", {"ref": MAST, "placement": _lrs(design_id, 100.0)})
    out = tmp_path / "colours.glb"
    await _export(wire, out)
    document = _check_structure(out.read_bytes())
    table = _table()
    names = ("TrackMaterial_Ballast_Placeholder", "TrackMaterial_Rail_Placeholder", "ObjectMaterial_steel")
    for name in names:
        seen = table[name]["base_colour"]
        written = _named(document, name)["pbrMetallicRoughness"]["baseColorFactor"]
        assert written[:3] == pytest.approx([_by_formula(value) for value in seen[:3]], abs=1e-6), name
        assert written[3] == seen[3]
        assert written[0] < seen[0]  # a mid tone is darker in linear: the values are not the table's own


def test_the_offline_renderer_takes_the_same_linear_colours():
    """Blender's base colour is linear too, so the job table must not hold the sRGB values."""
    params = families.material_table(gltf.read_materials(list(_table().values())))
    name = "TrackMaterial_Ballast_Placeholder"
    expected = [_by_formula(value) for value in _table()[name]["base_colour"][:3]]
    assert list(params[name].base_colour[:3]) == pytest.approx(expected, abs=1e-6)


def test_a_lamp_is_written_with_its_strength_and_a_board_without():
    materials = {item.name: item for item in gltf.read_materials(list(_table().values()))}
    chosen = tuple(materials[f"ObjectMaterial_{name}"] for name in ("lamp_red", "retro_white", "steel"))
    export = gltf.SceneExport(root=gltf.SceneNode(name="root"), materials=chosen, asset_extras={})
    document = _parse(gltf.build_glb(export)[0])[0]
    lamp, board, steel = document["materials"]
    assert document["extensionsUsed"] == [gltf.EMISSIVE_EXTENSION]
    assert lamp["extensions"][gltf.EMISSIVE_EXTENSION] == {"emissiveStrength": 2.0}
    assert lamp["emissiveFactor"] == pytest.approx(lamp["pbrMetallicRoughness"]["baseColorFactor"][:3])
    # a board gives 0.12 of its own colour, as the client draws it, and needs no strength
    shine = [0.12 * value for value in board["pbrMetallicRoughness"]["baseColorFactor"][:3]]
    assert board["emissiveFactor"] == pytest.approx(shine, rel=1e-3) and "extensions" not in board
    assert "emissiveFactor" not in steel


# --- a swept system's own material ---


async def test_a_swept_system_wears_its_objects_own_material(tmp_path):
    session, design_id = await kralupy(tmp_path / "platform.coypub")
    await activate(session, "heavy_rail")
    rule = rule_params("example_platform", [(design_id, 3540.0, 3740.0)])
    await ok(session, "generator.create", rule)

    async def swept(name: str) -> dict:
        out = tmp_path / name
        await handle_gltf_export(session, {"path": str(out), "layers": ["systems"]})
        document = _check_structure(out.read_bytes())
        found = {}
        for node in document["nodes"]:
            if node.get("name", "").startswith("system ") and "mesh" in node:
                used = document["meshes"][node["mesh"]]["primitives"]
                found[node["name"]] = [document["materials"][p["material"]] for p in used]
        return found

    before = await swept("before.glb")
    folder = tmp_path / "net"
    write(folder, "net_color.png", png(4, 4, 90))
    given = {"path": str(folder), **CREDIT, "base_colour": [0.5, 1, 1], "mapping": "item"}
    net = await ok(session, "material.import", given)
    objects = [row.id for row in session.project.design.values() if row.kind == placement_rows.OBJECT_KIND]
    await ok(session, "object.set_material", {"ids": objects, "sha256": net["sha256"]})
    after = await swept("after.glb")
    assert before and set(after) == set(before)
    for name, materials in after.items():
        for material, plain in zip(materials, before[name], strict=True):
            factor = material["pbrMetallicRoughness"]["baseColorFactor"]
            assert factor[:3] == pytest.approx([_by_formula(0.5), 1.0, 1.0]), name
            assert factor != plain["pbrMetallicRoughness"]["baseColorFactor"]


# --- the issues and the stretch ---


def _issues(reply: dict) -> dict[str, dict]:
    return {issue["key"]: issue for issue in reply["issues"]}


async def test_an_export_with_nothing_left_out_has_no_issue(tmp_path):
    wire, design_id = await _bend()
    await wire.ok("object.place", {"ref": MAST, "placement": _lrs(design_id, 100.0)})
    layers = ["tracks", "objects"]
    assert (await _export(wire, tmp_path / "all.glb", layers=layers))["issues"] == []


async def test_what_is_left_out_is_an_issue_with_its_entities(tmp_path):
    wire, design_id = await _bend()
    near = await wire.ok("object.place", {"ref": MAST, "placement": _lrs(design_id, 100.0), "name": "Near"})
    far = await wire.ok("object.place", {"ref": MAST, "placement": _lrs(design_id, 2500.0), "name": "Far"})
    label = {"text": "Mill", "anchor": {"kind": "world", "e": E0, "n": N0, "h": 200.0}}
    label_id = (await wire.ok("label.add", {"label": label}))["id"]
    piece = {"kind": "along", "alignment_id": design_id, "s_from": 50.0, "s_to": 150.0, "offset": 5.0}
    route = {"name": "R1", "pieces": [{**piece, "type": "trench_cable"}]}
    route_id = (await wire.ok("cable.add_route", route))["id"]
    box = [E0 - 10.0, N0 - 50.0, E0 + 200.0, N0 + 50.0]
    reply = await _export(wire, tmp_path / "part.glb", extent={"box": box}, terrain=True)
    found = _issues(reply)
    outside = found["gltf.outside_extent"]
    named = {item["id"]: (item["kind"], item["name"]) for item in outside["objects"]}
    assert named == {design_id: ("alignment_design", "Bend"), far["object_id"]: ("object", "Far")}
    assert outside["count"] == 2  # an alignment counts once, however many of its parts are outside
    assert near["object_id"] not in named
    assert found["gltf.labels"]["objects"] == [{"kind": "place_label", "id": label_id, "name": "Mill"}]
    assert found["gltf.cables"]["objects"] == [{"kind": "cable_route", "id": route_id, "name": "R1"}]
    assert found["gltf.no_terrain"]["objects"] == [] and found["gltf.no_terrain"]["count"] == 1
    for issue in reply["issues"]:
        assert issue["message"] and "{" not in issue["message"]


async def test_a_stretch_of_an_alignment_is_an_extent(tmp_path):
    wire, design_id = await _bend()
    ids = {
        s: (await wire.ok("object.place", {"ref": MAST, "placement": _lrs(design_id, s)}))["object_id"]
        for s in (100.0, 1500.0, 2900.0)
    }

    async def outside(**along) -> set[str]:
        extent = {"along": {"alignment_id": design_id, **along}}
        params = {"extent": extent, "layers": ["objects"], "overwrite": True}
        reply = await _export(wire, tmp_path / "stretch.glb", **params)
        return {item["id"] for item in _issues(reply).get("gltf.outside_extent", {"objects": []})["objects"]}

    assert await outside() == set()
    middle = {"station_from": 1400.0, "station_to": 1600.0, "margin_m": 50.0}
    assert await outside(**middle) == {ids[100.0], ids[2900.0]}
    assert await outside(station_from=1400.0) == {ids[100.0]}

    refusals = [
        ({"along": {"alignment_id": design_id}, "box": [0.0, 0.0, 1.0, 1.0]}, "gltf.bad_extent"),
        ({"along": {"alignment_id": "none"}}, "gltf.no_stretch"),
        ({"along": {"alignment_id": design_id, "station_from": 9e5}}, "gltf.no_stretch"),
        ({"along": {"alignment_id": design_id, "margin_m": -1.0}}, "gltf.bad_margin"),
    ]
    for extent, key in refusals:
        params = {"path": str(tmp_path / "refused.glb"), "extent": extent}
        reply, _blobs, _events = await wire.call("gltf.export", params)
        assert (reply.type, reply.error.code, reply.error.key) == ("err", ErrorCode.BAD_PARAMS, key)


async def test_a_material_of_an_object_is_not_an_issue(tmp_path):
    wire, design_id = await _bend()
    placed = await wire.ok("object.place", {"ref": MAST, "placement": _lrs(design_id, 100.0)})
    net = await _imported(wire, tmp_path, "net", 90, mapping="item")
    await wire.ok("object.set_material", {"ids": [placed["object_id"]], "sha256": net})
    reply = await _export(wire, tmp_path / "own.glb", layers=["tracks", "objects"])
    assert reply["issues"] == []
