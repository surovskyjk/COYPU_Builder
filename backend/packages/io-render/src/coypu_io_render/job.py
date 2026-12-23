"""The render job file `coypu/render_job/1` and its poses file (T-236 contract 2, ADR 0025 §7).

The job file is JSON, written into a job folder. Every position and rotation is in Godot axes (= glTF axes)
relative to the base point, float64; the bridge script turns them into Blender's axes. `origin` is the point
the bridge subtracts, in Python's float64, from every root node of the scene and every camera before Blender
stores them in float32: the centre of the outputs' cameras, rounded to whole metres (`origin_of`).

A path in the job (the scene, a poses file, an output) is relative to the job folder unless it is absolute, so
a job file need not hold the user's folders.

The poses file holds `camera_path.bake`'s arrays as raw little-endian bytes behind a JSON header:
- a 4-byte little-endian header length, then the UTF-8 JSON header `{"schema": "coypu/render_poses/1", "fps",
  "frame_count", "arrays": [{"name", "dtype", "shape", "offset", "nbytes"}]}`;
- each array at its `offset` from the start of the file, 8-byte aligned.
"""

from __future__ import annotations

import json
import math
import os
import struct
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, Final, Literal

import msgspec

from coypu_io_render.message_keys import MESSAGES
from coypu_kernel.messages import keyed

JOB_SCHEMA: Final = "coypu/render_job/1"
POSES_SCHEMA: Final = "coypu/render_poses/1"
JOB_FILE: Final = "job.json"
FRAME_PATTERN: Final = "frame_%06d.png"
DEFAULT_SILENCE_S: Final = 120.0
FRAME_SILENCE_MAX_S: Final = 3600.0
"""The longest silence of one frame while it renders (T-254, F268): Cycles prints nothing while it samples."""
POSE_ARRAYS: Final = (("position", "<f8", 3), ("rotation", "<f4", 4), ("fov_deg", "<f4", 0))

Vec3 = tuple[float, float, float]
Quat = tuple[float, float, float, float]


class CameraSpec(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    """A camera in Godot axes relative to the base point: `rotation` is a unit quaternion (x, y, z, w) of a
    camera looking down its -Z axis; `fov_deg` is the vertical field of view."""

    position: Vec3
    rotation: Quat
    fov_deg: float


class StillOutput(msgspec.Struct, frozen=True, tag_field="kind", tag="still", forbid_unknown_fields=True):
    camera: CameraSpec
    width: int
    height: int
    path: str


class FramesOutput(msgspec.Struct, frozen=True, tag_field="kind", tag="frames", forbid_unknown_fields=True):
    """Frames `first` to `last` (inclusive) of the pose table in `poses`, written as `frame_%06d.png` with the
    frame's own index into `folder`."""

    poses: str
    first: int
    last: int
    fps: int
    width: int
    height: int
    folder: str


class PanoramaOutput(
    msgspec.Struct, frozen=True, tag_field="kind", tag="panorama", forbid_unknown_fields=True
):
    """An equirectangular panorama `width` × `width / 2` from `position`, its centre column looking at
    `heading_deg`, clockwise from grid north."""

    position: Vec3
    heading_deg: float
    width: int
    path: str


class EncodeOutput(msgspec.Struct, frozen=True, tag_field="kind", tag="encode", forbid_unknown_fields=True):
    """The PNG sequence `pattern` in `frames_folder`, encoded to the MP4 `path` at `fps`."""

    frames_folder: str
    pattern: str
    fps: int
    path: str


Output = StillOutput | FramesOutput | PanoramaOutput | EncodeOutput


class Sun(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    """`scene.sun`'s answer: `direction` points from the scene toward the sun in Godot axes; `strength` is the
    sun lamp's irradiance in W/m²."""

    direction: Vec3
    azimuth_deg: float
    elevation_deg: float
    strength: float


class Sky(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    kind: Literal["physical"] = "physical"


class MaterialParams(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    """A material's render parameters: the values of `shared/materials.json`, the colour in linear
    RGB, and its family's noise."""

    base_colour: tuple[float, float, float, float]
    roughness: float
    metallic: float
    family: str | None = None
    noise_scale: float = 0.0
    noise_strength: float = 0.0


class RenderSettings(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    engine: Literal["CYCLES"] = "CYCLES"
    samples: int = 64
    denoise: bool = False
    device: Literal["AUTO", "GPU", "CPU"] = "AUTO"
    seed: int = 0


class RenderJob(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    """One job for the bridge script. `scene` is None for a job that only encodes."""

    outputs: tuple[Output, ...]
    origin: Vec3 = (0.0, 0.0, 0.0)
    scene: str | None = None
    sun: Sun | None = None
    sky: Sky = msgspec.field(default_factory=Sky)
    materials: dict[str, MaterialParams] = msgspec.field(default_factory=dict)
    render: RenderSettings = msgspec.field(default_factory=RenderSettings)
    silence_timeout_s: float = DEFAULT_SILENCE_S
    schema: str = JOB_SCHEMA


def encode_job(job: RenderJob) -> bytes:
    return msgspec.json.format(msgspec.json.encode(job), indent=1) + b"\n"


def decode_job(data: bytes) -> RenderJob:
    job = msgspec.json.decode(data, type=RenderJob)
    if job.schema != JOB_SCHEMA:
        raise keyed(MESSAGES, "render.bad_schema", found=job.schema, expected=JOB_SCHEMA)
    return job


def _write_atomic(path: Path, data: bytes) -> None:
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".part")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def write_job(folder: Path, job: RenderJob) -> Path:
    """Writes `job` as `job.json` into `folder` and returns its path."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / JOB_FILE
    _write_atomic(path, encode_job(job))
    return path


def read_job(path: Path) -> RenderJob:
    return decode_job(path.read_bytes())


def resolve(folder: Path, relative: str) -> Path:
    """A job path: absolute as it is, otherwise relative to the job folder."""
    path = Path(relative)
    return path if path.is_absolute() else folder / path


def origin_of(positions: Iterable[Sequence[float]]) -> Vec3:
    """The centre of the box around `positions`, rounded to whole metres; (0, 0, 0) for none."""
    low = [math.inf, math.inf, math.inf]
    high = [-math.inf, -math.inf, -math.inf]
    for point in positions:
        for axis in range(3):
            value = float(point[axis])
            low[axis] = min(low[axis], value)
            high[axis] = max(high[axis], value)
    if low[0] == math.inf:
        return (0.0, 0.0, 0.0)
    return (
        float(round((low[0] + high[0]) / 2.0)),
        float(round((low[1] + high[1]) / 2.0)),
        float(round((low[2] + high[2]) / 2.0)),
    )


def _raw(name: str, array: Any, dtype: str, columns: int) -> tuple[bytes, list[int]]:
    """The C-ordered little-endian bytes of `array` (a numpy array or anything with the buffer protocol), and
    its shape. The dtype is checked, never converted, so the file holds the bake's arrays bit for bit."""
    actual = getattr(array, "dtype", None)
    if actual is None or actual.str != dtype:
        raise keyed(MESSAGES, "render.bad_poses", name=name, reason=f"dtype {actual}, not {dtype}")
    shape = [int(n) for n in array.shape]
    expected_rank = 1 if columns == 0 else 2
    if len(shape) != expected_rank or (columns and shape[1] != columns):
        raise keyed(MESSAGES, "render.bad_poses", name=name, reason=f"shape {shape}")
    if not array.flags["C_CONTIGUOUS"]:
        raise keyed(MESSAGES, "render.bad_poses", name=name, reason="not C-contiguous")
    return bytes(memoryview(array).cast("B")), shape


def write_poses(path: Path, fps: int, position: Any, rotation: Any, fov_deg: Any) -> Path:
    """Writes the bake's arrays (`position` (n, 3) <f8, `rotation` (n, 4) <f4, `fov_deg` (n,) <f4) to
    `path`."""
    arrays = {"position": position, "rotation": rotation, "fov_deg": fov_deg}
    raws: list[tuple[str, str, bytes, list[int]]] = []
    count: int | None = None
    for name, dtype, columns in POSE_ARRAYS:
        raw, shape = _raw(name, arrays[name], dtype, columns)
        if count is None:
            count = shape[0]
        elif shape[0] != count:
            raise keyed(MESSAGES, "render.bad_poses", name=name, reason=f"{shape[0]} rows, not {count}")
        raws.append((name, dtype, raw, shape))
    entries: list[dict[str, Any]] = []
    header = b""
    # the offsets depend on the header's length, which depends on the offsets: settle it in a few rounds
    start = 0
    for _ in range(4):
        offset = start
        entries = []
        for name, dtype, raw, shape in raws:
            offset += -offset % 8
            entries.append(
                {"name": name, "dtype": dtype, "shape": shape, "offset": offset, "nbytes": len(raw)}
            )
            offset += len(raw)
        header = json.dumps(
            {"schema": POSES_SCHEMA, "fps": int(fps), "frame_count": int(count or 0), "arrays": entries},
            separators=(",", ":"),
        ).encode("utf-8")
        needed = 4 + len(header)
        needed += -needed % 8
        if needed == start:
            break
        start = needed
    body = bytearray(struct.pack("<I", len(header)) + header)
    for (_name, _dtype, raw, _shape), entry in zip(raws, entries, strict=True):
        body += b"\x00" * (entry["offset"] - len(body))
        body += raw
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_atomic(path, bytes(body))
    return path


def read_poses_header(data: bytes) -> dict[str, Any]:
    (length,) = struct.unpack_from("<I", data, 0)
    header = json.loads(data[4 : 4 + length].decode("utf-8"))
    if header.get("schema") != POSES_SCHEMA:
        raise keyed(MESSAGES, "render.bad_schema", found=str(header.get("schema")), expected=POSES_SCHEMA)
    return header


def read_poses(path: Path) -> tuple[dict[str, Any], Mapping[str, bytes]]:
    """The poses file's header and the raw bytes of each array, by name."""
    data = path.read_bytes()
    header = read_poses_header(data)
    arrays = {
        entry["name"]: data[entry["offset"] : entry["offset"] + entry["nbytes"]] for entry in header["arrays"]
    }
    return header, arrays
