"""T-224 A, round 2 item 6: the junction solves of an IFC export run on the worker thread of the job, never
on the event loop (ADR 0013 §8). The handler reads the project's values on the loop and builds the view in the
job. The export itself is a child process (T-224 A round 3); here it runs in this process with a stub export.
"""

from __future__ import annotations

import asyncio
import threading
from types import SimpleNamespace

import pytest

from coypu_io_gis import jobs
from coypu_io_ifc import export as export_module
from coypu_io_ifc.export import ExportSummary, export_job
from coypu_server import ifc_view, ifc_views
from quantity_support import build_kralupy

TIME = "2026-12-15T10:00:00"


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    return build_kralupy(tmp_path_factory.mktemp("export_job"), catenary=None).project


def test_the_junction_solve_leaves_the_event_loop(project, tmp_path, monkeypatch):
    solver_threads: list[int] = []
    real_solve = ifc_view._solve_junctions

    def recording_solve(project_arg, variant):
        solver_threads.append(threading.get_ident())
        return real_solve(project_arg, variant)

    summaries: list[object] = []

    def fake_export(view, path, options, token=None, temporary=None):
        summaries.append(view)
        return ExportSummary(path=str(path), bytes=0, products=0)

    def in_process(target, args, deadline_s, label=None, token=None):
        # the child's target, run here: the view is the one the parent built, on the job's thread
        return export_job(*args)

    monkeypatch.setattr(ifc_view, "_solve_junctions", recording_solve)
    monkeypatch.setattr(ifc_views, "_require_project", lambda session: project)
    monkeypatch.setattr(export_module, "export", fake_export)
    monkeypatch.setattr(jobs, "run_job", in_process)
    session = SimpleNamespace(gate=asyncio.Semaphore(1))
    loop_thread = threading.get_ident()
    params = {"path": str(tmp_path / "out.ifc"), "options": {"time": TIME}}

    asyncio.run(ifc_views.handle_ifc_export(session, params))

    assert len(solver_threads) == 1
    assert solver_threads[0] != loop_thread
    assert len(summaries) == 1
