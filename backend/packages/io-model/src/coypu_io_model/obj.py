"""A Wavefront OBJ reader (T-192).

It reads `v` (x, y, z; a fourth weight is ignored), `vn`, `vt` (ignored, as are texture coordinates in a
face), `f` with polygons fanned into triangles `(v0, vi, vi+1)`, positive and negative (relative) indices,
`usemtl` names, and `Kd` from each `mtllib` file, which must lie inside the model's folder. Groups, objects,
smoothing groups, lines and points are left out. When every corner of every face names a normal, the normals
are kept; otherwise the whole model gets flat normals. The result is in the source's axes (y up by default)
and units: `axes.to_project` maps it.
"""

from __future__ import annotations

import math
from dataclasses import replace
from pathlib import Path
from typing import Final

import numpy as np

from coypu_io_model import errors
from coypu_io_model.errors import ModelError
from coypu_io_model.gltf import MAX_BUFFER_BYTES, _inside
from coypu_io_model.mesh import (
    DEFAULT_MATERIAL,
    DEFAULT_RGBA,
    MAX_MATERIALS,
    MAX_TRIANGLES,
    Material,
    ModelMesh,
    Piece,
    assemble,
)
from coypu_kernel.cancel import CancelToken

CHECK_EVERY: Final = 65_536  # lines between two looks at the token
MAX_MTL_BYTES: Final = 16 * 1024 * 1024


def _number(token: str, line: int) -> float:
    try:
        value = float(token)
    except ValueError:
        raise ModelError(
            errors.MALFORMED, f"line {line} of the OBJ has '{token[:40]}' where a number goes", line=line
        ) from None
    if not math.isfinite(value):
        raise ModelError(
            errors.NOT_FINITE, f"line {line} of the OBJ has a number that is not finite", line=line
        )
    return value


def _index(token: str, count: int, line: int, what: str) -> int:
    """A 1-based or negative (relative) index into `count` items, as a 0-based one."""
    try:
        raw = int(token)
    except ValueError:
        raise ModelError(
            errors.MALFORMED, f"line {line} of the OBJ has '{token[:40]}' where an index goes", line=line
        ) from None
    resolved = raw - 1 if raw > 0 else count + raw
    if raw == 0 or not 0 <= resolved < count:
        raise ModelError(
            errors.INDEX_RANGE,
            f"line {line} of the OBJ names {what} {raw}, but {count} are defined before it",
            line=line,
            index=raw,
            count=count,
        )
    return resolved


def read_mtl(text: str) -> dict[str, tuple[float, float, float, float]]:
    """The diffuse colour (`Kd`, with `d` or `Tr` as alpha) of each material of an MTL file."""
    colours: dict[str, list[float]] = {}
    current: list[float] | None = None
    for number, raw in enumerate(text.splitlines(), start=1):
        parts = raw.split("#", 1)[0].split()
        if not parts:
            continue
        keyword = parts[0]
        if keyword == "newmtl" and len(parts) >= 2:
            current = [1.0, 1.0, 1.0, 1.0]
            colours[" ".join(parts[1:])] = current
        elif current is not None and keyword == "Kd" and len(parts) >= 4:
            current[:3] = [min(max(_number(v, number), 0.0), 1.0) for v in parts[1:4]]
        elif current is not None and keyword == "d" and len(parts) >= 2:
            current[3] = min(max(_number(parts[1], number), 0.0), 1.0)
        elif current is not None and keyword == "Tr" and len(parts) >= 2:
            current[3] = min(max(1.0 - _number(parts[1], number), 0.0), 1.0)
    return {name: (rgba[0], rgba[1], rgba[2], rgba[3]) for name, rgba in colours.items()}


def read_text(text: str, folder: Path | None = None, token: CancelToken | None = None) -> ModelMesh:
    """The triangles of an OBJ's text; its `mtllib` files are read from `folder`."""
    vertices: list[tuple[float, float, float]] = []
    normals: list[tuple[float, float, float]] = []
    corner_v: list[int] = []
    corner_n: list[int] = []
    tri_material: list[int] = []
    materials: list[str] = []
    slots: dict[str, int] = {}
    colours: dict[str, tuple[float, float, float, float]] = {}
    current = DEFAULT_MATERIAL
    every_normal = True
    for number, raw in enumerate(text.splitlines(), start=1):
        if token is not None and number % CHECK_EVERY == 0:
            token.check()
        line = raw.strip()
        if not line or line[0] == "#":
            continue
        parts = line.split()
        keyword = parts[0]
        if keyword == "v":
            if len(parts) < 4:
                raise ModelError(
                    errors.MALFORMED, f"line {number} of the OBJ has a 'v' with fewer than 3 numbers"
                )
            vertices.append((_number(parts[1], number), _number(parts[2], number), _number(parts[3], number)))
        elif keyword == "vn":
            if len(parts) < 4:
                raise ModelError(
                    errors.MALFORMED, f"line {number} of the OBJ has a 'vn' with fewer than 3 numbers"
                )
            normals.append((_number(parts[1], number), _number(parts[2], number), _number(parts[3], number)))
        elif keyword == "f":
            if len(parts) < 4:
                raise ModelError(
                    errors.MALFORMED, f"line {number} of the OBJ has a face of fewer than 3 corners"
                )
            face_v: list[int] = []
            face_n: list[int] = []
            for corner in parts[1:]:
                fields = corner.split("/")
                face_v.append(_index(fields[0], len(vertices), number, "vertex"))
                if len(fields) >= 3 and fields[2]:
                    face_n.append(_index(fields[2], len(normals), number, "normal"))
                else:
                    face_n.append(-1)
                    every_normal = False
            if current not in slots:
                if len(materials) >= MAX_MATERIALS:
                    raise ModelError(errors.TOO_MANY_MATERIALS, "the OBJ uses too many materials")
                slots[current] = len(materials)
                materials.append(current)
            for i in range(1, len(face_v) - 1):
                corner_v.extend((face_v[0], face_v[i], face_v[i + 1]))
                corner_n.extend((face_n[0], face_n[i], face_n[i + 1]))
                tri_material.append(slots[current])
            if len(tri_material) > MAX_TRIANGLES:
                raise ModelError(
                    errors.TOO_MANY_TRIANGLES,
                    f"the model has more than {MAX_TRIANGLES} triangles",
                    limit=MAX_TRIANGLES,
                )
        elif keyword == "usemtl":
            current = " ".join(parts[1:]) or DEFAULT_MATERIAL
        elif keyword == "mtllib" and folder is not None:
            for name in parts[1:]:
                colours.update(_mtl(folder, name))
    if not tri_material:
        raise ModelError(errors.EMPTY, "the OBJ has no faces")
    positions = np.asarray(vertices, dtype=np.float64)
    v_index = np.asarray(corner_v, dtype=np.int64).reshape(-1, 3)
    if every_normal:
        pairs = np.stack([np.asarray(corner_v), np.asarray(corner_n)], axis=1)
        unique, inverse = np.unique(pairs, axis=0, return_inverse=True)
        piece_positions = positions[unique[:, 0]]
        piece_normals = np.asarray(normals, dtype=np.float64)[unique[:, 1]]
        piece_indices = inverse.reshape(-1, 3)
    else:
        piece_positions, piece_normals, piece_indices = positions, None, v_index
    table = tuple(Material(name, colours.get(name, DEFAULT_RGBA)) for name in materials)
    mesh = assemble([Piece(piece_positions, piece_normals, piece_indices, 0)], table, 1.0)
    # one piece keeps the triangles in file order, so each takes its own material back
    return replace(mesh, material_index=np.asarray(tri_material, dtype=np.int64))


def _mtl(folder: Path, name: str) -> dict[str, tuple[float, float, float, float]]:
    path = _inside(folder, name)
    try:
        size = path.stat().st_size
    except OSError:
        return {}  # a missing material library leaves the default colours
    if size > MAX_MTL_BYTES:
        raise ModelError(
            errors.BUFFERS_TOO_LARGE,
            f"the material library '{name}' is {size} bytes, more than the cap of {MAX_MTL_BYTES}",
            size=size,
            limit=MAX_MTL_BYTES,
        )
    return read_mtl(path.read_bytes().decode("utf-8", errors="replace"))


def read_obj(path: Path, token: CancelToken | None = None) -> ModelMesh:
    """An `.obj` file, its `mtllib` files read from its own folder only."""
    path = Path(path)
    try:
        size = path.stat().st_size
    except OSError:
        raise ModelError(errors.NOT_FOUND, f"the file '{path.name}' cannot be read", name=path.name) from None
    if size > MAX_BUFFER_BYTES:
        raise ModelError(
            errors.BUFFERS_TOO_LARGE,
            f"'{path.name}' is {size} bytes, more than the cap of {MAX_BUFFER_BYTES}",
            size=size,
            limit=MAX_BUFFER_BYTES,
        )
    return read_text(path.read_bytes().decode("utf-8", errors="replace"), path.parent, token)
