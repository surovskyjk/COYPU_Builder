"""The one type every reader returns (T-192 contract 1), and the pieces it is assembled from.

A `ModelMesh` holds float64 positions (n, 3), normals (n, 3) or None, triangle indices (m, 3), each triangle's
index into `materials`, the materials and `source_units`, the metres one source unit is. Triangles are wound
counter-clockwise seen from outside, as glTF's are. A reader collects `Piece`s, one per primitive and node,
and `assemble` joins them: when some pieces carry normals and some do not, the others get flat normals, the
face normal on three vertices of their own, as glTF asks of a primitive without normals.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_io_model import errors
from coypu_io_model.errors import ModelError

MAX_TRIANGLES: Final = 5_000_000
MAX_MATERIALS: Final = 65_535  # a triangle's material index is a u16 in the blob
MAX_NAME_BYTES: Final = 256
DEFAULT_RGBA: Final = (1.0, 1.0, 1.0, 1.0)
DEFAULT_MATERIAL: Final = "default"


@dataclass(frozen=True)
class Material:
    """A material as the source names it: its name, its base colour (RGBA, 0..1) and the texture it names,
    which is not decoded (T-192 out of scope)."""

    name: str
    rgba: tuple[float, float, float, float] = DEFAULT_RGBA
    texture: str = ""


@dataclass(frozen=True, eq=False)
class ModelMesh:
    positions: np.ndarray  # float64 (n, 3)
    normals: np.ndarray | None  # float64 (n, 3), unit length, or None when the source has none
    indices: np.ndarray  # int64 (m, 3), counter-clockwise from outside
    material_index: np.ndarray  # int64 (m,)
    materials: tuple[Material, ...]
    source_units: float = 1.0  # metres per source unit

    @property
    def triangle_count(self) -> int:
        return len(self.indices)

    def corners(self) -> np.ndarray:
        """Each triangle's three corner positions, (m, 3, 3): what a reference is compared with, whatever
        vertices the reader shares."""
        return self.positions[self.indices]


@dataclass(eq=False)
class Piece:
    """One primitive's triangles in model space, before the pieces are joined."""

    positions: np.ndarray
    normals: np.ndarray | None
    indices: np.ndarray
    material: int


def face_normals(corners: np.ndarray) -> np.ndarray:
    """The unit normal of each triangle (m, 3, 3), counter-clockwise from outside; zero for a triangle with no
    area."""
    normal = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    length = np.linalg.norm(normal, axis=1, keepdims=True)
    return np.divide(normal, length, out=np.zeros_like(normal), where=length > 0.0)


def flat(positions: np.ndarray, indices: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The triangles with three vertices each and the face normal on all three (glTF's flat normals)."""
    corners = positions[indices]
    normals = np.repeat(face_normals(corners), 3, axis=0)
    return corners.reshape(-1, 3), normals, np.arange(3 * len(indices), dtype=np.int64).reshape(-1, 3)


def unit_rows(vectors: np.ndarray) -> np.ndarray:
    length = np.linalg.norm(vectors, axis=1, keepdims=True)
    return np.divide(vectors, length, out=np.zeros_like(vectors), where=length > 0.0)


def check_triangles(count: int) -> None:
    if count > MAX_TRIANGLES:
        raise ModelError(
            errors.TOO_MANY_TRIANGLES,
            f"the model has {count} triangles, more than the cap of {MAX_TRIANGLES}",
            count=count,
            limit=MAX_TRIANGLES,
        )


def check_finite(array: np.ndarray, what: str) -> None:
    if not bool(np.all(np.isfinite(array))):
        raise ModelError(errors.NOT_FINITE, f"the model's {what} hold a value that is not finite", what=what)


def assemble(pieces: Sequence[Piece], materials: Sequence[Material], source_units: float = 1.0) -> ModelMesh:
    """One mesh of `pieces` in their order. Every index is checked against its piece's vertex count."""
    total = sum(len(piece.indices) for piece in pieces)
    check_triangles(total)
    if total == 0:
        raise ModelError(errors.EMPTY, "the model has no triangles")
    if len(materials) > MAX_MATERIALS:
        raise ModelError(
            errors.TOO_MANY_MATERIALS,
            f"the model has {len(materials)} materials, more than the cap of {MAX_MATERIALS}",
            count=len(materials),
            limit=MAX_MATERIALS,
        )
    any_normals = any(piece.normals is not None for piece in pieces if len(piece.indices))
    positions: list[np.ndarray] = []
    normals: list[np.ndarray] = []
    indices: list[np.ndarray] = []
    material: list[np.ndarray] = []
    offset = 0
    for piece in pieces:
        if len(piece.indices) == 0:
            continue
        tri = np.asarray(piece.indices, dtype=np.int64).reshape(-1, 3)
        count = len(piece.positions)
        if int(tri.min()) < 0 or int(tri.max()) >= count:
            raise ModelError(
                errors.INDEX_RANGE,
                f"a triangle names vertex {int(tri.max())} of a primitive of {count} vertices",
                index=int(tri.max()),
                count=count,
            )
        pos = np.asarray(piece.positions, dtype=np.float64)
        nrm = None if piece.normals is None else np.asarray(piece.normals, dtype=np.float64)
        if nrm is not None and nrm.shape != pos.shape:
            raise ModelError(errors.MALFORMED, "a primitive has a normal count unlike its positions")
        used, local = np.unique(tri, return_inverse=True)  # only the vertices a triangle uses, in order
        pos, tri = pos[used], local.reshape(-1, 3)
        nrm = None if nrm is None else nrm[used]
        if any_normals:
            if nrm is None:
                pos, nrm, tri = flat(pos, tri)
            normals.append(nrm)
        positions.append(pos)
        indices.append(tri + offset)
        material.append(np.full(len(tri), piece.material, dtype=np.int64))
        offset += len(pos)
    stacked = np.vstack(positions)
    check_finite(stacked, "positions")
    normal_rows = np.vstack(normals) if any_normals else None
    if normal_rows is not None:
        check_finite(normal_rows, "normals")
        normal_rows = unit_rows(normal_rows)
    return ModelMesh(
        positions=stacked,
        normals=normal_rows,
        indices=np.vstack(indices),
        material_index=np.concatenate(material),
        materials=tuple(materials),
        source_units=float(source_units),
    )
