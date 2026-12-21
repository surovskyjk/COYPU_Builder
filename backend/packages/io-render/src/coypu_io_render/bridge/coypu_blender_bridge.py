# SPDX-License-Identifier: MIT
# Copyright (c) 2026 the COYPU Builder authors.
#
# Permission is hereby granted, free of charge, to any person obtaining a copy of this software and
# associated documentation files (the "Software"), to deal in the Software without restriction, including
# without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the
# following conditions: The above copyright notice and this permission notice shall be included in all copies
# or substantial portions of the Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND.
"""COYPU Builder's Blender bridge (ADR 0025 §7, T-236): the only code Blender runs for COYPU Builder.

Blender runs it as `blender --background --factory-startup --python-exit-code 2 --python <this file> -- <job
file>`. It reads the job file (`coypu/render_job/1`), imports the scene's GLB, sets the materials, the sun and
the sky, renders every still, frame sequence and panorama, encodes every PNG sequence, and prints:
- `COYPU_PROGRESS {"phase", "done", "total"}` at least once per output and once per frame. Each frame, a
  still's and a panorama's included, is announced before it renders by a `rendering` line whose `done` is the
  number of frames rendered so far, below its `total`; the parent allows a frame a longer silence until the
  next progress line, since Blender prints nothing while Cycles samples (T-254);
- one last line `COYPU_RESULT {"outputs": [...], "blender": "<version>"}`.

Any error ends the script with an exception, so Blender exits with code 2. An error names its reason with a
code word (`not_glb`, `no_frames`), for the job log: the user reads the backend's keyed message.

Axes. The job's positions and rotations are in Godot axes, which are glTF's. Blender's glTF importer turns a
location (x, y, z) into (x, -z, y) and a rotation quaternion (x, y, z, w) into Blender's (w, x, -z, y); a
camera or a light also gets a turn of +90° about its own X axis, because glTF's camera looks down -Z with +Y
up while the converted frame would look down +Y. This script applies the same rule, once, in
`location_to_blender`, `quaternion_to_blender` and `camera_rotation_to_blender`.

Precision. Blender stores positions in float32, so the scene must sit near Blender's origin. `origin` is
subtracted in Python's float64 before Blender sees a number: from the translation of every root node of the
GLB (the first node down each branch that has a transform or carries something) and from every camera.

The pure helpers above `Bridge` need only the standard library; Blender's own modules are loaded when a
`Bridge` is made.
"""

from __future__ import annotations

import json
import math
import re
import struct
import sys
from array import array
from pathlib import Path
from typing import Any

PROGRESS = "COYPU_PROGRESS "
RESULT = "COYPU_RESULT "
SQRT_HALF = math.sqrt(0.5)
CAMERA_CORRECTION = (SQRT_HALF, SQRT_HALF, 0.0, 0.0)  # (w, x, y, z): +90° about the camera's own X axis
SKY_STRENGTH = 0.1
SUN_ANGLE_DEG = 0.545
CLIP_START_M = 0.1
CLIP_END_M = 50000.0
SKY_TYPES = ("MULTIPLE_SCATTERING", "NISHITA", "SINGLE_SCATTERING", "HOSEK_WILKIE")
GPU_KINDS = ("OPTIX", "CUDA", "HIP", "ONEAPI", "METAL")
GLB_MAGIC = b"glTF"
JSON_CHUNK = 0x4E4F534A
BIN_CHUNK = 0x004E4942
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_CARRIES = ("mesh", "camera", "skin", "extensions")
_TRANSFORMS = ("translation", "rotation", "scale", "matrix")


def emit_progress(phase: str, done: int, total: int | None) -> None:
    print(PROGRESS + json.dumps({"phase": phase, "done": done, "total": total}), flush=True)


def emit_result(outputs: list[dict[str, Any]], blender: str) -> None:
    print(RESULT + json.dumps({"outputs": outputs, "blender": blender}), flush=True)


# --- the axes (pure) -------------------------------------------------------------------------------------


def location_to_blender(v: tuple[float, float, float]) -> tuple[float, float, float]:
    """A Godot (glTF) position in Blender's axes, as the glTF importer converts it."""
    x, y, z = (float(c) for c in v)
    return (x, -z, y)


def quaternion_to_blender(q: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    """A Godot (glTF) rotation (x, y, z, w) as Blender's (w, x, y, z), as the glTF importer converts it."""
    x, y, z, w = (float(c) for c in q)
    return (w, x, -z, y)


def quaternion_multiply(a: tuple[float, ...], b: tuple[float, ...]) -> tuple[float, float, float, float]:
    """The Hamilton product of two (w, x, y, z) quaternions: `a` then `b` in the object's own frame."""
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    )


def camera_rotation_to_blender(q: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    """A Godot camera's rotation (x, y, z, w) as a Blender camera's (w, x, y, z): the importer's rule plus its
    camera correction, so the camera looks where the Godot camera looks."""
    return quaternion_multiply(quaternion_to_blender(q), CAMERA_CORRECTION)


def camera_pose(
    position: tuple[float, float, float],
    rotation: tuple[float, float, float, float],
    origin: tuple[float, float, float],
) -> tuple[tuple[float, float, float], tuple[float, float, float, float]]:
    """A Godot camera's Blender location (with `origin` subtracted in float64 first) and rotation."""
    shifted = (position[0] - origin[0], position[1] - origin[1], position[2] - origin[2])
    return location_to_blender(shifted), camera_rotation_to_blender(rotation)


def heading_rotation(heading_deg: float) -> tuple[float, float, float, float]:
    """The Godot rotation (x, y, z, w) of a level camera looking at `heading_deg`, clockwise from grid
    north."""
    half = -math.radians(heading_deg) / 2.0
    return (0.0, math.sin(half), 0.0, math.cos(half))


def sky_angles(direction: tuple[float, float, float]) -> tuple[float, float]:
    """The sky texture's sun elevation and rotation (radians) for a Godot direction toward the sun. The
    rotation turns clockwise from Blender's +Y (grid north) toward +X (east)."""
    x, y, z = location_to_blender(direction)
    length = math.sqrt(x * x + y * y + z * z) or 1.0
    elevation = math.asin(max(-1.0, min(1.0, z / length)))
    return elevation, math.atan2(x, y) % (2.0 * math.pi)


# --- the GLB (pure) --------------------------------------------------------------------------------------


def shift_nodes(document: dict[str, Any], origin: tuple[float, float, float]) -> int:
    """Subtracts `origin` from the translation of every root node of the default scene, and returns how many
    were shifted. A node with no transform that carries nothing is a group: its children are its roots."""
    nodes = document.get("nodes", [])
    scenes = document.get("scenes", [])
    if not scenes:
        return 0
    scene = scenes[int(document.get("scene", 0))]
    ox, oy, oz = (float(c) for c in origin)
    shifted = 0

    def visit(index: int) -> None:
        nonlocal shifted
        node = nodes[index]
        if "matrix" in node:
            matrix = [float(v) for v in node["matrix"]]
            matrix[12] -= ox
            matrix[13] -= oy
            matrix[14] -= oz
            node["matrix"] = matrix
            shifted += 1
            return
        has_transform = any(key in node for key in _TRANSFORMS)
        carries = any(key in node for key in _CARRIES)
        if not has_transform and not carries and node.get("children"):
            for child in node["children"]:
                visit(int(child))
            return
        t = node.get("translation", [0.0, 0.0, 0.0])
        node["translation"] = [float(t[0]) - ox, float(t[1]) - oy, float(t[2]) - oz]
        shifted += 1

    for root in scene.get("nodes", []):
        visit(int(root))
    return shifted


def split_glb(data: bytes) -> tuple[dict[str, Any], bytes | None]:
    """The JSON document and the binary chunk of a GLB."""
    magic, _version, length = struct.unpack_from("<4sII", data, 0)
    if magic != GLB_MAGIC or length > len(data):
        raise ValueError("not_glb")
    json_length, json_type = struct.unpack_from("<II", data, 12)
    if json_type != JSON_CHUNK:
        raise ValueError("glb_without_json")
    document = json.loads(data[20 : 20 + json_length].decode("utf-8"))
    at = 20 + json_length
    binary = None
    if at + 8 <= length:
        bin_length, bin_type = struct.unpack_from("<II", data, at)
        if bin_type == BIN_CHUNK:
            binary = data[at + 8 : at + 8 + bin_length]
    return document, binary


def join_glb(document: dict[str, Any], binary: bytes | None) -> bytes:
    text = json.dumps(document, separators=(",", ":")).encode("utf-8")
    text += b" " * (-len(text) % 4)
    body = struct.pack("<II", len(text), JSON_CHUNK) + text
    if binary is not None:
        padded = binary + b"\x00" * (-len(binary) % 4)
        body += struct.pack("<II", len(padded), BIN_CHUNK) + padded
    return struct.pack("<4sII", GLB_MAGIC, 2, 12 + len(body)) + body


def shift_glb(data: bytes, origin: tuple[float, float, float]) -> bytes:
    """The GLB `data` with `origin` subtracted from its root nodes, in float64."""
    document, binary = split_glb(data)
    shift_nodes(document, origin)
    return join_glb(document, binary)


# --- the files (pure) ------------------------------------------------------------------------------------


def resolve(folder: Path, name: str) -> Path:
    path = Path(name)
    return path if path.is_absolute() else folder / path


def read_poses(path: Path) -> tuple[dict[str, Any], dict[str, array]]:
    """The poses file's header and its arrays (`position` as float64, `rotation` and `fov_deg` as float32)."""
    data = path.read_bytes()
    (length,) = struct.unpack_from("<I", data, 0)
    header = json.loads(data[4 : 4 + length].decode("utf-8"))
    arrays: dict[str, array] = {}
    for entry in header["arrays"]:
        values = array("d" if entry["dtype"] == "<f8" else "f")
        values.frombytes(data[entry["offset"] : entry["offset"] + entry["nbytes"]])
        if sys.byteorder != "little":
            values.byteswap()
        arrays[entry["name"]] = values
    return header, arrays


def png_size(path: Path) -> tuple[int, int]:
    with open(path, "rb") as source:
        head = source.read(24)
    if head[:8] != PNG_SIGNATURE:
        raise ValueError("not_png", str(path))
    width, height = struct.unpack(">II", head[16:24])
    return int(width), int(height)


def sequence(folder: Path, pattern: str) -> list[Path]:
    """The files of a printf-style `pattern` (such as `frame_%06d.png`) in `folder`, by their index."""
    match = re.fullmatch(r"(.*)%0(\d+)d(.*)", pattern)
    if match is None:
        raise ValueError("pattern_without_field", pattern)
    prefix, digits, suffix = match.group(1), int(match.group(2)), match.group(3)
    expression = re.compile(re.escape(prefix) + r"(\d{" + str(digits) + "})" + re.escape(suffix))
    found = []
    for entry in folder.iterdir():
        hit = expression.fullmatch(entry.name)
        if hit is not None and entry.is_file():
            found.append((int(hit.group(1)), entry))
    return [entry for _index, entry in sorted(found)]


# --- Blender ---------------------------------------------------------------------------------------------


class Bridge:
    """One run of the job inside Blender."""

    def __init__(self, job_path: Path) -> None:
        import bpy  # Blender's own modules: only Blender's Python has them (tools/check_deps.py HOST_MODULES)
        import mathutils

        self.bpy = bpy
        self.mathutils = mathutils
        self.job_path = job_path
        self.folder = job_path.parent
        self.job = json.loads(job_path.read_text(encoding="utf-8"))
        self.origin = tuple(float(c) for c in self.job.get("origin", (0.0, 0.0, 0.0)))
        self.outputs = self.job["outputs"]
        self.render_units = sum(self._units(output) for output in self.outputs)
        self.rendered = 0
        self.written = 0

    @staticmethod
    def _units(output: dict[str, Any]) -> int:
        if output["kind"] == "frames":
            return int(output["last"]) - int(output["first"]) + 1
        return 0 if output["kind"] == "encode" else 1

    @property
    def scene(self) -> Any:
        return self.bpy.context.scene

    def run(self) -> None:
        bpy = self.bpy
        emit_progress("loading", 0, 1)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        if self.job.get("scene"):
            self._import_scene(resolve(self.folder, self.job["scene"]))
        self._materials()
        self._light()
        self._settings()
        emit_progress("loading", 1, 1)
        reported: list[dict[str, Any]] = []
        for output in self.outputs:
            kind = output["kind"]
            if kind == "still":
                reported.append(self._still(output))
            elif kind == "panorama":
                reported.append(self._panorama(output))
            elif kind == "frames":
                reported.append(self._frames(output))
            elif kind == "encode":
                reported.append(self._encode(output))
            else:
                raise ValueError("unknown_output_kind", kind)
            self.written += 1
            emit_progress("writing", self.written, len(self.outputs))
        emit_result(reported, bpy.app.version_string)

    # the scene

    def _import_scene(self, path: Path) -> None:
        shifted = self.folder / "scene_shifted.glb"
        shifted.write_bytes(shift_glb(path.read_bytes(), self.origin))
        self.bpy.ops.import_scene.gltf(filepath=str(shifted))

    def _materials(self) -> None:
        table = self.job.get("materials", {})
        for material in self.bpy.data.materials:
            params = table.get(material.name)
            tree = material.node_tree
            if params is None or tree is None:
                continue
            bsdf = next((node for node in tree.nodes if node.type == "BSDF_PRINCIPLED"), None)
            if bsdf is None:
                continue
            base = bsdf.inputs["Base Color"]
            colour = [float(c) for c in params["base_colour"]]
            bsdf.inputs["Roughness"].default_value = float(params["roughness"])
            bsdf.inputs["Metallic"].default_value = float(params["metallic"])
            if base.is_linked:
                continue
            base.default_value = colour
            strength = float(params.get("noise_strength", 0.0))
            if strength <= 0.0:
                continue
            geometry = tree.nodes.new("ShaderNodeNewGeometry")
            noise = tree.nodes.new("ShaderNodeTexNoise")
            noise.inputs["Scale"].default_value = float(params.get("noise_scale", 1.0))
            tree.links.new(geometry.outputs["Position"], noise.inputs["Vector"])
            shade = tree.nodes.new("ShaderNodeMath")
            shade.operation = "MULTIPLY_ADD"  # value = noise * 2 s + (1 - s): a brightness of 1 ± s
            tree.links.new(noise.outputs[0], shade.inputs[0])
            shade.inputs[1].default_value = 2.0 * strength
            shade.inputs[2].default_value = 1.0 - strength
            tint = tree.nodes.new("ShaderNodeHueSaturation")  # inputs: hue, saturation, value, factor, colour
            tint.inputs[0].default_value = 0.5
            tint.inputs[1].default_value = 1.0
            tree.links.new(shade.outputs[0], tint.inputs[2])
            tint.inputs[3].default_value = 1.0
            tint.inputs[4].default_value = colour
            tree.links.new(tint.outputs[0], base)

    def _light(self) -> None:
        sun = self.job.get("sun")
        if not sun:
            return
        bpy, mathutils = self.bpy, self.mathutils
        direction = mathutils.Vector(location_to_blender(sun["direction"])).normalized()
        lamp = bpy.data.lights.new("COYPU_Sun", "SUN")
        lamp.energy = max(0.0, float(sun["strength"]))
        lamp.angle = math.radians(SUN_ANGLE_DEG)
        holder = bpy.data.objects.new("COYPU_Sun", lamp)
        self.scene.collection.objects.link(holder)
        holder.rotation_mode = "QUATERNION"
        holder.rotation_quaternion = direction.to_track_quat("Z", "Y")  # the lamp shines down its -Z
        world = bpy.data.worlds.new("COYPU_World")
        self.scene.world = world
        if hasattr(world, "use_nodes") and not world.use_nodes:
            world.use_nodes = True
        tree = world.node_tree
        tree.nodes.clear()
        sky = tree.nodes.new("ShaderNodeTexSky")
        kinds = [item.identifier for item in sky.bl_rna.properties["sky_type"].enum_items]
        sky.sky_type = next(kind for kind in SKY_TYPES if kind in kinds)
        elevation, rotation = sky_angles(sun["direction"])
        if hasattr(sky, "sun_disc"):
            sky.sun_disc = False  # the lamp is the sun; the sky gives the light of the sky alone
        if hasattr(sky, "sun_elevation"):
            sky.sun_elevation = elevation
            sky.sun_rotation = rotation
        if hasattr(sky, "sun_direction"):
            sky.sun_direction = tuple(direction)
        background = tree.nodes.new("ShaderNodeBackground")
        background.inputs[1].default_value = SKY_STRENGTH
        output = tree.nodes.new("ShaderNodeOutputWorld")
        tree.links.new(sky.outputs[0], background.inputs[0])
        tree.links.new(background.outputs[0], output.inputs[0])

    def _settings(self) -> None:
        scene = self.scene
        render = self.job.get("render", {})
        scene.render.engine = "CYCLES"
        scene.cycles.samples = int(render.get("samples", 64))
        scene.cycles.use_denoising = bool(render.get("denoise", False))
        scene.cycles.seed = int(render.get("seed", 0))
        scene.cycles.device = self._device(str(render.get("device", "AUTO")))
        scene.render.resolution_percentage = 100
        scene.render.film_transparent = False
        settings = scene.render.image_settings
        if hasattr(settings, "media_type"):
            settings.media_type = "IMAGE"
        settings.file_format = "PNG"
        settings.color_mode = "RGB"
        settings.color_depth = "8"
        scene.view_settings.view_transform = "AgX"  # the presentation look's tone mapper

    def _device(self, wanted: str) -> str:
        if wanted == "CPU":
            return "CPU"
        try:
            preferences = self.bpy.context.preferences.addons["cycles"].preferences
        except (KeyError, AttributeError):
            return "CPU"
        for kind in GPU_KINDS:
            try:
                preferences.compute_device_type = kind
            except (TypeError, ValueError):
                continue
            preferences.get_devices()
            devices = [device for device in preferences.devices if device.type == kind]
            if devices:
                for device in preferences.devices:
                    device.use = device.type == kind
                return "GPU"
        print("COYPU: no usable GPU; rendering on the CPU", file=sys.stderr, flush=True)
        return "CPU"

    def _camera(self, name: str) -> tuple[Any, Any]:
        data = self.bpy.data.cameras.new(name)
        data.clip_start = CLIP_START_M
        data.clip_end = CLIP_END_M
        holder = self.bpy.data.objects.new(name, data)
        self.scene.collection.objects.link(holder)
        holder.rotation_mode = "QUATERNION"
        self.scene.camera = holder
        return holder, data

    def _place(self, holder: Any, position: Any, rotation: Any) -> None:
        location, quaternion = camera_pose(tuple(position), tuple(rotation), self.origin)
        holder.location = location
        holder.rotation_quaternion = quaternion

    @staticmethod
    def _fov(data: Any, fov_deg: float) -> None:
        data.sensor_fit = "VERTICAL"
        data.angle_y = math.radians(float(fov_deg))

    def _write_still(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.scene.render.filepath = str(path)
        self.bpy.ops.render.render(write_still=True)

    def _still(self, output: dict[str, Any]) -> dict[str, Any]:
        holder, data = self._camera("COYPU_Still")
        camera = output["camera"]
        self._fov(data, camera["fov_deg"])
        self._place(holder, camera["position"], camera["rotation"])
        width, height = int(output["width"]), int(output["height"])
        self.scene.render.resolution_x, self.scene.render.resolution_y = width, height
        emit_progress("rendering", self.rendered, self.render_units)
        self._write_still(resolve(self.folder, output["path"]))
        self.rendered += 1
        emit_progress("rendering", self.rendered, self.render_units)
        return {"path": output["path"], "kind": "still", "width": width, "height": height}

    def _panorama(self, output: dict[str, Any]) -> dict[str, Any]:
        holder, data = self._camera("COYPU_Panorama")
        data.type = "PANO"
        if hasattr(data, "panorama_type"):
            data.panorama_type = "EQUIRECTANGULAR"
        else:
            data.cycles.panorama_type = "EQUIRECTANGULAR"
        self._place(holder, output["position"], heading_rotation(float(output["heading_deg"])))
        width = int(output["width"])
        self.scene.render.resolution_x, self.scene.render.resolution_y = width, width // 2
        emit_progress("rendering", self.rendered, self.render_units)
        self._write_still(resolve(self.folder, output["path"]))
        self.rendered += 1
        emit_progress("rendering", self.rendered, self.render_units)
        return {"path": output["path"], "kind": "panorama", "width": width, "height": width // 2}

    def _frames(self, output: dict[str, Any]) -> dict[str, Any]:
        _header, poses = read_poses(resolve(self.folder, output["poses"]))
        holder, data = self._camera("COYPU_Path")
        data.sensor_fit = "VERTICAL"
        first, last = int(output["first"]), int(output["last"])
        position, rotation, fov = poses["position"], poses["rotation"], poses["fov_deg"]
        scene = self.scene
        scene.render.fps = int(output["fps"])
        scene.render.fps_base = 1.0
        scene.frame_start, scene.frame_end = first, last
        for frame in range(first, last + 1):  # a keyframed camera from the baked table (ADR 0025 §7)
            self._place(holder, position[3 * frame : 3 * frame + 3], rotation[4 * frame : 4 * frame + 4])
            self._fov(data, fov[frame])
            holder.keyframe_insert("location", frame=frame)
            holder.keyframe_insert("rotation_quaternion", frame=frame)
            data.keyframe_insert("lens", frame=frame)
        width, height = int(output["width"]), int(output["height"])
        scene.render.resolution_x, scene.render.resolution_y = width, height
        target = resolve(self.folder, output["folder"])
        for frame in range(first, last + 1):
            emit_progress("rendering", self.rendered, self.render_units)
            scene.frame_set(frame)
            self._write_still(target / f"frame_{frame:06d}.png")
            self.rendered += 1
        emit_progress("rendering", self.rendered, self.render_units)
        return {
            "path": output["folder"],
            "kind": "frames",
            "width": width,
            "height": height,
            "frames": last - first + 1,
        }

    def _encode(self, output: dict[str, Any]) -> dict[str, Any]:
        bpy = self.bpy
        files = sequence(resolve(self.folder, output["frames_folder"]), output["pattern"])
        if not files:
            raise ValueError("no_frames", output["frames_folder"])
        width, height = png_size(files[0])
        scene = self.scene
        editor = scene.sequence_editor_create()
        strips = getattr(editor, "strips", None)
        if strips is None:
            strips = editor.sequences
        strip = strips.new_image(name="frames", filepath=str(files[0]), channel=1, frame_start=1)
        for extra in files[1:]:
            strip.elements.append(extra.name)
        total = len(files)
        scene.frame_start, scene.frame_end = 1, total
        scene.render.fps = int(output["fps"])
        scene.render.fps_base = 1.0
        scene.render.resolution_x, scene.render.resolution_y = width, height
        scene.render.use_sequencer = True
        scene.view_settings.view_transform = "Standard"  # the frames are already display-referred
        settings = scene.render.image_settings
        if hasattr(settings, "media_type"):
            settings.media_type = "VIDEO"
        settings.file_format = "FFMPEG"
        ffmpeg = scene.render.ffmpeg
        ffmpeg.format = "MPEG4"
        ffmpeg.codec = "H264"
        ffmpeg.constant_rate_factor = "HIGH"
        ffmpeg.ffmpeg_preset = "GOOD"
        ffmpeg.audio_codec = "NONE"
        target = resolve(self.folder, output["path"])
        target.parent.mkdir(parents=True, exist_ok=True)
        scene.render.filepath = str(target)
        emit_progress("encoding", 0, total)

        def written(rendered: Any, *_args: Any) -> None:
            emit_progress("encoding", rendered.frame_current - rendered.frame_start + 1, total)

        bpy.app.handlers.render_write.append(written)
        try:
            bpy.ops.render.render(animation=True)
        finally:
            bpy.app.handlers.render_write.remove(written)
        movie = Path(bpy.path.abspath(scene.render.frame_path(frame=scene.frame_start)))
        if movie != target and movie.is_file():
            movie.replace(target)
        return {"path": output["path"], "kind": "video", "width": width, "height": height, "frames": total}


def job_argument(argv: list[str]) -> Path:
    """The job file: the argument after `--` on Blender's command line."""
    if "--" not in argv or argv.index("--") + 1 >= len(argv):
        raise SystemExit(2)
    return Path(argv[argv.index("--") + 1])


def main(argv: list[str]) -> None:
    Bridge(job_argument(argv)).run()


if __name__ == "__main__":
    main(sys.argv)
