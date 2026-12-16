"""The scene's wire messages (T-234, ADR 0025 §2): `scene.sun`, the sun of the project's place at a UTC time.

`SCENE_METHODS` joins the method table through `messages.FEATURE_METHODS`. A read: it changes no project and
sends no blob. This module imports `spec.py` only.

`direction` is the unit vector towards the sun in Godot axes (x east, y up, z = -north) on the grid, so a
light posed along it lights the scene as the project's drawing shows it. The angles are true-north angles;
`grid_azimuth_deg` is the azimuth on the grid, the true one less the grid convergence at the base point.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import ErrorCode, MethodSpec, Stability


class SceneSunParams(msgspec.Struct, frozen=True):
    utc: str | None = None  # an ISO 8601 date and time with its zone; null takes the project's `sun.utc`


class SceneSunResult(msgspec.Struct, frozen=True):
    utc: str  # the time used, ISO 8601 in UTC with a trailing Z
    lat_deg: float  # the base point's latitude and longitude (east positive), in degrees
    lon_deg: float
    azimuth_deg: float  # from true north, clockwise, in [0, 360)
    elevation_deg: float  # geometric, without refraction, in [-90, 90]
    grid_azimuth_deg: float  # the azimuth on the project grid: azimuth_deg less the grid convergence
    direction: tuple[float, float, float]  # the unit vector towards the sun, in Godot axes
    below_horizon: bool


_READ_ERRORS = (
    ErrorCode.NO_SESSION,
    ErrorCode.NO_PROJECT,
    ErrorCode.BAD_PARAMS,
    ErrorCode.CRS_REQUIRED,
)

SCENE_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="scene.sun",
        summary=(
            "The sun over the project's base point at a UTC time: its azimuth and elevation, its grid "
            "azimuth and its direction in Godot axes. Without `utc`, the project setting `sun.utc` is used,"
            " whose default is the June solstice of 2026 at 14:00 local standard time. A project with no "
            "CRS or base point is refused with `scene.sun.no_location`; a time with no zone with "
            "`scene.sun.naive_time`."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=SceneSunParams,
        result=SceneSunResult,
        errors=_READ_ERRORS,
    ),
)
