"""The repair worker (T-163 contract 4, F79): a large invalid footprint is repaired in a child process under a
hard
timeout and the caller's token, a dropped batch is never waited for, and a worker that dies is started
again."""

from __future__ import annotations

import functools
import logging
import math
import multiprocessing
import os
import subprocess
import sys
import threading
import time

import numpy as np
import pytest
import shapely

from coypu_io_mesh import repair
from coypu_kernel.cancel import CancelToken
from coypu_protocol.discovery import pid_alive

# the first figure-eight batch sent to a fresh worker; the worker starts on first use, so the first call is
# slow
SMALL_S = 5.0
WALK_VERTICES = 20000
# the most walks a slow batch may hold; past it the machine repairs too fast for the batch, and the test skips
MAX_WALKS = 160
# a slow batch's expected worker time, as a multiple of the wait it must outlast
SLOW_FACTOR = 4.0
# what a batch that a test cancels or kills must outlast: the test's waits of 0.2 to 0.5 s, and the start of
# the batch
HELD_S = 1.0


def _figure_eight(vertices: int) -> shapely.Polygon:
    """A closed ring that crosses itself once at the origin: invalid, with `vertices` vertices."""
    t = np.linspace(0.0, 2.0 * np.pi, vertices, endpoint=False)
    x = 100.0 * np.sin(t)
    y = 100.0 * np.sin(t) * np.cos(t)
    return shapely.Polygon(np.column_stack([x, y]))


def _random_walk(vertices: int, seed: int) -> shapely.Polygon:
    """A ring of `vertices` points wandering at random, so it is invalid and slow to repair."""
    rng = np.random.default_rng(seed)
    steps = rng.normal(size=(vertices, 2)) * 10.0
    ring = np.cumsum(steps, axis=0)
    ring = np.vstack([ring, ring[:1]])
    return shapely.Polygon(ring)


@functools.cache
def _walk_seconds() -> float:
    """The repair time of one walk on this machine, measured in this process, which runs the worker's GEOS:
    the shorter of two, so a busy moment does not make the batches short."""
    times = []
    for seed in range(2):
        walk = _random_walk(WALK_VERTICES, seed)
        started = time.perf_counter()
        shapely.make_valid(walk, method="structure")
        times.append(time.perf_counter() - started)
    return min(times)


def _slow_count(outlast_s: float) -> int:
    """How many walks the worker takes at least `SLOW_FACTOR` times `outlast_s` to repair, from the measured
    time of one walk, so a batch of them outlasts that wait on any machine. Skips when `MAX_WALKS` are not
    enough."""
    each = _walk_seconds()
    wanted = SLOW_FACTOR * outlast_s
    count = max(4, math.ceil(wanted / each))
    if count > MAX_WALKS:
        pytest.skip(
            f"one walk of {WALK_VERTICES} vertices repairs in {each * 1000:.0f} ms here, so {MAX_WALKS} "
            f"walks take under {wanted:.0f} s: no batch of them is sure to outlast {outlast_s} s"
        )
    print(f"repair worker: one walk {each * 1000:.0f} ms, {count} walks, expected {count * each:.1f} s")
    return count


def _slow_walks(outlast_s: float) -> list[shapely.Polygon]:
    """A batch that outlasts `outlast_s` in the worker on any machine (see `_slow_count`)."""
    return [_random_walk(WALK_VERTICES, seed) for seed in range(_slow_count(outlast_s))]


def _worker_process():
    pid = repair.worker_pid()
    for child in multiprocessing.active_children():
        if child.pid == pid:
            return child
    return None


def test_a_figure_eight_of_two_thousand_vertices_is_repaired_by_the_worker():
    polygon = _figure_eight(2000)
    assert not polygon.is_valid
    started = time.monotonic()
    result = repair.repair_polygons([polygon], method="structure", timeout_s=SMALL_S)
    assert result is not None and len(result) == 1
    assert result[0] is not None and result[0].is_valid and result[0].area > 0.0
    assert time.monotonic() - started < SMALL_S


def test_a_batch_past_its_timeout_is_dropped_and_the_next_batch_starts_a_new_worker():
    polygon = _figure_eight(2000)
    assert repair.repair_polygons([polygon], timeout_s=SMALL_S) is not None  # starts a worker
    starts = repair._WORKER.starts
    first_pid = repair.worker_pid()
    # a zero timeout drops the batch at once: the caller never waits for the repair, and the worker is killed
    assert repair.repair_polygons([polygon], timeout_s=0.0) is None
    assert repair.worker_pid() is None
    result = repair.repair_polygons([polygon], timeout_s=SMALL_S)
    assert result is not None and result[0] is not None and result[0].is_valid
    assert repair._WORKER.starts == starts + 1
    assert repair.worker_pid() != first_pid


def test_a_cancel_during_a_batch_returns_none_at_once():
    # the worker is started first: its start is a one-off wait the cancel does not interrupt, and it is not
    # what
    # this test times
    assert repair.repair_polygons([_figure_eight(2000)], timeout_s=SMALL_S) is not None
    token = CancelToken(label="the mesh bake")
    polygons = _slow_walks(HELD_S)
    outcome: list[object] = []

    def run() -> None:
        outcome.append(repair.repair_polygons(polygons, token, method="structure", timeout_s=60.0))

    thread = threading.Thread(target=run)
    thread.start()
    time.sleep(0.2)
    cancelled_at = time.monotonic()
    token.cancel()
    thread.join(timeout=10.0)
    assert not thread.is_alive()
    assert time.monotonic() - cancelled_at < 1.0
    assert outcome == [None]


def test_a_worker_killed_mid_batch_is_started_again_for_the_next_batch():
    polygon = _figure_eight(2000)
    assert repair.repair_polygons([polygon], timeout_s=SMALL_S) is not None  # the worker is running
    worker = _worker_process()
    assert worker is not None
    outcome: list[object] = []
    slow = _slow_walks(HELD_S)

    def run() -> None:
        outcome.append(repair.repair_polygons(slow, method="structure", timeout_s=60.0))

    thread = threading.Thread(target=run)
    thread.start()
    time.sleep(0.2)
    worker.kill()  # an outside kill, as the operating system or a crash would give
    thread.join(timeout=20.0)
    assert not thread.is_alive()
    assert outcome == [None]  # the dead worker's batch is dropped, not raised
    result = repair.repair_polygons([polygon], timeout_s=SMALL_S)
    assert result is not None and result[0] is not None and result[0].is_valid


def test_a_worker_killed_while_idle_is_started_again_for_the_next_batch_without_losing_it():
    polygon = _figure_eight(2000)
    assert repair.repair_polygons([polygon], timeout_s=SMALL_S) is not None  # the worker is running
    worker = _worker_process()
    assert worker is not None
    worker.kill()
    worker.join(SMALL_S)
    assert not worker.is_alive()
    # the next batch finds a dead child: it is started again, and the batch is repaired, not dropped
    starts = repair._WORKER.starts
    result = repair.repair_polygons([polygon], timeout_s=SMALL_S)
    assert result is not None and result[0] is not None and result[0].is_valid
    assert repair._WORKER.starts == starts + 1


def test_make_valid_polygons_repairs_a_small_polygon_in_process_and_sends_a_large_one_to_the_worker(
    monkeypatch,
):
    sent: list[int] = []

    def record(geometries, token=None, *, method="structure", timeout_s=None):
        sent.append(len(geometries))
        return [shapely.make_valid(geometry, method=method) for geometry in geometries]

    monkeypatch.setattr(repair, "repair_polygons", record)
    small = _figure_eight(60)
    large = _figure_eight(400)
    results = repair.make_valid_polygons([small, large], cap=100, method="linework")
    assert sent == [1]
    assert all(result is not None and result.is_valid for result in results)


def test_a_dropped_batch_gives_none_and_a_warning_that_counts_the_polygons(monkeypatch, caplog):
    monkeypatch.setattr(repair, "repair_polygons", lambda geometries, token=None, **kwargs: None)
    with caplog.at_level(logging.WARNING, logger="coypu_io_mesh.repair"):
        results = repair.make_valid_polygons([_figure_eight(400), _figure_eight(400)], cap=100)
    assert results == [None, None]
    assert any("2 invalid polygon(s)" in record.getMessage() for record in caplog.records)


def test_a_cancel_while_another_threads_batch_holds_the_worker_returns_at_once():
    assert repair.repair_polygons([_figure_eight(2000)], timeout_s=SMALL_S) is not None  # starts the worker
    slow_token = CancelToken(label="the first batch")
    slow = _slow_walks(HELD_S)
    first = threading.Thread(target=lambda: repair.repair_polygons(slow, slow_token, timeout_s=60.0))
    first.start()
    time.sleep(0.2)  # the first batch holds the lock, and runs
    token = CancelToken(label="the second batch")
    outcome: list[object] = []

    def second() -> None:
        outcome.append(repair.repair_polygons([_figure_eight(2000)], token, timeout_s=60.0))

    waiter = threading.Thread(target=second)
    waiter.start()
    time.sleep(0.2)  # the second batch is waiting for the lock
    cancelled_at = time.monotonic()
    token.cancel()
    waiter.join(timeout=5.0)
    try:
        assert not waiter.is_alive()
        assert time.monotonic() - cancelled_at < 0.5
        assert outcome == [None]
    finally:
        slow_token.cancel()
        first.join(timeout=10.0)


def test_a_cancel_during_the_workers_start_up_returns_at_once():
    repair._WORKER.close()  # the next batch starts a new worker, whose start-up is the wait this test times
    token = CancelToken(label="the start-up")
    outcome: list[object] = []

    def run() -> None:
        outcome.append(repair.repair_polygons([_figure_eight(2000)], token, timeout_s=60.0))

    thread = threading.Thread(target=run)
    thread.start()
    deadline = time.monotonic() + 5.0
    while repair.worker_pid() is None and time.monotonic() < deadline:
        time.sleep(0.002)  # the cancel comes once the child is started, not after a guess at its start-up
    assert repair.worker_pid() is not None  # the child is started, and not yet ready
    cancelled_at = time.monotonic()
    token.cancel()
    thread.join(timeout=5.0)
    assert not thread.is_alive()
    assert time.monotonic() - cancelled_at < 0.5
    assert outcome == [None]
    assert repair.worker_pid() is None


def test_the_worker_ends_when_the_backend_that_started_it_is_killed():
    # a backend killed without cleanup (no atexit) leaves its worker in a long repair; the worker's watch
    # ends it
    walks = _slow_count(HELD_S)
    parent = subprocess.Popen(
        [sys.executable, "-c", _KILLED_PARENT, str(WALK_VERTICES), str(walks)],
        stdout=subprocess.PIPE,
        text=True,
        stderr=subprocess.DEVNULL,
    )
    worker = None
    try:
        assert parent.stdout is not None
        worker = int(parent.stdout.readline())  # printed once the worker is ready and its batch is sent
        time.sleep(0.5)  # the slow batch is running in the worker
        assert pid_alive(worker)
        parent.kill()
        parent.wait(timeout=10)
        deadline = time.monotonic() + 5.0
        while pid_alive(worker) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not pid_alive(worker)
    finally:
        if parent.poll() is None:
            parent.kill()
        if worker is not None and pid_alive(worker):
            os.kill(worker, 9)


_KILLED_PARENT = """
import sys

import numpy as np
import shapely
from coypu_io_mesh import repair


def walk(vertices, seed):
    rng = np.random.default_rng(seed)
    ring = np.cumsum(rng.normal(size=(vertices, 2)) * 10.0, axis=0)
    return shapely.Polygon(np.vstack([ring, ring[:1]]))


t = np.linspace(0.0, 2.0 * np.pi, 2000, endpoint=False)
small = shapely.Polygon(np.column_stack([100.0 * np.sin(t), 100.0 * np.sin(t) * np.cos(t)]))
repair.repair_polygons([small], timeout_s=30.0)
print(repair.worker_pid(), flush=True)
vertices, count = int(sys.argv[1]), int(sys.argv[2])
repair.repair_polygons([walk(vertices, seed) for seed in range(count)], timeout_s=60.0)  # outlasts the wait
"""


def _inspire_figure_eight(vertices: int) -> str:
    """An INSPIRE building whose footprint is a figure-eight of `vertices` vertices: invalid, and over the
    in-process repair cap, so its repair goes to the worker (T-163, F79)."""
    t = np.linspace(0.0, 2.0 * np.pi, vertices, endpoint=False)
    x = -750000.0 + 100.0 * np.sin(t)
    y = -1050000.0 + 100.0 * np.sin(t) * np.cos(t)
    pos = " ".join(f"{a:.3f} {b:.3f}" for a, b in zip(np.append(x, x[0]), np.append(y, y[0]), strict=True))
    srs = "urn:ogc:def:crs:EPSG::5514"
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" '
        'xmlns:gml="http://www.opengis.net/gml/3.2" '
        'xmlns:bu-core2d="http://inspire.ec.europa.eu/schemas/bu-core2d/4.0" '
        'xmlns:bu-base="http://inspire.ec.europa.eu/schemas/bu-base/4.0" '
        'xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        '<wfs:member><bu-core2d:Building gml:id="B1"><bu-core2d:geometry2D>'
        f'<gml:Polygon srsName="{srs}"><gml:exterior><gml:LinearRing>'
        f'<gml:posList srsDimension="2">{pos}</gml:posList>'
        "</gml:LinearRing></gml:exterior></gml:Polygon>"
        "</bu-core2d:geometry2D></bu-core2d:Building></wfs:member></wfs:FeatureCollection>"
    )


def test_a_figure_eight_building_is_repaired_the_same_on_the_thread_path_and_the_child_path(tmp_path):
    # the reader's footprint repair starts the worker, so on the child path it runs inside a job child: that
    # child must be allowed to start children (T-163 A, round 2, item 3)
    from coypu_io_gis import jobs
    from coypu_io_gis.vector import inspire_bu
    from coypu_io_gis.vector.packed import unpack_raws

    source = tmp_path / "figure_eight.gml"
    source.write_text(_inspire_figure_eight(400), encoding="utf-8")
    thread = unpack_raws(inspire_bu.parse_file(source).packed)
    child = unpack_raws(jobs.run_job(inspire_bu.PARSE_TARGET, (source,), 120.0).packed)
    assert len(thread) == 1 and len(child) == 1
    assert thread[0].key == child[0].key == "B1"
    assert thread[0].polygons and child[0].polygons
    for ours, theirs in zip(thread[0].polygons, child[0].polygons, strict=True):
        assert len(ours) == len(theirs)
        for ring, other in zip(ours, theirs, strict=True):
            assert np.array_equal(ring, other)


def test_a_batch_over_the_default_timeout_is_dropped_within_it_and_the_next_batch_restarts_the_worker(
    caplog, monkeypatch
):
    # the default: no `timeout_s`, so the batch reads `BATCH_TIMEOUT_S` (T-163 contract 4); the walks take
    # the worker SLOW_FACTOR times that on this machine, as measured. A timeout scaled up would keep the
    # batch, and so fail here
    assert repair.BATCH_TIMEOUT_S == 5.0
    assert (
        repair.repair_polygons([_figure_eight(2000)], timeout_s=SMALL_S) is not None
    )  # the start-up, not timed
    slow = _slow_walks(repair.BATCH_TIMEOUT_S)
    real = repair.repair_polygons
    batch: list[float] = []

    def timed(geometries, token=None, **kwargs):
        # the batch's own clock: the validity checks before it, in this process, grow with the batch
        started = time.monotonic()
        try:
            return real(geometries, token, **kwargs)
        finally:
            batch.append(time.monotonic() - started)

    monkeypatch.setattr(repair, "repair_polygons", timed)
    started = time.monotonic()
    with caplog.at_level(logging.WARNING, logger="coypu_io_mesh.repair"):
        results = repair.make_valid_polygons(slow, cap=100, method="structure")
    elapsed = time.monotonic() - started
    monkeypatch.undo()
    print(f"repair worker: the batch was dropped after {batch[0]:.2f} s ({elapsed:.2f} s with its checks)")
    assert results == [None] * len(slow)
    assert len(batch) == 1
    assert batch[0] < repair.BATCH_TIMEOUT_S + 0.5
    assert any(f"{len(slow)} invalid polygon(s)" in record.getMessage() for record in caplog.records)
    starts = repair._WORKER.starts
    result = repair.repair_polygons([_figure_eight(2000)], timeout_s=SMALL_S)
    assert result is not None and result[0] is not None and result[0].is_valid
    assert repair._WORKER.starts == starts + 1


@pytest.fixture(autouse=True)
def _stop_worker_between_tests():
    yield
    repair._WORKER.close()
