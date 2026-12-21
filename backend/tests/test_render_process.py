"""T-236 criteria 3, 4 and 8 (contracts 3, 4 and 5): the bridge's child process, run on the fake Blender.

Each `FAKE_BLENDER_MODE` gives its result or its key, with progress that rises; a cancel ends the fake and its
child within 2 s (their process ids are checked); a run that prints nothing for the silence timeout is
stopped; every output is checked; and the bridge's own work for a 300-frame path stays within 300 ms. Also
the MP4 reader of contract 5 and the encode's frame scan and FFmpeg command line.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

import numpy as np
import pytest

from coypu_io_render import encode, job, outputs, process
from coypu_kernel.cancel import Cancelled, CancelToken, DeadlineExceeded
from coypu_kernel.messages import MessageError
from coypu_protocol.discovery import pid_alive
from fakes import PREFIX, end_recorded, launcher
from fakes.fake_blender import mp4, png
from timing_budget import assert_within_budget, measuring, timing_scale

CANCEL_LIMIT_S = 2.0


class Progress:
    """Collects the progress calls and checks that each phase's `done` never falls."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, int, int | None]] = []

    def __call__(self, phase: str, done: int, total: int | None) -> None:
        self.calls.append((phase, done, total))

    def assert_monotonic(self) -> None:
        assert self.calls, "no progress"
        last: dict[str, int] = {}
        for phase, done, total in self.calls:
            assert done >= last.get(phase, 0), (phase, done, last)
            assert total is None or 0 <= done <= total, (phase, done, total)
            last[phase] = done


def _poses(folder: Path, count: int, name: str = "poses.bin") -> str:
    position = np.zeros((count, 3), dtype="<f8")
    position[:, 2] = -np.arange(count, dtype="<f8")
    rotation = np.tile(np.array([0.0, 0.0, 0.0, 1.0], dtype="<f4"), (count, 1))
    fov = np.full(count, 50.0, dtype="<f4")
    job.write_poses(folder / name, 30, position, rotation, fov)
    return name


def _job(folder: Path, frames: int = 4, size: tuple[int, int] = (64, 36)) -> tuple[job.RenderJob, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    poses = _poses(folder, frames)
    camera = job.CameraSpec(position=(0.0, 2.0, 0.0), rotation=(0.0, 0.0, 0.0, 1.0), fov_deg=50.0)
    render_job = job.RenderJob(
        scene="scene.glb",
        outputs=(
            job.StillOutput(camera=camera, width=size[0], height=size[1], path="out/0_still.png"),
            job.PanoramaOutput(position=(0.0, 2.0, 0.0), heading_deg=0.0, width=128, path="out/1_pano.png"),
            job.FramesOutput(
                poses=poses,
                first=0,
                last=frames - 1,
                fps=30,
                width=size[0],
                height=size[1],
                folder="out/2_frames",
            ),
        ),
    )
    return render_job, job.write_job(folder, render_job)


def _frames_job(folder: Path, frames: int, size: tuple[int, int] = (16, 16)) -> tuple[job.RenderJob, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    poses = _poses(folder, frames)
    render_job = job.RenderJob(
        outputs=(
            job.FramesOutput(
                poses=poses,
                first=0,
                last=frames - 1,
                fps=30,
                width=size[0],
                height=size[1],
                folder="out/frames",
            ),
        ),
    )
    return render_job, job.write_job(folder, render_job)


def _run(job_path: Path, progress=None, token=None, silence_s: float = 30.0) -> process.BridgeResult:
    return process.run_bridge(PREFIX, job_path, progress, token, silence_s)


# --- criterion 3: each mode ---------------------------------------------------------------------------------


def test_ok_writes_every_output_of_the_right_size(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_BLENDER_MODE", "ok")
    render_job, job_path = _job(tmp_path / "job")
    progress = Progress()
    result = _run(job_path, progress)
    checked = outputs.check_outputs(render_job, job_path.parent, result)
    assert [(item.kind, item.width, item.height, item.frames) for item in checked] == [
        ("still", 64, 36, None),
        ("panorama", 128, 64, None),
        ("frames", 64, 36, 4),
    ]
    assert outputs.png_size(job_path.parent / "out" / "1_pano.png") == (128, 64)
    progress.assert_monotonic()
    assert {phase for phase, _done, _total in progress.calls} == {"loading", "rendering", "writing"}
    assert ("rendering", 6, 6) in progress.calls
    assert result.blender == "4.2.0"
    assert result.log_path == job_path.parent / process.LOG_FILE


def test_the_job_log_holds_no_home_folder_and_no_user_name(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_BLENDER_MODE", "ok")
    _render_job, job_path = _job(tmp_path / "job")
    result = _run(job_path)
    log = result.log_path.read_text(encoding="utf-8")
    assert "Read prefs: ~" in log
    assert str(Path.home()) not in log
    assert str(Path.home()).replace("\\", "/") not in log
    assert "COYPU_PROGRESS" not in log and "COYPU_RESULT" not in log
    assert process.Scrubber()(str(Path.home() / "x")) == str(Path("~") / "x")


def test_crash_is_script_failed_with_the_tail_of_stderr_in_the_log(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_BLENDER_MODE", "crash")
    _render_job, job_path = _job(tmp_path / "job")
    with pytest.raises(MessageError) as failed:
        _run(job_path)
    assert failed.value.key == "render.script_failed"
    log = (job_path.parent / process.LOG_FILE).read_text(encoding="utf-8").splitlines()
    marker = log.index(f"--- the last {process.STDERR_TAIL} lines of stderr ---")
    assert log[marker + 1 :] == [f"Traceback line {line}" for line in range(5, 45)]


def test_another_exit_code_is_blender_failed_with_its_code(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_BLENDER_MODE", "exit3")
    _render_job, job_path = _job(tmp_path / "job")
    with pytest.raises(MessageError) as failed:
        _run(job_path)
    assert (failed.value.key, failed.value.message_args) == ("render.blender_failed", {"code": 3})


def test_a_run_without_a_result_line_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_BLENDER_MODE", "no_result")
    _render_job, job_path = _job(tmp_path / "job")
    with pytest.raises(MessageError) as failed:
        _run(job_path)
    assert failed.value.key == "render.no_result"


def test_silent_is_stopped_after_the_silence_timeout(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_BLENDER_MODE", "silent")
    pids = tmp_path / "pids.txt"
    monkeypatch.setenv("FAKE_BLENDER_PIDS", str(pids))
    _render_job, job_path = _job(tmp_path / "job")
    started = time.monotonic()
    try:
        with pytest.raises(MessageError) as failed:
            _run(job_path, silence_s=1.0)
        elapsed = time.monotonic() - started
    finally:
        end_recorded(pids)
    assert (failed.value.key, failed.value.message_args) == ("render.silent", {"seconds": 1.0})
    assert 1.0 <= elapsed < 10.0
    assert not any(pid_alive(int(pid)) for pid in pids.read_text(encoding="ascii").split())


def test_bad_size_is_refused_by_the_output_check(tmp_path, monkeypatch):
    """Kills the mutant "an output whose size is not checked"."""
    monkeypatch.setenv("FAKE_BLENDER_MODE", "bad_size")
    render_job, job_path = _job(tmp_path / "job")
    result = _run(job_path)
    with pytest.raises(MessageError) as failed:
        outputs.check_outputs(render_job, job_path.parent, result)
    assert failed.value.key == "render.output_invalid"
    assert failed.value.message_args["path"].endswith("0_still.png")


def test_slow_output_on_stdout_keeps_the_run_alive_past_the_silence_timeout(tmp_path, monkeypatch):
    """100 frames of 50 ms, every line on stdout, under a 1 s silence timeout. Kills the mutant "the silence
    timer reset by stderr only"."""
    monkeypatch.setenv("FAKE_BLENDER_MODE", "slow")
    render_job, job_path = _frames_job(tmp_path / "job", 100)
    progress = Progress()
    started = time.monotonic()
    result = _run(job_path, progress, silence_s=1.0)
    assert time.monotonic() - started > 2.0
    checked = outputs.check_outputs(render_job, job_path.parent, result)
    assert checked[0].frames == 100
    progress.assert_monotonic()
    assert [done for phase, done, _total in progress.calls if phase == "rendering"][-1] == 100


def test_a_program_that_cannot_start_is_refused(tmp_path):
    _render_job, job_path = _job(tmp_path / "job")
    with pytest.raises(MessageError) as failed:
        process.run_bridge([str(tmp_path / "no_such_program")], job_path, None, None, 5.0)
    assert failed.value.key == "render.cannot_start"


# --- criterion 4: a cancel ends the whole tree --------------------------------------------------------------


def _wait_for_pids(path: Path, count: int, limit_s: float = 20.0) -> list[int]:
    deadline = time.monotonic() + limit_s
    while time.monotonic() < deadline:
        if path.exists():
            pids = [int(pid) for pid in path.read_text(encoding="ascii").split()]
            if len(pids) >= count:
                return pids
        time.sleep(0.02)
    raise AssertionError(f"the fake did not record {count} process ids")


@pytest.mark.parametrize(("mode", "count"), [("spawn_child", 2), ("slow", 1)])
def test_a_cancel_ends_the_fake_and_its_child_within_2_s(tmp_path, monkeypatch, mode, count):
    """In `spawn_child` mode the child ignores termination. Kills the mutant "cancel killing only the
    parent"."""
    monkeypatch.setenv("FAKE_BLENDER_MODE", mode)
    pids_file = tmp_path / "pids.txt"
    monkeypatch.setenv("FAKE_BLENDER_PIDS", str(pids_file))
    _render_job, job_path = _frames_job(tmp_path / "job", 100)
    token = CancelToken()
    raised: list[BaseException] = []

    def work() -> None:
        try:
            _run(job_path, Progress(), token)
        except BaseException as exc:  # noqa: BLE001 - the test inspects what the run raised
            raised.append(exc)

    runner = threading.Thread(target=work, daemon=True)
    runner.start()
    try:
        pids = _wait_for_pids(pids_file, count)
        assert all(pid_alive(pid) for pid in pids)
        started = time.monotonic()
        token.cancel()
        while any(pid_alive(pid) for pid in pids) and time.monotonic() - started < 10.0:
            time.sleep(0.02)
        ended_in = time.monotonic() - started
        runner.join(10.0)
    finally:
        token.cancel()
        end_recorded(pids_file)
    print(f"{mode}: the tree ended {ended_in * 1000:.0f} ms after the cancel")
    assert not any(pid_alive(pid) for pid in pids), f"still alive {ended_in:.2f} s after the cancel"
    assert ended_in < CANCEL_LIMIT_S
    assert len(raised) == 1 and isinstance(raised[0], Cancelled)


# --- T-254 contract 1: a frame's own silence limit (F268) ---------------------------------------------------

LIMIT_S = 1.0 * timing_scale()
"""The test's stand-in for `DEFAULT_SILENCE_S`, scaled so that the tests take seconds."""


def _still_job(folder: Path) -> tuple[job.RenderJob, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    camera = job.CameraSpec(position=(0.0, 2.0, 0.0), rotation=(0.0, 0.0, 0.0, 1.0), fov_deg=50.0)
    render_job = job.RenderJob(
        scene="scene.glb",
        outputs=(job.StillOutput(camera=camera, width=32, height=18, path="out/still.png"),),
    )
    return render_job, job.write_job(folder, render_job)


def test_a_frame_silent_for_three_times_the_limit_completes(tmp_path, monkeypatch):
    """Criterion 1: Cycles prints nothing while it samples a frame; the frame's limit is the job's remaining
    deadline, so a frame silent for 3 x the limit renders."""
    monkeypatch.setenv("FAKE_BLENDER_MODE", "silent_frame")
    monkeypatch.setenv("FAKE_BLENDER_SILENCE_S", f"{3.0 * LIMIT_S:.3f}")
    render_job, job_path = _still_job(tmp_path / "job")
    progress = Progress()
    started = time.monotonic()
    result = _run(job_path, progress, CancelToken(deadline_s=60.0 * timing_scale()), silence_s=LIMIT_S)
    assert time.monotonic() - started >= 3.0 * LIMIT_S
    assert [item.kind for item in outputs.check_outputs(render_job, job_path.parent, result)] == ["still"]
    assert ("rendering", 1, 1) in progress.calls


def test_a_run_silent_outside_a_frame_is_stopped_with_the_limit_outside_frames(tmp_path, monkeypatch):
    """Criterion 1 and the mutant "the frame's limit applied outside frames too": after the still's last
    `rendering` line (its `done` equals its `total`) no frame renders, so the run is stopped after the limit
    outside frames, and `render.silent` names that limit."""
    monkeypatch.setenv("FAKE_BLENDER_MODE", "silent_after_frame")
    monkeypatch.setenv("FAKE_BLENDER_SILENCE_S", f"{3.0 * LIMIT_S:.3f}")
    pids = tmp_path / "pids.txt"
    monkeypatch.setenv("FAKE_BLENDER_PIDS", str(pids))
    _render_job, job_path = _still_job(tmp_path / "job")
    started = time.monotonic()
    try:
        with pytest.raises(MessageError) as failed:
            _run(job_path, Progress(), CancelToken(deadline_s=60.0 * timing_scale()), silence_s=LIMIT_S)
        elapsed = time.monotonic() - started
    finally:
        end_recorded(pids)
    assert (failed.value.key, failed.value.message_args) == ("render.silent", {"seconds": round(LIMIT_S, 3)})
    assert LIMIT_S <= elapsed < 3.0 * LIMIT_S


def test_a_frame_past_its_own_limit_is_stopped_naming_the_frames_limit(tmp_path, monkeypatch):
    """A frame's limit is the job's remaining deadline, at most the frame cap: past the cap the run is
    stopped, and `render.silent` names the cap, not the limit outside frames."""
    monkeypatch.setenv("FAKE_BLENDER_MODE", "silent_frame")
    pids = tmp_path / "pids.txt"
    monkeypatch.setenv("FAKE_BLENDER_PIDS", str(pids))
    _render_job, job_path = _still_job(tmp_path / "job")
    cap = 2.0 * LIMIT_S
    try:
        with pytest.raises(MessageError) as failed:
            process.run_bridge(
                PREFIX, job_path, Progress(), CancelToken(deadline_s=60.0 * timing_scale()), LIMIT_S, cap
            )
    finally:
        end_recorded(pids)
    assert (failed.value.key, failed.value.message_args) == ("render.silent", {"seconds": round(cap, 3)})
    assert process.run_bridge.__defaults__ == (job.FRAME_SILENCE_MAX_S,)
    assert job.FRAME_SILENCE_MAX_S == 3600.0


def test_the_jobs_deadline_ends_a_silent_frame_as_before(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_BLENDER_MODE", "silent_frame")
    pids = tmp_path / "pids.txt"
    monkeypatch.setenv("FAKE_BLENDER_PIDS", str(pids))
    _render_job, job_path = _still_job(tmp_path / "job")
    try:
        with pytest.raises(DeadlineExceeded):
            _run(job_path, Progress(), CancelToken(deadline_s=3.0 * LIMIT_S), silence_s=LIMIT_S)
    finally:
        end_recorded(pids)
    assert not any(pid_alive(int(pid)) for pid in pids.read_text(encoding="ascii").split())


def test_a_cancel_during_a_silent_frame_ends_the_run_within_2_s(tmp_path, monkeypatch):
    """Criterion 1: the fake is held inside a frame that stays silent for a minute when the cancel comes."""
    monkeypatch.setenv("FAKE_BLENDER_MODE", "silent_frame")
    pids_file = tmp_path / "pids.txt"
    monkeypatch.setenv("FAKE_BLENDER_PIDS", str(pids_file))
    _render_job, job_path = _still_job(tmp_path / "job")
    token = CancelToken()
    progress = Progress()
    raised: list[BaseException] = []

    def work() -> None:
        try:
            _run(job_path, progress, token, silence_s=LIMIT_S)
        except BaseException as exc:  # noqa: BLE001 - the test inspects what the run raised
            raised.append(exc)

    runner = threading.Thread(target=work, daemon=True)
    runner.start()
    try:
        (pid,) = _wait_for_pids(pids_file, 1)
        deadline = time.monotonic() + 20.0
        while ("rendering", 0, 1) not in progress.calls and time.monotonic() < deadline:
            time.sleep(0.02)
        assert ("rendering", 0, 1) in progress.calls
        time.sleep(2.0 * LIMIT_S)  # past the limit outside frames: the frame's own limit holds it
        assert pid_alive(pid) and not raised
        started = time.monotonic()
        token.cancel()
        while pid_alive(pid) and time.monotonic() - started < 10.0:
            time.sleep(0.02)
        ended_in = time.monotonic() - started
        runner.join(10.0)
    finally:
        token.cancel()
        end_recorded(pids_file)
    assert not pid_alive(pid), f"still alive {ended_in:.2f} s after the cancel"
    assert ended_in < CANCEL_LIMIT_S
    assert len(raised) == 1 and isinstance(raised[0], Cancelled)


# --- criterion 8: the bridge's own overhead -----------------------------------------------------------------


def test_the_bridges_overhead_for_a_300_frame_path_is_within_300_ms(tmp_path, monkeypatch):
    """The job file, the poses file, starting the program, parsing its progress and checking its 300 outputs:
    the whole run less the fake's own work, which stands for Blender's own start, rendering and writing (the
    fake measures it, from its first statement to its result line). The scene export is not part of it."""
    monkeypatch.setenv("FAKE_BLENDER_MODE", "ok")
    work_file = tmp_path / "work.txt"
    monkeypatch.setenv("FAKE_BLENDER_WORK", str(work_file))
    samples: list[float] = []
    with measuring():
        for run in range(9):
            folder = tmp_path / f"job{run}"
            started = time.perf_counter()
            render_job, job_path = _frames_job(folder, 300)
            result = _run(job_path, Progress())
            checked = outputs.check_outputs(render_job, folder, result)
            total_s = time.perf_counter() - started
            samples.append((total_s - float(work_file.read_bytes())) * 1000.0)
            assert checked[0].frames == 300
    assert_within_budget(samples, 300.0, "bridge overhead of a 300-frame path", inclusive=True)


# --- contract 5: the outputs --------------------------------------------------------------------------------


def test_the_mp4_reader_counts_the_video_samples(tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(mp4(30))
    assert outputs.mp4_frames(video) == (True, 30)
    outputs.check_mp4(video, 30, 30)
    with pytest.raises(MessageError) as wrong:
        outputs.check_mp4(video, 31, None)
    assert wrong.value.key == "render.output_invalid"
    not_video = tmp_path / "n.mp4"
    not_video.write_bytes(png(4, 4))
    assert outputs.mp4_frames(not_video)[0] is False
    with pytest.raises(MessageError):
        outputs.check_mp4(not_video, 1, None)


def test_the_png_reader_reads_the_size(tmp_path):
    image = tmp_path / "a.png"
    image.write_bytes(png(17, 9))
    assert outputs.png_size(image) == (17, 9)
    outputs.check_png(image, 17, 9)
    with pytest.raises(MessageError):
        outputs.check_png(image, 18, 9)
    with pytest.raises(MessageError):
        outputs.check_png(tmp_path / "missing.png", 1, 1)


def test_an_output_the_script_did_not_report_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_BLENDER_MODE", "ok")
    render_job, job_path = _job(tmp_path / "job")
    result = _run(job_path)
    partial = process.BridgeResult(result.outputs[:1], result.blender, result.elapsed_s, result.log_path)
    with pytest.raises(MessageError) as failed:
        outputs.check_outputs(render_job, job_path.parent, partial)
    assert failed.value.key == "render.output_invalid"


# --- the encode ---------------------------------------------------------------------------------------------


def _sequence(folder: Path, frames: range) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for frame in frames:
        (folder / outputs.frame_name(frame)).write_bytes(png(16, 16))
    return folder


def test_the_frame_scan_needs_an_unbroken_sequence(tmp_path):
    assert encode.frame_indices(_sequence(tmp_path / "a", range(5, 35))) == list(range(5, 35))
    with pytest.raises(MessageError) as empty:
        encode.frame_indices(_sequence(tmp_path / "b", range(0)))
    assert empty.value.key == "render.no_frames"
    gap = _sequence(tmp_path / "c", range(10))
    (gap / outputs.frame_name(4)).unlink()
    with pytest.raises(MessageError) as broken:
        encode.frame_indices(gap)
    assert (broken.value.key, broken.value.message_args["frame"]) == ("render.frames_gap", 4)


def test_the_ffmpeg_command_line(tmp_path):
    argv = encode.ffmpeg_argv("ffmpeg", tmp_path, 12, 25, tmp_path / "v.mp4")
    assert argv[:7] == ["ffmpeg", "-nostdin", "-y", "-framerate", "25", "-start_number", "12"]
    assert argv[argv.index("-i") + 1] == str(tmp_path / job.FRAME_PATTERN)
    assert argv[argv.index("-c:v") + 1] == "libx264" and argv[argv.index("-pix_fmt") + 1] == "yuv420p"
    assert argv[-1] == str(tmp_path / "v.mp4")


def test_the_encode_through_the_fake_blender_and_the_fake_ffmpeg(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_BLENDER_MODE", "ok")
    frames = _sequence(tmp_path / "frames", range(30))
    folder = tmp_path / "job"
    folder.mkdir()
    encode_job = encode.blender_job(frames, 30, "video.mp4", 30.0)
    progress = Progress()
    result = process.run_bridge(PREFIX, job.write_job(folder, encode_job), progress, None, 30.0)
    checked = outputs.check_outputs(encode_job, folder, result, encode_frames={0: 30})
    assert [(item.kind, item.frames) for item in checked] == [("video", 30)]
    progress.assert_monotonic()

    ffmpeg = launcher(tmp_path / "bin", name="ffmpeg")
    target = tmp_path / "ff.mp4"
    progress = Progress()
    argv = encode.ffmpeg_argv(str(ffmpeg), frames, 0, 30, target)
    encode.run_ffmpeg(argv, 30, progress, None, 30.0, tmp_path / "ffmpeg.log")
    outputs.check_mp4(target, 30, None)
    progress.assert_monotonic()
    assert progress.calls[0] == ("encoding", 0, 30) and progress.calls[-1] == ("encoding", 30, 30)


def test_an_encode_whose_video_has_the_wrong_frame_count_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_BLENDER_MODE", "ok")
    monkeypatch.setenv("FAKE_BLENDER_MP4_FRAMES", "29")
    frames = _sequence(tmp_path / "frames", range(30))
    folder = tmp_path / "job"
    folder.mkdir()
    encode_job = encode.blender_job(frames, 30, "video.mp4", 30.0)
    result = process.run_bridge(PREFIX, job.write_job(folder, encode_job), None, None, 30.0)
    with pytest.raises(MessageError) as failed:
        outputs.check_outputs(encode_job, folder, result, encode_frames={0: 30})
    assert failed.value.key == "render.output_invalid"
