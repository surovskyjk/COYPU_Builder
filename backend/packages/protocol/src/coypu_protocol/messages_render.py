"""The offline render's wire messages (T-236, ADR 0025 §7): `render.status`, the Blender and FFmpeg the
backend would use; `render.offline`, a job that renders stills, panoramas and camera paths through Blender;
and `render.encode`, a job that encodes a PNG sequence to MP4. `RENDER_METHODS` joins the method table through
`messages.FEATURE_METHODS`. This module imports `spec.py` and the extent it shares with the glTF export, never
`messages.py`.

Positions are in Godot axes relative to the base point, in float64, as the client holds them; a rotation is a
unit quaternion (x, y, z, w) of a camera looking down its -Z axis. Blender is the user's own program: nothing
is bundled, and the scene and the job stay on the user's machine.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.messages_interop import GltfExtentDTO
from coypu_protocol.spec import ErrorCode, MethodSpec, Stability


class BlenderInfoDTO(msgspec.Struct, frozen=True):
    """The Blender the backend would use. `reason_key` names why it cannot be used, with `reason_args`; it is
    empty for a usable Blender. `looked_in` lists the places searched, in order."""

    found: bool
    path: str | None
    version: str | None
    supported: bool  # 4.2 or newer
    reason_key: str = ""
    reason_args: dict[str, str | int | float] = msgspec.field(default_factory=dict)
    looked_in: tuple[str, ...] = ()


class FfmpegInfoDTO(msgspec.Struct, frozen=True):
    found: bool
    path: str | None
    version: str | None
    reason_key: str = ""
    reason_args: dict[str, str | int | float] = msgspec.field(default_factory=dict)
    looked_in: tuple[str, ...] = ()


class RenderStatusParams(msgspec.Struct, frozen=True):
    blender_path: str | None = (
        None  # the user's setting; null looks in COYPU_BLENDER, PATH, the install folders
    )
    ffmpeg_path: str | None = None  # the user's setting; null looks in COYPU_FFMPEG and PATH


class RenderStatusResult(msgspec.Struct, frozen=True):
    blender: BlenderInfoDTO
    ffmpeg: FfmpegInfoDTO


class RenderCameraDTO(msgspec.Struct, frozen=True):
    position: tuple[float, float, float]  # Godot axes relative to the base point [m]
    rotation: tuple[float, float, float, float]  # a unit quaternion (x, y, z, w); the camera looks down -Z
    fov_deg: float = 60.0  # vertical


class RenderOutputDTO(msgspec.Struct, frozen=True):
    """One output. `kind` is:
    - `still`: `camera`, `width`, `height` and `path`, a .png file;
    - `panorama`: an equirectangular panorama `width` × `width / 2` from `position`, its centre looking at
      `heading_deg` (clockwise from grid north), written to `path`, a .png file;
    - `path`: frames `first` to `last` (null: all) of the camera path `camera_path` baked at `fps`, `width` ×
      `height`, written as `frame_%06d.png` into the folder `folder`.

    Every path is absolute and outside the repository."""

    kind: str
    path: str | None = None
    width: int = 1920
    height: int = 1080
    camera: RenderCameraDTO | None = None
    position: tuple[float, float, float] | None = None
    heading_deg: float = 0.0
    camera_path: str | None = None
    fps: int = 30
    first: int | None = None
    last: int | None = None
    folder: str | None = None


class RenderQualityDTO(msgspec.Struct, frozen=True):
    samples: int = 64  # the path tracer's samples per pixel: draft 64, final 512
    denoise: bool = False
    device: str = "AUTO"  # AUTO (a GPU when one is usable), GPU or CPU


class RenderSpecDTO(msgspec.Struct, frozen=True):
    outputs: tuple[RenderOutputDTO, ...]
    variant_id: str | None = None  # null: the preferred variant, as `gltf.export` takes it
    extent: GltfExtentDTO | None = None  # null: the variant's alignments' box plus 200 m
    quality: RenderQualityDTO = msgspec.field(default_factory=RenderQualityDTO)


class RenderOfflineParams(msgspec.Struct, frozen=True):
    spec: RenderSpecDTO
    blender_path: str | None = None  # the user's setting, as `render.status` takes it
    overwrite: bool = False  # True replaces an existing still, panorama or frame
    keep_job_folder: bool = False  # True keeps the job folder (scene, job file, poses, log) after a success
    job_id: str | None = None  # names the request for `job.cancel` and `job.progress` (T-163)


class RenderedOutputDTO(msgspec.Struct, frozen=True):
    kind: str  # still, panorama or path
    path: str  # the file, or for a path the folder
    width: int
    height: int
    frames: int | None = None  # for a path: the number of frames written


class RenderOfflineResult(msgspec.Struct, frozen=True):
    outputs: tuple[RenderedOutputDTO, ...]  # in the order of the spec's outputs
    blender_version: str
    elapsed_s: float
    job_folder: str | None = None  # the kept job folder, with `keep_job_folder`


class RenderEncodeParams(msgspec.Struct, frozen=True):
    frames_dir: str  # absolute: a folder holding a contiguous frame_%06d.png sequence
    fps: int
    path: str  # absolute, outside the repository, ending in .mp4
    overwrite: bool = False
    encoder: str | None = None  # "blender" or "ffmpeg"; null: Blender when found, else a configured FFmpeg
    blender_path: str | None = None
    ffmpeg_path: str | None = None
    job_id: str | None = None


class RenderEncodeResult(msgspec.Struct, frozen=True):
    path: str
    frames: int
    encoder: str  # "blender" or "ffmpeg"
    elapsed_s: float


_JOB_ERRORS = (
    ErrorCode.NO_SESSION,
    ErrorCode.BAD_PARAMS,
    ErrorCode.NOT_FOUND,
    ErrorCode.INTERNAL,
    ErrorCode.BUSY,
)

RENDER_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="render.status",
        summary=(
            "The Blender and the FFmpeg the backend would use: found or not, the path, the version, and why "
            "not (`render.blender_missing` with the places looked in, `render.blender_too_old` for a Blender "
            "older than 4.2). Blender is looked for at `blender_path`, then `COYPU_BLENDER`, then on `PATH`, "
            "then in the platform's install folders; FFmpeg at `ffmpeg_path`, then `COYPU_FFMPEG`, then on "
            "`PATH`. Only a program named blender or ffmpeg is run, with `--version`; a read-scope "
            "connection is refused it."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=RenderStatusParams,
        result=RenderStatusResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.BAD_PARAMS, ErrorCode.BUSY),
        effects=("process_run",),  # runs `--version`: a read-scope connection is refused it
    ),
    MethodSpec(
        name="render.offline",
        summary=(
            "Render stills, panoramas and camera paths through Blender (ADR 0025 §7). The backend exports "
            "the variant's scene as `gltf.export` does, takes the sun from `scene.sun` and each path's poses "
            "from `camera_path.bake`, writes a `coypu/render_job/1` file into a job folder under its cache, "
            "and runs `blender --background --factory-startup` with the bridge script. Blender's progress "
            "comes as `job.progress` (loading, rendering, writing). A run that prints nothing for 120 s is "
            "stopped with `render.silent`; a failing script is `render.script_failed`. Every output is "
            "checked (`render.output_invalid`) and then moved to its target; an existing target is refused "
            "with `render.output_exists` unless `overwrite`. The job folder is deleted after a success "
            "unless `keep_job_folder`. Nothing leaves the machine, and the document is not changed."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=RenderOfflineParams,
        result=RenderOfflineResult,
        effects=("file_write", "process_run"),
        errors=(*_JOB_ERRORS, ErrorCode.NO_PROJECT, ErrorCode.CRS_REQUIRED),
    ),
    MethodSpec(
        name="render.encode",
        summary=(
            "Encode a frame_%06d.png sequence to an MP4 at `fps`: through Blender when it is found, else "
            "through a configured FFmpeg (`-framerate <fps> -i frame_%06d.png -c:v libx264 -pix_fmt yuv420p "
            "-crf 18`), or through the `encoder` named. With neither it is refused with `render.no_encoder`; "
            "an existing `path` without `overwrite` with `render.output_exists`. The video is checked: an "
            "`ftyp` box and one sample per frame. It needs no project."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=RenderEncodeParams,
        result=RenderEncodeResult,
        effects=("file_write", "process_run"),
        errors=_JOB_ERRORS,
    ),
)
"""The offline render (T-236): one read and two jobs."""
