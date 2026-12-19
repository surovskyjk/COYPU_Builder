"""The camera paths' wire messages (T-235 Part B, ADR 0025 §4): the commands that change a path
(`camera_path.create`, `camera_path.set`, `camera_path.delete`), the list of the active variant's paths, and
`camera_path.bake`, the pose table of a path at a frame rate. `CAMERA_PATH_METHODS` joins the method table
through `messages.FEATURE_METHODS`. This module imports `spec.py` only.

A path's spec is `CameraPathSpecDTO`; it is stored as JSON in its design row
(docs/data-contracts/camera-path.md). Positions are (E, N, H) in the project CRS, in float64. The bake's
`position` blob is float64 in Godot axes relative to the base point (`f64` in ADR 0026 §3's classes), so the
client places a frame with `Origin.local_of` and never evaluates a spline (ADR 0007).
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import BlobSpec, ErrorCode, MethodSpec, Stability

_WRITE_ERRORS = (
    ErrorCode.NO_SESSION,
    ErrorCode.NO_PROJECT,
    ErrorCode.BAD_PARAMS,
    ErrorCode.NOT_FOUND,
    ErrorCode.INTERNAL,
)
_READ_ERRORS = (ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND)


class KeyframeDTO(msgspec.Struct, frozen=True):
    """A keyframe of a `keyframes` path. `heading_deg` is clockwise from grid north and `pitch_deg` positive
    looking up; `look_at`, when given, replaces both. A positive `roll_deg` turns the camera clockwise as seen
    from behind it. `fov_deg` (vertical) overrides the path's."""

    t: float  # seconds from the path's start: 0 for the first keyframe, then strictly increasing
    position: tuple[float, float, float]  # E, N, H
    heading_deg: float = 0.0
    pitch_deg: float = 0.0
    roll_deg: float | None = None
    look_at: tuple[float, float, float] | None = None
    fov_deg: float | None = None


class AlongTrackDTO(msgspec.Struct, frozen=True):
    """An `along_track` path: the camera at `(s, y, z)` in the alignment's track frame, from `s_from` to
    `s_to` at `speed_mps` (backwards when `s_to < s_from`), looking at `(s ± look_ahead_m, y, z)`. Cant tilts
    the frame only when `bank` is true."""

    alignment_id: str  # an imported alignment or an alignment design of the path's variant
    s_from: float
    s_to: float
    speed_mps: float
    y: float = 0.0  # left of the track centre, in metres
    z: float = 3.0  # above the track plane, in metres
    look_ahead_m: float = 50.0
    bank: bool = False


class ChaseDTO(msgspec.Struct, frozen=True):
    back_m: float = 25.0
    up_m: float = 6.0
    side_m: float = 0.0  # to the car's right


class EyeDTO(msgspec.Struct, frozen=True):
    """The cab eye, as the client's cab rig places it: above the floor, behind the front face, and to the
    right; `side_m` null is half the car's width less 0.3 m."""

    height_m: float = 1.6
    setback_m: float = 0.6
    side_m: float | None = None


class FollowRunDTO(msgspec.Struct, frozen=True):
    """A `follow_run` path: the camera rides the run's lead car from `t_from` to `t_to` (run seconds), in the
    cab or behind it (`chase`, in the car's frame without roll)."""

    run_id: str
    t_to: float
    t_from: float = 0.0
    view: str = "cab"  # "cab" or "chase"
    chase: ChaseDTO = msgspec.field(default_factory=ChaseDTO)
    eye: EyeDTO = msgspec.field(default_factory=EyeDTO)


class CameraPathSpecDTO(msgspec.Struct, frozen=True):
    """A camera path. `kind` is `keyframes` (with `keyframes`), `along_track` (with `along_track`) or
    `follow_run` (with `follow_run`). `duration_s` is derived for `along_track` and `follow_run`; for
    `keyframes` it is the last keyframe's time unless a positive one is given."""

    name: str
    kind: str
    fov_deg: float = 60.0  # vertical
    duration_s: float | None = None
    keyframes: tuple[KeyframeDTO, ...] = ()
    along_track: AlongTrackDTO | None = None
    follow_run: FollowRunDTO | None = None


class CameraPathCreateParams(msgspec.Struct, frozen=True):
    spec: CameraPathSpecDTO


class CameraPathSetParams(msgspec.Struct, frozen=True):
    id: str
    spec: CameraPathSpecDTO


class CameraPathIdParams(msgspec.Struct, frozen=True):
    id: str


class CameraPathRevisionResult(msgspec.Struct, frozen=True):
    id: str
    revision: int  # the revision the command made


class CameraPathDTO(msgspec.Struct, frozen=True):
    """A path of the active variant: its summary and its stored spec (the spec with its derived duration)."""

    id: str
    name: str
    kind: str
    duration_s: float
    spec: CameraPathSpecDTO


class CameraPathListResult(msgspec.Struct, frozen=True):
    paths: tuple[CameraPathDTO, ...]  # by name, then id


class CameraPathBakeParams(msgspec.Struct, frozen=True):
    id: str
    fps: int = 30  # 24, 25, 30, 50 or 60


class CameraPathBakeResult(msgspec.Struct, frozen=True):
    id: str
    revision: int  # the document revision the table was baked at
    fps: int
    frame_count: int  # floor(duration_s * fps) + 1, at most 36 000
    duration_s: float


_MISSING = (
    " A path whose alignment or run is gone is kept and listed; baking it is refused with "
    "`camera_path.missing_source`."
)

CAMERA_PATH_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="camera_path.create",
        summary=(
            "Add a camera path to the active variant: its spec is checked, its duration derived, and it is "
            "stored as a design row, copied into a new variant. Returns its id and the revision. One "
            "history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=CameraPathCreateParams,
        result=CameraPathRevisionResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="camera_path.set",
        summary=(
            "Replace a camera path's spec; the spec is checked as `camera_path.create` checks it. One "
            "history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=CameraPathSetParams,
        result=CameraPathRevisionResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="camera_path.delete",
        summary="Delete a camera path. One history entry; undo restores its row byte for byte.",
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=CameraPathIdParams,
        result=CameraPathRevisionResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="camera_path.list",
        summary="List the active variant's camera paths: id, name, kind, duration and spec, by name."
        + _MISSING,
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=CameraPathListResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT),
    ),
    MethodSpec(
        name="camera_path.bake",
        summary=(
            "Bake a camera path into a pose table at `fps` (24, 25, 30, 50 or 60): frame k is the pose at "
            "k / fps seconds, and the frame count is floor(duration_s * fps) + 1, at most 36 000. Positions "
            "are float64 in Godot axes relative to the base point; rotations are quaternions (x, y, z, w) in "
            "Godot axes for a camera looking down -Z. The client and the Blender bridge read this table and "
            "never evaluate a spline." + _MISSING
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=CameraPathBakeParams,
        result=CameraPathBakeResult,
        blobs=(
            BlobSpec(
                "position",
                "<f8",
                "(n, 3)",
                "The camera's position, Godot axes relative to the base point [m].",
            ),
            BlobSpec(
                "rotation",
                "<f4",
                "(n, 4)",
                "The camera's orientation, a unit quaternion (x, y, z, w) in Godot axes; the camera looks "
                "down -Z.",
            ),
            BlobSpec("fov_deg", "<f4", "(n,)", "The vertical field of view [degrees]."),
        ),
        errors=_READ_ERRORS,
    ),
)
"""The camera paths (T-235 B, ADR 0025 §4): three commands, the list and the bake."""
