"""Rigid transforms of placement (ADR 0022): a local transform from its translation and rotation, and the
world pose of a placement.

A transform is a 4 x 4 float64 matrix that maps local points to the parent frame, `p' = R p + t`, and is held
as a tuple of its 16 values, row by row, so a frozen value can carry it. A rotation is given in degrees about
z, then about the rotated y, then about the rotated x: `R = Rz(rz) Ry(ry) Rx(rx)`.

An item's local frame has x forward, y left and z up, in metres. An `LrsAnchor` places it on the track frame
at its station (`lrs.frames`): `follows: track_plane` takes the frame with its pitch and cant, and
`follows: level` keeps the item upright, turned to the plan heading. A `WorldAnchor` places it at (e, n, h),
turned by `yaw` about the vertical. `heading_offset` and `yaw` are radians, counter-clockwise.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Final

import numpy as np

from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import frames
from coypu_model.anchor import LrsAnchor, WorldAnchor

TRACK_PLANE: Final = "track_plane"
LEVEL: Final = "level"
FOLLOWS: Final = (TRACK_PLANE, LEVEL)

Transform = tuple[float, ...]
IDENTITY: Final[Transform] = tuple(float(value) for value in np.eye(4).ravel())


def rotation(rx: float, ry: float, rz: float) -> np.ndarray:
    """`Rz(rz) Ry(ry) Rx(rx)`, angles in radians."""
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    about_z = np.array([[cz, -sz, 0.0], [sz, cz, 0.0], [0.0, 0.0, 1.0]])
    about_y = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]])
    about_x = np.array([[1.0, 0.0, 0.0], [0.0, cx, -sx], [0.0, sx, cx]])
    return about_z @ about_y @ about_x


def matrix_of(translation: Sequence[float], angles_rad: Sequence[float]) -> np.ndarray:
    """The 4 x 4 transform of a translation and a rotation (radians about x, y and z, applied z first)."""
    out = np.eye(4)
    out[:3, :3] = rotation(float(angles_rad[0]), float(angles_rad[1]), float(angles_rad[2]))
    out[:3, 3] = [float(value) for value in translation]
    return out


def as_tuple(matrix: np.ndarray) -> Transform:
    return tuple(float(value) for value in np.asarray(matrix, dtype=np.float64).ravel())


def as_matrix(transform: Transform) -> np.ndarray:
    return np.asarray(transform, dtype=np.float64).reshape(4, 4)


def inverse(matrix: np.ndarray) -> np.ndarray:
    """The inverse of a rigid transform: the transposed rotation and the rotated, negated translation."""
    out = np.eye(4)
    rot = matrix[:3, :3].T
    out[:3, :3] = rot
    out[:3, 3] = -rot @ matrix[:3, 3]
    return out


def _yaw_basis(angle: np.ndarray) -> np.ndarray:
    c, s = np.cos(angle), np.sin(angle)
    basis = np.zeros((len(angle), 3, 3))
    basis[:, 0, 0], basis[:, 0, 1] = c, -s
    basis[:, 1, 0], basis[:, 1, 1] = s, c
    basis[:, 2, 2] = 1.0
    return basis


def lrs_poses(
    alignment: Alignment,
    s: Sequence[float],
    y: Sequence[float],
    z: Sequence[float],
    heading_offset: Sequence[float],
    follows: str,
) -> np.ndarray:
    """The world poses (n, 4, 4) of LRS anchors on one alignment, in project coordinates (E, N, H)."""
    stations = np.asarray(s, dtype=np.float64)
    out = np.tile(np.eye(4), (len(stations), 1, 1))
    if len(stations) == 0:
        return out
    fr = frames(alignment, stations)
    y_arr = np.asarray(y, dtype=np.float64)[:, None]
    z_arr = np.asarray(z, dtype=np.float64)[:, None]
    turn = _yaw_basis(np.asarray(heading_offset, dtype=np.float64))
    if follows == TRACK_PLANE:
        frame = np.stack([fr.tangent, fr.left, fr.up], axis=-1)
        out[:, :3, :3] = frame @ turn
        out[:, :3, 3] = fr.origin + y_arr * fr.left + z_arr * fr.up
        return out
    heading = fr.heading
    left = np.column_stack([-np.sin(heading), np.cos(heading), np.zeros_like(heading)])
    out[:, :3, :3] = _yaw_basis(heading) @ turn
    position = fr.origin.copy()
    position[:, :2] += y_arr * left[:, :2]
    position[:, 2] += z_arr[:, 0]
    out[:, :3, 3] = position
    return out


def lrs_pose(alignment: Alignment, anchor: LrsAnchor, follows: str) -> np.ndarray:
    return lrs_poses(alignment, [anchor.s], [anchor.y], [anchor.z], [anchor.heading_offset], follows)[0]


def world_pose(anchor: WorldAnchor) -> np.ndarray:
    out = np.eye(4)
    out[:3, :3] = _yaw_basis(np.array([anchor.yaw]))[0]
    out[:3, 3] = [anchor.e, anchor.n, anchor.h]
    return out
