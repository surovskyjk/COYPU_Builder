"""T-273, contract 5: an item of the new primitives leaves the project like any other. The example of
`placement.md` is placed on a track; the IFC export's body and the glTF export's meshes hold its volume, a
glowing lamp keeps its light in the glTF, and the quantities read the item's own expressions."""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pytest

from coypu_design.placement.item import load_item
from coypu_design.placement.primitives import item_mesh, volume
from test_gltf_scene_export import _bend, _export, _lrs, _part_meshes
from test_gltf_writer import _accessor_data, _parse

PAGE = Path(__file__).resolve().parents[2] / "docs" / "data-contracts" / "placement.md"
NAME = "Žďár 8"


def _example() -> str:
    blocks = re.findall(r"```yaml\n(.*?)```", PAGE.read_text(encoding="utf-8"), re.DOTALL)
    return next(block for block in blocks if "name: palette_example" in block)


def _closed_volume(points: np.ndarray, triangles: np.ndarray) -> float:
    """The volume inside triangles wound counter-clockwise from outside, about their own middle."""
    return -volume(points - points.mean(axis=0), triangles)


async def _placed():
    wire, design_id = await _bend()
    await wire.ok("catalogue.import", {"text": _example()})
    await wire.ok(
        "object.place",
        {
            "ref": "palette_example",
            "placement": _lrs(design_id, 500.0),
            "parameters": {"station_name": NAME},
        },
    )
    mesh = item_mesh(load_item(_example(), source="placement.md").resolve({"station_name": NAME}))
    return wire, volume(mesh.positions, mesh.triangles)


async def test_the_gltf_export_holds_the_items_volume_and_its_lamps_light(tmp_path):
    wire, expected = await _placed()
    out = tmp_path / "example.glb"
    await _export(wire, out)
    document, binary = _parse(out.read_bytes())
    node = next(
        i for i, n in enumerate(document["nodes"]) if n.get("extras", {}).get("item") == "palette_example"
    )
    found, names = 0.0, set()
    for index in _part_meshes(document, node):
        for primitive in document["meshes"][index]["primitives"]:
            points = _accessor_data(document, binary, primitive["attributes"]["POSITION"]).astype(np.float64)
            triangles = _accessor_data(document, binary, primitive["indices"]).reshape(-1, 3).astype(np.int64)
            found += _closed_volume(points, triangles)
            names.add(document["materials"][primitive["material"]]["name"])
    assert found == pytest.approx(expected, rel=1e-4)  # float32 positions
    assert {"ObjectMaterial_lamp_green", "ObjectMaterial_retro_white"} <= names
    lamp = next(m for m in document["materials"] if m["name"] == "ObjectMaterial_lamp_green")
    assert lamp["emissiveFactor"] == pytest.approx(lamp["pbrMetallicRoughness"]["baseColorFactor"][:3])
    assert lamp["extensions"]["KHR_materials_emissive_strength"]["emissiveStrength"] == 2.0  # T-291


async def test_the_ifc_export_holds_the_items_volume(tmp_path):
    ifcopenshell = pytest.importorskip("ifcopenshell")
    wire, expected = await _placed()
    out = tmp_path / "example.ifc"
    await wire.ok("ifc.export", {"path": str(out), "overwrite": True, "options": {}})
    file = ifcopenshell.open(str(out))
    volumes = []
    for body in file.by_type("IfcTriangulatedFaceSet"):
        points = np.array(body.Coordinates.CoordList, dtype=np.float64)
        triangles = np.array(body.CoordIndex, dtype=np.int64) - 1
        volumes.append(_closed_volume(points, triangles))
    assert volumes and min(abs(v - expected) for v in volumes) <= 1e-6 * expected, json.dumps(volumes)
