"""T-210 (ADR 0014 §4): the WBS nodes and the project settings survive a save and a reopen. The
`project_setting` table is created with the first setting and is absent from a file that holds none, so a
file without settings opens and saves as it did before T-210."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from coypu_document import coypub
from coypu_document import settings as project_settings
from coypu_document.coypub import WbsRecord
from fixtures.synthetic.project_wire import _document

NODES = (
    WbsRecord("n-1", None, "1", "Earthworks"),
    WbsRecord("n-1-1", "n-1", "1.1", "Cut"),
    WbsRecord("n-10", None, "3.10", "Ten"),
)
ACTIVE = project_settings.canonical_text("a" * 64)


def _tables(path: Path) -> set[str]:
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    finally:
        conn.close()


def test_wbs_nodes_and_a_setting_are_read_back_as_they_were_written(tmp_path):
    target = tmp_path / "wbs.coypub"
    coypub.write_document(target, _document(wbs=NODES, settings={project_settings.ACTIVE_WBS: ACTIVE}))
    document = coypub.read_document(target)
    assert document.wbs == NODES
    assert document.settings == {project_settings.ACTIVE_WBS: ACTIVE}


def test_a_file_with_no_setting_has_no_settings_table(tmp_path):
    target = tmp_path / "plain.coypub"
    coypub.write_document(target, _document(wbs=NODES))
    assert "project_setting" not in _tables(target)
    document = coypub.read_document(target)
    assert document.wbs == NODES
    assert document.settings == {}


def test_a_file_with_a_setting_holds_the_settings_table(tmp_path):
    target = tmp_path / "setting.coypub"
    coypub.write_document(target, _document(settings={project_settings.ACTIVE_WBS: ACTIVE}))
    assert "project_setting" in _tables(target)


def test_a_file_with_no_wbs_and_no_setting_opens_with_both_empty(tmp_path):
    target = tmp_path / "empty.coypub"
    coypub.write_document(target, _document())
    assert "project_setting" not in _tables(target)
    document = coypub.read_document(target)
    assert document.wbs == ()
    assert document.settings == {}


def test_the_wbs_kind_is_a_definition_kind_the_document_holds():
    assert "wbs" in coypub.DOCUMENT_DEFINITION_KINDS
