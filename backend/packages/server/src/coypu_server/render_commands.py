"""The offline render's methods (T-236 Part A, ADR 0025 §7): `render.status`, `render.offline` and
`render.encode`. None of them changes the document.

`render.offline` exports the scene with T-228's writer (`gltf.export`'s handler, into the job folder), takes
the sun from `scene.sun` and each path's poses from `camera_path.bake`, writes the `coypu/render_job/1` file
and runs the bridge on a worker thread under the request's job token, so `job.cancel` kills Blender's process
tree. The outputs are rendered into the job folder, checked, and only then moved to their targets, so a failed
or cancelled render leaves no partial output where the user asked for one. The job folder lies under the
backend's cache (`render-jobs/`); it is deleted after a success unless `keep_job_folder` is set, and kept
after a failure for its log.

`find_blender`, `find_ffmpeg` and `blender_prefix` are the module's seams: the tests put the fake Blender
behind them.
"""

from __future__ import annotations

import contextlib
import math
import os
import shutil
import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import msgspec

from coypu_io_render import discovery, encode, families, outputs, process
from coypu_io_render import job as render_job
from coypu_io_render.message_keys import MESSAGES
from coypu_kernel.cancel import Cancelled, CancelToken
from coypu_kernel.messages import MessageError, keyed
from coypu_protocol import messages_render as wire
from coypu_protocol import paths
from coypu_protocol.spec import ErrorCode
from coypu_server import camera_path_views, gltf_textures, gltf_views, handlers, scene_views
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import refusal
from coypu_server.session import Session, current_job, report_progress

HandlerResult = tuple[dict[str, Any], dict[str, Any]]
JOB_FOLDERS: Final = "render-jobs"
SCENE_FILE: Final = "scene.glb"
VIDEO_FILE: Final = "video.mp4"
SUN_STRENGTH_W_M2: Final = 3.0
"""The sun lamp's irradiance [W/m²]; with the sky at a tenth of its strength it gives a clear day under
AgX."""
MAX_SIDE: Final = 8192
MIN_SIDE: Final = 16
MAX_SAMPLES: Final = 16384
DEVICES: Final = ("AUTO", "GPU", "CPU")
MAX_FPS: Final = 120


def find_blender(explicit: str | None) -> discovery.BlenderInfo:
    return discovery.find_blender(explicit)


def find_ffmpeg(explicit: str | None) -> discovery.FfmpegInfo:
    return discovery.find_ffmpeg(explicit)


def blender_prefix(info: discovery.BlenderInfo) -> list[str]:
    """The argv prefix that runs the Blender `info` names."""
    return [str(info.path)]


def _fail(code: ErrorCode, key: str, **args: Any) -> ProtocolError:
    return refusal(code, keyed(MESSAGES, key, **args))


def _token() -> CancelToken:
    job = current_job()
    return job.token if job is not None else CancelToken()


def _job_folder() -> Path:
    root = paths.cache_dir() / JOB_FOLDERS
    root.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="job-", dir=root))


def _drop(folder: Path) -> None:
    shutil.rmtree(folder, ignore_errors=True)


def _move(source: Path, target: Path) -> None:
    """Moves `source` onto `target`, replacing it; across drives, by a copy beside the target and a rename."""
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.replace(source, target)
        return
    except OSError:
        pass
    temporary = target.with_name(f".{target.name}.part")
    shutil.copy2(source, temporary)
    os.replace(temporary, target)
    source.unlink(missing_ok=True)


def _blender_dto(info: discovery.BlenderInfo) -> wire.BlenderInfoDTO:
    return wire.BlenderInfoDTO(
        found=info.found,
        path=info.path,
        version=info.version,
        supported=info.supported,
        reason_key=info.reason_key,
        reason_args=dict(info.reason_args),
        looked_in=info.looked_in,
    )


def _ffmpeg_dto(info: discovery.FfmpegInfo) -> wire.FfmpegInfoDTO:
    return wire.FfmpegInfoDTO(
        found=info.found,
        path=info.path,
        version=info.version,
        reason_key=info.reason_key,
        reason_args=dict(info.reason_args),
        looked_in=info.looked_in,
    )


def _refuse_blender(info: discovery.BlenderInfo) -> ProtocolError:
    code = ErrorCode.BAD_PARAMS if info.found else ErrorCode.NOT_FOUND
    return refusal(code, keyed(MESSAGES, info.reason_key, **dict(info.reason_args)))


async def handle_render_status(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    handlers._require_hello(session)
    req = handlers._convert(params, wire.RenderStatusParams)

    def look() -> tuple[discovery.BlenderInfo, discovery.FfmpegInfo]:
        return find_blender(req.blender_path), find_ffmpeg(req.ffmpeg_path)

    blender, ffmpeg = await handlers._offload(session, look)
    result = wire.RenderStatusResult(blender=_blender_dto(blender), ffmpeg=_ffmpeg_dto(ffmpeg))
    return msgspec.to_builtins(result), {}


# --- render.offline -----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Planned:
    """One checked output of the spec: its kind, its target (a file, or a folder for a path) and its size."""

    index: int
    dto: wire.RenderOutputDTO
    target: Path
    width: int
    height: int


def _check_size(width: int, height: int) -> None:
    if not (MIN_SIDE <= width <= MAX_SIDE and MIN_SIDE <= height <= MAX_SIDE):
        raise _fail(ErrorCode.BAD_PARAMS, "render.bad_size", width=width, height=height, limit=MAX_SIDE)


def _png_target(index: int, dto: wire.RenderOutputDTO, overwrite: bool) -> Path:
    if dto.path is None:
        raise _fail(ErrorCode.BAD_PARAMS, "render.missing_field", kind=dto.kind, index=index, field="path")
    target = handlers._checked_output_path(dto.path)
    if target.suffix.lower() != ".png":
        raise _fail(ErrorCode.BAD_PARAMS, "render.bad_suffix", path=dto.path, suffix=".png")
    if target.exists() and not overwrite:
        raise _fail(ErrorCode.BAD_PARAMS, "render.output_exists", path=dto.path)
    return target


def _check_camera(index: int, camera: wire.RenderCameraDTO) -> None:
    values = (*camera.position, *camera.rotation, camera.fov_deg)
    norm = math.sqrt(sum(v * v for v in camera.rotation))
    if (
        not all(math.isfinite(v) for v in values)
        or abs(norm - 1.0) > 1e-3
        or not 1.0 <= camera.fov_deg <= 170.0
    ):
        raise _fail(ErrorCode.BAD_PARAMS, "render.bad_camera", index=index)


def _plan(spec: wire.RenderSpecDTO, overwrite: bool) -> list[_Planned]:
    if not spec.outputs:
        raise _fail(ErrorCode.BAD_PARAMS, "render.no_outputs")
    quality = spec.quality
    if not 1 <= quality.samples <= MAX_SAMPLES or quality.device not in DEVICES:
        raise _fail(ErrorCode.BAD_PARAMS, "render.bad_quality", limit=MAX_SAMPLES)
    planned: list[_Planned] = []
    for index, dto in enumerate(spec.outputs):
        if dto.kind == "still":
            if dto.camera is None:
                raise _fail(
                    ErrorCode.BAD_PARAMS, "render.missing_field", kind=dto.kind, index=index, field="camera"
                )
            _check_camera(index, dto.camera)
            _check_size(dto.width, dto.height)
            planned.append(_Planned(index, dto, _png_target(index, dto, overwrite), dto.width, dto.height))
        elif dto.kind == "panorama":
            if dto.position is None or not all(math.isfinite(v) for v in dto.position):
                raise _fail(
                    ErrorCode.BAD_PARAMS, "render.missing_field", kind=dto.kind, index=index, field="position"
                )
            _check_size(dto.width, dto.width // 2)
            target = _png_target(index, dto, overwrite)
            planned.append(_Planned(index, dto, target, dto.width, dto.width // 2))
        elif dto.kind == "path":
            for name in ("camera_path", "folder"):
                if getattr(dto, name) is None:
                    raise _fail(
                        ErrorCode.BAD_PARAMS, "render.missing_field", kind=dto.kind, index=index, field=name
                    )
            _check_size(dto.width, dto.height)
            folder = handlers._checked_output_path(str(dto.folder))
            planned.append(_Planned(index, dto, folder, dto.width, dto.height))
        else:
            raise _fail(ErrorCode.BAD_PARAMS, "render.bad_kind", kind=dto.kind)
    return planned


def _frame_range(planned: _Planned, frame_count: int, overwrite: bool) -> tuple[int, int]:
    dto = planned.dto
    first = 0 if dto.first is None else dto.first
    last = frame_count - 1 if dto.last is None else dto.last
    if not 0 <= first <= last < frame_count:
        raise _fail(ErrorCode.BAD_PARAMS, "render.bad_frames", first=first, last=last, count=frame_count)
    if not overwrite:
        for frame in range(first, last + 1):
            if (planned.target / outputs.frame_name(frame)).exists():
                raise _fail(ErrorCode.BAD_PARAMS, "render.output_exists", path=str(planned.target))
    return first, last


def _usable_blender(info: discovery.BlenderInfo) -> discovery.BlenderInfo:
    if not info.usable:
        raise _refuse_blender(info)
    return info


def _job_outputs(
    session: Session, folder: Path, planned: list[_Planned], overwrite: bool
) -> tuple[list[render_job.Output], list[tuple[float, float, float]]]:
    """The job's outputs, written relative to the job folder, and the positions of every camera they use."""
    job_outputs: list[render_job.Output] = []
    cameras: list[tuple[float, float, float]] = []
    for item in planned:
        dto = item.dto
        if dto.kind == "still":
            assert dto.camera is not None
            camera = render_job.CameraSpec(
                position=tuple(float(v) for v in dto.camera.position),  # type: ignore[arg-type]
                rotation=tuple(float(v) for v in dto.camera.rotation),  # type: ignore[arg-type]
                fov_deg=float(dto.camera.fov_deg),
            )
            cameras.append(camera.position)
            job_outputs.append(
                render_job.StillOutput(camera, item.width, item.height, f"out/{item.index}_still.png")
            )
        elif dto.kind == "panorama":
            assert dto.position is not None
            position = (float(dto.position[0]), float(dto.position[1]), float(dto.position[2]))
            cameras.append(position)
            job_outputs.append(
                render_job.PanoramaOutput(
                    position, float(dto.heading_deg), item.width, f"out/{item.index}_pano.png"
                )
            )
        else:
            reply, blobs = camera_path_views.handle_camera_path_bake(
                session, {"id": dto.camera_path, "fps": dto.fps}
            )
            first, last = _frame_range(item, int(reply["frame_count"]), overwrite)
            poses = f"poses_{item.index}.bin"
            render_job.write_poses(
                folder / poses, int(reply["fps"]), blobs["position"], blobs["rotation"], blobs["fov_deg"]
            )
            cameras.extend(tuple(float(v) for v in row) for row in blobs["position"][first : last + 1])  # type: ignore[misc]
            job_outputs.append(
                render_job.FramesOutput(
                    poses, first, last, int(reply["fps"]), item.width, item.height, f"out/{item.index}_frames"
                )
            )
    return job_outputs, cameras


def _sun(session: Session) -> render_job.Sun:
    reply, _blobs = scene_views.handle_scene_sun(session, {})
    direction = tuple(float(v) for v in reply["direction"])
    strength = 0.0 if reply["below_horizon"] else SUN_STRENGTH_W_M2
    return render_job.Sun(
        direction=direction,  # type: ignore[arg-type]
        azimuth_deg=float(reply["azimuth_deg"]),
        elevation_deg=float(reply["elevation_deg"]),
        strength=strength,
    )


def _deliver(
    planned: list[_Planned], checked: Sequence[outputs.CheckedOutput]
) -> tuple[wire.RenderedOutputDTO, ...]:
    """Moves each checked output from the job folder to its target."""
    delivered = []
    for item, output in zip(planned, checked, strict=True):
        if item.dto.kind == "path":
            item.target.mkdir(parents=True, exist_ok=True)
            for frame in sorted(output.path.iterdir()):
                _move(frame, item.target / frame.name)
        else:
            _move(output.path, item.target)
        kind = item.dto.kind
        frames = output.frames if kind == "path" else None
        delivered.append(wire.RenderedOutputDTO(kind, str(item.target), output.width, output.height, frames))
    return tuple(delivered)


def _keyed_failure(exc: MessageError) -> ProtocolError:
    """A failure of the run or of its outputs: the program failed, not the request."""
    return refusal(ErrorCode.INTERNAL, exc)


async def handle_render_offline(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    started = time.perf_counter()
    handlers._require_project(session)
    req = handlers._convert(params, wire.RenderOfflineParams)
    spec = req.spec
    planned = _plan(spec, req.overwrite)
    blender = _usable_blender(await handlers._offload(session, find_blender, req.blender_path))
    sun = _sun(session)
    token = _token()
    folder = _job_folder()
    succeeded = False
    try:
        export: dict[str, Any] = {"path": str(folder / SCENE_FILE), "terrain": True, "overwrite": True}
        if spec.variant_id is not None:
            export["variant"] = spec.variant_id
        if spec.extent is not None:
            export["extent"] = msgspec.to_builtins(spec.extent)
        await gltf_views.handle_gltf_export(session, export)
        job_outputs, cameras = _job_outputs(session, folder, planned, req.overwrite)
        # T-278: the project's own materials; their images come with the scene file
        stand_ins = gltf_textures.StandIns(handlers._require_project(session), gltf_views._materials())
        job = render_job.RenderJob(
            outputs=tuple(job_outputs),
            origin=render_job.origin_of(cameras),
            scene=SCENE_FILE,
            sun=sun,
            materials=families.material_table(stand_ins.table().values()),
            render=render_job.RenderSettings(
                samples=spec.quality.samples,
                denoise=spec.quality.denoise,
                device=spec.quality.device,  # type: ignore[arg-type]
            ),
        )
        job_path = render_job.write_job(folder, job)
        prefix = blender_prefix(blender)

        def work() -> tuple[process.BridgeResult, tuple[wire.RenderedOutputDTO, ...]]:
            result = process.run_bridge(prefix, job_path, report_progress, token, job.silence_timeout_s)
            checked = outputs.check_outputs(job, folder, result)
            return result, _deliver(planned, checked)

        try:
            result, delivered = await handlers._offload(session, work)
        except MessageError as exc:
            raise _keyed_failure(exc) from None
        succeeded = True
    except Cancelled:
        _drop(folder)
        raise
    finally:
        if succeeded:
            if not req.keep_job_folder:
                _drop(folder)
        elif not (folder / process.LOG_FILE).exists():
            _drop(folder)  # refused before Blender ran: there is no log to keep
    reply = wire.RenderOfflineResult(
        outputs=delivered,
        blender_version=result.blender or str(blender.version),
        elapsed_s=time.perf_counter() - started,
        job_folder=str(folder) if req.keep_job_folder else None,
    )
    return msgspec.to_builtins(reply), {}


# --- render.encode ------------------------------------------------------------------------------------------


async def handle_render_encode(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    started = time.perf_counter()
    handlers._require_hello(session)
    req = handlers._convert(params, wire.RenderEncodeParams)
    if not 1 <= req.fps <= MAX_FPS:
        raise _fail(ErrorCode.BAD_PARAMS, "render.bad_fps", fps=req.fps)
    target = handlers._checked_output_path(req.path)
    if target.suffix.lower() != ".mp4":
        raise _fail(ErrorCode.BAD_PARAMS, "render.bad_suffix", path=req.path, suffix=".mp4")
    if target.exists() and not req.overwrite:
        raise _fail(ErrorCode.BAD_PARAMS, "render.output_exists", path=req.path)
    if req.encoder not in (None, "blender", "ffmpeg"):
        raise _fail(ErrorCode.BAD_PARAMS, "render.encoder_unavailable", encoder=req.encoder)
    frames_dir = Path(req.frames_dir)
    if not frames_dir.is_absolute():
        raise _fail(ErrorCode.BAD_PARAMS, "render.no_frames", folder=req.frames_dir)
    try:
        indices = encode.frame_indices(frames_dir)
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from None

    def choose() -> tuple[str, discovery.BlenderInfo | None, discovery.FfmpegInfo | None]:
        blender = find_blender(req.blender_path) if req.encoder in (None, "blender") else None
        if req.encoder == "blender":
            return "blender", blender, None
        if req.encoder is None and blender is not None and blender.usable:
            return "blender", blender, None
        return "ffmpeg", None, find_ffmpeg(req.ffmpeg_path)

    encoder, blender, ffmpeg = await handlers._offload(session, choose)
    if encoder == "blender":
        assert blender is not None
        _usable_blender(blender)
    else:
        assert ffmpeg is not None
        if not ffmpeg.found:
            if req.encoder is None:
                raise _fail(ErrorCode.NOT_FOUND, "render.no_encoder")
            raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, ffmpeg.reason_key, **dict(ffmpeg.reason_args)))
    token = _token()
    folder = _job_folder()
    count = len(indices)
    silence = render_job.DEFAULT_SILENCE_S

    def work() -> None:
        video = folder / VIDEO_FILE
        if encoder == "blender":
            assert blender is not None
            job = encode.blender_job(frames_dir, req.fps, VIDEO_FILE, silence)
            job_path = render_job.write_job(folder, job)
            result = process.run_bridge(blender_prefix(blender), job_path, report_progress, token, silence)
            outputs.check_outputs(job, folder, result, encode_frames={0: count})
        else:
            assert ffmpeg is not None and ffmpeg.path is not None
            argv = encode.ffmpeg_argv(ffmpeg.path, frames_dir, indices[0], req.fps, video)
            encode.run_ffmpeg(argv, count, report_progress, token, silence, folder / process.LOG_FILE)
            outputs.check_mp4(video, count, None)
        _move(video, target)

    try:
        await handlers._offload(session, work)
    except MessageError as exc:
        raise _keyed_failure(exc) from None
    except Cancelled:
        _drop(folder)
        raise
    with contextlib.suppress(OSError):
        _drop(folder)
    reply = wire.RenderEncodeResult(
        path=str(target), frames=count, encoder=encoder, elapsed_s=time.perf_counter() - started
    )
    return msgspec.to_builtins(reply), {}
