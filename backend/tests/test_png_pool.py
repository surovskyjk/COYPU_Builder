"""T-294, contract 2 (F446): the sheets of a set drawn as pictures in worker processes, with the calling
thread's bytes, one count of the sheets done, and no child left after a cancel, a failure or the end."""

from __future__ import annotations

import multiprocessing
import subprocess
import sys
import threading
import time
from multiprocessing.process import BaseProcess
from pathlib import Path as FilePath

import pytest

from coypu_drafting.model import Image
from coypu_io_drawings import png_pool
from coypu_io_drawings.fonts import load_font_metrics
from coypu_io_drawings.png import picture, write_png
from coypu_io_drawings.png_pool import worker_count
from coypu_io_mesh import repair
from coypu_kernel.cancel import Cancelled, CancelToken
from coypu_kernel.messages import MessageError
from test_jobs import _alive
from test_png_writer import composed, line
from timing_budget import timing_scale

pytest.importorskip("PIL.Image")
HANG_S = 120.0
CANCEL_S = 1.0


def drawing() -> list[BaseProcess]:
    """The children that draw. The mesh repair's worker, one long-lived child by design, may have been started
    by an earlier test and is none of them."""
    worker = repair.worker_pid()
    return [child for child in multiprocessing.active_children() if child.pid != worker]


def sheets(count: int) -> list:
    return [
        composed(line((10.0, 10.0), (20.0 + index, 50.0), (80.0, 10.0 + index))) for index in range(count)
    ]


def files(folder: FilePath) -> list[bytes]:
    return [path.read_bytes() for path in sorted(folder.iterdir(), key=lambda p: int(p.stem.split("-")[1]))]


def refused() -> object:
    """A sheet the writer cannot draw, in a child or in the calling thread: its picture is not one."""
    return composed(Image(frame=(30.0, 20.0, 50.0, 40.0), png=b"no picture", layer="thin"))


@pytest.mark.parametrize(
    ("count", "cores", "expected"),
    [(1, 16, 0), (2, 16, 0), (3, 16, 3), (50, 16, 4), (50, 5, 3), (50, 4, 2), (50, 3, 0), (50, 1, 0)],
)
def test_the_children_are_at_most_four_and_leave_two_cores(count, cores, expected):
    assert worker_count(count, cores) == expected


def test_the_children_write_the_bytes_of_the_calling_thread_in_the_sheets_order(tmp_path):
    metrics, given = load_font_metrics(), sheets(9)
    told: dict[int, list[int]] = {}
    for workers in (0, 3):
        folder = tmp_path / str(workers)
        folder.mkdir()
        told[workers] = []
        write_png(
            given,
            folder / "set.png",
            metrics=metrics,
            dpi=150,
            workers=workers,
            progress=told[workers].append,
        )
    assert files(tmp_path / "3") == files(tmp_path / "0")
    assert len(set(files(tmp_path / "3"))) == 9
    assert told[3] == told[0] == list(range(1, 10))
    assert drawing() == []


def test_the_children_draw_the_sheets_not_the_calling_thread():
    metrics, given = load_font_metrics(), sheets(4)

    def never(_sheet):
        raise AssertionError("the calling thread drew a sheet")

    found = png_pool.draw_all(given, metrics, 150, CancelToken(), never, workers=2)
    assert found == [picture(sheet, metrics, 150, CancelToken()) for sheet in given]


def test_a_cancel_ends_every_child_within_a_second_and_leaves_no_file(tmp_path):
    token = CancelToken()
    ended: list[tuple[float, BaseException]] = []
    drawn = threading.Event()

    def run() -> None:
        try:
            write_png(
                sheets(200),
                tmp_path / "set.png",
                metrics=load_font_metrics(),
                dpi=300,
                cancel=token,
                workers=3,
                progress=lambda _done: drawn.set(),
            )
        except BaseException as error:  # noqa: BLE001  (the test reads what it raised)
            ended.append((time.perf_counter(), error))

    worker = threading.Thread(target=run)
    worker.start()
    assert drawn.wait(HANG_S)
    children = drawing()
    assert children
    start = time.perf_counter()
    token.cancel()
    worker.join(HANG_S)
    ((at, error),) = ended
    assert isinstance(error, Cancelled)
    assert at - start <= CANCEL_S * timing_scale()
    assert drawing() == [] and not any(child.is_alive() for child in children)
    assert list(tmp_path.iterdir()) == []


def test_a_sheet_a_child_cannot_draw_gives_the_writers_own_refusal(tmp_path):
    given = [*sheets(3), refused()]
    raised = []
    for workers in (0, 2):
        with pytest.raises(Exception) as caught:
            write_png(given, tmp_path / "set.png", metrics=load_font_metrics(), dpi=150, workers=workers)
        raised.append((caught.type, str(caught.value)))
    assert raised[0] == raised[1]
    assert drawing() == [] and list(tmp_path.iterdir()) == []


def test_the_sheets_of_children_that_die_are_drawn_by_the_calling_thread(tmp_path):
    """Both children are killed after the first sheet; the set is still whole and in order."""
    metrics, given = load_font_metrics(), sheets(12)
    expected = [picture(sheet, metrics, 150, CancelToken()) for sheet in given]
    here: list[int] = []

    def kill(done: int) -> None:
        if done == 1:
            for child in drawing():
                child.kill()
                child.join()

    def draw(sheet):
        here.append(1)
        return picture(sheet, metrics, 150, CancelToken())

    found = png_pool.draw_all(given, metrics, 150, CancelToken(), draw, workers=2, progress=kill)
    assert found == expected
    assert here


def test_a_machine_that_starts_no_child_draws_the_set_itself(monkeypatch):
    def refuse(*_args):
        raise OSError("no more processes")

    monkeypatch.setattr(png_pool, "_Worker", refuse)
    metrics, given = load_font_metrics(), sheets(4)
    found = png_pool.draw_all(
        given, metrics, 150, CancelToken(), lambda s: picture(s, metrics, 150, CancelToken()), workers=2
    )
    assert len(found) == 4


PARENT = """
import multiprocessing, os, sys
from coypu_io_drawings.fonts import load_font_metrics
from coypu_io_drawings.png_pool import _Worker

if __name__ == "__main__":
    workers = [_Worker(load_font_metrics(), 150) for _ in range(2)]
    for worker in workers:
        assert worker.read() == b"ready"
    print(*(worker.process.pid for worker in workers), flush=True)
    os._exit(1)
"""


def test_a_parent_that_dies_leaves_no_child(tmp_path):
    """The parent ends with no clean-up while its children wait for a sheet; they end by themselves."""
    script = tmp_path / "parent.py"
    script.write_bytes(PARENT.encode())
    done = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=HANG_S)
    pids = [int(word) for word in done.stdout.split()]
    assert len(pids) == 2, done.stderr
    limit = time.monotonic() + 10.0 * timing_scale()
    while any(_alive(pid) for pid in pids) and time.monotonic() < limit:
        time.sleep(0.05)
    assert not any(_alive(pid) for pid in pids)


def test_another_resolution_is_refused_before_a_child_starts(tmp_path, monkeypatch):
    monkeypatch.setattr(png_pool, "_Worker", lambda *_args: pytest.fail("a child was started"))
    with pytest.raises(MessageError):
        write_png(sheets(4), tmp_path / "set.png", metrics=load_font_metrics(), dpi=301, workers=2)
