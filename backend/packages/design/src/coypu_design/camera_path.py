"""Camera paths (T-235 Part B, ADR 0025 §4): the spec of a `camera_path`, its checks, and the bake of a path
into a pose table at a frame rate.

A path is one of three kinds:

- `keyframes`: keyframes of a time, a position (E, N, H), a heading, a pitch, an optional roll, an optional
  look-at point and an optional field of view. Positions are interpolated by centripetal Catmull-Rom with the
  end points duplicated, orientations by spherical interpolation of the keyframes' quaternions, and the field
  of view linearly, each by the keyframe interval's own fraction of time.
- `along_track`: the camera rides `(s, y, z)` in an alignment's track frame from `s_from` to `s_to` at a
  speed, and looks at `(s ± look_ahead_m, y, z)`, the sign following the direction of travel. Cant tilts the
  frame only when `bank` is set.
- `follow_run`: the camera rides a run's lead car from `t_from` to `t_to`: in the cab, at the eye point of the
  client's cab rig, or behind it, in the car's frame without roll.

The bake is pure: the caller hands it a `BakeContext` with the alignments and the runs a path may name, and
the base point. The pose table holds float64 positions in Godot axes relative to the base point, and
quaternions `(x, y, z, w)` in Godot axes for a camera that looks down -Z (ADR 0007: the client and the
Blender bridge read the same table and never evaluate a spline).

Angles: `heading_deg` is clockwise from grid north, `pitch_deg` is positive looking up, and a positive
`roll_deg` turns the camera clockwise as seen from behind it, so the right side of the picture goes down.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Final

import numpy as np

from coypu_design.message_keys import MESSAGES
from coypu_kernel.crs import quaternion_from_matrix, vector_to_godot
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import frames
from coypu_kernel.messages import MessageError, keyed

KIND: Final = "camera_path"
KEYFRAMES: Final = "keyframes"
ALONG_TRACK: Final = "along_track"
FOLLOW_RUN: Final = "follow_run"
PATH_KINDS: Final = (KEYFRAMES, ALONG_TRACK, FOLLOW_RUN)
CAB: Final = "cab"
CHASE: Final = "chase"
VIEWS: Final = (CAB, CHASE)
FPS_CHOICES: Final = (24, 25, 30, 50, 60)
MAX_FRAMES: Final = 36_000
DEFAULT_FOV_DEG: Final = 60.0
MIN_FOV_DEG: Final = 1.0
MAX_FOV_DEG: Final = 170.0
MAX_NAME_CHARS: Final = 200
MAX_KEYFRAMES: Final = 1000
MAX_ABS_COORDINATE: Final = 1.0e8
"""No coordinate of a path is farther than this from zero, in metres or seconds."""
CAB_EYE_HEIGHT_M: Final = 1.6
"""The client's cab rig (`CabCamera.EYE_HEIGHT_ABOVE_FLOOR_M`): the eye above the car's floor."""
CAB_SETBACK_M: Final = 0.6
"""`CabCamera.CAB_FRONT_SETBACK_M`: the eye behind the car's front face."""
CAB_SIDE_INSET_M: Final = 0.3
"""`CabCamera.CAB_LATERAL_INSET_M`: the eye in from the car's right side wall, the default of `side_m`."""
CHASE_BACK_M: Final = 25.0
CHASE_UP_M: Final = 6.0
FRAME_EPSILON: Final = 1e-9
"""The frame count is `floor(duration_s * fps + FRAME_EPSILON) + 1`, so a duration that is a whole number of
frames short by a rounding error still gets its last frame."""
_ZERO_LENGTH_M: Final = 1e-12
_SLERP_LINEAR_DOT: Final = 0.9999995


def _refuse(key: str, **args: Any) -> MessageError:
    return keyed(MESSAGES, key, **args)


# --- the spec ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Keyframe:
    t: float
    position: tuple[float, float, float]  # E, N, H
    heading_deg: float = 0.0
    pitch_deg: float = 0.0
    roll_deg: float | None = None
    look_at: tuple[float, float, float] | None = None
    fov_deg: float | None = None


@dataclass(frozen=True)
class AlongTrack:
    alignment_id: str
    s_from: float
    s_to: float
    speed_mps: float
    y: float = 0.0
    z: float = 3.0
    look_ahead_m: float = 50.0
    bank: bool = False


@dataclass(frozen=True)
class ChaseOffset:
    back_m: float = CHASE_BACK_M
    up_m: float = CHASE_UP_M
    side_m: float = 0.0  # positive to the car's right


@dataclass(frozen=True)
class CabEye:
    height_m: float = CAB_EYE_HEIGHT_M
    setback_m: float = CAB_SETBACK_M
    side_m: float | None = None  # positive to the car's right; None: half the car's width less the inset


@dataclass(frozen=True)
class FollowRun:
    run_id: str
    t_from: float
    t_to: float
    view: str = CAB
    chase: ChaseOffset = field(default_factory=ChaseOffset)
    eye: CabEye = field(default_factory=CabEye)


@dataclass(frozen=True)
class CameraPathSpec:
    """A checked camera path. `duration_s` is the path's length in time: the last keyframe's `t` when not
    given, and always derived for `along_track` and `follow_run`."""

    name: str
    kind: str
    fov_deg: float = DEFAULT_FOV_DEG
    duration_s: float = 0.0
    keyframes: tuple[Keyframe, ...] = ()
    along_track: AlongTrack | None = None
    follow_run: FollowRun | None = None

    def source_id(self) -> str | None:
        """The alignment or the run the path rides, or None for keyframes."""
        if self.along_track is not None:
            return self.along_track.alignment_id
        if self.follow_run is not None:
            return self.follow_run.run_id
        return None


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _refuse("camera_path.not_number", name=name)
    number = float(value)
    if not math.isfinite(number) or abs(number) > MAX_ABS_COORDINATE:
        raise _refuse("camera_path.not_number", name=name)
    return number


def _optional_number(value: Any, name: str) -> float | None:
    return None if value is None else _number(value, name)


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _refuse("camera_path.not_text", name=name)
    return value


def _vector(value: Any, name: str) -> tuple[float, float, float]:
    if not isinstance(value, list | tuple) or len(value) != 3:
        raise _refuse("camera_path.not_vector", name=name)
    return (_number(value[0], name), _number(value[1], name), _number(value[2], name))


def _record(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise _refuse("camera_path.not_record", name=name)
    return value


def _fov(value: float, name: str) -> float:
    if not MIN_FOV_DEG <= value <= MAX_FOV_DEG:
        raise _refuse("camera_path.fov_range", name=name, low=MIN_FOV_DEG, high=MAX_FOV_DEG)
    return value


def _keyframe_of(value: Any) -> Keyframe:
    raw = _record(value, "keyframe")
    fov = _optional_number(raw.get("fov_deg"), "fov_deg")
    look_at = raw.get("look_at")
    return Keyframe(
        t=_number(raw.get("t"), "t"),
        position=_vector(raw.get("position"), "position"),
        heading_deg=_number(raw.get("heading_deg", 0.0), "heading_deg"),
        pitch_deg=_number(raw.get("pitch_deg", 0.0), "pitch_deg"),
        roll_deg=_optional_number(raw.get("roll_deg"), "roll_deg"),
        look_at=None if look_at is None else _vector(look_at, "look_at"),
        fov_deg=None if fov is None else _fov(fov, "fov_deg"),
    )


def _keyframes_of(value: Any) -> tuple[Keyframe, ...]:
    if not isinstance(value, list | tuple):
        raise _refuse("camera_path.not_list", name="keyframes")
    if not 2 <= len(value) <= MAX_KEYFRAMES:
        raise _refuse("camera_path.keyframe_count", low=2, high=MAX_KEYFRAMES, count=len(value))
    keys = tuple(_keyframe_of(item) for item in value)
    if keys[0].t != 0.0:
        raise _refuse("camera_path.first_time", t=keys[0].t)
    for index in range(1, len(keys)):
        if not keys[index].t > keys[index - 1].t:
            raise _refuse("camera_path.time_order", index=index, t=keys[index].t, previous=keys[index - 1].t)
    return keys


def _along_track_of(value: Any) -> AlongTrack:
    raw = _record(value, "along_track")
    track = AlongTrack(
        alignment_id=_text(raw.get("alignment_id"), "alignment_id"),
        s_from=_number(raw.get("s_from"), "s_from"),
        s_to=_number(raw.get("s_to"), "s_to"),
        speed_mps=_number(raw.get("speed_mps"), "speed_mps"),
        y=_number(raw.get("y", 0.0), "y"),
        z=_number(raw.get("z", 3.0), "z"),
        look_ahead_m=_number(raw.get("look_ahead_m", 50.0), "look_ahead_m"),
        bank=_flag(raw.get("bank", False), "bank"),
    )
    if track.s_from == track.s_to:
        raise _refuse("camera_path.empty_range", s=track.s_from)
    if track.speed_mps <= 0.0:
        raise _refuse("camera_path.not_positive", name="speed_mps", value=track.speed_mps)
    if track.look_ahead_m <= 0.0:
        raise _refuse("camera_path.not_positive", name="look_ahead_m", value=track.look_ahead_m)
    return track


def _flag(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise _refuse("camera_path.not_flag", name=name)
    return value


def _follow_run_of(value: Any) -> FollowRun:
    raw = _record(value, "follow_run")
    view = raw.get("view", CAB)
    if view not in VIEWS:
        raise _refuse("camera_path.bad_view", view=str(view))
    chase_raw = _record(raw.get("chase", {}), "chase")
    eye_raw = _record(raw.get("eye", {}), "eye")
    side = eye_raw.get("side_m")
    run = FollowRun(
        run_id=_text(raw.get("run_id"), "run_id"),
        t_from=_number(raw.get("t_from", 0.0), "t_from"),
        t_to=_number(raw.get("t_to"), "t_to"),
        view=view,
        chase=ChaseOffset(
            back_m=_number(chase_raw.get("back_m", CHASE_BACK_M), "back_m"),
            up_m=_number(chase_raw.get("up_m", CHASE_UP_M), "up_m"),
            side_m=_number(chase_raw.get("side_m", 0.0), "side_m"),
        ),
        eye=CabEye(
            height_m=_number(eye_raw.get("height_m", CAB_EYE_HEIGHT_M), "height_m"),
            setback_m=_number(eye_raw.get("setback_m", CAB_SETBACK_M), "setback_m"),
            side_m=None if side is None else _number(side, "side_m"),
        ),
    )
    if run.t_from < 0.0:
        raise _refuse("camera_path.negative_time", t=run.t_from)
    if not run.t_to > run.t_from:
        raise _refuse("camera_path.empty_time_range", t_from=run.t_from, t_to=run.t_to)
    return run


def spec_of(data: Any) -> CameraPathSpec:
    """The checked spec of a JSON record (the wire's spec, or a row's). A record that is not a camera path is
    refused with a keyed `MessageError`. `duration_s` is derived for `along_track` and `follow_run`, and is
    the last keyframe's time for `keyframes` unless the record gives a positive one."""
    raw = _record(data, "spec")
    name = _text(raw.get("name"), "name").strip()
    if len(name) > MAX_NAME_CHARS or any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise _refuse("camera_path.bad_name", limit=MAX_NAME_CHARS)
    kind = raw.get("kind")
    if kind not in PATH_KINDS:
        raise _refuse("camera_path.bad_kind", kind=str(kind))
    fov = _fov(_number(raw.get("fov_deg", DEFAULT_FOV_DEG), "fov_deg"), "fov_deg")
    given = _optional_number(raw.get("duration_s"), "duration_s")
    if kind == KEYFRAMES:
        keys = _keyframes_of(raw.get("keyframes"))
        duration = keys[-1].t if given is None or given <= 0.0 else given
        return CameraPathSpec(name=name, kind=kind, fov_deg=fov, duration_s=duration, keyframes=keys)
    if kind == ALONG_TRACK:
        track = _along_track_of(raw.get("along_track"))
        duration = abs(track.s_to - track.s_from) / track.speed_mps
        return CameraPathSpec(name=name, kind=kind, fov_deg=fov, duration_s=duration, along_track=track)
    run = _follow_run_of(raw.get("follow_run"))
    return CameraPathSpec(name=name, kind=kind, fov_deg=fov, duration_s=run.t_to - run.t_from, follow_run=run)


def spec_data(spec: CameraPathSpec) -> dict[str, Any]:
    """The JSON record of a checked spec: every field, defaults included, so a record reads back as the same
    spec and gives the same bytes."""
    out: dict[str, Any] = {
        "name": spec.name,
        "kind": spec.kind,
        "fov_deg": spec.fov_deg,
        "duration_s": spec.duration_s,
    }
    if spec.kind == KEYFRAMES:
        out["keyframes"] = [
            {
                "t": key.t,
                "position": list(key.position),
                "heading_deg": key.heading_deg,
                "pitch_deg": key.pitch_deg,
                "roll_deg": key.roll_deg,
                "look_at": None if key.look_at is None else list(key.look_at),
                "fov_deg": key.fov_deg,
            }
            for key in spec.keyframes
        ]
    elif spec.along_track is not None:
        track = spec.along_track
        out["along_track"] = {
            "alignment_id": track.alignment_id,
            "s_from": track.s_from,
            "s_to": track.s_to,
            "speed_mps": track.speed_mps,
            "y": track.y,
            "z": track.z,
            "look_ahead_m": track.look_ahead_m,
            "bank": track.bank,
        }
    elif spec.follow_run is not None:
        run = spec.follow_run
        out["follow_run"] = {
            "run_id": run.run_id,
            "t_from": run.t_from,
            "t_to": run.t_to,
            "view": run.view,
            "chase": {"back_m": run.chase.back_m, "up_m": run.chase.up_m, "side_m": run.chase.side_m},
            "eye": {"height_m": run.eye.height_m, "setback_m": run.eye.setback_m, "side_m": run.eye.side_m},
        }
    return out


def frame_count(duration_s: float, fps: int) -> int:
    """`floor(duration_s * fps) + 1` (contract 7), with `FRAME_EPSILON` for a duration a rounding error
    short."""
    return math.floor(duration_s * fps + FRAME_EPSILON) + 1


# --- the bake context ----------------------------------------------------------------------------


@dataclass(frozen=True)
class CarFrames:
    """The lead car's body at each of `n` times: its centre (E, N, H) and its unit axes, as the trainset chain
    poses it (`coypu_kinematics.trainset`): `forward` signed by the direction of travel, `up` with the cant's
    roll, `left = up × forward`."""

    origin: np.ndarray  # (n, 3)
    forward: np.ndarray  # (n, 3)
    left: np.ndarray  # (n, 3)
    up: np.ndarray  # (n, 3)


@dataclass(frozen=True)
class RunSource:
    """A run a `follow_run` path may ride: the lead car's body at run times, and the lead car's size."""

    lead_body: Callable[[np.ndarray], CarFrames]
    length_m: float
    width_m: float
    floor_height_m: float
    duration_s: float


@dataclass(frozen=True)
class BakeContext:
    base: tuple[float, float, float]  # the base point (E0, N0, H0)
    alignments: Mapping[str, Alignment] = field(default_factory=dict)
    runs: Mapping[str, RunSource] = field(default_factory=dict)


@dataclass(frozen=True)
class PoseTable:
    """A baked path: frame `k` is the pose at `k / fps` seconds from the path's start."""

    fps: int
    duration_s: float
    position: np.ndarray  # (n, 3) float64, Godot axes relative to the base point
    rotation: (
        np.ndarray
    )  # (n, 4) float64 unit quaternions (x, y, z, w), Godot axes, the camera looking down -Z
    fov_deg: np.ndarray  # (n,) float64, vertical

    @property
    def frame_count(self) -> int:
        return len(self.fov_deg)


# --- orientation helpers -------------------------------------------------------------------------

_UP = np.array([0.0, 0.0, 1.0])


def _unit(v: np.ndarray) -> np.ndarray:
    norm = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.where(norm < _ZERO_LENGTH_M, 1.0, norm)


def _rows(v: np.ndarray) -> np.ndarray:
    return np.atleast_2d(np.asarray(v, dtype=np.float64))


def quaternions(forward: np.ndarray, up_hint: np.ndarray, roll_rad: np.ndarray | float = 0.0) -> np.ndarray:
    """(n, 4) Godot quaternions of cameras looking along `forward` (n, 3, in E, N, H), their up as near
    `up_hint` as the forward allows, turned by `roll_rad` clockwise as seen from behind. A forward along the
    hint takes east as its right."""
    f = _unit(_rows(forward))
    hint = np.broadcast_to(_rows(up_hint), f.shape)
    right = np.cross(f, hint)
    right[np.linalg.norm(right, axis=1) < 1e-9] = (1.0, 0.0, 0.0)
    right = _unit(right)
    up = np.cross(right, f)
    roll = np.broadcast_to(np.asarray(roll_rad, dtype=np.float64), (len(f),))[:, None]
    if np.any(roll != 0.0):
        cos_r, sin_r = np.cos(roll), np.sin(roll)
        right, up = cos_r * right - sin_r * up, cos_r * up + sin_r * right
    return _basis_quaternions(f, right, up)


def _basis_quaternions(forward: np.ndarray, right: np.ndarray, up: np.ndarray) -> np.ndarray:
    """Quaternions of the bases (right, up, back = -forward), given in E, N, H, mapped to Godot axes."""
    basis = np.stack(
        [
            vector_to_godot(right, dtype=np.float64),
            vector_to_godot(up, dtype=np.float64),
            vector_to_godot(-forward, dtype=np.float64),
        ],
        axis=-1,
    )
    q = quaternion_from_matrix(basis)
    return q / np.linalg.norm(q, axis=1, keepdims=True)


def heading_forward(heading_deg: float, pitch_deg: float) -> np.ndarray:
    """The unit view direction (E, N, H) of a heading clockwise from grid north and a pitch up."""
    h, p = math.radians(heading_deg), math.radians(pitch_deg)
    return np.array([math.sin(h) * math.cos(p), math.cos(h) * math.cos(p), math.sin(p)])


def slerp(q0: np.ndarray, q1: np.ndarray, u: np.ndarray) -> np.ndarray:
    """Spherical interpolation of unit quaternions (n, 4) at fractions `u` (n,), along the shorter arc."""
    q0 = np.atleast_2d(q0)
    q1 = np.atleast_2d(q1).copy()
    u = np.atleast_1d(np.asarray(u, dtype=np.float64))[:, None]
    dot = np.sum(q0 * q1, axis=1, keepdims=True)
    q1 = np.where(dot < 0.0, -q1, q1)
    dot = np.abs(dot)
    near = dot > _SLERP_LINEAR_DOT
    theta = np.arccos(np.clip(dot, -1.0, 1.0))
    sin_theta = np.sin(theta)
    safe = np.where(near, 1.0, sin_theta)
    a = np.where(near, 1.0 - u, np.sin((1.0 - u) * theta) / safe)
    b = np.where(near, u, np.sin(u * theta) / safe)
    out = a * q0 + b * q1
    return out / np.linalg.norm(out, axis=1, keepdims=True)


# --- centripetal Catmull-Rom ---------------------------------------------------------------------


def _lerp_knots(
    p0: np.ndarray, p1: np.ndarray, k0: np.ndarray, k1: np.ndarray, tau: np.ndarray
) -> np.ndarray:
    """The point at `tau` of the line through `p0` at knot `k0` and `p1` at knot `k1`; `p1` when the knots
    meet (the two points are then the same point)."""
    span = k1 - k0
    same = span <= 0.0
    safe = np.where(same, 1.0, span)[:, None]
    mixed = ((k1 - tau)[:, None] * p0 + (tau - k0)[:, None] * p1) / safe
    return np.where(same[:, None], p1, mixed)


def catmull_rom(points: np.ndarray, times: np.ndarray, t: np.ndarray, alpha: float = 0.5) -> np.ndarray:
    """Positions at `t` (n,) on the Catmull-Rom spline through `points` (m, 3), point `i` reached at
    `times[i]`. `alpha` 0.5 is the centripetal spline; the end points are duplicated, and within a keyframe
    interval the curve's own parameter moves in proportion to time (Barry and Goldman's pyramid)."""
    pts = np.asarray(points, dtype=np.float64)
    m = len(pts)
    padded = np.vstack([pts[:1], pts, pts[-1:]])
    t = np.clip(np.asarray(t, dtype=np.float64), times[0], times[-1])
    seg = np.clip(np.searchsorted(times, t, side="right") - 1, 0, m - 2)
    p0, p1, p2, p3 = padded[seg], padded[seg + 1], padded[seg + 2], padded[seg + 3]
    k1 = np.zeros(len(t))
    k0 = k1 - np.linalg.norm(p1 - p0, axis=1) ** alpha
    k2 = k1 + np.linalg.norm(p2 - p1, axis=1) ** alpha
    k3 = k2 + np.linalg.norm(p3 - p2, axis=1) ** alpha
    u = (t - times[seg]) / (times[seg + 1] - times[seg])
    tau = k1 + u * (k2 - k1)
    a1 = _lerp_knots(p0, p1, k0, k1, tau)
    a2 = _lerp_knots(p1, p2, k1, k2, tau)
    a3 = _lerp_knots(p2, p3, k2, k3, tau)
    b1 = _lerp_knots(a1, a2, k0, k2, tau)
    b2 = _lerp_knots(a2, a3, k1, k3, tau)
    c = _lerp_knots(b1, b2, k1, k2, tau)
    exact0 = u <= 0.0
    exact1 = u >= 1.0
    c[exact0] = p1[exact0]
    c[exact1] = p2[exact1]
    return c


# --- the bake ------------------------------------------------------------------------------------


def keyframe_quaternions(spec: CameraPathSpec) -> np.ndarray:
    """(m, 4) the orientation of each keyframe: its look-at point when it has one, else its heading and pitch,
    then its roll."""
    out = []
    for key in spec.keyframes:
        if key.look_at is not None:
            forward = np.asarray(key.look_at) - np.asarray(key.position)
            if np.linalg.norm(forward) < _ZERO_LENGTH_M:
                forward = heading_forward(key.heading_deg, key.pitch_deg)
        else:
            forward = heading_forward(key.heading_deg, key.pitch_deg)
        roll = math.radians(key.roll_deg) if key.roll_deg is not None else 0.0
        out.append(quaternions(forward, _UP, roll)[0])
    q = np.array(out)
    for index in range(1, len(q)):
        if np.dot(q[index - 1], q[index]) < 0.0:
            q[index] = -q[index]
    return q


def _sample_times(duration_s: float, fps: int) -> np.ndarray:
    n = frame_count(duration_s, fps)
    return np.minimum(np.arange(n, dtype=np.float64) / fps, duration_s)


def _bake_keyframes(spec: CameraPathSpec, base: np.ndarray, t: np.ndarray) -> tuple[np.ndarray, ...]:
    keys = spec.keyframes
    times = np.array([key.t for key in keys])
    local = np.array([key.position for key in keys]) - base
    position = catmull_rom(local, times, t)
    q = keyframe_quaternions(spec)
    clamped = np.clip(t, times[0], times[-1])
    seg = np.clip(np.searchsorted(times, clamped, side="right") - 1, 0, len(keys) - 2)
    u = np.clip((clamped - times[seg]) / (times[seg + 1] - times[seg]), 0.0, 1.0)
    rotation = slerp(q[seg], q[seg + 1], u)
    fovs = np.array([spec.fov_deg if key.fov_deg is None else key.fov_deg for key in keys])
    fov = fovs[seg] + u * (fovs[seg + 1] - fovs[seg])
    return position, rotation, fov


def _level_axes(tangent: np.ndarray, heading: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The track frame's left and up without cant: left horizontal, up square to the tangent."""
    left = np.column_stack([-np.sin(heading), np.cos(heading), np.zeros_like(heading)])
    up = np.cross(tangent, left)
    return left, up


def _track_points(alignment: Alignment, s: np.ndarray, track: AlongTrack) -> tuple[np.ndarray, np.ndarray]:
    fr = frames(alignment, s)
    if track.bank:
        left, up = fr.left, fr.up
    else:
        left, up = _level_axes(fr.tangent, fr.heading)
    return fr.origin + track.y * left + track.z * up, up


def along_track_poses(
    alignment: Alignment, track: AlongTrack, t: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The camera's positions (E, N, H), its look-ahead points and its up hints at path times `t`."""
    sign = 1.0 if track.s_to >= track.s_from else -1.0
    low, high = sorted((track.s_from, track.s_to))
    s = np.clip(track.s_from + sign * track.speed_mps * t, low, high)
    s0, s1 = alignment.station_start, alignment.station_end
    position, up = _track_points(alignment, s, track)
    ahead = np.clip(s + sign * track.look_ahead_m, s0, s1)
    target, _ = _track_points(alignment, ahead, track)
    return position, target, up if track.bank else np.broadcast_to(_UP, position.shape)


def _bake_along_track(
    spec: CameraPathSpec, context: BakeContext, base: np.ndarray, t: np.ndarray
) -> tuple[np.ndarray, ...]:
    track = spec.along_track
    assert track is not None
    alignment = context.alignments[track.alignment_id]
    s0, s1 = alignment.station_start, alignment.station_end
    for station in (track.s_from, track.s_to):
        if not s0 - 1e-6 <= station <= s1 + 1e-6:
            raise _refuse("camera_path.station_outside", station=station, start=s0, end=s1)
    position, target, up = along_track_poses(alignment, track, t)
    forward = target - position
    degenerate = np.linalg.norm(forward, axis=1) < 1e-9
    if np.any(degenerate):
        sign = 1.0 if track.s_to >= track.s_from else -1.0
        s = np.clip(track.s_from + sign * track.speed_mps * t, *sorted((track.s_from, track.s_to)))
        forward[degenerate] = sign * frames(alignment, s[degenerate]).tangent
    rotation = quaternions(forward, up)
    return position - base, rotation, np.full(len(t), spec.fov_deg)


def cab_eye(body: CarFrames, source: RunSource, eye: CabEye) -> np.ndarray:
    """The cab eye point (E, N, H) of the client's cab rig (`CabCamera.eye_offset`): forward to the cab end
    less the setback, up the floor height plus the eye height, and to the right by `side_m`."""
    forward_m = max(source.length_m * 0.5 - eye.setback_m, 0.0)
    side_m = eye.side_m if eye.side_m is not None else max(source.width_m * 0.5 - CAB_SIDE_INSET_M, 0.0)
    up_m = source.floor_height_m + eye.height_m
    return body.origin + forward_m * body.forward - side_m * body.left + up_m * body.up


def _bake_follow_run(
    spec: CameraPathSpec, context: BakeContext, base: np.ndarray, t: np.ndarray
) -> tuple[np.ndarray, ...]:
    run = spec.follow_run
    assert run is not None
    source = context.runs[run.run_id]
    body = source.lead_body(run.t_from + t)
    if run.view == CAB:
        position = cab_eye(body, source, run.eye)
        rotation = _basis_quaternions(body.forward, -body.left, body.up)
    else:
        forward = body.forward
        left = _unit(np.cross(np.broadcast_to(_UP, forward.shape), forward))
        up = np.cross(forward, left)
        chase = run.chase
        position = body.origin - chase.back_m * forward - chase.side_m * left + chase.up_m * up
        rotation = _basis_quaternions(forward, -left, up)
    return position - base, rotation, np.full(len(t), spec.fov_deg)


def check_fps(fps: int) -> int:
    if isinstance(fps, bool) or fps not in FPS_CHOICES:
        raise _refuse("camera_path.bad_fps", fps=str(fps), choices=", ".join(str(f) for f in FPS_CHOICES))
    return fps


def bake(spec: CameraPathSpec, context: BakeContext, fps: int) -> PoseTable:
    """The pose table of `spec` at `fps` frames per second: `floor(duration_s * fps) + 1` frames, at most
    `MAX_FRAMES`. The alignment or run the path names must be in `context`; the caller refuses a path whose
    source is gone before it bakes."""
    check_fps(fps)
    count = frame_count(spec.duration_s, fps)
    if count > MAX_FRAMES:
        raise _refuse("camera_path.too_many_frames", count=count, limit=MAX_FRAMES, fps=fps)
    t = _sample_times(spec.duration_s, fps)
    base = np.asarray(context.base, dtype=np.float64)
    if spec.kind == KEYFRAMES:
        position, rotation, fov = _bake_keyframes(spec, base, t)
    elif spec.kind == ALONG_TRACK:
        position, rotation, fov = _bake_along_track(spec, context, base, t)
    else:
        position, rotation, fov = _bake_follow_run(spec, context, base, t)
    return PoseTable(
        fps=fps,
        duration_s=spec.duration_s,
        position=vector_to_godot(position, dtype=np.float64),
        rotation=rotation,
        fov_deg=np.asarray(fov, dtype=np.float64),
    )
