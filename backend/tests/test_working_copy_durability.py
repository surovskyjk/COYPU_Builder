"""The working copy's commits without a disk flush each (T-267, acceptance criteria 1 to 3, ADR 0014 as
amended).

Both connections that commit to the working copy run with `synchronous=NORMAL`; the helper that opens them is
the only place in the packages that sets it. A commit made just before the process dies without closing
anything, as an app crash ends it, is read by the next connection.
"""

from __future__ import annotations

import pickle
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

from coypu_document import coypub, history
from coypu_document.working_copy import WorkingCopy
from fixtures.synthetic.project_wire import _document

NORMAL = 1
FULL = 2
CHILD_DEADLINE_S = 60.0  # a hang guard, unscaled
PACKAGES = Path(__file__).resolve().parents[1] / "packages"
_PRAGMA = re.compile(r"PRAGMA\s+synchronous", re.IGNORECASE)

_CRASHING_CHILD = """
import os
import pickle
import sys
from pathlib import Path

from coypu_document import history
from coypu_document.working_copy import WorkingCopy

working = WorkingCopy(Path(sys.argv[1]))
document = pickle.loads(Path(sys.argv[2]).read_bytes())
conn = working.open()
entry = history.Entry(1, "project.rename", "{}", "Rename", "2026-12-22T00:00:00+00:00", "app", None, "{}", 1)
working.write_all(conn, document, "2026-12-22T00:00:00+00:00", entry=entry)
sys.stdout.write(str(conn.execute("PRAGMA synchronous").fetchone()[0]))
sys.stdout.flush()
os._exit(0)
"""


def _fresh(tmp_path: Path) -> WorkingCopy:
    folder = tmp_path / "working"
    folder.mkdir()
    return WorkingCopy.fresh(folder, _document(), coypub.now_iso())


def _synchronous(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA synchronous").fetchone()[0])


def test_both_working_copy_connections_commit_with_synchronous_normal(tmp_path):
    working = _fresh(tmp_path)
    try:
        assert _synchronous(working.open()) == NORMAL
        other = working.connect()
        try:
            assert _synchronous(other) == NORMAL
        finally:
            other.close()
        plain = sqlite3.connect(working.path)
        try:
            assert _synchronous(plain) == FULL  # SQLite's default, which every other connection keeps
        finally:
            plain.close()
    finally:
        working.remove()


def test_the_working_copy_helper_is_the_only_place_that_sets_synchronous():
    found = sorted(
        f"{path.relative_to(PACKAGES).as_posix()}:{number}"
        for path in PACKAGES.rglob("*.py")
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if _PRAGMA.search(line)
    )
    assert len(found) == 1, found
    assert found[0].startswith("document/src/coypu_document/working_copy.py:"), found


def test_a_commit_made_just_before_an_app_crash_is_read_by_the_next_connection(tmp_path):
    working = _fresh(tmp_path)
    working.close()
    renamed = tmp_path / "renamed.pickle"
    renamed.write_bytes(pickle.dumps(_document(name="renamed before the crash")))
    child = subprocess.run(
        [sys.executable, "-c", _CRASHING_CHILD, str(working.path), str(renamed)],
        capture_output=True,
        text=True,
        timeout=CHILD_DEADLINE_S,
        check=False,
    )
    assert child.returncode == 0, child.stderr
    assert child.stdout == str(NORMAL)
    log = working.path.with_name(f"{working.path.name}-wal")
    assert log.stat().st_size > 0  # the commit is in the log: the child closed and checkpointed nothing
    conn = sqlite3.connect(working.path)
    try:
        assert conn.execute("SELECT name FROM project").fetchone()[0] == "renamed before the crash"
        assert [entry.command for entry in history.entries(conn)] == ["project.rename"]
    finally:
        conn.close()
    working.remove()
