"""The working copy's commits without a disk flush each (T-267, acceptance criteria 1 to 3, ADR 0014 as
amended), and without SQLite's automatic checkpoint (T-271, acceptance criterion 1).

Both connections that commit to the working copy run with `synchronous=NORMAL` and `wal_autocheckpoint=0`; the
helper that opens them is the only place in the packages that sets either. A commit made just before the
process dies without closing anything, as an app crash ends it, is read by the next connection. Commits past
the old mark of 1000 pages copy nothing into the database; the idle checkpoint copies them, past the hard
bound as a `RESTART`, and Save and Close leave an empty log.
"""

from __future__ import annotations

import ast
import os
import pickle
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

from coypu_document import coypub, history, working_copy
from coypu_document.working_copy import CHECKPOINT_PAGES, WorkingCopy
from fixtures.synthetic.project_wire import _document

NORMAL = 1
FULL = 2
SQLITE_AUTOCHECKPOINT = 1000  # SQLite's default mark, which every other connection keeps
CHILD_DEADLINE_S = 60.0  # a hang guard, unscaled
PACKAGES = Path(__file__).resolve().parents[1] / "packages"
HELPER = PACKAGES / "document" / "src" / "coypu_document" / "working_copy.py"
_PRAGMAS = ("synchronous", "wal_autocheckpoint")
ROW_BYTES = 8000  # a row of two pages and a bit: a commit of three frames
ROWS_PAST_THE_MARK = 400  # about 1200 frames, past the old mark of 1000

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


def _autocheckpoint(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA wal_autocheckpoint").fetchone()[0])


def test_both_working_copy_connections_turn_the_automatic_checkpoint_off(tmp_path):
    working = _fresh(tmp_path)
    try:
        assert _autocheckpoint(working.open()) == 0
        other = working.connect()
        try:
            assert _autocheckpoint(other) == 0
        finally:
            other.close()
        plain = sqlite3.connect(working.path)
        try:
            assert _autocheckpoint(plain) == SQLITE_AUTOCHECKPOINT
        finally:
            plain.close()
    finally:
        working.remove()


def _helper_lines() -> range:
    tree = ast.parse(HELPER.read_text(encoding="utf-8"))
    (helper,) = (
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "_working_connection"
    )
    assert helper.end_lineno is not None
    return range(helper.lineno, helper.end_lineno + 1)


def test_the_working_copy_helper_is_the_only_place_that_sets_synchronous_and_the_autocheckpoint():
    helper = _helper_lines()
    for pragma in _PRAGMAS:
        pattern = re.compile(rf"PRAGMA\s+{pragma}\b", re.IGNORECASE)
        found = sorted(
            (path, number)
            for path in PACKAGES.rglob("*.py")
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
            if pattern.search(line)
        )
        names = [f"{path.relative_to(PACKAGES).as_posix()}:{number}" for path, number in found]
        assert len(found) == 1, (pragma, names)
        assert found[0][0] == HELPER and found[0][1] in helper, (pragma, names)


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


def _commit_rows(conn: sqlite3.Connection, rows: int) -> None:
    """`rows` commits of one row each, as many commands would make them."""
    conn.execute("CREATE TABLE IF NOT EXISTS bulk (data BLOB)")
    for _ in range(rows):
        conn.execute("INSERT INTO bulk (data) VALUES (?)", (os.urandom(ROW_BYTES),))


def _rows_in_the_database_alone(working: WorkingCopy, tmp_path: Path) -> int:
    """The rows of `bulk` that the database file holds by itself: a copy of it without its log."""
    alone = tmp_path / "alone.coypub"
    shutil.copyfile(working.path, alone)
    conn = sqlite3.connect(alone)
    try:
        return int(conn.execute("SELECT count(*) FROM bulk").fetchone()[0])
    finally:
        conn.close()


def test_commits_past_the_old_mark_copy_nothing_until_the_idle_checkpoint_copies_them(tmp_path):
    working = _fresh(tmp_path)
    try:
        _commit_rows(working.open(), ROWS_PAST_THE_MARK)
        state = working.wal_state()
        assert state.frames > CHECKPOINT_PAGES and state.backfilled == 0, state  # no commit checkpointed
        done = working.idle_checkpoint()
        assert done is not None and done.mode == "PASSIVE" and not done.busy, done
        assert done.copied == done.frames == state.frames, (done, state)
        assert working.wal_state().pending == 0
        assert _rows_in_the_database_alone(working, tmp_path) == ROWS_PAST_THE_MARK
        other = sqlite3.connect(working.path)
        try:
            assert other.execute("SELECT count(*) FROM bulk").fetchone()[0] == ROWS_PAST_THE_MARK
        finally:
            other.close()
    finally:
        working.remove()


def test_below_the_mark_and_after_close_the_idle_checkpoint_runs_nothing(tmp_path):
    working = _fresh(tmp_path)
    _commit_rows(working.open(), 10)
    assert 0 < working.wal_state().pending < CHECKPOINT_PAGES
    assert working.idle_checkpoint() is None
    working.close()
    assert working.idle_checkpoint() is None
    working.remove()


def test_past_the_hard_bound_the_idle_checkpoint_restarts_the_log(tmp_path, monkeypatch):
    monkeypatch.setattr(working_copy, "WAL_BOUND_PAGES", CHECKPOINT_PAGES + 100)
    modes: list[str] = []
    checkpoint = WorkingCopy._checkpoint

    def counted(self: WorkingCopy, mode: str):
        modes.append(mode)
        return checkpoint(self, mode)

    monkeypatch.setattr(WorkingCopy, "_checkpoint", counted)
    working = _fresh(tmp_path)
    try:
        conn = working.open()
        _commit_rows(conn, ROWS_PAST_THE_MARK)
        assert working.wal_state().frames >= working_copy.WAL_BOUND_PAGES
        done = working.idle_checkpoint()
        assert done is not None and done.mode == "RESTART" and not done.busy, done
        assert modes == ["PASSIVE", "RESTART"]
        _commit_rows(conn, 1)
        assert working.wal_state().frames < 10  # the next commit wrote the log from its start
        assert _rows_in_the_database_alone(working, tmp_path) == ROWS_PAST_THE_MARK
    finally:
        working.remove()


def _log_bytes(working: WorkingCopy) -> int:
    log = working.path.with_name(f"{working.path.name}-wal")
    return log.stat().st_size if log.exists() else 0


def test_save_leaves_the_working_copy_with_an_empty_log(tmp_path):
    working = _fresh(tmp_path)
    try:
        conn = working.open()
        _commit_rows(conn, 50)
        assert _log_bytes(working) > 0
        target = tmp_path / "saved.coypub"
        working.publish(target, "saved", coypub.now_iso())
        assert _log_bytes(working) == 0
        assert working.wal_state().frames == 0
        assert _rows_in_the_database_alone(working, tmp_path) == 50
        saved = sqlite3.connect(target)
        try:
            assert saved.execute("SELECT count(*) FROM bulk").fetchone()[0] == 50
        finally:
            saved.close()
    finally:
        working.remove()


def test_close_leaves_the_working_copy_with_an_empty_log_while_another_connection_is_open(tmp_path):
    working = _fresh(tmp_path)
    other = working.connect()  # still open, so closing the session's connection is not the last close
    try:
        _commit_rows(working.open(), 50)
        assert _log_bytes(working) > 0
        working.close()
        assert _log_bytes(working) == 0
        assert _rows_in_the_database_alone(working, tmp_path) == 50
    finally:
        other.close()
        working.remove()
