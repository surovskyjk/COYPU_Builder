"""T-224 A, round 3 item 4: the IFC export's model and write run in a child process (ADR 0003 addendum,
through `coypu_io_gis.jobs.run_job`). The event loop keeps answering while the export runs, and a cancel ends
the child within a second and leaves neither the target nor the temporary file.
"""

from __future__ import annotations

import asyncio
import threading
import time
from types import SimpleNamespace

import pytest

from coypu_kernel.cancel import Cancelled, CancelToken
from coypu_server import ifc_views
from quantity_support import build_kralupy

TIME = "2026-12-15T10:00:00"
LOOP_GAP_S = 0.2  # ADR 0003: the loop answers a ping within 200 ms
MIN_EXPORT_S = 5.0


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    built = build_kralupy(tmp_path_factory.mktemp("export_child"))
    try:
        yield built
    finally:
        built.close()


def _params(path):
    return {"path": str(path), "options": {"time": TIME}}


def test_a_cancelled_export_ends_within_a_second_and_leaves_no_file(model, tmp_path, monkeypatch):
    token = CancelToken()
    cancelled_at: list[float] = []
    monkeypatch.setattr(ifc_views, "_require_project", lambda session: model.project)
    monkeypatch.setattr(ifc_views, "_token", lambda: token)
    session = SimpleNamespace(gate=asyncio.Semaphore(1))
    out = tmp_path / "cancelled.ifc"

    def cancel() -> None:
        cancelled_at.append(time.perf_counter())
        token.cancel()

    timer = threading.Timer(3.0, cancel)
    timer.start()
    try:
        with pytest.raises(Cancelled):
            asyncio.run(ifc_views.handle_ifc_export(session, _params(out)))
        raised = time.perf_counter()
    finally:
        timer.cancel()
    assert cancelled_at, "the cancel was not sent"
    assert raised - cancelled_at[0] <= 1.0
    assert not out.exists()
    assert not list(tmp_path.glob("*.ifc.tmp"))


def test_the_loop_answers_while_a_long_export_runs(model, tmp_path, monkeypatch):
    monkeypatch.setattr(ifc_views, "_require_project", lambda session: model.project)
    session = SimpleNamespace(gate=asyncio.Semaphore(1))
    out = tmp_path / "answered.ifc"

    async def measure() -> tuple[float, float]:
        gaps: list[float] = []
        started = time.perf_counter()
        export = asyncio.ensure_future(ifc_views.handle_ifc_export(session, _params(out)))
        last = time.perf_counter()
        while not export.done():
            await asyncio.sleep(0.02)
            now = time.perf_counter()
            gaps.append(now - last)
            last = now
        await export
        return max(gaps, default=0.0), time.perf_counter() - started

    worst_gap, duration = asyncio.run(measure())
    assert duration >= MIN_EXPORT_S, "the export must be long enough to show the loop answers during it"
    assert worst_gap <= LOOP_GAP_S, worst_gap
    assert out.exists()
