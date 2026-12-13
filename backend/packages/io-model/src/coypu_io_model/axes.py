"""A source's up axis and unit, mapped to the project's right-handed z-up metres (T-192 contract 2).

glTF is y-up metres by its specification, OBJ is y-up by default and IFC (through ifcopenshell) is z-up
metres. A y-up source turns by +90° about x: `(x, y, z)` becomes `(x, −z, y)`, so the source's up is the
project's up and its +z (towards the viewer in a y-up tool) becomes −y. That is a rotation, so the winding and
the handedness are kept. The unit is the metres one source unit is; positions are scaled by it and normals are
not. The model's origin stays the item's origin.
"""

from __future__ import annotations

import math
from typing import Final

import numpy as np

from coypu_io_model import errors
from coypu_io_model.errors import ModelError
from coypu_io_model.mesh import ModelMesh

UP_AXES: Final = ("y", "z")
Y_UP_TO_Z_UP: Final = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]])
MIN_UNIT: Final = 1e-6
MAX_UNIT: Final = 1e6


def check_up_axis(up_axis: str) -> str:
    if up_axis not in UP_AXES:
        raise ModelError(errors.UP_AXIS, f"the up axis must be 'y' or 'z', got '{up_axis}'", up_axis=up_axis)
    return up_axis


def check_unit(unit: float) -> float:
    if isinstance(unit, bool) or not isinstance(unit, int | float) or not math.isfinite(unit):
        raise ModelError(errors.UNIT, "the unit must be a finite number of metres per source unit")
    if not MIN_UNIT <= unit <= MAX_UNIT:
        raise ModelError(
            errors.UNIT,
            f"the unit must be from {MIN_UNIT} to {MAX_UNIT} metres per source unit, got {unit}",
            unit=float(unit),
            low=MIN_UNIT,
            high=MAX_UNIT,
        )
    return float(unit)


def to_project(mesh: ModelMesh, up_axis: str, unit: float) -> ModelMesh:
    """`mesh` in the project's z-up metres, from a source whose up axis is `up_axis` and whose unit is `unit`
    metres."""
    check_up_axis(up_axis)
    scale = check_unit(unit)
    positions = mesh.positions
    normals = mesh.normals
    if up_axis == "y":
        positions = positions @ Y_UP_TO_Z_UP.T
        normals = None if normals is None else normals @ Y_UP_TO_Z_UP.T
    if scale != 1.0:
        positions = positions * scale
    return ModelMesh(
        positions=positions,
        normals=normals,
        indices=mesh.indices,
        material_index=mesh.material_index,
        materials=mesh.materials,
        source_units=scale,
    )
