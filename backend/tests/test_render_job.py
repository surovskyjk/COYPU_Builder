"""T-236 criterion 2 (contract 2): the job file round-trips through msgspec, the poses file holds the bake's
arrays bit for bit, and `origin` is the rounded centre of the cameras. Also the bridge script's pure helpers:
the Godot-to-Blender axes of a location, a camera and the sky, and the origin subtracted from the GLB's root
nodes in float64 (the mutants of criterion 9 on the axes and the origin are killed here).
"""

from __future__ import annotations

import json
import math
import struct

import msgspec
import numpy as np
import pytest

from coypu_io_mesh import gltf_scene as gltf
from coypu_io_render import job
from coypu_io_render.bridge import coypu_blender_bridge as bridge
from coypu_kernel.messages import MessageError


def _poses(count: int, seed: int = 7) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    position = rng.normal(0.0, 5000.0, (count, 3)).astype("<f8")
    rotation = rng.normal(0.0, 1.0, (count, 4)).astype("<f4")
    rotation /= np.linalg.norm(rotation, axis=1, keepdims=True)
    fov = rng.uniform(30.0, 70.0, count).astype("<f4")
    return position, rotation, fov


def _full_job() -> job.RenderJob:
    return job.RenderJob(
        scene="scene.glb",
        origin=(12000.0, 55.0, -9000.0),
        outputs=(
            job.StillOutput(
                camera=job.CameraSpec(
                    position=(12000.25, 55.5, -9000.125), rotation=(0.0, 0.0, 0.0, 1.0), fov_deg=50.0
                ),
                width=1920,
                height=1080,
                path="out/0_still.png",
            ),
            job.FramesOutput(
                poses="poses_1.bin", first=0, last=29, fps=30, width=640, height=360, folder="out/1_frames"
            ),
            job.PanoramaOutput(
                position=(1.5, 2.5, -3.5), heading_deg=33.3, width=4096, path="out/2_pano.png"
            ),
            job.EncodeOutput(
                frames_folder="out/1_frames", pattern=job.FRAME_PATTERN, fps=30, path="video.mp4"
            ),
        ),
        sun=job.Sun(
            direction=(0.1, 0.8, -0.59160797830996), azimuth_deg=170.5, elevation_deg=53.1, strength=3.0
        ),
        materials={
            "ObjectMaterial_steel": job.MaterialParams(
                base_colour=(0.5, 0.5, 0.5, 1.0),
                roughness=0.4,
                metallic=0.8,
                family="steel",
                noise_scale=1.0,
                noise_strength=0.06,
            )
        },
        render=job.RenderSettings(samples=512, denoise=True, device="GPU"),
        silence_timeout_s=90.0,
    )


def test_the_job_file_round_trips_through_msgspec(tmp_path):
    original = _full_job()
    path = job.write_job(tmp_path, original)
    assert path == tmp_path / "job.json"
    assert job.read_job(path) == original
    raw = json.loads(path.read_bytes())
    assert raw["schema"] == "coypu/render_job/1"
    assert [output["kind"] for output in raw["outputs"]] == ["still", "frames", "panorama", "encode"]
    assert raw["render"] == {"engine": "CYCLES", "samples": 512, "denoise": True, "device": "GPU", "seed": 0}
    assert raw["sky"] == {"kind": "physical"}
    assert raw["outputs"][0]["camera"]["position"] == [12000.25, 55.5, -9000.125]  # float64 kept exactly
    assert b"\r" not in path.read_bytes()


def test_a_job_file_with_an_unknown_kind_or_schema_is_refused():
    data = json.loads(job.encode_job(_full_job()))
    data["outputs"][0]["kind"] = "hologram"
    with pytest.raises(msgspec.ValidationError):
        job.decode_job(json.dumps(data).encode())
    data = json.loads(job.encode_job(_full_job()))
    data["schema"] = "coypu/render_job/2"
    with pytest.raises(MessageError) as refused:
        job.decode_job(json.dumps(data).encode())
    assert refused.value.key == "render.bad_schema"


def test_the_poses_file_holds_the_bakes_arrays_bit_for_bit(tmp_path):
    position, rotation, fov = _poses(301)
    path = job.write_poses(tmp_path / "poses.bin", 30, position, rotation, fov)
    header, arrays = job.read_poses(path)
    assert (header["fps"], header["frame_count"]) == (30, 301)
    assert arrays["position"] == position.tobytes()
    assert arrays["rotation"] == rotation.tobytes()
    assert arrays["fov_deg"] == fov.tobytes()
    for entry in header["arrays"]:
        assert entry["offset"] % 8 == 0
    (length,) = struct.unpack_from("<I", path.read_bytes(), 0)
    assert json.loads(path.read_bytes()[4 : 4 + length]) == header
    _header, read = bridge.read_poses(path)  # the bridge script reads the same values
    assert list(read["position"]) == position.ravel().tolist()
    assert list(read["rotation"]) == rotation.ravel().tolist()
    assert list(read["fov_deg"]) == fov.tolist()


def test_a_pose_array_of_another_type_or_length_is_refused(tmp_path):
    position, rotation, fov = _poses(10)
    with pytest.raises(MessageError) as refused:
        job.write_poses(tmp_path / "a.bin", 30, position.astype("<f4"), rotation, fov)
    assert (refused.value.key, refused.value.message_args["name"]) == ("render.bad_poses", "position")
    with pytest.raises(MessageError):
        job.write_poses(tmp_path / "b.bin", 30, position, rotation[:9], fov)


def test_the_origin_is_the_rounded_centre_of_the_cameras():
    cameras = [(14999.6, 10.2, -9000.4), (15010.2, 30.0, -8990.1), (15005.0, 20.7, -8995.5)]
    assert job.origin_of(cameras) == (15005.0, 20.0, -8995.0)
    assert job.origin_of([]) == (0.0, 0.0, 0.0)
    assert job.origin_of([(-0.4, 0.6, 1234567.8)]) == (-0.0, 1.0, 1234568.0)


# --- the bridge's axes (contract 2: the conversion lives in the script, once) -------------------------------


def _rotate(q_wxyz: tuple[float, ...], v: tuple[float, float, float]) -> np.ndarray:
    w, x, y, z = q_wxyz
    u = np.array([x, y, z])
    vec = np.asarray(v, dtype=np.float64)
    return vec + 2.0 * np.cross(u, np.cross(u, vec) + w * vec)


def test_a_godot_point_lands_where_the_gltf_importer_puts_it():
    # Godot: x east, y up, z south. Blender: x east, y north, z up.
    assert bridge.location_to_blender((1.0, 2.0, 3.0)) == (1.0, -3.0, 2.0)
    assert bridge.location_to_blender((0.0, 0.0, -10.0)) == (0.0, 10.0, 0.0)  # 10 m north
    assert bridge.quaternion_to_blender((0.1, 0.2, 0.3, 0.9)) == (0.9, 0.1, -0.3, 0.2)


def test_a_camera_looks_where_the_godot_camera_looks():
    identity = bridge.camera_rotation_to_blender((0.0, 0.0, 0.0, 1.0))
    assert np.allclose(_rotate(identity, (0.0, 0.0, -1.0)), (0.0, 1.0, 0.0))  # looks north
    assert np.allclose(_rotate(identity, (0.0, 1.0, 0.0)), (0.0, 0.0, 1.0))  # up is up
    east = bridge.camera_rotation_to_blender(bridge.heading_rotation(90.0))
    assert np.allclose(_rotate(east, (0.0, 0.0, -1.0)), (1.0, 0.0, 0.0))
    s = math.sin(math.radians(-15.0))
    c = math.cos(math.radians(-15.0))
    down = bridge.camera_rotation_to_blender((s, 0.0, 0.0, c))  # pitched 30° down about Godot's x
    assert np.allclose(_rotate(down, (0.0, 0.0, -1.0)), (0.0, math.cos(math.radians(30)), -0.5))


def test_the_camera_pose_subtracts_the_origin_in_float64_before_the_axes():
    location, _rotation = bridge.camera_pose(
        (15000.25, 210.5, -9000.125), (0.0, 0.0, 0.0, 1.0), (15000.0, 200.0, -9000.0)
    )
    assert location == (0.25, 0.125, 10.5)


def test_the_sky_sees_the_sun_where_the_lamp_does():
    elevation, rotation = bridge.sky_angles((0.0, 1.0, 0.0))
    assert elevation == pytest.approx(math.pi / 2)
    e = math.radians(30.0)
    east = (math.cos(e), math.sin(e), 0.0)
    elevation, rotation = bridge.sky_angles(east)
    assert (elevation, rotation) == (pytest.approx(e), pytest.approx(math.pi / 2))
    south = (0.0, math.sin(e), math.cos(e))
    assert bridge.sky_angles(south)[1] == pytest.approx(math.pi)


# --- the GLB's origin ---------------------------------------------------------------------------------------


def _triangle(key: str) -> gltf.SceneMesh:
    return gltf.SceneMesh(
        key=key,
        positions=np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]),
        indices=np.array([[0, 1, 2]]),
        material=np.array([0]),
    )


def test_the_origin_is_subtracted_from_every_root_node_in_float64(tmp_path):
    far = (15003.123456789012, 201.5, -9000.987654321098)
    other = (14990.5, 199.25, -8999.75)
    export = gltf.SceneExport(
        root=gltf.SceneNode(
            "root",
            children=(
                gltf.SceneNode(
                    "group",
                    children=(
                        gltf.SceneNode("a", translation=far, mesh=_triangle("a")),
                        gltf.SceneNode("b", translation=other, mesh=_triangle("b")),
                    ),
                ),
            ),
        ),
        materials=(gltf.SceneMaterial("m"),),
    )
    data, _stats = gltf.build_glb(export)
    origin = (15000.0, 200.0, -9000.0)
    shifted = bridge.shift_glb(data, origin)
    before, binary = bridge.split_glb(data)
    after, shifted_binary = bridge.split_glb(shifted)
    assert shifted_binary == binary
    by_name = {node["name"]: node for node in after["nodes"]}
    assert by_name["a"]["translation"] == [far[0] - origin[0], far[1] - origin[1], far[2] - origin[2]]
    assert by_name["b"]["translation"] == [other[0] - origin[0], other[1] - origin[1], other[2] - origin[2]]
    assert "translation" not in by_name["root"] and "translation" not in by_name["group"]
    assert len(shifted) % 4 == 0
    assert struct.unpack_from("<4sII", shifted, 0) == (b"glTF", 2, len(shifted))
    untouched = {node["name"]: node for node in before["nodes"]}
    assert untouched["a"]["translation"] == list(far)


def test_a_root_with_a_matrix_or_a_mesh_is_shifted_itself():
    document = {
        "scene": 0,
        "scenes": [{"nodes": [0, 1]}],
        "nodes": [
            {"matrix": [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 10.5, 20.5, 30.5, 1]},
            {"mesh": 0, "children": [2]},
            {"translation": [5.0, 5.0, 5.0]},
        ],
    }
    assert bridge.shift_nodes(document, (10.0, 20.0, 30.0)) == 2
    assert document["nodes"][0]["matrix"][12:15] == [0.5, 0.5, 0.5]
    assert document["nodes"][1]["translation"] == [-10.0, -20.0, -30.0]
    assert document["nodes"][2]["translation"] == [5.0, 5.0, 5.0]  # a child moves with its root
