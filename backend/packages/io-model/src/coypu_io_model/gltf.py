"""A glTF 2.0 and GLB reader in numpy (T-192).

It reads:

- buffers that are embedded in a GLB's binary chunk, given as data URIs, or external files, which must
  resolve inside the model's own folder (`model.path_outside` otherwise);
- accessors of every component type, normalised or not, strided buffer views, and sparse accessors;
- the node hierarchy of the default scene, each node's transform its `matrix` or `T · R · S`, a node's world
  transform its parent's times its own;
- triangles, triangle strips and triangle fans (points and lines carry no triangles and are left out);
- each material's name and `baseColorFactor` (linear in the file, sRGB in the mesh, T-305), and the texture
  its base colour names, which is not decoded.

The result is in glTF's own axes (y up, metres): `axes.to_project` maps it. Triangles are counter-clockwise
from outside; a node whose world transform mirrors (a negative determinant) has its triangles turned, as the
specification asks. Every refusal is a `ModelError`: malformed JSON or structure, a truncated GLB or
buffer, an accessor or a buffer view out of range, an index past the vertex count, a required extension (Draco
and meshopt compression among them), and the caps below.
"""

from __future__ import annotations

import base64
import binascii
import json
import math
import struct
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final
from urllib.parse import unquote

import numpy as np

from coypu_io_model import errors
from coypu_io_model.errors import ModelError
from coypu_io_model.mesh import (
    DEFAULT_MATERIAL,
    DEFAULT_RGBA,
    MAX_TRIANGLES,
    Material,
    ModelMesh,
    Piece,
    assemble,
    check_finite,
    unit_rows,
)
from coypu_kernel.cancel import CancelToken

MAX_BUFFER_BYTES: Final = 512 * 1024 * 1024
MAX_DEPTH: Final = 64
MAX_JSON_BYTES: Final = 64 * 1024 * 1024
GLB_MAGIC: Final = b"glTF"
GLB_HEADER: Final = struct.Struct("<4sII")
CHUNK_HEADER: Final = struct.Struct("<II")
CHUNK_JSON: Final = 0x4E4F534A
CHUNK_BIN: Final = 0x004E4942
TRIANGLES, TRIANGLE_STRIP, TRIANGLE_FAN = 4, 5, 6
COMPONENTS: Final[Mapping[int, str]] = {
    5120: "<i1",
    5121: "<u1",
    5122: "<i2",
    5123: "<u2",
    5125: "<u4",
    5126: "<f4",
}
WIDTHS: Final[Mapping[str, int]] = {
    "SCALAR": 1,
    "VEC2": 2,
    "VEC3": 3,
    "VEC4": 4,
    "MAT2": 4,
    "MAT3": 9,
    "MAT4": 16,
}
INDEX_TYPES: Final = frozenset({5121, 5123, 5125})
SUPPORTED_EXTENSIONS: Final = frozenset({"KHR_materials_emissive_strength", "KHR_texture_transform"})
DATA_URI_PREFIXES: Final = ("data:application/octet-stream;base64,", "data:application/gltf-buffer;base64,")


def _malformed(message: str, **args: str | int | float) -> ModelError:
    return ModelError(errors.MALFORMED, f"the glTF is malformed: {message}", **args)


def _refuse_constant(token: str) -> float:
    raise ValueError(f"{token} is not a JSON number")


def _json(text: bytes) -> dict[str, Any]:
    if len(text) > MAX_JSON_BYTES:
        raise ModelError(
            errors.BUFFERS_TOO_LARGE,
            f"the glTF JSON is {len(text)} bytes, more than the cap of {MAX_JSON_BYTES}",
            size=len(text),
            limit=MAX_JSON_BYTES,
        )
    try:
        document = json.loads(text.decode("utf-8-sig"), parse_constant=_refuse_constant)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise _malformed("its JSON cannot be read") from None
    if not isinstance(document, dict):
        raise _malformed("its JSON is not an object")
    return document


def split_glb(data: bytes) -> tuple[dict[str, Any], bytes | None]:
    """The JSON and the binary chunk of a GLB. A file shorter than its header or its chunks says is
    `model.truncated`."""
    if len(data) < GLB_HEADER.size:
        raise ModelError(errors.TRUNCATED, "the GLB is shorter than its header")
    magic, version, length = GLB_HEADER.unpack_from(data, 0)
    if magic != GLB_MAGIC:
        raise _malformed("the GLB does not start with 'glTF'")
    if version != 2:
        raise _malformed(f"the GLB is version {version}, not 2", version=version)
    if length > len(data):
        raise ModelError(
            errors.TRUNCATED,
            f"the GLB says it is {length} bytes, but the file has {len(data)}",
            declared=length,
            size=len(data),
        )
    offset = GLB_HEADER.size
    document: dict[str, Any] | None = None
    binary: bytes | None = None
    while offset < length:
        if offset + CHUNK_HEADER.size > length:
            raise ModelError(errors.TRUNCATED, "a GLB chunk header is cut short")
        size, kind = CHUNK_HEADER.unpack_from(data, offset)
        offset += CHUNK_HEADER.size
        if offset + size > length:
            raise ModelError(errors.TRUNCATED, "a GLB chunk is cut short", declared=size)
        body = data[offset : offset + size]
        offset += size
        if document is None:
            if kind != CHUNK_JSON:
                raise _malformed("the GLB's first chunk is not JSON")
            document = _json(body)
        elif kind == CHUNK_BIN and binary is None:
            binary = body
    if document is None:
        raise ModelError(errors.TRUNCATED, "the GLB has no JSON chunk")
    return document, binary


def _list(document: Mapping[str, Any], name: str) -> list[Any]:
    value = document.get(name, [])
    if not isinstance(value, list):
        raise _malformed(f"'{name}' is not a list")
    return value


def _get(items: Sequence[Any], index: Any, what: str) -> dict[str, Any]:
    if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(items):
        raise _malformed(f"{what} {index!r} does not exist", what=what)
    item = items[index]
    if not isinstance(item, dict):
        raise _malformed(f"{what} {index} is not an object", what=what)
    return item


def _count(value: Any, what: str, low: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < low:
        raise _malformed(f"{what} must be a whole number of at least {low}", what=what)
    return value


def _inside(folder: Path, uri: str) -> Path:
    """The file a relative URI names, refused when it resolves outside `folder`."""
    name = unquote(uri)
    candidate = Path(name)
    if ":" in name or candidate.is_absolute() or name.startswith(("/", "\\")):
        raise ModelError(
            errors.PATH_OUTSIDE, f"the buffer '{uri}' is not a path inside the model's folder", uri=uri[:200]
        )
    base = folder.resolve()
    target = (base / candidate).resolve()
    if not target.is_relative_to(base):
        raise ModelError(
            errors.PATH_OUTSIDE, f"the buffer '{uri}' resolves outside the model's folder", uri=uri[:200]
        )
    return target


class _Reader:
    def __init__(
        self, document: dict[str, Any], binary: bytes | None, folder: Path | None, token: CancelToken | None
    ) -> None:
        self.document = document
        self.binary = binary
        self.folder = folder
        self.token = token
        self.buffers: dict[int, bytes] = {}
        self.accessors: dict[int, np.ndarray] = {}
        asset = document.get("asset")
        if not isinstance(asset, dict) or not str(asset.get("version", "")).startswith("2"):
            raise _malformed("its asset version is not 2.x")
        required = document.get("extensionsRequired", [])
        if not isinstance(required, list):
            raise _malformed("'extensionsRequired' is not a list")
        for extension in required:
            if extension not in SUPPORTED_EXTENSIONS:
                raise ModelError(
                    errors.EXTENSION_UNSUPPORTED,
                    f"the model requires the extension '{extension}', which is not supported",
                    extension=str(extension)[:100],
                )
        self.buffer_list = _list(document, "buffers")
        self.views = _list(document, "bufferViews")
        self.accessor_list = _list(document, "accessors")
        self.meshes = _list(document, "meshes")
        self.nodes = _list(document, "nodes")
        self.material_list = _list(document, "materials")
        self._check_buffer_total()

    def _check_buffer_total(self) -> None:
        total = 0
        for index in range(len(self.buffer_list)):
            total += _count(
                _get(self.buffer_list, index, "buffer").get("byteLength"), "a buffer's byteLength"
            )
        if total > MAX_BUFFER_BYTES:
            raise ModelError(
                errors.BUFFERS_TOO_LARGE,
                f"the model's buffers are {total} bytes, more than the cap of {MAX_BUFFER_BYTES}",
                size=total,
                limit=MAX_BUFFER_BYTES,
            )

    def check(self) -> None:
        if self.token is not None:
            self.token.check()

    def buffer(self, index: int) -> bytes:
        found = self.buffers.get(index)
        if found is not None:
            return found
        entry = _get(self.buffer_list, index, "buffer")
        length = _count(entry.get("byteLength"), "a buffer's byteLength", 1)
        uri = entry.get("uri")
        if uri is None:
            if index != 0 or self.binary is None:
                raise _malformed(f"buffer {index} has no URI and no GLB binary chunk", buffer=index)
            data = self.binary
        elif not isinstance(uri, str):
            raise _malformed(f"buffer {index} has a URI that is not text", buffer=index)
        elif uri.startswith("data:"):
            data = self._data_uri(uri, index)
        else:
            data = self._external(uri)
        if len(data) < length:
            raise ModelError(
                errors.TRUNCATED,
                f"buffer {index} has {len(data)} bytes, fewer than its byteLength {length}",
                buffer=index,
                size=len(data),
                declared=length,
            )
        data = data[:length]
        self.buffers[index] = data
        return data

    @staticmethod
    def _data_uri(uri: str, index: int) -> bytes:
        prefix = next((p for p in DATA_URI_PREFIXES if uri.startswith(p)), None)
        if prefix is None:
            raise _malformed(f"buffer {index} is a data URI that is not base64 binary", buffer=index)
        try:
            return base64.b64decode(uri[len(prefix) :], validate=True)
        except (binascii.Error, ValueError):
            raise _malformed(f"buffer {index} is a data URI that is not valid base64", buffer=index) from None

    def _external(self, uri: str) -> bytes:
        if self.folder is None:
            raise ModelError(
                errors.PATH_OUTSIDE,
                f"the buffer '{uri}' names a file, and this model has no folder",
                uri=uri[:200],
            )
        target = _inside(self.folder, uri)
        try:
            size = target.stat().st_size
        except OSError:
            raise ModelError(errors.NOT_FOUND, f"the buffer file '{uri}' is missing", uri=uri[:200]) from None
        if size > MAX_BUFFER_BYTES:
            raise ModelError(
                errors.BUFFERS_TOO_LARGE,
                f"the buffer file '{uri}' is {size} bytes, more than the cap of {MAX_BUFFER_BYTES}",
                size=size,
                limit=MAX_BUFFER_BYTES,
            )
        return target.read_bytes()

    def _view(self, index: Any) -> tuple[bytes, int, int, int | None]:
        """A buffer view's buffer, offset, length and stride."""
        view = _get(self.views, index, "bufferView")
        data = self.buffer(view.get("buffer"))
        offset = _count(view.get("byteOffset", 0), "a bufferView's byteOffset")
        length = _count(view.get("byteLength"), "a bufferView's byteLength", 1)
        stride = view.get("byteStride")
        if stride is not None:
            stride = _count(stride, "a bufferView's byteStride", 4)
            if stride > 252 or stride % 4:
                raise _malformed("a bufferView's byteStride must be a multiple of 4 from 4 to 252")
        if offset + length > len(data):
            raise ModelError(
                errors.ACCESSOR_RANGE,
                f"bufferView {index} runs past the end of its buffer",
                view=int(index),
                end=offset + length,
                size=len(data),
            )
        return data, offset, length, stride

    def _read(
        self, view_index: Any, byte_offset: int, count: int, dtype: str, width: int, what: str
    ) -> np.ndarray:
        data, offset, length, stride = self._view(view_index)
        size = np.dtype(dtype).itemsize
        element = size * width
        step = element if stride is None else stride
        if byte_offset % size:
            raise _malformed(f"{what} is not aligned to its component size")
        end = byte_offset + step * (count - 1) + element if count else 0
        if end > length:
            raise ModelError(
                errors.ACCESSOR_RANGE,
                f"{what} needs {end} bytes of a bufferView of {length}",
                end=end,
                size=length,
            )
        if count == 0:
            return np.zeros((0, width), dtype=dtype)
        array = np.ndarray(
            shape=(count, width),
            dtype=dtype,
            buffer=data,
            offset=offset + byte_offset,
            strides=(step, size),
        )
        return np.array(array, copy=True)

    def accessor(self, index: Any) -> np.ndarray:
        """An accessor's values, (count, width), as float64, normalised when it says so, with its sparse
        values in place."""
        if isinstance(index, int) and not isinstance(index, bool) and index in self.accessors:
            return self.accessors[index]
        acc = _get(self.accessor_list, index, "accessor")
        component = acc.get("componentType")
        if component not in COMPONENTS:
            raise _malformed(f"accessor {index} has an unknown componentType", accessor=int(index))
        kind = acc.get("type")
        if kind not in WIDTHS:
            raise _malformed(f"accessor {index} has an unknown type", accessor=int(index))
        dtype, width = COMPONENTS[component], WIDTHS[kind]
        count = _count(acc.get("count"), "an accessor's count", 1)
        if count > 3 * MAX_TRIANGLES:
            raise ModelError(
                errors.TOO_MANY_TRIANGLES,
                f"accessor {index} has {count} elements, more than {MAX_TRIANGLES} triangles hold",
                count=count,
                limit=MAX_TRIANGLES,
            )
        offset = _count(acc.get("byteOffset", 0), "an accessor's byteOffset")
        if "bufferView" in acc:
            raw = self._read(acc["bufferView"], offset, count, dtype, width, f"accessor {index}")
        else:
            raw = np.zeros((count, width), dtype=dtype)
        sparse = acc.get("sparse")
        if sparse is not None:
            raw = self._sparse(raw, sparse, dtype, width, index)
        values = raw.astype(np.float64)
        if acc.get("normalized", False) and component != 5126:
            info = np.iinfo(np.dtype(dtype))
            values = values / info.max if info.min == 0 else np.maximum(values / info.max, -1.0)
        check_finite(values, f"accessor {index}'s values")
        self.accessors[int(index)] = values
        return values

    def _sparse(self, raw: np.ndarray, sparse: Any, dtype: str, width: int, index: Any) -> np.ndarray:
        if not isinstance(sparse, dict):
            raise _malformed(f"accessor {index}'s sparse is not an object")
        count = _count(sparse.get("count"), "a sparse count", 1)
        if count > len(raw):
            raise ModelError(
                errors.ACCESSOR_RANGE,
                f"accessor {index} has {count} sparse values for {len(raw)} elements",
                count=count,
                size=len(raw),
            )
        where, values = sparse.get("indices"), sparse.get("values")
        if not isinstance(where, dict) or not isinstance(values, dict):
            raise _malformed(f"accessor {index}'s sparse has no indices or values")
        if where.get("componentType") not in INDEX_TYPES:
            raise _malformed(f"accessor {index}'s sparse indices have an invalid componentType")
        positions = self._read(
            where.get("bufferView"),
            _count(where.get("byteOffset", 0), "a sparse byteOffset"),
            count,
            COMPONENTS[where["componentType"]],
            1,
            f"accessor {index}'s sparse indices",
        )[:, 0].astype(np.int64)
        replacements = self._read(
            values.get("bufferView"),
            _count(values.get("byteOffset", 0), "a sparse byteOffset"),
            count,
            dtype,
            width,
            f"accessor {index}'s sparse values",
        )
        if len(positions) and (int(positions.max()) >= len(raw)):
            raise ModelError(
                errors.ACCESSOR_RANGE,
                f"accessor {index} has a sparse index past its {len(raw)} elements",
                index=int(positions.max()),
                size=len(raw),
            )
        if len(positions) > 1 and bool(np.any(np.diff(positions) <= 0)):
            raise _malformed(f"accessor {index}'s sparse indices are not strictly increasing")
        out = raw.copy()
        out[positions] = replacements
        return out

    def material(self, index: Any) -> Material:
        if index is None:
            return Material(DEFAULT_MATERIAL, DEFAULT_RGBA)
        entry = _get(self.material_list, index, "material")
        name = entry.get("name")
        name = name if isinstance(name, str) and name else f"material_{index}"
        pbr = entry.get("pbrMetallicRoughness", {})
        if not isinstance(pbr, dict):
            raise _malformed(f"material {index}'s pbrMetallicRoughness is not an object")
        factor = pbr.get("baseColorFactor", list(DEFAULT_RGBA))
        if (
            not isinstance(factor, list)
            or len(factor) != 4
            or not all(isinstance(v, int | float) and not isinstance(v, bool) for v in factor)
            or not all(math.isfinite(v) for v in factor)
        ):
            raise _malformed(f"material {index}'s baseColorFactor is not four numbers")
        red, green, blue, alpha = (min(max(float(v), 0.0), 1.0) for v in factor)
        rgba = (srgb(red), srgb(green), srgb(blue), alpha)
        texture = ""
        base = pbr.get("baseColorTexture")
        if isinstance(base, dict):
            texture = self._texture_name(base.get("index"))
        return Material(name, rgba, texture)

    def _texture_name(self, index: Any) -> str:
        textures = _list(self.document, "textures")
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(textures):
            return ""
        texture = textures[index]
        source = texture.get("source") if isinstance(texture, dict) else None
        images = _list(self.document, "images")
        if isinstance(source, int) and not isinstance(source, bool) and 0 <= source < len(images):
            image = images[source]
            if isinstance(image, dict):
                for key in ("name", "uri"):
                    value = image.get(key)
                    if isinstance(value, str) and not value.startswith("data:"):
                        return value[:200]
        return f"texture_{index}"


def srgb(linear: float) -> float:
    """A linear colour component of a glTF file as the sRGB one a mesh holds, as an OBJ's and an IFC's are."""
    return linear * 12.92 if linear <= 0.0031308 else 1.055 * linear ** (1.0 / 2.4) - 0.055


def triangles_of(mode: int, indices: np.ndarray) -> np.ndarray:
    """The triangles of a primitive's index list (m, 3), counter-clockwise as the specification orders them:
    a strip's triangle i is (i, i + 1, i + 2) for an even i and (i, i + 2, i + 1) for an odd one; a fan's is
    (i + 1, i + 2, 0)."""
    count = len(indices)
    if mode == TRIANGLES:
        usable = count - count % 3
        return indices[:usable].reshape(-1, 3)
    if count < 3:
        return np.zeros((0, 3), dtype=np.int64)
    i = np.arange(count - 2)
    if mode == TRIANGLE_STRIP:
        odd = i % 2
        return np.stack([indices[i], indices[i + 1 + odd], indices[i + 2 - odd]], axis=1)
    return np.stack([indices[i + 1], indices[i + 2], np.full(len(i), indices[0])], axis=1)


def quaternion_matrix(q: Sequence[float]) -> np.ndarray:
    """The rotation of a unit quaternion (x, y, z, w)."""
    x, y, z, w = (float(v) for v in q)
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if norm == 0.0:
        raise _malformed("a node's rotation is a zero quaternion")
    x, y, z, w = x / norm, y / norm, z / norm, w / norm
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )


def _numbers(value: Any, size: int, what: str) -> list[float]:
    if (
        not isinstance(value, list)
        or len(value) != size
        or not all(isinstance(v, int | float) and not isinstance(v, bool) for v in value)
        or not all(math.isfinite(v) for v in value)
    ):
        raise _malformed(f"a node's {what} is not {size} finite numbers", what=what)
    return [float(v) for v in value]


def local_matrix(node: Mapping[str, Any]) -> np.ndarray:
    """A node's local transform: its column-major `matrix`, or `T · R · S`."""
    if "matrix" in node:
        return np.array(_numbers(node["matrix"], 16, "matrix")).reshape(4, 4).T
    translation = np.eye(4)
    translation[:3, 3] = _numbers(node.get("translation", [0, 0, 0]), 3, "translation")
    rotation = np.eye(4)
    rotation[:3, :3] = quaternion_matrix(_numbers(node.get("rotation", [0, 0, 0, 1]), 4, "rotation"))
    scale = np.diag([*_numbers(node.get("scale", [1, 1, 1]), 3, "scale"), 1.0])
    return translation @ rotation @ scale


def _roots(document: Mapping[str, Any], nodes: Sequence[Any]) -> list[Any]:
    scenes = _list(document, "scenes")
    if scenes:
        chosen = document.get("scene", 0)
        scene = _get(scenes, chosen, "scene")
        roots = scene.get("nodes", [])
        if not isinstance(roots, list):
            raise _malformed("a scene's nodes is not a list")
        return roots
    children: set[int] = set()
    for node in nodes:
        if isinstance(node, dict):
            for child in node.get("children", []) or []:
                if isinstance(child, int):
                    children.add(child)
    return [index for index in range(len(nodes)) if index not in children]


def read_document(
    document: dict[str, Any],
    binary: bytes | None = None,
    folder: Path | None = None,
    token: CancelToken | None = None,
) -> ModelMesh:
    """The triangles of a parsed glTF document, with the GLB binary chunk and the folder its external buffers
    are read from."""
    reader = _Reader(document, binary, folder, token)
    pieces: list[Piece] = []
    materials: list[Material] = []
    material_slots: dict[Any, int] = {}
    total = 0
    visited: set[int] = set()
    stack: list[tuple[Any, np.ndarray, int]] = [
        (root, np.eye(4), 1) for root in reversed(_roots(document, reader.nodes))
    ]
    while stack:
        index, parent, depth = stack.pop()
        if depth > MAX_DEPTH:
            raise ModelError(
                errors.HIERARCHY_TOO_DEEP,
                f"the node hierarchy is more than {MAX_DEPTH} levels deep",
                limit=MAX_DEPTH,
            )
        node = _get(reader.nodes, index, "node")
        if index in visited:
            raise _malformed(f"node {index} appears twice in the hierarchy (a cycle or a shared node)")
        visited.add(index)
        reader.check()
        world = parent @ local_matrix(node)
        if "mesh" in node:
            mesh = _get(reader.meshes, node["mesh"], "mesh")
            for primitive in _list(mesh, "primitives"):
                piece = _piece(reader, primitive, world)
                if piece is None:
                    continue
                total += len(piece.indices)
                if total > MAX_TRIANGLES:
                    raise ModelError(
                        errors.TOO_MANY_TRIANGLES,
                        f"the model has more than {MAX_TRIANGLES} triangles",
                        limit=MAX_TRIANGLES,
                    )
                key = primitive.get("material")
                if key not in material_slots:
                    material_slots[key] = len(materials)
                    materials.append(reader.material(key))
                piece.material = material_slots[key]
                pieces.append(piece)
        children = node.get("children", [])
        if not isinstance(children, list):
            raise _malformed(f"node {index}'s children is not a list")
        for child in reversed(children):
            stack.append((child, world, depth + 1))
    return assemble(pieces, materials, 1.0)


def _piece(reader: _Reader, primitive: Any, world: np.ndarray) -> Piece | None:
    if not isinstance(primitive, dict):
        raise _malformed("a mesh primitive is not an object")
    mode = primitive.get("mode", TRIANGLES)
    if mode not in (0, 1, 2, 3, TRIANGLES, TRIANGLE_STRIP, TRIANGLE_FAN):
        raise _malformed(f"a primitive has the unknown mode {mode!r}")
    if mode not in (TRIANGLES, TRIANGLE_STRIP, TRIANGLE_FAN):
        return None
    for extension in primitive.get("extensions", {}) or {}:
        if extension not in SUPPORTED_EXTENSIONS:
            raise ModelError(
                errors.EXTENSION_UNSUPPORTED,
                f"a primitive uses the extension '{extension}', which is not supported",
                extension=str(extension)[:100],
            )
    attributes = primitive.get("attributes")
    if not isinstance(attributes, dict) or "POSITION" not in attributes:
        raise _malformed("a primitive has no POSITION attribute")
    positions = reader.accessor(attributes["POSITION"])
    if positions.shape[1] != 3:
        raise _malformed("a primitive's POSITION is not VEC3")
    normals = None
    if "NORMAL" in attributes:
        normals = reader.accessor(attributes["NORMAL"])
        if normals.shape != positions.shape:
            raise _malformed("a primitive's NORMAL does not match its POSITION")
    if "indices" in primitive:
        acc = _get(reader.accessor_list, primitive["indices"], "accessor")
        if acc.get("componentType") not in INDEX_TYPES or acc.get("type") != "SCALAR":
            raise _malformed("a primitive's indices are not unsigned SCALARs")
        indices = reader.accessor(primitive["indices"])[:, 0].astype(np.int64)
    else:
        indices = np.arange(len(positions), dtype=np.int64)
    if len(indices) and int(indices.max()) >= len(positions):
        raise ModelError(
            errors.INDEX_RANGE,
            f"a primitive's index {int(indices.max())} is past its {len(positions)} vertices",
            index=int(indices.max()),
            count=len(positions),
        )
    triangles = triangles_of(mode, indices)
    linear = world[:3, :3]
    moved = positions @ linear.T + world[:3, 3]
    determinant = float(np.linalg.det(linear))
    if normals is not None:
        # the inverse transpose, applied to rows; a node that flattens its mesh gets flat normals instead
        normals = unit_rows(normals @ np.linalg.inv(linear)) if abs(determinant) > 1e-300 else None
    if determinant < 0.0:
        triangles = triangles[:, [0, 2, 1]]
    return Piece(moved, normals, triangles, 0)


def read_bytes(data: bytes, folder: Path | None = None, token: CancelToken | None = None) -> ModelMesh:
    """A glTF (JSON) or GLB model from its bytes; external buffers are read from `folder`."""
    if data[:4] == GLB_MAGIC:
        document, binary = split_glb(data)
    else:
        document, binary = _json(data), None
    return read_document(document, binary, folder, token)


def read_gltf(path: Path, token: CancelToken | None = None) -> ModelMesh:
    """A `.gltf` or `.glb` file, its external buffers read from its own folder only."""
    path = Path(path)
    try:
        size = path.stat().st_size
    except OSError:
        raise ModelError(errors.NOT_FOUND, f"the file '{path.name}' cannot be read", name=path.name) from None
    if size > MAX_BUFFER_BYTES + MAX_JSON_BYTES:
        raise ModelError(
            errors.BUFFERS_TOO_LARGE,
            f"'{path.name}' is {size} bytes, more than the cap of {MAX_BUFFER_BYTES}",
            size=size,
            limit=MAX_BUFFER_BYTES,
        )
    return read_bytes(path.read_bytes(), path.parent, token)
