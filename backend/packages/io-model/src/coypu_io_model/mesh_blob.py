"""The internal mesh blob (ADR 0022 §2, T-192): a model converted once, stored by the SHA-256 of its bytes.

The blob is glTF-equivalent and little-endian, every section starting on a 4-byte boundary:

- the header, 48 bytes: the magic `CMB1`, u32 version (1), u32 vertex count n, u32 triangle count m, u32
  material count k, u32 material table bytes, and 6 × f32 bounds (min x, y, z, then max x, y, z);
- the material table: k entries, each a u32 name length, the UTF-8 name padded with zeros to 4 bytes, and
  4 × f32 RGBA;
- positions: n × 3 f32, z-up metres in the item's frame;
- normals: n × 3 f32, unit length (computed flat when the source has none);
- indices: m × 3 u32, counter-clockwise from outside (glTF's winding);
- material index: m × u16, padded with zeros to 4 bytes.

The same mesh always gives the same bytes, so a glTF file and the GLB of the same model give the same hash.
`decode` checks every length, count, index, material index and value before it returns arrays, so a blob from
a file or a child process is either read in full or refused with `model.blob`.
"""

from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass
from functools import cached_property
from typing import Final

import numpy as np

from coypu_io_model import errors
from coypu_io_model.errors import ModelError
from coypu_io_model.mesh import (
    MAX_MATERIALS,
    MAX_NAME_BYTES,
    MAX_TRIANGLES,
    Material,
    ModelMesh,
    check_finite,
    check_triangles,
    flat,
)

MAGIC: Final = b"CMB1"
VERSION: Final = 1
HEADER: Final = struct.Struct("<4s5I6f")
MAX_VERTICES: Final = 3 * MAX_TRIANGLES
MEDIA_TYPE: Final = "application/vnd.coypu.mesh"


def _pad(size: int) -> int:
    return (-size) % 4


@dataclass(frozen=True, eq=False)
class MeshBlob:
    """A decoded blob: its arrays as the blob holds them, and its bytes."""

    data: bytes
    positions: np.ndarray  # <f4 (n, 3)
    normals: np.ndarray  # <f4 (n, 3)
    indices: np.ndarray  # <u4 (m, 3)
    material_index: np.ndarray  # <u2 (m,)
    materials: tuple[Material, ...]
    bounds: tuple[tuple[float, float, float], tuple[float, float, float]]

    @cached_property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()

    @property
    def triangle_count(self) -> int:
        return len(self.indices)

    @property
    def vertex_count(self) -> int:
        return len(self.positions)


def _material_bytes(material: Material) -> bytes:
    name = material.name.encode("utf-8")
    if len(name) > MAX_NAME_BYTES:
        name = name[:MAX_NAME_BYTES].decode("utf-8", errors="ignore").encode("utf-8")
    rgba = np.clip(np.asarray(material.rgba, dtype=np.float64), 0.0, 1.0)
    check_finite(rgba, "material colours")
    return b"".join(
        (struct.pack("<I", len(name)), name, b"\0" * _pad(len(name)), rgba.astype("<f4").tobytes())
    )


def encode(mesh: ModelMesh) -> bytes:
    """The blob of `mesh`: float32 positions and normals (flat normals when the mesh has none), u32 indices,
    u16 material indices, the material table and the bounds."""
    indices = np.asarray(mesh.indices, dtype=np.int64).reshape(-1, 3)
    positions = np.asarray(mesh.positions, dtype=np.float64).reshape(-1, 3)
    normals = mesh.normals
    if normals is None:
        positions, normals, indices = flat(positions, indices)
    check_triangles(len(indices))
    if len(indices) == 0:
        raise ModelError(errors.EMPTY, "the model has no triangles")
    if int(indices.min()) < 0 or int(indices.max()) >= len(positions):
        raise ModelError(errors.INDEX_RANGE, "a triangle names a vertex the model does not have")
    if len(mesh.materials) > MAX_MATERIALS or len(mesh.materials) == 0:
        raise ModelError(
            errors.TOO_MANY_MATERIALS, f"a model has from 1 to {MAX_MATERIALS} materials", limit=MAX_MATERIALS
        )
    material_index = np.asarray(mesh.material_index, dtype=np.int64)
    if material_index.shape != (len(indices),) or (
        len(material_index)
        and (int(material_index.min()) < 0 or int(material_index.max()) >= len(mesh.materials))
    ):
        raise ModelError(errors.MALFORMED, "a triangle names a material the model does not have")
    check_finite(positions, "positions")
    check_finite(normals, "normals")
    pos32 = np.ascontiguousarray(positions, dtype="<f4")
    nrm32 = np.ascontiguousarray(normals, dtype="<f4")
    check_finite(pos32, "positions")  # a float64 beyond the float32 range becomes infinite here
    low = pos32.min(axis=0)
    high = pos32.max(axis=0)
    table = b"".join(_material_bytes(material) for material in mesh.materials)
    header = HEADER.pack(
        MAGIC,
        VERSION,
        len(pos32),
        len(indices),
        len(mesh.materials),
        len(table),
        *low.tolist(),
        *high.tolist(),
    )
    material16 = np.ascontiguousarray(material_index, dtype="<u2").tobytes()
    return b"".join(
        (
            header,
            table,
            pos32.tobytes(),
            nrm32.tobytes(),
            np.ascontiguousarray(indices, dtype="<u4").tobytes(),
            material16,
            b"\0" * _pad(len(material16)),
        )
    )


def _refuse(reason: str) -> ModelError:
    return ModelError(errors.BLOB, f"the mesh blob is not valid: {reason}", reason=reason)


def _materials(view: memoryview, count: int) -> tuple[Material, ...]:
    materials: list[Material] = []
    offset = 0
    for _ in range(count):
        if offset + 4 > len(view):
            raise _refuse("the material table is cut short")
        (size,) = struct.unpack_from("<I", view, offset)
        offset += 4
        if size > MAX_NAME_BYTES or offset + size + _pad(size) + 16 > len(view):
            raise _refuse("a material entry is cut short")
        try:
            name = bytes(view[offset : offset + size]).decode("utf-8")
        except UnicodeDecodeError:
            raise _refuse("a material name is not UTF-8") from None
        offset += size + _pad(size)
        rgba = np.frombuffer(view[offset : offset + 16], dtype="<f4")
        if not bool(np.all(np.isfinite(rgba))) or bool(np.any((rgba < 0.0) | (rgba > 1.0))):
            raise _refuse("a material colour is outside 0 to 1")
        offset += 16
        materials.append(Material(name, tuple(float(v) for v in rgba)))  # type: ignore[arg-type]
    if offset != len(view):
        raise _refuse("the material table has bytes after its last entry")
    return tuple(materials)


def decode(data: bytes) -> MeshBlob:
    """The blob's arrays, every part checked. Raises `ModelError` (`model.blob`) for anything else."""
    if not isinstance(data, bytes | bytearray) or len(data) < HEADER.size:
        raise _refuse("it is shorter than its header")
    data = bytes(data)
    magic, version, n, m, k, table_bytes, *bounds = HEADER.unpack_from(data, 0)
    if magic != MAGIC:
        raise _refuse("it does not start with the blob's magic")
    if version != VERSION:
        raise _refuse(f"version {version} is not known")
    if n > MAX_VERTICES or m > MAX_TRIANGLES or not 1 <= k <= MAX_MATERIALS or m == 0 or n == 0:
        raise _refuse("a count is outside its range")
    if table_bytes % 4:
        raise _refuse("the material table is not aligned")
    material_bytes = 2 * m
    expected = HEADER.size + table_bytes + 24 * n + 12 * m + material_bytes + _pad(material_bytes)
    if len(data) != expected:
        raise _refuse(f"it has {len(data)} bytes where its counts need {expected}")
    view = memoryview(data)
    offset = HEADER.size
    materials = _materials(view[offset : offset + table_bytes], k)
    offset += table_bytes
    positions = np.frombuffer(data, dtype="<f4", count=3 * n, offset=offset).reshape(n, 3)
    offset += 12 * n
    normals = np.frombuffer(data, dtype="<f4", count=3 * n, offset=offset).reshape(n, 3)
    offset += 12 * n
    indices = np.frombuffer(data, dtype="<u4", count=3 * m, offset=offset).reshape(m, 3)
    offset += 12 * m
    material_index = np.frombuffer(data, dtype="<u2", count=m, offset=offset)
    offset += material_bytes
    if any(data[offset:]):
        raise _refuse("its padding is not zero")
    if not (bool(np.all(np.isfinite(positions))) and bool(np.all(np.isfinite(normals)))):
        raise _refuse("a position or a normal is not finite")
    if int(indices.max()) >= n:
        raise _refuse("a triangle names a vertex past the vertex count")
    if int(material_index.max()) >= k:
        raise _refuse("a triangle names a material past the material count")
    low = tuple(float(v) for v in positions.min(axis=0))
    high = tuple(float(v) for v in positions.max(axis=0))
    if (low, high) != (tuple(bounds[:3]), tuple(bounds[3:])):
        raise _refuse("its bounds are not the bounds of its positions")
    return MeshBlob(
        data=data,
        positions=positions,
        normals=normals,
        indices=indices,
        material_index=material_index,
        materials=materials,
        bounds=(low, high),  # type: ignore[arg-type]
    )
