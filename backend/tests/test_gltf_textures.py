"""T-278 contract item 6: the glTF export carries the project's own materials.

A definition mapped along the surface dresses the track with its images, and one mapped to the item the placed
objects, whose triangles get coordinates in metres of the item's own frame. The images are the project's bytes
unchanged, each once. A definition mapped to the ground leaves the colour the surface was made with."""

from __future__ import annotations

import numpy as np
import pytest

from coypu_io_mesh import gltf_scene as gltf
from coypu_io_render import families
from coypu_server import gltf_textures, gltf_views
from test_gltf_scene_export import MAST, _bend, _lrs
from test_gltf_writer import _accessor_data, _check_structure, _parse
from test_materials_textures import CREDIT, png, write


async def _imported(wire, tmp_path, name: str, shade: int, roles=("color",), **more) -> str:
    folder = tmp_path / name
    for step, role in enumerate(roles):
        write(folder, f"{name}_{role}.png", png(4, 4, shade + step))
    reply = await wire.ok("material.import", {"path": str(folder), **CREDIT, **more})
    return reply["sha256"]


def _named(document: dict, name: str) -> dict:
    return next(item for item in document["materials"] if item["name"] == name)


def _image_bytes(document: dict, binary: bytes, texture: dict) -> bytes:
    image = document["images"][document["textures"][texture["index"]]["source"]]
    view = document["bufferViews"][image["bufferView"]]
    return binary[view["byteOffset"] : view["byteOffset"] + view["byteLength"]]


async def test_the_export_carries_the_images_of_the_track_and_of_an_object(tmp_path):
    wire, design_id = await _bend()
    placed = await wire.ok("object.place", {"ref": MAST, "placement": _lrs(design_id, 100.0)})
    await wire.ok("object.place", {"ref": MAST, "placement": _lrs(design_id, 150.0)})
    roles = ("color", "normal", "roughness")
    stones = await _imported(wire, tmp_path, "stones", 10, roles, size_m=2.0, mapping="surface")
    net = await _imported(wire, tmp_path, "net", 90, mapping="item", size_m=0.5, base_colour=[0.5, 1.0, 1.0])
    ground = await _imported(wire, tmp_path, "ground", 200, mapping="world")
    await wire.ok("material.use", {"name": "ballast", "sha256": stones})
    await wire.ok("material.use", {"name": "rail", "sha256": ground})
    await wire.ok("object.set_material", {"ids": [placed["object_id"]], "sha256": net})
    out = tmp_path / "textured.glb"
    await wire.ok("gltf.export", {"path": str(out)})
    document = _check_structure(out.read_bytes())
    binary = _parse(out.read_bytes())[1]
    ballast = _named(document, "TrackMaterial_Ballast_Placeholder")
    surface = ballast["pbrMetallicRoughness"]
    assert surface["baseColorTexture"]["extensions"]["KHR_texture_transform"] == {"scale": [0.5, 0.5]}
    assert "KHR_texture_transform" in document["extensionsUsed"]
    assert _image_bytes(document, binary, surface["baseColorTexture"]) == png(4, 4, 10)
    assert _image_bytes(document, binary, ballast["normalTexture"]) == png(4, 4, 11)
    assert _image_bytes(document, binary, surface["metallicRoughnessTexture"]) == png(4, 4, 12)
    rail = _named(document, "TrackMaterial_Rail_Placeholder")["pbrMetallicRoughness"]
    assert "baseColorTexture" not in rail and rail["metallicFactor"] == 0.7
    # The mast with its own material: its parts name the net's image, the other mast's do not.
    own = [
        index
        for index, item in enumerate(document["materials"])
        if item["name"].startswith("ObjectMaterial_") and "baseColorTexture" in item["pbrMetallicRoughness"]
    ]
    assert own and len(document["images"]) == 4
    factor = document["materials"][own[0]]["pbrMetallicRoughness"]["baseColorFactor"]
    assert factor[0] == pytest.approx(gltf_textures.linear(0.5)) and factor[1] == 1.0
    dressed = [
        mesh
        for mesh in document["meshes"]
        if any(primitive["material"] in own for primitive in mesh["primitives"])
    ]
    plain = [mesh for mesh in document["meshes"] if mesh["name"].startswith("item:") and mesh not in dressed]
    assert dressed and len(plain) == len(dressed)
    for mesh in dressed:
        primitive = mesh["primitives"][0]
        points = _accessor_data(document, binary, primitive["attributes"]["POSITION"])
        uvs = _accessor_data(document, binary, primitive["attributes"]["TEXCOORD_0"])
        triangles = _accessor_data(document, binary, primitive["indices"]).reshape(-1, 3)
        # In metres of the item: no triangle is stretched by more than the cube's steepest lean, 1/sqrt(3).
        area = _areas(points[triangles])
        on_image = _areas(uvs[triangles])
        kept = area > 1e-6
        ratio = on_image[kept] / area[kept]
        assert ratio.min() > 0.57 and ratio.max() < 1.0 + 1e-3


def _areas(corners: np.ndarray) -> np.ndarray:
    a, b = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
    if corners.shape[-1] == 2:
        return 0.5 * np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0])
    return 0.5 * np.linalg.norm(np.cross(a, b), axis=1)


async def test_a_colour_without_images_goes_to_the_export_and_to_the_offline_renderer(tmp_path):
    wire, _design_id = await _bend()
    stones = await _imported(wire, tmp_path, "stones", 10, base_colour=[0.5, 0.25, 0.0], roughness=0.4)
    await wire.ok("material.use", {"name": "ballast", "sha256": stones})
    project = wire.session.project
    base = gltf_views._materials()
    name = "TrackMaterial_Ballast_Placeholder"
    # The colour image is mapped to the ground, which a file cannot carry: the ballast stays as it was.
    assert gltf_textures.StandIns(project, base).table()[name] is base[name]
    (item,) = (await wire.ok("material.list"))["materials"]
    await wire.ok("material.set", {"sha256": item["sha256"], "drop_images": ["colour"]})
    material = gltf_textures.StandIns(project, base).table()[name]
    params = families.material_table([material])[name]
    assert params.roughness == 0.4 and params.family == "ballast"
    assert params.base_colour[:2] == pytest.approx((0.2140, 0.0509), abs=1e-4)


def test_a_box_is_mapped_in_metres_and_only_where_it_is_textured():
    square = np.array([[0.0, 0, 0], [2, 0, 0], [2, 0, 3], [0, 0, 3]])
    mesh = gltf.SceneMesh(
        key="wall",
        positions=square,
        normals=np.tile([0.0, -1.0, 0.0], (4, 1)),
        indices=np.array([[0, 1, 2], [0, 2, 3]]),
        material=np.array([0, 1]),
    )
    assert gltf_textures.box_mapped(mesh, []) is mesh
    mapped = gltf_textures.box_mapped(mesh, [1])
    assert mapped.uvs is not None and len(mapped.positions) == 7
    assert mapped.indices.tolist() == [[0, 1, 2], [4, 5, 6]]
    assert mapped.uvs[4:].tolist() == [[0.0, 0.0], [2.0, -3.0], [0.0, -3.0]]


def test_a_roughness_image_is_left_out_of_a_metal():
    image = gltf.SceneImage("rough", "image/png", png())
    material = gltf.SceneMaterial("steel", metallic=1.0, images={"roughness": image})
    export = gltf.SceneExport(root=gltf.SceneNode(name="root"), materials=(material,), asset_extras={})
    data, _stats = gltf.build_glb(export)
    document, _binary = _parse(data)
    assert "metallicRoughnessTexture" not in document["materials"][0]["pbrMetallicRoughness"]
    assert "images" not in document
