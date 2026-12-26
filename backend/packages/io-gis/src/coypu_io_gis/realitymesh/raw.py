"""A mesh as its file gives it (T-319), before it is placed: triangles, picture coordinates and materials, the
limits of what is read, and the turn from the file's axes to east, north and height.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from coypu_io_gis.message_keys import MESSAGES
from coypu_kernel.messages import MessageError, keyed

MAX_FILE_BYTES = 4 * 10**9
MAX_TRIANGLES = 20_000_000
MAX_VERTICES = 60_000_000  # of the positions, and of the picture coordinates
MAX_MATERIALS = 4096
MAX_PICTURES = 1000
MAX_PICTURE_SIDE_PX = 16_384
MAX_PICTURE_BYTES = 1_000_000_000
MAX_UV = 10_000.0
GREY = (190, 190, 190)  # a triangle without a material
AXES = ("Y", "Z")


@dataclass(frozen=True)
class Picture:
    """A picture of a mesh: a file, or `size` bytes of the mesh's own file from `offset` on."""

    name: str
    path: Path
    offset: int = 0
    size: int | None = None


@dataclass(frozen=True)
class Look:
    """What a material shows: a picture (its number), else a colour."""

    picture: int | None
    colour: tuple[int, int, int] = GREY


@dataclass(eq=False)
class RawMesh:
    """The triangles of a file. `positions` are in the file's own axes; picture coordinates count from
    the picture's top left corner, to the right and down."""

    positions: np.ndarray  # f8 (n, 3)
    uvs: np.ndarray  # f4 (m, 2)
    triangles: np.ndarray  # i4 (t, 3) into the positions
    uv_triangles: np.ndarray  # i4 (t, 3) into the uvs, -1 without any
    materials: np.ndarray  # i2 (t,) into the looks
    looks: list[Look]
    pictures: list[Picture]


def refuse(key: str, name: str, **args: str | int | float) -> MessageError:
    return keyed(MESSAGES, key, name=name, **args)


def turned(points: np.ndarray, from_axis: str, to_axis: str = "Z") -> np.ndarray:
    """Points of a file whose up axis is `from_axis` as those of one whose up axis is `to_axis`. From Y to Z,
    (x, y, z) becomes (x, -z, y), the turn glTF states; it keeps the triangles' sides."""
    if from_axis == to_axis:
        return points
    x, y, z = points[:, 0], points[:, 1], points[:, 2]
    return np.column_stack([x, -z, y] if from_axis == "Y" else [x, z, -y])


def checked_uvs(uvs: np.ndarray, name: str) -> np.ndarray:
    """Picture coordinates as float32, each a number that counts at most `MAX_UV` repeats."""
    if len(uvs) and not bool((np.abs(uvs) <= MAX_UV).all()):  # a NaN fails too
        raise refuse("realitymesh.not_finite", name)
    return uvs.astype(np.float32)


def check_file(path: Path) -> int:
    size = path.stat().st_size
    if size > MAX_FILE_BYTES:
        raise refuse("realitymesh.file_too_large", path.name, limit=MAX_FILE_BYTES / 1e9)
    return size


def check_triangles(count: int, name: str) -> None:
    if count > MAX_TRIANGLES:
        raise refuse("realitymesh.too_many_triangles", name, count=count, limit=MAX_TRIANGLES)


def check_vertices(count: int, name: str) -> None:
    if count > MAX_VERTICES:
        raise refuse("realitymesh.too_many_vertices", name, count=count, limit=MAX_VERTICES)
