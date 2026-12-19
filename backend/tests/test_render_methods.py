"""T-236 criteria 4 and 5 (contract 6): `render.status`, `render.offline` and `render.encode` through the
feature map, with the fake Blender behind `render_commands.find_blender` and `blender_prefix`.

On the Kralupy project, one still, one panorama and a 30-frame camera path are written and returned; the kept
job folder holds the scene from T-228's writer (the same bytes `gltf.export` writes), the sun of `scene.sun`
and the poses of `camera_path.bake`. `render.encode` refuses an existing path without `overwrite` and refuses
without an encoder; `job.cancel` on the wire ends the fake and its child within 2 s.
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any

import pytest
from websockets.asyncio.client import connect

from coypu_io_render import discovery, job, outputs
from coypu_protocol.codec import decode_frame
from coypu_protocol.discovery import pid_alive
from coypu_protocol.messages import ErrorCode
from coypu_server import render_commands
from coypu_server.app import serve
from fakes import PREFIX, end_recorded, launcher
from fakes.fake_blender import png
from fixtures.synthetic.placement import kralupy
from fixtures.synthetic.project_wire import KRALUPY_COYPU
from test_camera_path_commands import _keyframes
from test_document_edits import Wire
from test_job_cancel import HELLO, _ok, _reply, _send

FAKE_INFO = discovery.BlenderInfo(found=True, path="fake-blender", version="4.2.0", supported=True)
MISSING_BLENDER = discovery.BlenderInfo(
    found=False,
    path=None,
    version=None,
    supported=False,
    reason_key="render.blender_missing",
    reason_args={"places": "PATH"},
    looked_in=("PATH",),
)
MISSING_FFMPEG = discovery.FfmpegInfo(
    found=False,
    path=None,
    version=None,
    reason_key="render.ffmpeg_missing",
    reason_args={"places": "PATH"},
    looked_in=("PATH",),
)


@pytest.fixture
def fake_blender(monkeypatch):
    """The fake Blender in `ok` mode stands behind the server's discovery; FFmpeg is missing."""
    monkeypatch.setenv("FAKE_BLENDER_MODE", "ok")
    monkeypatch.setattr(render_commands, "find_blender", lambda explicit: FAKE_INFO)
    monkeypatch.setattr(render_commands, "find_ffmpeg", lambda explicit: MISSING_FFMPEG)
    monkeypatch.setattr(render_commands, "blender_prefix", lambda info: list(PREFIX))


def _job_folders() -> set[Path]:
    root = render_commands.paths.cache_dir() / render_commands.JOB_FOLDERS
    return set(root.iterdir()) if root.exists() else set()


async def _kralupy(tmp_path: Path) -> tuple[Wire, str]:
    session, _design_id = await kralupy(tmp_path / "render.coypub")
    wire = Wire(session.project)
    path_id = (await wire.ok("camera_path.create", {"spec": _keyframes()}))["id"]
    return wire, path_id


def _spec(out: Path, path_id: str, camera_position: list[float]) -> dict[str, Any]:
    return {
        "outputs": [
            {
                "kind": "still",
                "camera": {"position": camera_position, "rotation": [0.0, 0.0, 0.0, 1.0], "fov_deg": 50.0},
                "width": 320,
                "height": 180,
                "path": str(out / "still.png"),
            },
            {
                "kind": "panorama",
                "position": camera_position,
                "heading_deg": 30.0,
                "width": 256,
                "path": str(out / "pano.png"),
            },
            {
                "kind": "path",
                "camera_path": path_id,
                "fps": 30,
                "first": 0,
                "last": 29,
                "width": 160,
                "height": 90,
                "folder": str(out / "frames"),
            },
        ],
        "quality": {"samples": 16, "denoise": False, "device": "CPU"},
    }


async def test_render_offline_writes_a_still_a_panorama_and_a_30_frame_path(tmp_path, fake_blender):
    wire, path_id = await _kralupy(tmp_path)
    reply, blobs, _events = await wire.call("camera_path.bake", {"id": path_id, "fps": 30})
    assert reply.type == "res" and reply.result["frame_count"] >= 30
    camera = [float(v) for v in blobs["position"][0]]
    out = tmp_path / "out"
    reply, _blobs, _events = await wire.call(
        "render.offline", {"spec": _spec(out, path_id, camera), "keep_job_folder": True, "job_id": "r1"}
    )
    assert reply.type == "res", reply.error
    result = reply.result
    assert [(item["kind"], item["width"], item["height"], item["frames"]) for item in result["outputs"]] == [
        ("still", 320, 180, None),
        ("panorama", 256, 128, None),
        ("path", 160, 90, 30),
    ]
    assert [item["path"] for item in result["outputs"]] == [
        str(out / "still.png"),
        str(out / "pano.png"),
        str(out / "frames"),
    ]
    assert outputs.png_size(out / "still.png") == (320, 180)
    assert outputs.png_size(out / "pano.png") == (256, 128)
    assert sorted(entry.name for entry in (out / "frames").iterdir()) == [
        outputs.frame_name(i) for i in range(30)
    ]
    assert result["blender_version"] == "4.2.0"
    assert result["elapsed_s"] > 0.0

    folder = Path(result["job_folder"])
    render_job = job.read_job(folder / "job.json")
    assert render_job.render == job.RenderSettings(samples=16, denoise=False, device="CPU")
    assert render_job.origin == tuple(float(round(v)) for v in render_job.origin)

    # the scene: T-228's writer, the same bytes as gltf.export writes for the same request
    scene = folder / str(render_job.scene)
    exported = tmp_path / "exported.glb"
    await wire.ok("gltf.export", {"path": str(exported), "terrain": True})
    assert scene.read_bytes() == exported.read_bytes()

    # the sun: scene.sun's
    sun = await wire.ok("scene.sun")
    assert render_job.sun is not None
    assert list(render_job.sun.direction) == sun["direction"]
    assert (render_job.sun.azimuth_deg, render_job.sun.elevation_deg) == (
        sun["azimuth_deg"],
        sun["elevation_deg"],
    )
    assert render_job.sun.strength == render_commands.SUN_STRENGTH_W_M2

    # the poses: the bake's, bit for bit
    frames = render_job.outputs[2]
    assert isinstance(frames, job.FramesOutput)
    assert (frames.first, frames.last, frames.fps) == (0, 29, 30)
    _header, arrays = job.read_poses(folder / frames.poses)
    for name in ("position", "rotation", "fov_deg"):
        assert arrays[name] == blobs[name].tobytes(), name

    # every material of the scene has its row; a family brings its noise
    assert render_job.materials
    families = {params.family for params in render_job.materials.values()}
    assert "ballast" in families or "rail_steel" in families


async def test_the_job_folder_is_deleted_after_a_success_and_kept_after_a_failure(
    tmp_path, fake_blender, monkeypatch
):
    wire, path_id = await _kralupy(tmp_path)
    out = tmp_path / "out"
    spec = _spec(out, path_id, [0.0, 50.0, 0.0])
    spec["outputs"] = spec["outputs"][:1]
    before = _job_folders()
    result = await wire.ok("render.offline", {"spec": spec})
    assert result["job_folder"] is None
    assert _job_folders() == before

    monkeypatch.setenv("FAKE_BLENDER_MODE", "bad_size")
    reply, _blobs, _events = await wire.call("render.offline", {"spec": spec, "overwrite": True})
    assert (reply.type, reply.error.code, reply.error.key) == (
        "err",
        ErrorCode.INTERNAL,
        "render.output_invalid",
    )
    kept = _job_folders() - before
    assert len(kept) == 1 and (kept.pop() / "job.log").exists()
    assert outputs.png_size(out / "still.png") == (320, 180), "a failed render left the earlier output alone"


async def test_render_offline_refuses_an_existing_output_and_a_bad_spec(tmp_path, fake_blender):
    wire, path_id = await _kralupy(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    (out / "still.png").write_bytes(png(4, 4))
    spec = _spec(out, path_id, [0.0, 50.0, 0.0])
    reply, _blobs, _events = await wire.call("render.offline", {"spec": spec})
    assert (reply.error.code, reply.error.key) == (ErrorCode.BAD_PARAMS, "render.output_exists")
    bad = dict(spec, outputs=[dict(spec["outputs"][2], last=10_000)])
    reply, _blobs, _events = await wire.call("render.offline", {"spec": bad})
    assert (reply.error.code, reply.error.key) == (ErrorCode.BAD_PARAMS, "render.bad_frames")
    bad = dict(spec, outputs=[dict(spec["outputs"][1], path=str(out / "pano.jpg"))])
    reply, _blobs, _events = await wire.call("render.offline", {"spec": bad})
    assert (reply.error.code, reply.error.key) == (ErrorCode.BAD_PARAMS, "render.bad_suffix")
    bad = dict(spec, outputs=[dict(spec["outputs"][1], width=100_000)])
    reply, _blobs, _events = await wire.call("render.offline", {"spec": bad})
    assert (reply.error.code, reply.error.key) == (ErrorCode.BAD_PARAMS, "render.bad_size")
    reply, _blobs, _events = await wire.call("render.offline", {"spec": dict(spec, outputs=[])})
    assert (reply.error.code, reply.error.key) == (ErrorCode.BAD_PARAMS, "render.no_outputs")


async def test_render_offline_without_a_usable_blender_names_why(tmp_path, monkeypatch):
    wire, path_id = await _kralupy(tmp_path)
    spec = _spec(tmp_path / "out", path_id, [0.0, 50.0, 0.0])
    monkeypatch.setattr(render_commands, "find_blender", lambda explicit: MISSING_BLENDER)
    reply, _blobs, _events = await wire.call("render.offline", {"spec": spec})
    assert (reply.error.code, reply.error.key, reply.error.args) == (
        ErrorCode.NOT_FOUND,
        "render.blender_missing",
        {"places": "PATH"},
    )
    old = discovery.BlenderInfo(True, "old", "4.1.0", False, "render.blender_too_old", {"version": "4.1.0"})
    monkeypatch.setattr(render_commands, "find_blender", lambda explicit: old)
    reply, _blobs, _events = await wire.call("render.offline", {"spec": spec})
    assert (reply.error.code, reply.error.key) == (ErrorCode.BAD_PARAMS, "render.blender_too_old")


# --- render.status ------------------------------------------------------------------------------------------


async def test_render_status_reports_the_blender_and_the_ffmpeg_it_would_use(tmp_path):
    discovery.clear_cache()
    wire = Wire()
    supported = launcher(tmp_path / "new", version="5.0.0")
    ffmpeg = launcher(tmp_path / "ff", name="ffmpeg")
    status = await wire.ok("render.status", {"blender_path": str(supported), "ffmpeg_path": str(ffmpeg)})
    assert {
        key: status["blender"][key] for key in ("found", "path", "version", "supported", "reason_key")
    } == {
        "found": True,
        "path": str(supported),
        "version": "5.0.0",
        "supported": True,
        "reason_key": "",
    }
    assert {key: status["ffmpeg"][key] for key in ("found", "path", "version", "reason_key")} == {
        "found": True,
        "path": str(ffmpeg),
        "version": "6.1-fake",
        "reason_key": "",
    }
    old = launcher(tmp_path / "old", version="4.1.0")
    status = await wire.ok("render.status", {"blender_path": str(old)})
    assert (status["blender"]["supported"], status["blender"]["reason_key"]) == (
        False,
        "render.blender_too_old",
    )
    assert status["blender"]["reason_args"] == {"version": "4.1.0"}
    missing = str(tmp_path / "none" / "blender")
    status = await wire.ok("render.status", {"blender_path": missing})
    assert (status["blender"]["found"], status["blender"]["reason_key"]) == (
        False,
        "render.blender_not_found_at",
    )


# --- render.encode ------------------------------------------------------------------------------------------


def _sequence(folder: Path, count: int) -> Path:
    folder.mkdir(parents=True)
    for frame in range(count):
        (folder / outputs.frame_name(frame)).write_bytes(png(16, 16))
    return folder


async def test_render_encode_through_the_fake_blender(tmp_path, fake_blender):
    wire = Wire()
    frames = _sequence(tmp_path / "frames", 30)
    target = tmp_path / "video.mp4"
    result = await wire.ok("render.encode", {"frames_dir": str(frames), "fps": 30, "path": str(target)})
    assert (result["path"], result["frames"], result["encoder"]) == (str(target), 30, "blender")
    assert outputs.mp4_frames(target) == (True, 30)
    reply, _blobs, _events = await wire.call(
        "render.encode", {"frames_dir": str(frames), "fps": 30, "path": str(target)}
    )
    assert (reply.error.code, reply.error.key) == (ErrorCode.BAD_PARAMS, "render.output_exists")
    again = await wire.ok(
        "render.encode", {"frames_dir": str(frames), "fps": 30, "path": str(target), "overwrite": True}
    )
    assert again["frames"] == 30


async def test_render_encode_through_ffmpeg_when_blender_is_missing(tmp_path, monkeypatch):
    ffmpeg = launcher(tmp_path / "bin", name="ffmpeg")
    found = discovery.FfmpegInfo(found=True, path=str(ffmpeg), version="6.1-fake")
    monkeypatch.setattr(render_commands, "find_blender", lambda explicit: MISSING_BLENDER)
    monkeypatch.setattr(render_commands, "find_ffmpeg", lambda explicit: found)
    wire = Wire()
    frames = _sequence(tmp_path / "frames", 12)
    target = tmp_path / "video.mp4"
    result = await wire.ok("render.encode", {"frames_dir": str(frames), "fps": 25, "path": str(target)})
    assert (result["frames"], result["encoder"]) == (12, "ffmpeg")
    assert outputs.mp4_frames(target) == (True, 12)


async def test_render_encode_without_any_encoder_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(render_commands, "find_blender", lambda explicit: MISSING_BLENDER)
    monkeypatch.setattr(render_commands, "find_ffmpeg", lambda explicit: MISSING_FFMPEG)
    wire = Wire()
    frames = _sequence(tmp_path / "frames", 3)
    params = {"frames_dir": str(frames), "fps": 30, "path": str(tmp_path / "v.mp4")}
    reply, _blobs, _events = await wire.call("render.encode", params)
    assert (reply.error.code, reply.error.key) == (ErrorCode.NOT_FOUND, "render.no_encoder")
    reply, _blobs, _events = await wire.call("render.encode", dict(params, encoder="ffmpeg"))
    assert (reply.error.code, reply.error.key) == (ErrorCode.NOT_FOUND, "render.ffmpeg_missing")
    reply, _blobs, _events = await wire.call(
        "render.encode", dict(params, frames_dir=str(tmp_path / "empty"))
    )
    assert (reply.error.code, reply.error.key) == (ErrorCode.BAD_PARAMS, "render.no_frames")
    assert not (tmp_path / "v.mp4").exists()


# --- job.cancel on the wire ---------------------------------------------------------------------------------


@pytest.fixture
async def server_url():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


def _pids(path: Path) -> list[int]:
    return [int(pid) for pid in path.read_text(encoding="ascii").split()] if path.exists() else []


async def test_job_cancel_ends_blender_and_its_child_within_2_s(
    server_url, fake_blender, monkeypatch, tmp_path
):
    monkeypatch.setenv("FAKE_BLENDER_MODE", "spawn_child")
    pids_file = tmp_path / "pids.txt"
    monkeypatch.setenv("FAKE_BLENDER_PIDS", str(pids_file))
    spec = {
        "outputs": [
            {
                "kind": "still",
                "camera": {"position": [0.0, 50.0, 0.0], "rotation": [0.0, 0.0, 0.0, 1.0]},
                "width": 64,
                "height": 36,
                "path": str(tmp_path / "out" / "still.png"),
            }
        ],
        "extent": {"box": [-733100.0, -1024900.0, -732400.0, -1024200.0]},  # the project has no design yet
    }
    try:
        async with connect(server_url) as ws:
            await _ok(ws, "hello", "session.hello", HELLO)
            await _ok(ws, "new", "project.new", {"crs": "EPSG:5514"})
            await _ok(ws, "import", "import.coypu", {"path": str(KRALUPY_COYPU), "profile_idealised": False})
            before = _job_folders()
            await _send(ws, "render", "render.offline", {"spec": spec, "job_id": "render-1"})
            progress: list[dict[str, Any]] = []
            async with asyncio.timeout(60):
                while len(progress) < 3 or len(_pids(pids_file)) < 2:
                    envelope, _tail = decode_frame(await ws.recv_unfiltered())
                    assert envelope.id != "render", envelope.error
                    if envelope.type == "evt" and envelope.method == "job.progress":
                        progress.append(envelope.result)
            rendering = [item["done"] for item in progress if item["phase"] == "rendering"]
            assert rendering == sorted(rendering) and {item["job_id"] for item in progress} == {"render-1"}
            pids = _pids(pids_file)
            assert all(pid_alive(pid) for pid in pids)
            started = time.perf_counter()
            await _send(ws, "cancel", "job.cancel", {"job_id": "render-1"})
            cancel = await _reply(ws, "cancel")
            run = await _reply(ws, "render")
            while any(pid_alive(pid) for pid in pids) and time.perf_counter() - started < 10.0:
                await asyncio.sleep(0.01)
            ended_s = time.perf_counter() - started
    finally:
        end_recorded(pids_file)
    print(f"\ncancel: Blender and its child ended {ended_s * 1000:.0f} ms after job.cancel")
    assert cancel.result == {"cancelled": True}
    assert (run.type, run.error.code) == ("err", ErrorCode.CANCELLED)
    assert not any(pid_alive(pid) for pid in pids)
    assert ended_s < 2.0
    assert _job_folders() == before, "a cancelled render leaves no job folder"
    assert not (tmp_path / "out" / "still.png").exists()
