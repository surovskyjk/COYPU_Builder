"""T-236 criterion 7: the bridge with a real Blender. Skipped unless `COYPU_BLENDER` names a Blender
executable.

- A 320 × 180 still of a synthetic scene: a red cube 10 m in front of a camera about 15 km from the base
  point, the path tracer with 16 samples on the CPU. The image has its size and its centre pixel is red, which
  shows that the axes, the `origin` and the camera are right.
- 30 frames encoded to an MP4 that passes contract 5.
- A panorama of the empty sky: the sky is brightest at the sun's azimuth, which shows the sky's sun and the
  panorama's heading turn the way the job says.
"""

from __future__ import annotations

import math
import os
import time
from pathlib import Path

import numpy as np
import pytest

from coypu_io_mesh import gltf_scene as gltf
from coypu_io_render import discovery, job, outputs, process
from coypu_kernel.cancel import CancelToken

pytestmark = pytest.mark.skipif(
    not os.environ.get(discovery.BLENDER_ENV),
    reason="COYPU_BLENDER is not set: name a Blender 4.2 or newer executable to run the real-Blender tests",
)

CAMERA = (12000.0, 55.0, -9000.0)  # 15 km from the base point, in Godot axes
CUBE_DISTANCE_M = 10.0
RED = "TestRed"
DEADLINE_S = 600.0


def _blender() -> discovery.BlenderInfo:
    info = discovery.find_blender(None)
    assert info.usable, (info.reason_key, dict(info.reason_args))
    return info


def _cube(size: float) -> gltf.SceneMesh:
    """A cube of edge `size` around its node's origin: 24 vertices with flat normals, counter-clockwise from
    outside."""
    h = size / 2.0
    faces = (
        ((1, 0, 0), ((h, -h, -h), (h, h, -h), (h, h, h), (h, -h, h))),
        ((-1, 0, 0), ((-h, -h, h), (-h, h, h), (-h, h, -h), (-h, -h, -h))),
        ((0, 1, 0), ((-h, h, -h), (-h, h, h), (h, h, h), (h, h, -h))),
        ((0, -1, 0), ((-h, -h, -h), (h, -h, -h), (h, -h, h), (-h, -h, h))),
        ((0, 0, 1), ((-h, -h, h), (h, -h, h), (h, h, h), (-h, h, h))),
        ((0, 0, -1), ((h, -h, -h), (-h, -h, -h), (-h, h, -h), (h, h, -h))),
    )
    positions, normals, indices = [], [], []
    for normal, corners in faces:
        start = len(positions)
        positions.extend(corners)
        normals.extend([normal] * 4)
        indices.extend([(start, start + 1, start + 2), (start, start + 2, start + 3)])
    return gltf.SceneMesh(
        key="cube",
        positions=np.asarray(positions, dtype=np.float64),
        indices=np.asarray(indices, dtype=np.int64),
        material=np.zeros(len(indices), dtype=np.int64),
        normals=np.asarray(normals, dtype=np.float64),
    )


def _scene(folder: Path) -> str:
    """A GLB with a red cube 10 m north of `CAMERA` (Godot's -Z is north), its node at its float64 place."""
    centre = (CAMERA[0], CAMERA[1], CAMERA[2] - CUBE_DISTANCE_M)
    cube = gltf.SceneNode("cube", translation=centre, mesh=_cube(4.0))
    export = gltf.SceneExport(
        root=gltf.SceneNode("root", children=(gltf.SceneNode("objects", children=(cube,)),)),
        materials=(gltf.SceneMaterial(RED, (1.0, 0.0, 0.0, 1.0), metallic=0.0, roughness=1.0),),
    )
    gltf.write_glb(export, folder / "scene.glb")
    return "scene.glb"


def _sun(azimuth_deg: float, elevation_deg: float, strength: float) -> job.Sun:
    a, e = math.radians(azimuth_deg), math.radians(elevation_deg)
    direction = (math.sin(a) * math.cos(e), math.sin(e), -math.cos(a) * math.cos(e))
    return job.Sun(
        direction=direction, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg, strength=strength
    )


def _run(folder: Path, render_job: job.RenderJob) -> tuple[process.BridgeResult, float]:
    info = _blender()
    path = job.write_job(folder, render_job)
    start = time.perf_counter()
    result = process.run_bridge(
        [info.path], path, None, CancelToken(DEADLINE_S), render_job.silence_timeout_s
    )
    return result, time.perf_counter() - start


def _pixels(path: Path) -> np.ndarray:
    image = pytest.importorskip("PIL.Image")
    with image.open(path) as opened:
        return np.asarray(opened.convert("RGB"), dtype=np.float64) / 255.0


def test_a_red_cube_ten_metres_ahead_of_a_camera_15_km_out_fills_the_centre_of_the_still(tmp_path):
    folder = tmp_path / "job"
    folder.mkdir()
    render_job = job.RenderJob(
        scene=_scene(folder),
        origin=job.origin_of([CAMERA]),
        outputs=(
            job.StillOutput(
                camera=job.CameraSpec(position=CAMERA, rotation=(0.0, 0.0, 0.0, 1.0), fov_deg=40.0),
                width=320,
                height=180,
                path="out/still.png",
            ),
        ),
        sun=_sun(180.0, 40.0, 2.0),  # behind the camera, which looks north
        materials={  # a family's noise, so its node chain runs in Blender too
            RED: job.MaterialParams(
                base_colour=(1.0, 0.0, 0.0, 1.0),
                roughness=1.0,
                metallic=0.0,
                family="concrete",
                noise_scale=2.0,
                noise_strength=0.1,
            )
        },
        render=job.RenderSettings(samples=16, denoise=False, device="CPU"),
    )
    assert render_job.origin == (12000.0, 55.0, -9000.0)
    result, elapsed = _run(folder, render_job)
    checked = outputs.check_outputs(render_job, folder, result)
    assert [(item.kind, item.width, item.height) for item in checked] == [("still", 320, 180)]
    red, green, blue = _pixels(folder / "out" / "still.png")[90, 160]
    print(
        f"\nBlender {result.blender}: still in {elapsed:.1f} s, centre pixel {red:.3f} {green:.3f} {blue:.3f}"
    )
    assert red > 0.6 and green < 0.3 and blue < 0.3, (red, green, blue)


def test_thirty_frames_encode_to_an_mp4_that_passes_contract_5(tmp_path):
    frames = tmp_path / "frames"
    frames.mkdir()
    image = pytest.importorskip("PIL.Image")
    for index in range(30):
        shade = int(255 * index / 29)
        image.new("RGB", (64, 36), (shade, 0, 255 - shade)).save(frames / outputs.frame_name(index))
    folder = tmp_path / "job"
    folder.mkdir()
    render_job = job.RenderJob(
        outputs=(
            job.EncodeOutput(frames_folder=str(frames), pattern=job.FRAME_PATTERN, fps=30, path="video.mp4"),
        ),
    )
    result, elapsed = _run(folder, render_job)
    checked = outputs.check_outputs(render_job, folder, result, encode_frames={0: 30})
    print(f"\nBlender {result.blender}: 30 frames encoded in {elapsed:.1f} s")
    assert [(item.kind, item.frames) for item in checked] == [("video", 30)]
    assert outputs.mp4_frames(folder / "video.mp4") == (True, 30)


def test_the_panorama_sees_the_sky_brightest_at_the_suns_azimuth(tmp_path):
    folder = tmp_path / "job"
    folder.mkdir()
    sun_azimuth = 120.0
    heading = 30.0
    render_job = job.RenderJob(
        origin=(0.0, 0.0, 0.0),
        outputs=(
            job.PanoramaOutput(position=(0.0, 2.0, 0.0), heading_deg=heading, width=144, path="pano.png"),
        ),
        sun=_sun(sun_azimuth, 25.0, 2.0),
        render=job.RenderSettings(samples=16, denoise=False, device="CPU"),
    )
    result, _elapsed = _run(folder, render_job)
    outputs.check_outputs(render_job, folder, result)
    pixels = _pixels(folder / "pano.png")
    height, width, _ = pixels.shape
    sky = pixels[: height // 2].sum(axis=2)  # the upper half: rows from the zenith to the horizon
    column = int(np.argmax(sky.max(axis=0)))
    azimuth = (heading + (column + 0.5 - width / 2) / width * 360.0) % 360.0
    gap = abs((azimuth - sun_azimuth + 180.0) % 360.0 - 180.0)
    print(f"\nthe sky is brightest at azimuth {azimuth:.1f}, the sun's is {sun_azimuth}")
    assert gap < 15.0, azimuth
