"""The glTF 2.0 scene writer: one binary glTF (GLB) of a variant's scene (ADR 0028 §6, T-228).

The writer is ours, with no dependency beyond numpy. It takes a tree of frozen `SceneNode`s, each with its
transform, its mesh, camera or light, and its extras, and writes one GLB: four-byte aligned chunks, one
buffer, one buffer view per attribute, accessors with `min` and `max` for positions, `uint32` indices where a
primitive needs them and `uint16` otherwise, and the output is deterministic for a given tree.

Precision (ADR 0026 §3). A mesh's `frame` says what its positions are relative to:
- `"base"`: base-relative Godot axes in float64, as the wire's tile data is once it is placed. The writer
  subtracts the node's translation (its tile origin) in float64 and only then narrows to float32. The node
  carries no rotation or scale.
- `"local"`: already in the node's own frame (an instanced object's item frame). The writer narrows them as
  they are, and the node's translation, rotation and scale place them.

Winding. glTF's front faces are counter-clockwise seen from outside. The triangles a mesh gives are counter-
clockwise from outside; the caller turns the wire's clockwise triangles around before it builds a mesh.
"""

from __future__ import annotations

import json
import math
import os
import struct
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO, Final, Literal

import numpy as np

from coypu_io_mesh.message_keys import MESSAGES
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import MessageError, render

GLTF_VERSION: Final = "2.0"
GENERATOR: Final = "coypu-io-mesh"
MAX_LOCAL_M: Final = 1024.0
"""No vertex coordinate exceeds this in magnitude after narrowing (T-228 contract 3)."""
MAX_UINT16_VERTICES: Final = 65536
GLB_MAGIC: Final = b"glTF"
JSON_CHUNK: Final = 0x4E4F534A
BIN_CHUNK: Final = 0x004E4942
LIGHTS_EXTENSION: Final = "KHR_lights_punctual"
TRANSFORM_EXTENSION: Final = "KHR_texture_transform"
EMISSIVE_EXTENSION: Final = "KHR_materials_emissive_strength"
IDENTITY_ROTATION: Final = (0.0, 0.0, 0.0, 1.0)
FLOAT: Final = 5126
UNSIGNED_SHORT: Final = 5123
UNSIGNED_INT: Final = 5125
_FRAMES: Final = ("local", "base")

Frame = Literal["local", "base"]


@dataclass(frozen=True, eq=False)
class SceneImage:
    """An image a material names, as its file holds it (T-278). Images with one `key` are written once."""

    key: str
    media_type: str  # "image/png" or "image/jpeg"
    data: bytes


@dataclass(frozen=True, eq=False)
class SceneMaterial:
    """A metallic-roughness material by its name (ADR 0025 §6). Its colours are linear RGB, as glTF's factors
    are; `read_materials` turns the sRGB values of `shared/materials.json` (F422)."""

    name: str
    base_colour: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0)
    metallic: float = 0.0
    roughness: float = 1.0
    emissive: tuple[float, float, float] = (0.0, 0.0, 0.0)
    """The light it gives, linear RGB from 0 to 1: a lamp's colour (T-273)."""
    emissive_strength: float = 1.0
    """What `emissive` is multiplied by: above 1 it is written as `KHR_materials_emissive_strength` (F402)."""
    images: Mapping[str, SceneImage] = field(default_factory=dict)
    """By role, `colour`, `normal` and `roughness` (T-278). A roughness image is written only for a material
    whose metallic value is 0: glTF reads the metal from the same image's blue."""
    image_size: float = 1.0
    """The length in the mesh's own coordinates one image covers. The coordinates of the track, the roads and
    the corridor are metres of offset and station, so the size goes into `KHR_texture_transform`."""


@dataclass(frozen=True, eq=False)
class SceneMesh:
    """A mesh's triangles and vertices. Meshes with one `key` share one glTF mesh when they are local; a base-
    frame mesh is written once per node, because its vertices depend on the node's origin.

    positions: (n, 3) float64, in the frame named by `frame`.
    normals: (n, 3) float64 or None. uvs: (n, 2) float64 or None.
    indices: (m, 3) int, counter-clockwise from outside.
    material: (m,) int, an index into `SceneExport.materials`.
    """

    key: str
    positions: np.ndarray
    indices: np.ndarray
    material: np.ndarray
    normals: np.ndarray | None = None
    uvs: np.ndarray | None = None
    frame: Frame = "local"


@dataclass(frozen=True, eq=False)
class SceneCamera:
    """A perspective camera, looking down its node's -Z axis as glTF cameras do."""

    name: str
    yfov_deg: float
    near: float
    far: float


@dataclass(frozen=True, eq=False)
class SceneLight:
    """A directional light (KHR_lights_punctual), shining down its node's -Z axis, lux and linear RGB."""

    name: str
    colour: tuple[float, float, float] = (1.0, 1.0, 1.0)
    illuminance_lux: float = 1.0


@dataclass(frozen=True, eq=False)
class SceneNode:
    """One node of the scene tree. `translation` is in metres; `rotation` is a unit quaternion (x, y, z, w).

    `extras` holds JSON values only (strings, numbers, booleans, None, and lists or mappings of them).
    """

    name: str
    translation: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation: tuple[float, float, float, float] = IDENTITY_ROTATION
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0)
    mesh: SceneMesh | None = None
    camera: SceneCamera | None = None
    light: SceneLight | None = None
    extras: Mapping[str, Any] = field(default_factory=dict)
    children: tuple[SceneNode, ...] = ()


@dataclass(frozen=True, eq=False)
class SceneExport:
    """The whole scene: its root node (no transform), its materials, and the asset's extras (the CRS, the base
    point, the project, the variant, the revision, the exporter's name and version)."""

    root: SceneNode
    materials: tuple[SceneMaterial, ...] = ()
    asset_extras: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class GlbStats:
    """What a written file holds: its size, and the counts the export reports."""

    bytes: int
    nodes: int
    meshes: int
    primitives: int
    triangles: int
    materials: int
    cameras: int
    lights: int


class _Buffer:
    """The binary chunk being built: every view padded to four bytes, so each accessor is aligned."""

    def __init__(self) -> None:
        self.data = bytearray()
        self.views: list[dict[str, int]] = []

    def add(self, array: np.ndarray) -> int:
        raw = np.ascontiguousarray(array).tobytes()
        offset = len(self.data)
        self.data += raw
        self.data += b"\x00" * (-len(self.data) % 4)
        self.views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(raw)})
        return len(self.views) - 1


class _Writer:
    def __init__(self, export: SceneExport, cancel: CancelToken | None) -> None:
        self.export = export
        self.cancel = cancel
        self.buffer = _Buffer()
        self.accessors: list[dict[str, Any]] = []
        self.meshes: list[dict[str, Any]] = []
        self.mesh_index: dict[str, int] = {}
        self.cameras: list[dict[str, Any]] = []
        self.lights: list[dict[str, Any]] = []
        self.images: list[dict[str, Any]] = []
        self.image_index: dict[str, int] = {}
        self.primitives = 0
        self.triangles = 0
        self.node_count = 0

    def _check(self) -> None:
        if self.cancel is not None:
            self.cancel.check()

    def _accessor(self, array: np.ndarray, kind: str, component: int) -> int:
        view = self.buffer.add(array)
        entry: dict[str, Any] = {
            "bufferView": view,
            "componentType": component,
            "count": int(array.shape[0]),
            "type": kind,
        }
        if array.size:
            flat = array.reshape(len(array), -1)
            entry["min"] = [float(v) for v in flat.min(axis=0)]
            entry["max"] = [float(v) for v in flat.max(axis=0)]
        self.accessors.append(entry)
        return len(self.accessors) - 1

    def _mesh(self, mesh: SceneMesh, translation: np.ndarray) -> int:
        positions = _checked_positions(mesh, translation)
        count = len(positions)
        self._validate(mesh, count)
        attributes: dict[str, int] = {"POSITION": self._accessor(positions, "VEC3", FLOAT)}
        if mesh.normals is not None:
            normals = np.asarray(mesh.normals, dtype="<f4")
            attributes["NORMAL"] = self._accessor(normals, "VEC3", FLOAT)
        if mesh.uvs is not None:
            uvs = np.asarray(mesh.uvs, dtype="<f4")
            attributes["TEXCOORD_0"] = self._accessor(uvs, "VEC2", FLOAT)
        primitives: list[dict[str, Any]] = []
        triangles = np.asarray(mesh.indices, dtype=np.int64).reshape(-1, 3)
        materials = np.asarray(mesh.material, dtype=np.int64).reshape(-1)
        component, dtype = (UNSIGNED_SHORT, "<u2") if count <= MAX_UINT16_VERTICES else (UNSIGNED_INT, "<u4")
        for slot in np.unique(materials):
            self._check()
            chosen = triangles[materials == slot]
            self.triangles += len(chosen)
            index = self._accessor(
                np.ascontiguousarray(chosen.reshape(-1).astype(dtype)), "SCALAR", component
            )
            primitives.append({"attributes": attributes, "indices": index, "material": int(slot)})
            self.primitives += 1
        self.meshes.append({"name": mesh.key, "primitives": primitives})
        return len(self.meshes) - 1

    def _validate(self, mesh: SceneMesh, count: int) -> None:
        if mesh.frame not in _FRAMES:
            raise _refuse("gltf.bad_frame", key=mesh.key, frame=mesh.frame)
        if count == 0 or mesh.indices.size == 0:
            raise _refuse("gltf.no_triangles", key=mesh.key)
        triangles = np.asarray(mesh.indices, dtype=np.int64)
        if triangles.ndim != 2 or triangles.shape[1] != 3:
            raise _refuse("gltf.bad_indices", key=mesh.key)
        if int(triangles.min()) < 0 or int(triangles.max()) >= count:
            raise _refuse("gltf.index_range", key=mesh.key, count=count)
        material = np.asarray(mesh.material).reshape(-1)
        if len(material) != len(triangles):
            raise _refuse(
                "gltf.material_count", key=mesh.key, materials=len(material), triangles=len(triangles)
            )
        if mesh.normals is not None and np.asarray(mesh.normals).shape != (count, 3):
            raise _refuse("gltf.normals_shape", key=mesh.key)
        if mesh.uvs is not None and np.asarray(mesh.uvs).shape != (count, 2):
            raise _refuse("gltf.uvs_shape", key=mesh.key)
        if int(material.min()) < 0 or int(material.max()) >= len(self.export.materials):
            raise _refuse("gltf.material_range", key=mesh.key)

    def _node(self, node: SceneNode) -> dict[str, Any]:
        self._check()
        self.node_count += 1
        entry: dict[str, Any] = {"name": node.name}
        translation = np.asarray(node.translation, dtype=np.float64).reshape(3)
        rotation = np.asarray(node.rotation, dtype=np.float64).reshape(4)
        scale = np.asarray(node.scale, dtype=np.float64).reshape(3)
        if not np.all(np.isfinite(translation)) or not np.all(np.isfinite(rotation)):
            raise _refuse("gltf.transform_not_finite", node=node.name)
        if not math.isclose(float(np.linalg.norm(rotation)), 1.0, abs_tol=1e-9):
            raise _refuse("gltf.unit_rotation", node=node.name)
        if np.any(translation != 0.0):
            entry["translation"] = [float(v) for v in translation]
        if not np.array_equal(rotation, np.array(IDENTITY_ROTATION)):
            entry["rotation"] = [float(v) for v in rotation]
        if not np.array_equal(scale, np.ones(3)):
            entry["scale"] = [float(v) for v in scale]
        if node.mesh is not None:
            entry["mesh"] = self._mesh_for(node)
        if node.camera is not None:
            entry["camera"] = self._camera(node.camera)
        if node.light is not None:
            index = self._light(node.light)
            entry["extensions"] = {LIGHTS_EXTENSION: {"light": index}}
        if node.extras:
            entry["extras"] = _json_safe(node.extras)
        if node.children:
            entry["children"] = [self._node(child) for child in node.children]
        return entry

    def _mesh_for(self, node: SceneNode) -> int:
        mesh = node.mesh
        assert mesh is not None
        if mesh.frame == "base":
            if not (np.allclose(node.rotation, IDENTITY_ROTATION) and np.all(np.asarray(node.scale) == 1.0)):
                raise _refuse("gltf.base_transform", node=node.name, key=mesh.key)
            return self._mesh(mesh, np.asarray(node.translation, dtype=np.float64))
        if mesh.key not in self.mesh_index:
            self.mesh_index[mesh.key] = self._mesh(mesh, np.zeros(3))
        return self.mesh_index[mesh.key]

    def _camera(self, camera: SceneCamera) -> int:
        if not (0.0 < camera.near < camera.far) or not 0.0 < camera.yfov_deg < 180.0:
            raise _refuse("gltf.camera_range", camera=camera.name)
        self.cameras.append(
            {
                "name": camera.name,
                "type": "perspective",
                "perspective": {
                    "yfov": math.radians(camera.yfov_deg),
                    "znear": float(camera.near),
                    "zfar": float(camera.far),
                },
            }
        )
        return len(self.cameras) - 1

    def _light(self, light: SceneLight) -> int:
        if light.illuminance_lux < 0.0:
            raise _refuse("gltf.negative_lux", light=light.name)
        self.lights.append(
            {
                "name": light.name,
                "type": "directional",
                "color": [float(v) for v in light.colour],
                "intensity": float(light.illuminance_lux),
            }
        )
        return len(self.lights) - 1

    def _texture(self, image: SceneImage, size: float) -> dict[str, Any]:
        """The texture of `image`, which is written into the binary chunk the first time it is named. Texture
        and image have one index: there is one sampler."""
        if image.key not in self.image_index:
            view = self.buffer.add(np.frombuffer(image.data, dtype=np.uint8))
            self.image_index[image.key] = len(self.images)
            self.images.append({"bufferView": view, "mimeType": image.media_type, "name": image.key})
        info: dict[str, Any] = {"index": self.image_index[image.key]}
        if size != 1.0:
            info["extensions"] = {TRANSFORM_EXTENSION: {"scale": [1.0 / size, 1.0 / size]}}
        return info

    def _textured(self, material: SceneMaterial) -> dict[str, Any]:
        entry = _material(material)
        surface = entry["pbrMetallicRoughness"]
        if "colour" in material.images:
            surface["baseColorTexture"] = self._texture(material.images["colour"], material.image_size)
        if "roughness" in material.images and material.metallic == 0.0:
            surface["metallicRoughnessTexture"] = self._texture(
                material.images["roughness"], material.image_size
            )
        if "normal" in material.images:
            entry["normalTexture"] = self._texture(material.images["normal"], material.image_size)
        return entry

    def document(self) -> tuple[dict[str, Any], bytes]:
        root = self._node(self.export.root)
        materials = [self._textured(material) for material in self.export.materials]
        doc: dict[str, Any] = {
            "asset": {
                "version": GLTF_VERSION,
                "generator": GENERATOR,
                "extras": _json_safe(self.export.asset_extras),
            },
            "scene": 0,
            "scenes": [{"nodes": [0]}],
        }
        nodes: list[dict[str, Any]] = []
        _flatten(root, nodes)
        doc["nodes"] = nodes
        if self.meshes:
            doc["meshes"] = self.meshes
            doc["accessors"] = self.accessors
        if self.buffer.views:
            doc["bufferViews"] = self.buffer.views
            doc["buffers"] = [{"byteLength": len(self.buffer.data)}]
        if materials:
            doc["materials"] = materials
        if self.images:
            doc["images"] = self.images
            doc["samplers"] = [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}]
            doc["textures"] = [{"sampler": 0, "source": index} for index in range(len(self.images))]
        if self.cameras:
            doc["cameras"] = self.cameras
        used = [LIGHTS_EXTENSION] if self.lights else []
        if any(material.images and material.image_size != 1.0 for material in self.export.materials):
            used.append(TRANSFORM_EXTENSION)
        if any(EMISSIVE_EXTENSION in entry.get("extensions", {}) for entry in materials):
            used.append(EMISSIVE_EXTENSION)
        if used:
            doc["extensionsUsed"] = used
        if self.lights:
            doc["extensions"] = {LIGHTS_EXTENSION: {"lights": self.lights}}
        return doc, bytes(self.buffer.data)


def _flatten(node: dict[str, Any], out: list[dict[str, Any]]) -> int:
    """Lists the nodes depth first, the root at index 0, and turns each child list into indices."""
    index = len(out)
    out.append(node)
    children = node.get("children", [])
    if children:
        indices = []
        for child in children:
            indices.append(_flatten(child, out))
        node["children"] = indices
    return index


def _checked_positions(mesh: SceneMesh, translation: np.ndarray) -> np.ndarray:
    positions = np.asarray(mesh.positions, dtype=np.float64).reshape(-1, 3)
    if not np.all(np.isfinite(positions)):
        raise _refuse("gltf.not_finite", key=mesh.key)
    if mesh.frame == "base":
        positions = positions - translation
    narrowed = positions.astype("<f4")
    if narrowed.size and float(np.abs(narrowed).max()) > MAX_LOCAL_M:
        raise _refuse(
            "gltf.vertex_range",
            key=mesh.key,
            distance=round(float(np.abs(narrowed).max()), 1),
            limit=round(MAX_LOCAL_M),
        )
    return narrowed


def _material(material: SceneMaterial) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "name": material.name,
        "pbrMetallicRoughness": {
            "baseColorFactor": [float(v) for v in material.base_colour],
            "metallicFactor": float(material.metallic),
            "roughnessFactor": float(material.roughness),
        },
    }
    if any(value > 0.0 for value in material.emissive):
        entry["emissiveFactor"] = [float(v) for v in material.emissive]
        if material.emissive_strength > 1.0:
            entry["extensions"] = {
                EMISSIVE_EXTENSION: {"emissiveStrength": float(material.emissive_strength)}
            }
    if material.base_colour[3] < 1.0:
        entry["alphaMode"] = "BLEND"
    return entry


def _refuse(message_key: str, **args: object) -> MessageError:
    return MessageError(message_key, args, render(MESSAGES, message_key, args))


def _json_safe(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in sorted(value.items(), key=lambda p: str(p[0]))}
    if isinstance(value, list | tuple):
        return [_json_safe(item) for item in value]
    if isinstance(value, np.generic):
        return value.item()
    return value


def _glb(doc: dict[str, Any], binary: bytes) -> bytes:
    text = json.dumps(doc, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    text += b" " * (-len(text) % 4)
    chunks = [struct.pack("<II", len(text), JSON_CHUNK), text]
    if binary:
        padded = binary + b"\x00" * (-len(binary) % 4)
        chunks += [struct.pack("<II", len(padded), BIN_CHUNK), padded]
    body = b"".join(chunks)
    return struct.pack("<4sII", GLB_MAGIC, 2, 12 + len(body)) + body


def build_glb(export: SceneExport, cancel: CancelToken | None = None) -> tuple[bytes, GlbStats]:
    """The GLB bytes of a scene, and its counts. Raises `ValueError` for a scene the format cannot hold, and
    `Cancelled` when the token is cancelled while it is built."""
    writer = _Writer(export, cancel)
    doc, binary = writer.document()
    data = _glb(doc, binary)
    stats = GlbStats(
        bytes=len(data),
        nodes=len(doc["nodes"]),
        meshes=len(writer.meshes),
        primitives=writer.primitives,
        triangles=writer.triangles,
        materials=len(export.materials),
        cameras=len(writer.cameras),
        lights=len(writer.lights),
    )
    return data, stats


def write_glb(
    scene: SceneExport,
    path_or_stream: Path | str | BinaryIO,
    *,
    cancel: CancelToken | None = None,
) -> GlbStats:
    """Writes the scene as one GLB. A path is written to a temporary file beside it and renamed on success, so
    a cancel or an error leaves no file; a stream receives the bytes in one write."""
    data, stats = build_glb(scene, cancel)
    if hasattr(path_or_stream, "write"):
        path_or_stream.write(data)  # type: ignore[union-attr]
        return stats
    target = Path(path_or_stream)
    handle, temporary = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return stats


def linear(value: float) -> float:
    """An sRGB value from 0 to 1 as glTF's linear one."""
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def linear_rgba(rgba: Sequence[float]) -> tuple[float, float, float, float]:
    """An sRGB colour with its opacity, which is not a colour and stays, as glTF's `baseColorFactor`."""
    red, green, blue, opacity = (float(value) for value in rgba)
    return (linear(red), linear(green), linear(blue), opacity)


def read_materials(table: Sequence[Mapping[str, Any]]) -> tuple[SceneMaterial, ...]:
    """The materials of a parsed `shared/materials.json` `materials` list, in its order, in linear RGB. The
    table's colours are the client's, in sRGB. Its `emissive` is the colour times the client's emission energy
    up to 1, so the energy is their ratio, which the client multiplies the linear colour by."""
    made = []
    for entry in table:
        base = linear_rgba(entry["base_colour"])
        energy = max(entry.get("emissive", (0.0,))) / max(*entry["base_colour"][:3], 1e-9)
        made.append(
            SceneMaterial(
                name=str(entry["name"]),
                base_colour=base,
                metallic=float(entry["metallic"]),
                roughness=float(entry["roughness"]),
                emissive=(base[0] * energy, base[1] * energy, base[2] * energy),
                emissive_strength=float(entry.get("emissive_strength", 1.0)),
            )
        )
    return tuple(made)
