"""The camera of a BCF viewpoint (ADR 0028 §5, ADR 0024 §2, T-229 contract B1).

A review topic keeps its cameras in world coordinates, float64 (E, N, H) in the project CRS. A BCF file keeps
them in the IFC export's engineering coordinates: metres relative to the base point, z up, `x = E − E0`,
`y = N − N0`, `z = H − H0`. The two differ by the base point only, so a direction and an up vector keep their
components, and both are written as unit vectors. The field of view is vertical, in degrees, in both.

The client's Godot axes are not here: the client maps world to Godot as it maps everything else
(`crs.vector_to_godot`). `shared/golden/bcf_camera.json` pins the three forms.

The functions take any value with the camera's fields (`CameraFields`), so the server passes the model's
`Camera` and the reader's `BcfCamera` without this module importing either.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol

from coypu_kernel.crs import BasePoint
from coypu_kernel.message_keys import MESSAGES
from coypu_kernel.messages import MessageError, keyed

PERSPECTIVE = "perspective"
ORTHOGONAL = "orthogonal"
KINDS: tuple[str, ...] = (PERSPECTIVE, ORTHOGONAL)

Vector = tuple[float, float, float]


class CameraFields(Protocol):
    """What a camera holds, in whichever coordinates: the model's `Camera` and the reader's `BcfCamera` both
    have these fields."""

    @property
    def kind(self) -> str: ...
    @property
    def position(self) -> tuple[float, float, float]: ...
    @property
    def direction(self) -> tuple[float, float, float]: ...
    @property
    def up(self) -> tuple[float, float, float]: ...
    @property
    def field_of_view(self) -> float | None: ...
    @property
    def view_to_world_scale(self) -> float | None: ...


@dataclass(frozen=True)
class Camera:
    """A camera in world coordinates (E, N, H) of the project CRS."""

    kind: str
    position: Vector
    direction: Vector
    up: Vector
    field_of_view: float | None = None
    view_to_world_scale: float | None = None


@dataclass(frozen=True)
class BcfCamera:
    """A camera in the IFC export's engineering coordinates: metres from the base point, z up."""

    kind: str
    position: Vector
    direction: Vector
    up: Vector
    field_of_view: float | None = None
    view_to_world_scale: float | None = None


def _refuse(key: str, **args: object) -> MessageError:
    return keyed(MESSAGES, key, **args)


def _finite(values: tuple[float, float, float], name: str) -> Vector:
    triple = tuple(float(value) for value in values)
    if len(triple) != 3 or not all(math.isfinite(value) for value in triple):
        raise _refuse("bcf_camera.not_finite", name=name)
    return (triple[0], triple[1], triple[2])


def _unit(values: tuple[float, float, float], name: str) -> Vector:
    x, y, z = _finite(values, name)
    length = math.sqrt(x * x + y * y + z * z)
    if length == 0.0 or not math.isfinite(length):
        raise _refuse("bcf_camera.zero_vector", name=name)
    return (x / length, y / length, z / length)


def _lens(camera: CameraFields) -> tuple[float | None, float | None]:
    """The field of view of a perspective camera, or the view-to-world scale of an orthogonal one; the other
    is None. A camera of another kind, or without its own value, is refused."""
    if camera.kind == PERSPECTIVE:
        value = camera.field_of_view
        if value is None or not math.isfinite(value) or not 0.0 < value < 180.0:
            raise _refuse("bcf_camera.lens", kind=camera.kind, name="field_of_view")
        return float(value), None
    if camera.kind == ORTHOGONAL:
        value = camera.view_to_world_scale
        if value is None or not math.isfinite(value) or not value > 0.0:
            raise _refuse("bcf_camera.lens", kind=camera.kind, name="view_to_world_scale")
        return None, float(value)
    raise _refuse("bcf_camera.kind", kind=camera.kind)


def to_bcf(camera: CameraFields, base_point: BasePoint) -> BcfCamera:
    """A world camera in engineering coordinates: the position less the base point, and the direction and the
    up vector as unit vectors. Refuses a camera that is not finite, has a zero vector, or lacks its lens."""
    field_of_view, scale = _lens(camera)
    e, n, h = _finite(camera.position, "position")
    return BcfCamera(
        kind=camera.kind,
        position=(e - base_point.easting, n - base_point.northing, h - base_point.height),
        direction=_unit(camera.direction, "direction"),
        up=_unit(camera.up, "up"),
        field_of_view=field_of_view,
        view_to_world_scale=scale,
    )


def from_bcf(bcf: CameraFields, base_point: BasePoint) -> Camera:
    """The world camera of an engineering one: the inverse of `to_bcf`."""
    field_of_view, scale = _lens(bcf)
    x, y, z = _finite(bcf.position, "position")
    return Camera(
        kind=bcf.kind,
        position=(x + base_point.easting, y + base_point.northing, z + base_point.height),
        direction=_unit(bcf.direction, "direction"),
        up=_unit(bcf.up, "up"),
        field_of_view=field_of_view,
        view_to_world_scale=scale,
    )
