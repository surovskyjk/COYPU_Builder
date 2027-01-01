"""T-326: opening and closing projects leaves no objects, parsed files or folders behind in the backend."""

from __future__ import annotations

import asyncio
import gc
import os
import subprocess
import sys
from pathlib import Path

import pytest

from coypu_document import store
from coypu_protocol import paths
from coypu_server import handlers
from test_session_join import Link, _app, _close_all, server_url  # noqa: F401 (a fixture)

KRALUPY_XML = Path(__file__).parent / "fixtures" / "kralupy" / "kralupy_neratovice_092.xml"
KRALUPY_COYPU = KRALUPY_XML.with_suffix(".coypu")
WARM_UP = 2  # the first rounds load modules and fill caches of a fixed size
ROUNDS = 10
ALONE = "COYPU_TEST_ALONE"


async def _ok(link: Link, method: str, params: dict | None = None) -> dict:
    reply = await link.call(method, params)
    assert reply.type == "res", reply.error
    return reply.result


def _counts() -> tuple[int, int]:
    """The objects the collector follows, and the project states among them."""
    gc.collect()
    objects = gc.get_objects()
    return len(objects), sum(isinstance(each, handlers.ProjectState) for each in objects)


def test_opening_and_closing_leaves_nothing_behind():
    """The rounds run in a process of their own: what earlier tests left behind comes and goes in this one."""
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-k", "rounds", __file__]
    done = subprocess.run(
        command,
        env={**os.environ, ALONE: "1"},
        capture_output=True,
        timeout=300,
        encoding="utf-8",
        errors="replace",
    )
    assert done.returncode == 0 and "1 passed" in done.stdout, done.stdout + done.stderr


@pytest.mark.skipif(ALONE not in os.environ, reason="run by the test above, in a process of its own")
async def test_rounds_of_open_and_close_leave_the_counts_where_they_were(server_url, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv(paths.HOME_ENV, str(tmp_path / "home"))
    stack: list = []
    target = tmp_path / "line.coypub"
    try:
        app = await _app(server_url, stack)
        await _ok(app, "import.coypu", {"path": str(KRALUPY_COYPU)})
        await _ok(app, "project.save", {"path": str(target)})
        counts = []
        for _ in range(WARM_UP + ROUNDS):
            opened = await _ok(app, "project.open", {"path": str(target)})
            await _ok(app, "alignment.frame_table", {"alignment_id": opened["alignments"][0]["alignment_id"]})
            await _ok(app, "project.close", {"keep": False})
            app.events.clear()
            # The worker thread lets go of the closed project a moment after the reply is out.
            for _ in range(100):
                count = _counts()
                if count[1] == 0:
                    break
                await asyncio.sleep(0.05)
            counts.append(count)
        first, last = counts[WARM_UP - 1], counts[-1]
        assert last[1] == first[1], counts
        assert last[0] - first[0] < 5 * ROUNDS, counts
        registry = sys.modules.get("coypu_io_gis.sources.registry")
        assert registry is None or len(registry.PARSE_CACHE) == 0
        for _ in range(100):  # a folder goes in the background
            if not (left := [folder for folder in store.stores_root().iterdir() if folder.is_dir()]):
                break
            await asyncio.sleep(0.05)
        assert not left
    finally:
        await _close_all(stack)
