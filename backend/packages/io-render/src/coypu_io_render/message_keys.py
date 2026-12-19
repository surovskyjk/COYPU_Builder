"""The keyed sentences of io-render and of the render methods (ADR 0019, T-236). Each key is a stable dotted
name, its template holds the English, and its `{name}` fields are the named arguments. A key is never reused
for another meaning."""

from __future__ import annotations

from typing import Final

MESSAGES: Final[dict[str, str]] = {
    "render.blender_missing": "Blender was not found; looked in: {places}",
    "render.blender_not_found_at": "there is no Blender at {path}",
    "render.not_blender": "{path} is not a Blender executable: its name must be blender",
    "render.blender_no_version": "{path} did not report a Blender version: {reason}",
    "render.blender_too_old": "Blender {version} is too old: the bridge needs Blender 4.2 or newer",
    "render.ffmpeg_missing": "FFmpeg is not configured; looked in: {places}",
    "render.ffmpeg_not_found_at": "there is no FFmpeg at {path}",
    "render.not_ffmpeg": "{path} is not an FFmpeg executable: its name must be ffmpeg",
    "render.ffmpeg_no_version": "{path} did not report an FFmpeg version: {reason}",
    "render.cannot_start": "{program} could not be started: {reason}",
    "render.silent": "the renderer printed nothing for {seconds} s and was stopped",
    "render.script_failed": "the bridge script failed inside Blender; the job log holds its last lines",
    "render.blender_failed": "Blender ended with the exit code {code}",
    "render.no_result": "Blender ended without reporting what it wrote",
    "render.bad_result": "Blender's report of what it wrote cannot be read: {reason}",
    "render.output_invalid": "the output {path} is not valid: {why}",
    "render.no_encoder": "no encoder is available: install Blender or configure FFmpeg",
    "render.encoder_unavailable": "the encoder {encoder} is not available",
    "render.output_exists": "{path} exists; allow overwriting to replace it",
    "render.no_frames": "{folder} holds no frame_000000.png sequence",
    "render.frames_gap": "the frame sequence in {folder} has no frame {frame}",
    "render.ffmpeg_failed": "FFmpeg ended with the exit code {code}",
    "render.no_outputs": "the render asks for no output",
    "render.bad_kind": "'{kind}' is not an output kind; use still, panorama or path",
    "render.missing_field": "the {kind} output {index} needs {field}",
    "render.bad_size": "{width} × {height} pixels is outside 16 to {limit} pixels a side",
    "render.bad_suffix": "{path} must end in {suffix}",
    "render.bad_frames": "the frames {first} to {last} are outside the path's {count} frames",
    "render.bad_quality": "the quality needs 1 to {limit} samples and the device AUTO, GPU or CPU",
    "render.bad_fps": "{fps} frames a second is not allowed: use 1 to 120",
    "render.bad_camera": "the camera of output {index} is not a finite position, a unit rotation and a field "
    "of view between 1 and 170 degrees",
    "render.cannot_write": "cannot write {path}: {reason}",
    "render.bad_schema": "the file's schema is {found}, not {expected}",
    "render.bad_poses": "the pose array {name} cannot be written: {reason}",
}
