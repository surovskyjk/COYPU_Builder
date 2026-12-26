"""T-151, Part B (F75): the job runner that parses large JSON files in a child process.

The child is a `spawn` process: each test that starts one takes about a second or more, so the process tests
are few. A fixture asserts after every test in the suite that no child process outlived it (conftest.py).
"""

from __future__ import annotations

import ast
import asyncio
import dataclasses
import json
import math
import multiprocessing
import os
import pickle
import signal
import struct
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest

from coypu_io_gis import job_probes, jobs
from coypu_io_gis.sources import registry
from coypu_io_gis.sources.registry import ReaderFailure
from coypu_io_gis.vector import register_vector_readers
from coypu_io_gis.vector.features import RawFeature
from coypu_io_gis.vector.geojson import GeoJsonReader, parse_file
from coypu_io_gis.vector.packed import (
    ARRAY_FIELDS,
    PackedRaws,
    ParsedFile,
    check_packed,
    pack_raws,
    raws_once,
    unpack_raws,
)
from coypu_io_mesh import repair
from coypu_model.context import GeometryType

GEOJSON_PARSE = "coypu_io_gis.vector.geojson:parse_file"
CHILD_CLOCK = "coypu_io_gis.job_probes:child_clock"
PEAK_BYTES = "coypu_io_gis.models.ifc_reader:peak_bytes"
HOLD_GIL = "coypu_io_gis.job_probes:hold_gil"
RAW_REPLY = "coypu_io_gis.job_probes:raw_reply"
RETURN_LIST = "coypu_io_gis.job_probes:return_list"
MALFORMED = "returned a malformed result"
GIL_COUNT = (
    12_000_000  # run in a thread, one msgspec decode of this many numbers stalls the loop for about 0.9 s
)


@pytest.fixture(autouse=True)
def vector_readers(monkeypatch):
    monkeypatch.setattr(registry, "_READERS", {})
    register_vector_readers()


def _job_children() -> list:
    """The live children that are not the repair worker, which is one long-lived child by design (T-163)."""
    worker = repair.worker_pid()
    return [child for child in multiprocessing.active_children() if child.pid != worker]


def _collection(count: int, vertices: int = 4) -> dict:
    features = []
    for index in range(count):
        centre_lon = 14.40 + (index % 90) * 1e-3
        centre_lat = 50.05 + (index // 90) * 1e-3
        ring = [
            [
                centre_lon + 2e-4 * math.cos(2 * math.pi * k / vertices),
                centre_lat + 2e-4 * math.sin(2 * math.pi * k / vertices),
            ]
            for k in range(vertices)
        ]
        ring.append(ring[0])
        features.append(
            {
                "type": "Feature",
                "id": f"f{index}",
                "geometry": {"type": "Polygon", "coordinates": [ring]},
                "properties": {"height": 9.0 + index % 3, "name": f"n{index}"},
            }
        )
    return {"type": "FeatureCollection", "features": features}


def _write(path: Path, document: dict) -> Path:
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def _alive(pid: int) -> bool:
    """Whether a process is running, without touching it. `os.kill(pid, 0)` terminates a process on
    Windows, so there the state is read from a handle that only waits on the process."""
    if sys.platform == "win32":
        import ctypes

        synchronize = 0x00100000
        wait_timeout = 0x102
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(synchronize, False, pid)
        if not handle:
            return False
        try:
            return kernel32.WaitForSingleObject(handle, 0) == wait_timeout
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_the_pinned_job_constants():
    assert jobs.PROCESS_PARSE_BYTES == 8 * 2**20
    assert jobs.PARSE_DEADLINE_S == 120
    assert jobs.MAX_RESULT_BYTES == 1 << 30
    assert jobs.MAX_HEADER_BYTES == 16 * 2**20


def test_run_job_returns_the_result_of_a_function_in_a_child_process():
    started = time.time()
    child_time = jobs.run_job(CHILD_CLOCK, (), 60.0)
    assert isinstance(child_time, float)
    assert child_time >= started - 1.0


def test_a_spawned_childs_peak_memory_is_its_own_and_not_its_parents():
    """The child of `run_job` reports its own peak, not the one its parent had when it started it: Linux keeps
    `ru_maxrss` across fork and exec, which made CI's IFC import budget read the pytest process's peak."""
    from coypu_io_gis.models.ifc_reader import peak_bytes

    ballast = bytearray(400 * 2**20)
    for offset in range(0, len(ballast), 4096):
        ballast[offset] = 1
    parent = peak_bytes()
    child = jobs.run_job(PEAK_BYTES, (), 60.0, label="the peak probe")
    assert parent is not None and parent >= 400 * 2**20
    assert isinstance(child, int) and child < parent - 200 * 2**20
    assert ballast[0] == 1


def test_a_child_that_runs_past_its_deadline_is_terminated_and_refused_naming_the_limit(tmp_path):
    path = _write(tmp_path / "slow.geojson", _collection(40))
    with pytest.raises(ValueError, match=r"'slow.geojson' took longer than 0\.001 s to read"):
        jobs.run_job(GEOJSON_PARSE, (path,), 0.001)


def test_no_child_survives_a_deadline_refusal_and_it_is_terminated_not_left_to_its_grace(tmp_path):
    path = _write(tmp_path / "slow.geojson", _collection(40))
    started = time.perf_counter()
    with pytest.raises(ValueError):
        jobs.run_job(GEOJSON_PARSE, (path,), 0.001)
    # a terminated child is joined at once; one left to its 5 s grace period would hold the call past it
    assert time.perf_counter() - started < 4.5
    assert _job_children() == []


def test_an_exception_in_the_child_becomes_a_clean_refusal(tmp_path):
    path = tmp_path / "not-json.geojson"
    path.write_text("{ this is not json", encoding="utf-8")
    with pytest.raises(ValueError, match="is not valid JSON"):
        jobs.run_job(GEOJSON_PARSE, (path,), 60.0)


def test_an_unexpected_failure_in_the_child_is_a_reader_failure():
    with pytest.raises(ReaderFailure, match="failed: TypeError"):
        jobs.run_job(CHILD_CLOCK, (1,), 60.0)


def test_a_child_that_ends_without_a_result_is_a_reader_failure():
    with pytest.raises(ReaderFailure, match="ended without a result"):
        jobs.run_job("coypu_io_gis.job_probes:exit_without_result", (), 60.0)


class _PeekMeetsClosedPipe:
    """A receiver whose poll raises `BrokenPipeError` once the child has ended, as Windows' `PeekNamedPipe`
    does when it meets the pipe just as the child closes it (a CI run on Windows, 2026-12-20)."""

    def __init__(self, inner) -> None:
        self._inner = inner

    def poll(self, timeout: float) -> bool:
        try:
            self._inner.poll(60.0)
        except BrokenPipeError:
            pass
        raise BrokenPipeError(109, "The pipe has been ended")

    def __getattr__(self, name: str):
        return getattr(self._inner, name)


def test_a_poll_that_meets_the_ended_childs_closed_pipe_is_a_child_without_a_result(monkeypatch):
    await_reply = jobs._await_reply
    monkeypatch.setattr(
        jobs, "_await_reply", lambda receiver, token: await_reply(_PeekMeetsClosedPipe(receiver), token)
    )
    with pytest.raises(ReaderFailure, match="ended without a result"):
        jobs.run_job("coypu_io_gis.job_probes:exit_without_result", (), 60.0)
    assert _job_children() == []


def test_a_result_over_the_cap_is_a_clean_refusal(monkeypatch):
    monkeypatch.setattr(jobs, "MAX_RESULT_BYTES", 1000)
    with pytest.raises(ReaderFailure, match="returned a result over 1000 bytes"):
        jobs.run_job("coypu_io_gis.job_probes:large_result", (5000,), 60.0)
    assert _job_children() == []


def test_a_target_outside_the_package_is_refused_before_any_process_starts(monkeypatch):
    def no_process(*_args, **_kwargs):
        raise AssertionError("a process was started")

    monkeypatch.setattr(jobs.multiprocessing, "get_context", no_process)
    with pytest.raises(ValueError, match="outside the job packages"):
        jobs.run_job("os:getcwd", (), 60.0)
    with pytest.raises(ValueError, match="not a 'module:function' target"):
        jobs.run_job("coypu_io_gis.jobs", (), 60.0)


def test_a_target_outside_the_job_packages_is_refused_before_any_process_starts(monkeypatch):
    def no_process(*_args, **_kwargs):
        raise AssertionError("a process was started")

    monkeypatch.setattr(jobs.multiprocessing, "get_context", no_process)
    targets = (
        "coypu_evil:f",
        "coypu_engines:f",
        "coypu_builder:f",
        "coypu_:f",
        "coypu_io_gis_evil:f",
        ".coypu_x:f",
        "coypu_io_gis.:f",
    )
    for target in targets:
        with pytest.raises(ValueError, match="outside the job packages"):
            jobs.run_job(target, (), 60.0)


def test_every_target_constant_resolves_inside_the_job_packages():
    for name in ("citygml", "cityjson", "geojson", "inspire_bu"):
        module = jobs.import_module(f"coypu_io_gis.vector.{name}")
        targets = [value for attribute, value in vars(module).items() if attribute.endswith("_TARGET")]
        assert targets, name
        for target in targets:
            assert target.partition(":")[0].split(".")[0] in jobs.JOB_PACKAGES, target
            assert callable(jobs._resolve(target)), target


def test_a_small_file_never_starts_a_process(tmp_path, monkeypatch):
    path = _write(tmp_path / "small.geojson", _collection(3))

    def no_process(*_args, **_kwargs):
        raise AssertionError("a small file was sent to a process")

    monkeypatch.setattr(jobs, "run_job", no_process)
    parsed = jobs.run_parse(GEOJSON_PARSE, path)
    assert parsed.counts == {"polygon": 3}


def test_a_file_over_the_threshold_goes_through_a_process(tmp_path, monkeypatch):
    path = _write(tmp_path / "over.geojson", _collection(3))
    seen: list[tuple] = []
    real = jobs.run_job

    def spy(target, args, deadline_s, label=None):
        seen.append((target, deadline_s))
        return real(target, args, deadline_s, label)

    monkeypatch.setattr(jobs, "PROCESS_PARSE_BYTES", 1)
    monkeypatch.setattr(jobs, "run_job", spy)
    parsed = jobs.run_parse(GEOJSON_PARSE, path)
    assert seen == [(GEOJSON_PARSE, jobs.PARSE_DEADLINE_S)]
    assert parsed.counts == {"polygon": 3}


def test_a_file_over_the_byte_cap_is_refused_before_any_process_starts(tmp_path, monkeypatch):
    path = _write(tmp_path / "big.geojson", _collection(3))

    def no_process(*_args, **_kwargs):
        raise AssertionError("an oversized file was sent to a process")

    monkeypatch.setattr(jobs, "run_job", no_process)
    monkeypatch.setattr(jobs, "PROCESS_PARSE_BYTES", 1)
    with pytest.raises(ValueError, match=r"'big\.geojson' is \d+ bytes, more than the limit of 10 bytes"):
        jobs.run_parse(GEOJSON_PARSE, path, limit_bytes=10)


def test_the_process_and_thread_parses_of_one_file_are_identical_feature_for_feature(tmp_path, monkeypatch):
    path = _write(tmp_path / "same.geojson", _collection(60, vertices=12))
    thread = parse_file(path)
    monkeypatch.setattr(jobs, "PROCESS_PARSE_BYTES", 1)
    process = jobs.run_parse(GEOJSON_PARSE, path)
    assert process.declared_crs == thread.declared_crs
    assert process.counts == thread.counts
    assert process.messages == thread.messages
    for name in ("geometry", "feature_pieces", "feature_polygons", "polygon_start", "polygon_rings"):
        assert np.array_equal(getattr(process.packed, name), getattr(thread.packed, name)), name
    assert np.array_equal(process.packed.coords, thread.packed.coords)
    assert process.packed.records == thread.packed.records
    left = unpack_raws(process.packed)
    right = unpack_raws(thread.packed)
    assert [r.key for r in left] == [r.key for r in right]
    for a, b in zip(left, right, strict=True):
        assert a.attributes == b.attributes
        assert all(np.array_equal(x, y) for x, y in zip(a.lines, b.lines, strict=True))
        assert len(a.polygons) == len(b.polygons)


def test_a_reader_reads_the_same_features_from_a_process_parse(tmp_path, monkeypatch):
    path = _write(tmp_path / "reader.geojson", _collection(5))
    monkeypatch.setattr(jobs, "PROCESS_PARSE_BYTES", 1)
    raws = raws_once("geojson", path, GEOJSON_PARSE)
    assert [raw.key for raw in raws] == [f"f{i}" for i in range(5)]
    report = GeoJsonReader().inspect(path)
    assert report.counts == {"polygon": 5}


def test_a_call_that_holds_the_gil_does_not_stall_the_event_loop(monkeypatch):
    """The GIL test of F75 (T-151 B, S9): a `msgspec` decode of GIL_COUNT numbers holds the GIL for 0.9 s.
    In a thread of this process it stalls the event loop for that long, so the largest gap is about 0.9 s.
    In the job child, the loop keeps its schedule: the largest gap stays under 0.5 s."""
    monkeypatch.setattr(jobs, "PROCESS_PARSE_BYTES", 1)
    gaps: list[float] = []

    async def ticker(stop: asyncio.Event) -> None:
        while not stop.is_set():
            before = time.perf_counter()
            await asyncio.sleep(0.01)
            gaps.append(time.perf_counter() - before - 0.01)

    async def run() -> object:
        stop = asyncio.Event()
        task = asyncio.create_task(ticker(stop))
        result = await asyncio.to_thread(jobs.run_job, HOLD_GIL, (GIL_COUNT,), 120.0)
        stop.set()
        await task
        return result

    stalls: list[float] = []
    while not stalls or (stalls[-1] >= 0.5 and len(stalls) < 3):
        # F542: a hiccup of the machine is gone in the next run, a stall that the call causes is not
        gaps.clear()
        assert asyncio.run(run()) == GIL_COUNT
        stalls.append(max(gaps))
    assert stalls[-1] < 0.5, stalls


def test_a_job_child_ends_with_the_process_that_started_it(tmp_path):
    """S3: a backend killed in mid-parse leaves no job child running. The job child's pid is checked without
    any call that would kill it (`os.kill(pid, 0)` terminates a process on Windows)."""
    report = tmp_path / "pid.txt"
    parent = multiprocessing.get_context("spawn").Process(
        target=job_probes.run_sleep_job, args=(str(report),)
    )
    parent.start()
    job_pid: int | None = None
    try:
        waited_until = time.monotonic() + 60.0
        while not report.exists():
            assert parent.is_alive(), "the process that starts the job ended without it"
            assert time.monotonic() < waited_until, "the job child never reported its pid"
            time.sleep(0.1)
        job_pid = int(report.read_text(encoding="ascii"))
        assert _alive(job_pid)
        parent.kill()  # a hard kill: no cleanup runs in the parent
        parent.join(10)
        gone_by = time.monotonic() + 3.0
        while _alive(job_pid) and time.monotonic() < gone_by:
            time.sleep(0.05)
        assert not _alive(job_pid)
    finally:
        if parent.is_alive():
            parent.kill()
            parent.join()
        if job_pid is not None and _alive(job_pid):
            os.kill(job_pid, signal.SIGTERM)  # cleanup after a failure only


def test_the_geojson_reader_and_the_packed_form_import_neither_scipy_nor_shapely():
    """S4: a child that parses a GeoJSON file imports neither SciPy nor shapely."""
    code = (
        "import sys\n"
        "import coypu_io_gis.vector.geojson, coypu_io_gis.vector.packed\n"
        "for name in ('scipy', 'shapely'):\n"
        "    print(name, any(m == name or m.startswith(name + '.') for m in sys.modules))\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert result.stdout.split() == ["scipy", "False", "shapely", "False"]


class _BrokenSender:
    def send_bytes(self, _data: bytes) -> None:
        raise BrokenPipeError("the parent closed the pipe")

    def close(self) -> None:
        pass


def test_a_child_whose_parent_has_closed_the_pipe_ends_without_a_traceback(monkeypatch, capfd):
    """The result cannot be sent, so the child exits quietly: nothing is written to the shared stderr."""
    monkeypatch.setattr(jobs, "_watch_parent", lambda: None)
    jobs._child(CHILD_CLOCK, (), _BrokenSender())
    assert capfd.readouterr().err == ""


class _Connection:
    def __init__(self, error: BaseException | None = None) -> None:
        self.error = error

    def poll(self, _timeout: float | None = None) -> bool:
        return True

    def recv_bytes(self, _maxlength: int | None = None) -> bytes:
        assert self.error is not None
        raise self.error

    def send_bytes(self, _data: bytes) -> None:
        pass

    def close(self) -> None:
        pass


class _Process:
    pid = None

    def __init__(self, **_kwargs: object) -> None:
        pass

    def start(self) -> None:
        pass

    def is_alive(self) -> bool:
        return False


class _FakeContext:
    """A context whose pipe fails with the given error when the result is read (no process starts)."""

    def __init__(self, error: BaseException) -> None:
        self.error = error

    def Pipe(self, duplex: bool = False):  # noqa: N802 - the name multiprocessing uses
        return _Connection(self.error), _Connection()

    def Process(self, **kwargs: object):  # noqa: N802 - the name multiprocessing uses
        return _Process(**kwargs)


def test_a_result_over_the_cap_is_the_only_refusal_that_names_the_size(monkeypatch):
    monkeypatch.setattr(
        multiprocessing, "get_context", lambda _method: _FakeContext(OSError("bad message length"))
    )
    with pytest.raises(ReaderFailure, match=f"returned a result over {jobs.MAX_RESULT_BYTES} bytes"):
        jobs.run_job(CHILD_CLOCK, (), 60.0)


def test_any_other_pipe_failure_says_the_pipe_failed_and_not_the_size(monkeypatch):
    monkeypatch.setattr(
        multiprocessing, "get_context", lambda _method: _FakeContext(OSError("handle is closed"))
    )
    with pytest.raises(ReaderFailure, match="failed on its pipe: handle is closed") as caught:
        jobs.run_job(CHILD_CLOCK, (), 60.0)
    assert "over" not in str(caught.value)


# --- the child's reply is decoded, never unpickled (T-151 B, fix round 3) ---


def _frame(header: dict, *sections: bytes) -> bytes:
    """A reply built by hand, so a test can break any part of it. It does not use the encoder under test."""
    text = json.dumps(header).encode("ascii")
    return b"CBJ1" + struct.pack("<I", len(text)) + text + b"".join(sections)


def _split(payload: bytes) -> tuple[dict, bytes]:
    (length,) = struct.unpack_from("<I", payload, 4)
    return json.loads(payload[8 : 8 + length]), payload[8 + length :]


def _refused(payload: bytes) -> None:
    with pytest.raises(ReaderFailure, match=MALFORMED) as caught:
        jobs.decode_reply(payload, "crafted.geojson")
    assert "crafted.geojson" in str(caught.value)


class _Hostile:
    """A pickle whose REDUCE calls `os.system`. Unpickling it runs the command, which creates a marker."""

    def __init__(self, command: str) -> None:
        self.command = command

    def __reduce__(self):
        return (os.system, (self.command,))


def _hostile_pickle(marker: Path) -> bytes:
    command = f'"{sys.executable}" -c "import pathlib; pathlib.Path(r\'{marker}\').touch()"'
    return pickle.dumps(_Hostile(command), protocol=pickle.HIGHEST_PROTOCOL)


def _mixed_raws() -> list[RawFeature]:
    ring = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 0.0]])
    hole = ring * 0.25 + 0.1
    return [
        RawFeature("pg", GeometryType.POLYGON, polygons=[[ring, hole]], attributes={"height": 9.0}),
        RawFeature(
            "ln",
            GeometryType.LINE,
            lines=[np.array([[2.0, 2.0], [3.0, 3.0]]), np.array([[4.0, 4.0], [5.0, 4.0], [5.0, 5.0]])],
            attributes={"name": "road"},
        ),
        RawFeature("pt", GeometryType.POINT, lines=[np.array([[6.0, 6.0]])], attributes={}),
    ]


def _mixed_file(tmp_path: Path) -> Path:
    document = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": "pg",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [[14.0, 50.0], [14.001, 50.0], [14.001, 50.001], [14.0, 50.001], [14.0, 50.0]],
                        [
                            [14.0002, 50.0002],
                            [14.0008, 50.0002],
                            [14.0008, 50.0008],
                            [14.0002, 50.0008],
                            [14.0002, 50.0002],
                        ],
                    ],
                },
                "properties": {"height": 9.0},
            },
            {
                "type": "Feature",
                "id": "ln",
                "geometry": {"type": "LineString", "coordinates": [[14.002, 50.002], [14.003, 50.003]]},
                "properties": {"name": "road"},
            },
            {
                "type": "Feature",
                "id": "pt",
                "geometry": {"type": "Point", "coordinates": [14.005, 50.005]},
                "properties": {},
            },
        ],
    }
    return _write(tmp_path / "mixed.geojson", document)


def _parsed_reply(tmp_path: Path) -> tuple[dict, bytes]:
    return _split(jobs.encode_reply(parse_file(_mixed_file(tmp_path))))


def _with_header(tmp_path: Path, change) -> bytes:
    header, body = _parsed_reply(tmp_path)
    change(header)
    return _frame(header, body)


def test_a_pickle_sent_as_the_whole_reply_is_refused_and_does_not_run(tmp_path):
    marker = tmp_path / "ran"
    _refused(_hostile_pickle(marker))
    assert not marker.exists()


def test_a_pickle_placed_where_the_header_should_be_is_refused_and_does_not_run(tmp_path):
    marker = tmp_path / "ran"
    body = _hostile_pickle(marker)
    _refused(b"CBJ1" + struct.pack("<I", len(body)) + body)
    assert not marker.exists()


def test_a_hostile_pickle_through_a_real_child_is_refused_and_does_not_run(tmp_path):
    marker = tmp_path / "ran"
    with pytest.raises(ReaderFailure, match=MALFORMED):
        jobs.run_job(RAW_REPLY, (_hostile_pickle(marker),), 60.0)
    assert not marker.exists()
    assert _job_children() == []


def test_a_malformed_reply_through_a_real_child_is_refused():
    with pytest.raises(ReaderFailure, match=MALFORMED):
        jobs.run_job(RAW_REPLY, (b"CBJX" + b"\x00" * 12,), 60.0)


def test_a_wrong_magic_is_refused():
    _refused(b"CBJX" + jobs.encode_reply(3)[4:])


def test_a_header_length_past_the_reply_is_refused():
    _refused(b"CBJ1" + struct.pack("<I", 1000) + b'{"state":"ok","type":"none","value":null}')


def test_a_value_header_whose_length_runs_past_the_reply_is_refused():
    """An error text is decoded without a trailing check, so only the length check refuses a header that
    claims more bytes than the reply holds."""
    text = b'{"state":"value","text":"x"}'
    _refused(b"CBJ1" + struct.pack("<I", len(text) + 1000) + text)


def test_a_header_over_16_MiB_is_refused_even_when_the_reply_holds_it():
    """The header is valid JSON, so only the cap refuses it. Without the cap it would decode to a refusal
    that names the value's text."""
    text = b'{"state":"value","text":"x"}'
    padded = text + b" " * (jobs.MAX_HEADER_BYTES + 1 - len(text))
    _refused(b"CBJ1" + struct.pack("<I", len(padded)) + padded)


def test_a_header_that_is_not_an_object_is_refused():
    text = b"[1, 2]"
    _refused(b"CBJ1" + struct.pack("<I", len(text)) + text)


def test_a_header_nested_past_the_recursion_limit_is_refused():
    text = b"[" * 200_000 + b"]" * 200_000
    _refused(b"CBJ1" + struct.pack("<I", len(text)) + text)


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_a_non_finite_number_in_the_header_is_refused(constant):
    text = ('{"state":"ok","type":"float","value":' + constant + "}").encode("ascii")
    _refused(b"CBJ1" + struct.pack("<I", len(text)) + text)


def test_an_unknown_header_key_is_refused():
    _refused(_frame({"state": "value", "text": "x", "extra": 1}))


def test_a_missing_header_key_is_refused():
    _refused(_frame({"state": "value"}))


def test_a_text_that_is_not_a_string_is_refused():
    _refused(_frame({"state": "error", "text": ["x"]}))


def test_an_unknown_state_or_type_is_refused():
    _refused(_frame({"state": "maybe", "text": "x"}))
    _refused(_frame({"state": "ok", "type": "list", "value": []}))
    _refused(_frame({"state": "ok", "type": ["int"], "value": 1}))


@pytest.mark.parametrize(
    "header, sections",
    [
        ({"state": "ok", "type": "int", "value": True}, ()),
        ({"state": "ok", "type": "bool", "value": 1}, ()),
        ({"state": "ok", "type": "float", "value": 1}, ()),
        ({"state": "ok", "type": "str", "value": None}, ()),
        ({"state": "ok", "type": "none", "value": 0}, ()),
        ({"state": "ok", "type": "bytes", "nbytes": 2}, (b"ab", b"c")),
        ({"state": "ok", "type": "bytes", "nbytes": "2"}, (b"ab",)),
    ],
)
def test_a_scalar_of_the_wrong_type_or_length_is_refused(header, sections):
    _refused(_frame(header, *sections))


@pytest.mark.parametrize("payload", [jobs.encode_reply(7) + b"!", jobs.encode_reply(None) + b"x"])
def test_trailing_bytes_after_a_scalar_are_refused(payload):
    _refused(payload)


@pytest.mark.parametrize(
    "value", [None, True, False, 0, -7, 2.5, "text", "caf\u00e9", b"\x00\x01\xff", b""], ids=repr
)
def test_each_scalar_result_round_trips(value):
    decoded = jobs.decode_reply(jobs.encode_reply(value), "x")
    assert decoded == value
    assert type(decoded) is type(value)


def test_a_result_of_a_type_that_cannot_cross_the_pipe_is_refused():
    with pytest.raises(TypeError, match="the job returned a list, which cannot cross the pipe"):
        jobs.encode_reply([1, 2])
    with pytest.raises(TypeError, match="not finite"):
        jobs.encode_reply(float("nan"))


def test_the_child_sends_a_refusal_for_a_result_that_cannot_cross_the_pipe():
    with pytest.raises(ReaderFailure, match="failed: TypeError: the job returned a list"):
        jobs.run_job(RETURN_LIST, (), 60.0)


def test_a_real_parse_round_trips_through_the_reply_array_for_array(tmp_path):
    parsed = parse_file(_mixed_file(tmp_path))
    decoded = jobs.decode_reply(jobs.encode_reply(parsed), "mixed.geojson")
    assert isinstance(decoded, ParsedFile)
    assert decoded.declared_crs == parsed.declared_crs
    assert decoded.counts == parsed.counts
    assert decoded.messages == parsed.messages
    assert decoded.axis_order == parsed.axis_order
    for name, _, _ in ARRAY_FIELDS:
        left, right = getattr(decoded.packed, name), getattr(parsed.packed, name)
        assert left.dtype == right.dtype, name
        assert left.shape == right.shape, name
        assert np.array_equal(left, right), name
    assert decoded.packed.records == parsed.packed.records
    assert [raw.key for raw in unpack_raws(decoded.packed)] == ["pg", "ln", "pt"]


def test_the_decoded_arrays_own_their_data_and_do_not_view_the_reply(tmp_path):
    decoded = jobs.decode_reply(jobs.encode_reply(parse_file(_mixed_file(tmp_path))), "mixed.geojson")
    for name, _, _ in ARRAY_FIELDS:
        assert getattr(decoded.packed, name).flags.owndata, name


def test_the_array_fields_are_the_packed_fields_in_order_without_records():
    names = [field.name for field in dataclasses.fields(PackedRaws) if field.name != "records"]
    assert [name for name, _, _ in ARRAY_FIELDS] == names


def test_each_array_name_is_checked_and_an_out_of_order_array_is_refused(tmp_path):
    def rename(header):
        header["arrays"][0]["name"] = "geom"

    def swap_starts_and_rings(header):
        arrays = header["arrays"]
        arrays[3], arrays[4] = arrays[4], arrays[3]

    _refused(_with_header(tmp_path, rename))
    _refused(_with_header(tmp_path, swap_starts_and_rings))


def test_a_wrong_array_dtype_is_refused(tmp_path):
    def offsets_as_floats(header):
        header["arrays"][1]["dtype"] = "<f8"

    def coords_as_objects(header):
        header["arrays"][6]["dtype"] = "|O"

    _refused(_with_header(tmp_path, offsets_as_floats))
    _refused(_with_header(tmp_path, coords_as_objects))


def test_a_wrong_number_of_dimensions_is_refused(tmp_path):
    def geometry_as_a_column(header):
        shape = header["arrays"][0]["shape"]
        header["arrays"][0]["shape"] = [shape[0], 1]

    def coords_as_one_dimension(header):
        shape = header["arrays"][6]["shape"]
        header["arrays"][6]["shape"] = [shape[0] * 2]

    _refused(_with_header(tmp_path, geometry_as_a_column))
    _refused(_with_header(tmp_path, coords_as_one_dimension))


def test_an_nbytes_that_does_not_match_its_shape_is_refused(tmp_path):
    def bump(header):
        header["arrays"][1]["nbytes"] += 8

    _refused(_with_header(tmp_path, bump))


def test_sections_that_leave_bytes_of_the_reply_unread_are_refused(tmp_path):
    header, body = _parsed_reply(tmp_path)
    _refused(_frame(header, body + b"\x00"))
    header["records_nbytes"] -= 1
    _refused(_frame(header, body))


def test_sections_that_run_past_the_reply_are_refused(tmp_path):
    header, body = _parsed_reply(tmp_path)
    header["records_nbytes"] += 8
    _refused(_frame(header, body))
    reply = jobs.encode_reply(parse_file(_mixed_file(tmp_path)))
    _refused(reply[:-8])


@pytest.mark.parametrize(
    "key, value",
    [
        ("declared_crs", 5),
        ("messages", "text"),
        ("messages", [1]),
        ("counts", {"polygon": -1}),
        ("counts", {"polygon": True}),
        ("axis_order", "XY"),
        ("records_nbytes", -1),
        ("arrays", []),
        ("extra", 1),
    ],
)
def test_a_parsed_header_value_of_the_wrong_type_is_refused(tmp_path, key, value):
    def change(header):
        header[key] = value

    _refused(_with_header(tmp_path, change))


def _base_packed() -> PackedRaws:
    return pack_raws(_mixed_raws())


@pytest.mark.parametrize(
    "raws",
    [
        [],
        _mixed_raws(),
        [RawFeature("pt", GeometryType.POINT, lines=[np.array([[1.0, 2.0]])])],
        [RawFeature("pg", GeometryType.POLYGON, polygons=[[np.zeros((4, 2))], [np.ones((4, 2))]])],
    ],
    ids=["empty", "mixed", "one-point", "two-polygons"],
)
def test_check_packed_accepts_every_pack_raws_result(raws):
    check_packed(pack_raws(raws))


def test_check_packed_refuses_a_feature_offset_that_does_not_start_at_zero():
    feature_pieces = _base_packed().feature_pieces.copy()
    feature_pieces[0] = 1
    with pytest.raises(ValueError, match="does not start at 0"):
        check_packed(dataclasses.replace(_base_packed(), feature_pieces=feature_pieces))


def test_check_packed_refuses_an_offset_that_decreases():
    piece_offsets = _base_packed().piece_offsets.copy()
    piece_offsets[2] = 3
    with pytest.raises(ValueError, match="piece_offsets decreases"):
        check_packed(dataclasses.replace(_base_packed(), piece_offsets=piece_offsets))


def test_check_packed_refuses_an_offset_that_ends_at_the_wrong_length():
    feature_polygons = _base_packed().feature_polygons.copy()
    feature_polygons[-1] = 2
    with pytest.raises(ValueError, match="feature_polygons ends at 2, not 1"):
        check_packed(dataclasses.replace(_base_packed(), feature_polygons=feature_polygons))
    record_offsets = _base_packed().record_offsets.copy()
    record_offsets[-1] += 1
    with pytest.raises(ValueError, match="record_offsets ends at"):
        check_packed(dataclasses.replace(_base_packed(), record_offsets=record_offsets))


def test_check_packed_refuses_offsets_of_the_wrong_length():
    base = _base_packed()
    with pytest.raises(ValueError, match="feature_pieces has"):
        check_packed(dataclasses.replace(base, feature_pieces=base.feature_pieces[:-1]))


def test_check_packed_refuses_a_geometry_code_of_3():
    geometry = _base_packed().geometry.copy()
    geometry[0] = 3
    with pytest.raises(ValueError, match="a geometry code is not 0, 1 or 2"):
        check_packed(dataclasses.replace(_base_packed(), geometry=geometry))


def test_check_packed_refuses_a_polygon_beyond_the_pieces():
    polygon_rings = _base_packed().polygon_rings.copy()
    polygon_rings[0] = 99
    with pytest.raises(ValueError, match="a polygon lies outside the pieces"):
        check_packed(dataclasses.replace(_base_packed(), polygon_rings=polygon_rings))


def test_check_packed_refuses_a_polygon_that_starts_before_the_pieces():
    polygon_start = _base_packed().polygon_start.copy()
    polygon_start[0] = -1
    with pytest.raises(ValueError, match="a polygon lies outside the pieces"):
        check_packed(dataclasses.replace(_base_packed(), polygon_start=polygon_start))


def test_check_packed_refuses_a_record_offset_beyond_the_records():
    base = _base_packed()
    beyond = len(base.records) + 5
    record_offsets = np.array([0, beyond, beyond, beyond], dtype=np.int64)
    with pytest.raises(ValueError, match="record_offsets ends at"):
        check_packed(dataclasses.replace(base, record_offsets=record_offsets))


@pytest.mark.parametrize(
    "change",
    [
        lambda packed: {"geometry": np.array([3, 0, 1], dtype=np.uint8)},
        lambda packed: {"piece_offsets": np.array([0, 4, 3, 10, 13, 14], dtype=np.int64)},
    ],
)
def test_a_reply_with_a_broken_offset_is_refused_before_any_feature_is_built(change):
    packed = dataclasses.replace(_base_packed(), **change(_base_packed()))
    _refused(jobs.encode_reply(ParsedFile(declared_crs=None, packed=packed, messages=(), counts={})))


def test_jobs_never_imports_a_pickling_module():
    """T-151 B, fix round 3: the parent never unpickles the child's reply, so the job module imports no pickle
    module and names none."""
    tree = ast.parse(Path(jobs.__file__).read_text(encoding="utf-8"))
    imported: set[str] = set()
    named: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
        elif isinstance(node, ast.Name):
            named.add(node.id)
    forbidden = {"pickle", "_pickle", "cPickle", "marshal", "shelve", "dill"}
    assert not imported & forbidden
    assert not named & forbidden


def test_check_packed_refuses_negative_polygon_rings():
    polygon_rings = _base_packed().polygon_rings.copy()
    polygon_rings[0] = -1
    with pytest.raises(ValueError, match="a polygon lies outside the pieces"):
        check_packed(dataclasses.replace(_base_packed(), polygon_rings=polygon_rings))


def test_check_packed_refuses_polygon_arrays_of_different_lengths():
    base = _base_packed()
    with pytest.raises(ValueError, match="differ in length"):
        check_packed(dataclasses.replace(base, polygon_rings=base.polygon_rings[:0]))


def test_check_packed_refuses_empty_piece_offsets():
    base = _base_packed()
    with pytest.raises(ValueError, match="piece_offsets is empty"):
        check_packed(dataclasses.replace(base, piece_offsets=np.array([], dtype=np.int64)))


def test_an_array_section_that_runs_past_the_reply_is_refused(tmp_path):
    header, body = _parsed_reply(tmp_path)
    _refused(_frame(header, body[:16]))


@pytest.mark.parametrize("width", [0, 1, 3])
def test_a_reply_whose_coords_do_not_have_two_columns_is_refused(width):
    base = _base_packed()
    coords = np.zeros((len(base.coords), width))
    packed = dataclasses.replace(base, coords=coords)
    _refused(jobs.encode_reply(ParsedFile(declared_crs=None, packed=packed, messages=(), counts={})))


def test_check_packed_refuses_coords_with_three_columns():
    base = _base_packed()
    with pytest.raises(ValueError, match="coords does not have 2 columns"):
        check_packed(dataclasses.replace(base, coords=np.zeros((len(base.coords), 3))))


def _reply_with_record(record: bytes) -> bytes:
    base = pack_raws([RawFeature("a", GeometryType.POINT, lines=[np.array([[1.0, 2.0]])], attributes={})])
    packed = dataclasses.replace(
        base, records=record, record_offsets=np.array([0, len(record)], dtype=np.int64)
    )
    return jobs.encode_reply(ParsedFile(declared_crs=None, packed=packed, messages=(), counts={}))


@pytest.mark.parametrize(
    "record",
    [
        b"{not json",
        b'["a"]',
        b'["a", {}, 1]',
        b'{"a": {}}',
        b"[1, {}]",
        b'["a", 5]',
        b"[" * 100_000 + b"]" * 100_000,
    ],
    ids=[
        "not-json",
        "one-item",
        "three-items",
        "object",
        "key-not-str",
        "attributes-not-object",
        "nested-past-the-limit",
    ],
)
def test_a_malformed_record_is_refused_as_a_value_error_after_decoding(record):
    decoded = jobs.decode_reply(_reply_with_record(record), "mixed.geojson")
    with pytest.raises(ValueError, match="a feature record is malformed"):
        unpack_raws(decoded.packed)
