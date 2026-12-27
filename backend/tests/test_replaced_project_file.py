"""T-342: a save never overwrites a project file that another program has replaced, unless it is asked to. The
file is looked at when a save starts and right before the rename, and `project.file_state` tells the app."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

from coypu_document import coypub, file_stamp
from coypu_document.file_stamp import FileReplaced, SaveGuard
from coypu_document.working_copy import WorkingCopy
from fixtures.synthetic.project_wire import LAS_BOX, _doc_file, _write_las
from fixtures.synthetic.terrain import sample_irregular
from test_document_edits import Wire

NEW_FILE = b"another revision of the project"


async def _saved(target: Path) -> Wire:
    """A session whose project is saved to `target` and has an unsaved change since."""
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    await wire.ok("project.save", {"path": str(target)})
    await _change(wire)
    return wire


async def _change(wire: Wire, name: str = "Second") -> None:
    await wire.ok("variant.create", {"name": name})


def _replace(target: Path, body: bytes = NEW_FILE) -> str:
    """Puts another file in the place of `target`, as a launcher does, and returns its SHA-256."""
    other = target.with_name("incoming")
    other.write_bytes(body)
    os.replace(other, target)
    return hashlib.sha256(body).hexdigest()


async def _refused(wire: Wire, params: dict | None = None):
    reply, _blobs, _events = await wire.call("project.save", params)
    assert reply.type == "err"
    error = reply.error
    assert (error.code, error.key) == ("E_FILE_REPLACED", "project.file_replaced")
    return error


def _replace_during_the_save(monkeypatch, target: Path) -> None:
    real = coypub.sync_file

    def replaced_meanwhile(path):
        real(path)
        _replace(target)

    monkeypatch.setattr(coypub, "sync_file", replaced_meanwhile)


def _held(path):
    raise PermissionError(13, "Permission denied", str(path))


@pytest.mark.parametrize("by_path", [False, True])
async def test_a_replaced_file_is_not_overwritten(tmp_path, by_path):
    target = tmp_path / "line.coypub"
    wire = await _saved(target)
    found = _replace(target)
    before = await wire.ok("project.get")
    error = await _refused(wire, {"path": str(target)} if by_path else None)
    assert error.args == {"name": "line.coypub", "found": found}
    assert str(tmp_path) not in error.message
    assert target.read_bytes() == NEW_FILE
    assert not list(tmp_path.glob("*.tmp-*"))
    assert await wire.ok("project.get") == before and before["dirty"] is True


async def test_an_opened_file_that_was_replaced_is_not_overwritten(tmp_path):
    target = _doc_file(tmp_path, "opened.coypub")
    wire = Wire()
    await wire.ok("project.open", {"path": str(target)})
    await _change(wire)
    _replace(target)
    await _refused(wire)
    assert target.read_bytes() == NEW_FILE


async def test_a_file_replaced_after_the_open_read_it_is_noticed_at_the_save(tmp_path, monkeypatch):
    """The stamp is older than the copy, so a file put there right after the copy is another file."""
    target = _doc_file(tmp_path, "opened.coypub")
    real = WorkingCopy.from_file

    def replaced_after(source, folder):
        working = real(source, folder)
        _replace(target)
        return working

    monkeypatch.setattr(WorkingCopy, "from_file", replaced_after)
    wire = Wire()
    await wire.ok("project.open", {"path": str(target)})
    await _refused(wire)


async def test_a_file_that_cannot_be_read_is_refused_without_its_folder(tmp_path, monkeypatch):
    target = _doc_file(tmp_path, "held.coypub")
    monkeypatch.setattr(file_stamp, "take", _held)
    message = await Wire().refused("project.open", {"path": str(target)})
    assert message == "'held.coypub' cannot be opened: Permission denied"


async def test_a_file_held_by_its_writer_is_waited_for_and_then_refused(tmp_path, monkeypatch):
    target = tmp_path / "line.coypub"
    wire = await _saved(target)
    _replace(target)
    monkeypatch.setattr(coypub, "_REPLACE_RETRY_DELAYS_S", (0.0, 0.0))
    real, looks = file_stamp.look, []

    def held(path, known):
        looks.append(path)
        _held(path)

    monkeypatch.setattr(file_stamp, "look", held)
    message = await wire.refused("project.save")
    assert message == "could not save 'line.coypub': the file is in use by another program"
    assert len(looks) == 4  # when the save starts, and before each of the three attempts
    assert target.read_bytes() == NEW_FILE
    monkeypatch.setattr(file_stamp, "look", real)
    await _refused(wire)


async def test_a_project_with_linked_files_is_not_saved_over_a_replaced_file(tmp_path, monkeypatch):
    las = _write_las(tmp_path / "ground.las", sample_irregular(LAS_BOX, 25.0, seed=3))
    target = tmp_path / "line.coypub"
    wire = await _saved(target)
    settings = {"horizontal_crs": "EPSG:5514"}
    params = {"paths": [str(las)], "kind": "terrain", "settings": settings, "storage": "linked"}
    await wire.ok("import.run", params)
    found = _replace(target)
    assert (await _refused(wire)).args["found"] == found
    assert target.read_bytes() == NEW_FILE
    await wire.ok("project.save", {"overwrite": found})
    await _change(wire, "Third")
    await wire.ok("project.save")
    _replace(target)
    await _refused(wire)  # the save with links has kept a stamp too
    await wire.ok("project.save", {"overwrite": found})
    await _change(wire, "Fourth")
    _replace_during_the_save(monkeypatch, target)
    await _refused(wire)
    assert target.read_bytes() == NEW_FILE


async def test_a_file_replaced_while_the_save_runs_is_not_overwritten(tmp_path, monkeypatch):
    target = tmp_path / "line.coypub"
    wire = await _saved(target)
    _replace_during_the_save(monkeypatch, target)
    await _refused(wire)
    assert target.read_bytes() == NEW_FILE
    assert not list(tmp_path.glob("*.tmp-*"))


def test_the_file_is_looked_at_before_each_attempt_of_the_rename(tmp_path, monkeypatch):
    """On Windows the program that puts the new file there may hold it open at the first attempt."""
    target, temporary = tmp_path / "line.coypub", tmp_path / "temporary"
    target.write_bytes(b"old")
    temporary.write_bytes(b"mine")
    real = os.replace

    def held(source, destination):
        monkeypatch.setattr(os, "replace", real)
        _replace(target)
        raise PermissionError

    guard = SaveGuard(target, file_stamp.take(target))
    monkeypatch.setattr(os, "replace", held)
    with pytest.raises(FileReplaced):
        coypub.replace_file(temporary, target, guard.check)
    assert target.read_bytes() == NEW_FILE


async def test_overwrite_replaces_the_content_it_names_and_no_other(tmp_path):
    target = tmp_path / "line.coypub"
    wire = await _saved(target)
    first = _replace(target)
    assert (await _refused(wire)).args["found"] == first
    second = _replace(target, b"replaced once more")
    assert (await _refused(wire, {"overwrite": first})).args["found"] == second
    assert target.read_bytes() == b"replaced once more"
    assert (await wire.ok("project.save", {"overwrite": second}))["dirty"] is False
    await _change(wire, "Third")
    assert (await wire.ok("project.save"))["dirty"] is False
    assert (await wire.ok("project.file_state"))["state"] == "same"


async def test_the_same_content_is_the_same_file(tmp_path):
    target = tmp_path / "line.coypub"
    wire = await _saved(target)
    os.utime(target, ns=(1, 1))
    assert (await wire.ok("project.file_state"))["state"] == "same"
    await wire.ok("project.save")
    await _change(wire, "Third")
    _replace(target, target.read_bytes())
    assert (await wire.ok("project.file_state"))["state"] == "same"
    await wire.ok("project.save")


async def test_an_unchanged_file_is_not_read(tmp_path, monkeypatch):
    target = tmp_path / "line.coypub"
    target.write_bytes(b"content")
    known = file_stamp.take(target)
    monkeypatch.setattr(file_stamp, "take", lambda path: pytest.fail("the content was read"))
    assert file_stamp.look(target, known) is known


async def test_a_missing_file_is_written_again(tmp_path):
    target = tmp_path / "line.coypub"
    wire = await _saved(target)
    target.unlink()
    assert await wire.ok("project.file_state") == {"path": str(target), "state": "missing", "found": ""}
    await wire.ok("project.save")
    assert target.exists()


async def test_save_as_moves_the_look_to_the_new_file(tmp_path):
    first, second = tmp_path / "first.coypub", tmp_path / "second.coypub"
    wire = await _saved(first)
    _replace(first)
    second.write_bytes(b"the file dialog asked about this one")
    await wire.ok("project.save", {"path": str(second)})
    assert first.read_bytes() == NEW_FILE
    await _change(wire, "Third")
    await wire.ok("project.save")
    _replace(second)
    await _refused(wire)


async def test_a_reopened_file_is_the_new_one(tmp_path):
    target = tmp_path / "line.coypub"
    wire = await _saved(target)
    newer = _doc_file(tmp_path, "newer.coypub")
    os.replace(newer, target)
    await wire.ok("project.open", {"path": str(target)})
    await _change(wire)
    await wire.ok("project.save")


async def test_the_state_of_the_file(tmp_path, monkeypatch):
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    assert await wire.ok("project.file_state") == {"path": None, "state": "unsaved", "found": ""}
    target = tmp_path / "line.coypub"
    await wire.ok("project.save", {"path": str(target)})
    before = await wire.ok("project.get")
    assert await wire.ok("project.file_state") == {"path": str(target), "state": "same", "found": ""}
    found = _replace(target)
    assert await wire.ok("project.file_state") == {"path": str(target), "state": "replaced", "found": found}
    monkeypatch.setattr(file_stamp, "take", _held)
    assert (await wire.ok("project.file_state"))["state"] == "unknown"
    assert await wire.ok("project.get") == before


async def test_a_project_opened_for_reading_knows_that_its_file_was_replaced(tmp_path):
    target = _doc_file(tmp_path, "opened.coypub")
    wire = Wire()
    await wire.ok("project.open", {"path": str(target), "read_only": True})
    found = _replace(target)
    assert (await wire.ok("project.file_state"))["found"] == found


async def test_the_own_file_by_another_name_is_looked_at(tmp_path):
    target, link = tmp_path / "line.coypub", tmp_path / "link.coypub"
    wire = await _saved(target)
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("this system makes no symbolic links for the user")
    _replace(target)
    await _refused(wire, {"path": str(link)})


async def test_a_touched_file_is_read_once(tmp_path, monkeypatch):
    target = tmp_path / "line.coypub"
    wire = await _saved(target)
    os.utime(target, ns=(1, 1))
    assert (await wire.ok("project.file_state"))["state"] == "same"
    monkeypatch.setattr(file_stamp, "take", _held)
    assert (await wire.ok("project.file_state"))["state"] == "same"


async def test_a_save_during_the_look_is_no_replacement(tmp_path, monkeypatch):
    target = tmp_path / "line.coypub"
    wire = await _saved(target)
    old = wire.project.file_stamp
    await wire.ok("project.save")
    new = wire.project.file_stamp
    assert new.sha256 != old.sha256
    wire.project.file_stamp = old
    real = file_stamp.look

    def saved_meanwhile(path, known):
        found = real(path, known)
        wire.project.file_stamp = new
        return found

    monkeypatch.setattr(file_stamp, "look", saved_meanwhile)
    assert (await wire.ok("project.file_state"))["state"] == "same"
