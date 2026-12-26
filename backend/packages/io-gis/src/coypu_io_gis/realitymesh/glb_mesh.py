"""The reader of a mesh in a `.glb` file (T-319): one file that holds its triangles and its pictures.

The binary part is mapped, not read into memory, and every count, offset and length the file states is checked
against the part's size before memory is taken for it. Triangles, strips and fans are read with the nodes'
transforms in float64. A file that needs an extension (compressed geometry or pictures of other formats) and
one that keeps a part outside itself are refused.
"""

from __future__ import annotations

import json
import struct
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from coypu_io_gis.realitymesh.raw import (
    MAX_MATERIALS,
    MAX_PICTURES,
    Look,
    Picture,
    RawMesh,
    check_file,
    check_triangles,
    check_vertices,
    checked_uvs,
    refuse,
)
from coypu_io_model.errors import ModelError
from coypu_io_model.gltf import local_matrix, srgb, triangles_of

HEADER = struct.Struct("<4sII")
CHUNK = struct.Struct("<II")
JSON_CHUNK, BINARY_CHUNK = 0x4E4F534A, 0x004E4942
MAX_JSON_BYTES = 64 * 1024 * 1024
MAX_NODES = 50_000  # as the scene shows them: a node may be named more than once
MAX_PARTS = 20_000  # the primitives of all shown nodes together
MAX_DEPTH = 64
PICTURE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png"}
_COMPONENTS = {5120: "<i1", 5121: "<u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
_WIDTHS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
_TRIANGLE_MODES = (4, 5, 6)


@dataclass(frozen=True)
class _Range:
    start: int
    size: int


class _Glb:
    """An opened file: its document, and checked views of its binary part."""

    def __init__(self, path: Path, name: str, check: Callable[[int], None]) -> None:
        self.path, self.name, self.check = path, name, check
        size = check_file(path)
        with path.open("rb") as handle:
            head = handle.read(HEADER.size)
            if len(head) < HEADER.size:
                raise self.damaged("its header is cut short")
            magic, version, length = HEADER.unpack(head)
            if magic != b"glTF" or version != 2:
                raise refuse("realitymesh.not_a_mesh", name)
            if length > size:
                raise refuse("realitymesh.cut", name)
            text, self.binary = self._chunks(handle, length)
        try:
            document = json.loads(text)
        except (ValueError, RecursionError):
            raise self.damaged("its JSON cannot be read") from None
        if not isinstance(document, dict):
            raise self.damaged("its JSON is not an object")
        self.document = document
        needed = self.listed("extensionsRequired")
        if needed:
            raise refuse("realitymesh.extension", name, extension=str(needed[0])[:80])
        self.data = np.memmap(path, dtype=np.uint8, mode="r") if self.binary.size else np.zeros(0, np.uint8)

    def _chunks(self, handle, length: int) -> tuple[bytes, _Range]:
        text, binary, at = b"", _Range(0, 0), HEADER.size
        while at + CHUNK.size <= length:
            handle.seek(at)
            size, kind = CHUNK.unpack(handle.read(CHUNK.size))
            at += CHUNK.size
            if at + size > length:
                raise refuse("realitymesh.cut", self.name)
            if kind == JSON_CHUNK and not text:
                if size > MAX_JSON_BYTES:
                    raise self.damaged("its JSON is too large")
                text = handle.read(size)
            elif kind == BINARY_CHUNK and not binary.size:
                binary = _Range(at, size)
            at += size
        if not text:
            raise self.damaged("it has no JSON")
        return text, binary

    def damaged(self, detail: str):
        return refuse("realitymesh.damaged", self.name, detail=detail)

    def listed(self, key: str, of: dict[str, Any] | None = None) -> list[Any]:
        value = (self.document if of is None else of).get(key, [])
        if not isinstance(value, list):
            raise self.damaged(f"'{key}' is not a list")
        return value

    def entry(self, key: str, index: object) -> dict[str, Any]:
        items = self.listed(key)
        if type(index) is not int or not 0 <= index < len(items) or not isinstance(items[index], dict):
            raise self.damaged(f"'{key}' has no entry {index!r}"[:200])
        return items[index]

    def whole(self, of: dict[str, Any], key: str, default: int | None = None) -> int:
        value = of.get(key, default)
        if type(value) is not int or value < 0:
            raise self.damaged(f"'{key}' is not a whole number")
        return value

    def view(self, index: object) -> tuple[_Range, int]:
        """The bytes of a buffer view in the file, and its stride (0 when the elements touch)."""
        found = self.entry("bufferViews", index)
        buffer = self.entry("buffers", found.get("buffer"))
        if found.get("buffer") != 0 or "uri" in buffer:
            raise refuse("realitymesh.outside", self.name)
        start, size = self.whole(found, "byteOffset", 0), self.whole(found, "byteLength")
        if start + size > self.binary.size:
            raise refuse("realitymesh.false_count", self.name, count=start + size, there=self.binary.size)
        return _Range(self.binary.start + start, size), self.whole(found, "byteStride", 0)

    def accessor(self, index: object, width: int) -> np.ndarray:
        """The rows of an accessor, (count, width), as they are in the file."""
        found = self.entry("accessors", index)
        dtype = _COMPONENTS.get(found.get("componentType"))
        if dtype is None or _WIDTHS.get(found.get("type")) != width:
            raise self.damaged("an accessor has an unknown form")
        if "sparse" in found or "bufferView" not in found:
            raise refuse("realitymesh.extension", self.name, extension="sparse")
        count, offset = self.whole(found, "count"), self.whole(found, "byteOffset", 0)
        kind = np.dtype(dtype)
        held, stride = self.view(found["bufferView"])
        stride = stride or width * kind.itemsize
        if stride < width * kind.itemsize:
            raise self.damaged("an accessor's rows overlap")
        needed = offset + (count - 1) * stride + width * kind.itemsize if count else 0
        if needed > held.size:
            raise refuse("realitymesh.false_count", self.name, count=needed, there=held.size)
        check_vertices(count // 3 if width == 1 else count, self.name)
        if not count:
            return np.zeros((0, width), dtype=kind)
        rows = np.ndarray((count, width), kind, self.data, held.start + offset, (stride, kind.itemsize))
        return np.array(rows)

    def nodes(self) -> list[tuple[int, np.ndarray]]:
        """(mesh, transform) of each node of the scene that shows one."""
        nodes, scenes = self.listed("nodes"), self.listed("scenes")
        if scenes:
            roots = self.listed("nodes", self.entry("scenes", self.document.get("scene", 0)))
        else:
            listed = [self.listed("children", node) for node in nodes if isinstance(node, dict)]
            below = {child for children in listed for child in children if type(child) is int}
            roots = [index for index in range(len(nodes)) if index not in below]
        found: list[tuple[int, np.ndarray]] = []
        named = len(roots)
        self._bound_nodes(named, 0)
        top = np.eye(4)
        stack = [(index, top, 0) for index in reversed(roots)]
        while stack:
            self.check(0)
            index, above, depth = stack.pop()
            node = self.entry("nodes", index)
            try:
                world = above @ local_matrix(node)
            except ModelError as exc:
                raise self.damaged(str(exc)[:200]) from None
            if "mesh" in node:
                found.append((node["mesh"], world))
            children = self.listed("children", node)
            named += len(children)
            self._bound_nodes(named, depth + 1 if children else depth)
            stack.extend((child, world, depth + 1) for child in reversed(children))
        return found

    def _bound_nodes(self, named: int, depth: int) -> None:
        """Refuses too many nodes before they are put in line."""
        if named > MAX_NODES or depth > MAX_DEPTH:
            raise self.damaged("its nodes are too many or too deep")

    def primitives(self) -> list[tuple[dict[str, Any], np.ndarray]]:
        """(primitive, transform) of each part the scene shows. The parts, the triangles and the vertices are
        counted by what the file states, so a small file that repeats one of them is refused before it is
        read."""
        found = []
        parts = triangles = vertices = 0
        for mesh, world in self.nodes():
            listed = self.listed("primitives", self.entry("meshes", mesh))
            parts += len(listed)
            if parts > MAX_PARTS:
                raise refuse("realitymesh.too_many_parts", self.name, limit=MAX_PARTS)
            for primitive in listed:
                self.check(0)
                if not isinstance(primitive, dict) or not isinstance(primitive.get("attributes"), dict):
                    raise self.damaged("a primitive is not an object")
                if primitive.get("mode", 4) in _TRIANGLE_MODES:
                    if "KHR_draco_mesh_compression" in (primitive.get("extensions") or {}):
                        raise refuse(
                            "realitymesh.extension", self.name, extension="KHR_draco_mesh_compression"
                        )
                    points = self.whole(
                        self.entry("accessors", primitive["attributes"].get("POSITION")), "count"
                    )
                    vertices += points
                    triangles += self.stated_triangles(primitive, points)
                    check_vertices(vertices, self.name)
                    check_triangles(triangles, self.name)
                    found.append((primitive, world))
        return found

    def stated_triangles(self, primitive: dict[str, Any], points: int) -> int:
        corners = points
        if "indices" in primitive:
            corners = self.whole(self.entry("accessors", primitive["indices"]), "count")
        return corners // 3 if primitive.get("mode", 4) == 4 else max(0, corners - 2)

    # --- the materials ----------------------------------------------------------------------------------

    def pictures(self) -> list[Picture]:
        images = self.listed("images")
        if len(images) > MAX_PICTURES:
            raise refuse("realitymesh.too_many_pictures", self.name, limit=MAX_PICTURES)
        found = []
        for index in range(len(images)):
            image = self.entry("images", index)
            if "bufferView" not in image:
                raise refuse("realitymesh.outside", self.name)
            suffix = PICTURE_TYPES.get(image.get("mimeType"))
            if suffix is None:
                raise refuse("realitymesh.picture_type", self.name, picture=f"{index + 1}")
            held, _stride = self.view(image["bufferView"])
            found.append(Picture(f"{index + 1}{suffix}", self.path, held.start, held.size))
        return found

    def looks(self, pictures: int) -> list[tuple[Look, int]]:
        """Each material's look and the number of the picture coordinates it takes, then that of a triangle
        without a material."""
        if len(self.listed("materials")) >= MAX_MATERIALS:
            raise refuse("realitymesh.too_many_materials", self.name, limit=MAX_MATERIALS)
        found = []
        for index in range(len(self.listed("materials"))):
            material = self.entry("materials", index)
            metal = material.get("pbrMetallicRoughness") or {}
            factor = metal.get("baseColorFactor", [1, 1, 1, 1]) if isinstance(metal, dict) else None
            if not isinstance(factor, list) or len(factor) != 4 or not all(
                type(value) in (int, float) and 0.0 <= value <= 1.0 for value in factor
            ):  # fmt: skip
                raise self.damaged("a material's colour is not four numbers from 0 to 1")
            colour = tuple(round(255 * srgb(float(value))) for value in factor[:3])
            chosen = metal.get("baseColorTexture")
            number, uv_set = None, 0
            if chosen is not None:
                if not isinstance(chosen, dict):
                    raise self.damaged("a material's texture is not an object")
                if "KHR_texture_transform" in (chosen.get("extensions") or {}):
                    raise refuse("realitymesh.extension", self.name, extension="KHR_texture_transform")
                texture = self.entry("textures", chosen.get("index"))
                number, uv_set = texture.get("source"), self.whole(chosen, "texCoord", 0)
                if type(number) is not int or not 0 <= number < pictures:
                    raise refuse("realitymesh.picture_type", self.name, picture=str(chosen.get("index")))
            found.append((Look(number, colour), uv_set))  # type: ignore[arg-type]
        return [*found, (Look(None), 0)]


def _uvs(values: np.ndarray) -> np.ndarray:
    """Picture coordinates as float32: a whole number counts from 0 to its type's largest."""
    if values.dtype.kind == "u":
        return values.astype(np.float32) / np.float32(np.iinfo(values.dtype).max)
    return values.astype(np.float32)


def read_glb(path: Path, name: str, check: Callable[[int], None] = lambda _bytes: None) -> RawMesh:
    """The mesh of a `.glb` file, in the file's own axes. `check` is called with the bytes each part took."""
    glb = _Glb(path, name, check)
    pictures = glb.pictures()
    looks = glb.looks(len(pictures))
    positions, uvs, triangles, uv_triangles, materials = [], [], [], [], []
    vertices = count = 0
    for primitive, world in glb.primitives():
        attributes = primitive["attributes"]
        placed = glb.accessor(attributes.get("POSITION"), 3).astype(np.float64)
        if not bool(np.isfinite(placed).all()):
            raise refuse("realitymesh.not_finite", name)
        placed = placed @ world[:3, :3].T + world[:3, 3]
        order = np.arange(len(placed), dtype=np.int64)
        if "indices" in primitive:
            order = glb.accessor(primitive["indices"], 1)[:, 0].astype(np.int64)
        corners = triangles_of(primitive.get("mode", 4), order)
        if len(corners) and not 0 <= int(corners.min()) <= int(corners.max()) < len(placed):
            raise refuse("realitymesh.bad_index", name, index=int(corners.max()), there=len(placed))
        if np.linalg.det(world[:3, :3]) < 0:  # a mirrored part keeps its outside outside
            corners = corners[:, ::-1]
        material = primitive.get("material", len(looks) - 1)
        if type(material) is not int or not 0 <= material < len(looks):
            raise glb.damaged("a primitive's material does not exist")
        uv_name = f"TEXCOORD_{looks[material][1]}"
        coordinates = np.zeros((len(placed), 2), dtype=np.float32)
        if uv_name in attributes:
            coordinates = checked_uvs(_uvs(glb.accessor(attributes[uv_name], 2)), name)
            if len(coordinates) != len(placed):
                raise refuse("realitymesh.false_count", name, count=len(placed), there=len(coordinates))
        positions.append(placed)
        uvs.append(coordinates)
        triangles.append((corners + vertices).astype(np.int32))
        uv_triangles.append(triangles[-1] if uv_name in attributes else np.full(corners.shape, -1, np.int32))
        materials.append(np.full(len(corners), material, dtype=np.int16))
        vertices += len(placed)
        count += len(corners)
        check_vertices(vertices, name)
        check_triangles(count, name)
        check(placed.nbytes // 2 + corners.nbytes // 2)
    if not count:
        raise refuse("realitymesh.no_triangles", name)
    return RawMesh(
        np.concatenate(positions),
        np.concatenate(uvs),
        np.concatenate(triangles),
        np.concatenate(uv_triangles),
        np.concatenate(materials),
        [look for look, _set in looks],
        pictures,
    )


def glance(path: Path) -> tuple[tuple[np.ndarray, np.ndarray], dict[str, int]]:
    """The bounds and the counts the file states, without reading its triangles."""
    from coypu_io_gis.jobs import default_token  # deferred (ADR 0012)

    token = default_token(path.name)
    glb = _Glb(path, path.name, lambda _bytes: token.check())
    low, high, count = np.full(3, np.inf), np.full(3, -np.inf), 0
    for primitive, world in glb.primitives():
        glb.check(0)
        accessor = glb.entry("accessors", primitive["attributes"].get("POSITION"))
        ends = accessor.get("min"), accessor.get("max")
        if any(not isinstance(end, list) or len(end) != 3 for end in ends):
            raise glb.damaged("an accessor does not state its bounds")
        try:
            box = np.array(ends, dtype=np.float64)
        except (TypeError, ValueError):
            raise glb.damaged("an accessor's bounds are no numbers") from None
        corners = box[np.array(np.meshgrid([0, 1], [0, 1], [0, 1])).T.reshape(-1, 3), np.arange(3)]
        placed = corners @ world[:3, :3].T + world[:3, 3]
        if not bool(np.isfinite(placed).all()):
            raise refuse("realitymesh.not_finite", path.name)
        low, high = np.minimum(low, placed.min(axis=0)), np.maximum(high, placed.max(axis=0))
        count += glb.stated_triangles(primitive, glb.whole(accessor, "count"))
    if not count:
        raise refuse("realitymesh.no_triangles", path.name)
    return (low, high), {"triangles": count, "pictures": len(glb.pictures())}
