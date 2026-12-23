"""The shipped items read beforehand (F429, F438, F448): the files are current, a prepared definition gives
the same item as its YAML, and any other text is read from its YAML."""

from __future__ import annotations

import importlib.util
import sys
from importlib import resources
from pathlib import Path

import pytest

from coypu_design.placement import assembly, item, prepared
from coypu_design.placement.assembly import assembly_of, load_any
from coypu_design.placement.errors import PlacementError
from coypu_design.placement.item import item_of, load_definition
from coypu_server.placement_catalogue import entry_of, shipped

TOOL = Path(__file__).parents[2] / "tools" / "gen_prepared_items.py"
ROOT = resources.files("coypu_design")


def _tool():
    spec = importlib.util.spec_from_file_location("gen_prepared_items", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _texts() -> list[tuple[str, str]]:
    folders = [folder for group in prepared.FILES.values() for folder in group]
    files = [path for folder in folders for path in (ROOT / folder).iterdir() if path.name.endswith(".yaml")]
    return [(path.name, path.read_bytes().decode("utf-8")) for path in files]


def test_the_prepared_files_hold_every_shipped_item_and_are_current():
    assert _tool().main(["--check"]) == 0, "run tools/gen_prepared_items.py after a change to an item"
    missing = [name for name, text in _texts() if prepared.find(text, shipped(), source=name) is None]
    assert missing == []


def test_a_prepared_definition_gives_what_its_yaml_gives():
    kinds = set()
    for name, text in _texts()[::9]:
        read = load_definition(text, source=name)
        made = item_of(read, text) if read.schema.kind == item.KIND else assembly_of(read, text)
        kinds.add(read.schema.kind)
        assert load_any(text, source=name, shipped=shipped()) == made, name
    assert item.KIND in kinds


def test_a_shipped_item_is_built_without_reading_its_yaml(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("the YAML was read")

    monkeypatch.setattr(item, "load", refuse)
    monkeypatch.setattr(prepared, "load", refuse)
    for name, text in _texts():
        assert entry_of(text, name).definition.source == name


def test_a_changed_text_is_read_from_its_yaml_and_refused_at_its_line():
    name, text = next((name, text) for name, text in _texts() if "coypu/item/1" in text)
    assert prepared.find(text + "# note\n", shipped(), source=name) is None
    with pytest.raises(PlacementError) as caught:
        load_any(text + "surprise: 1\n", source=name, shipped=shipped())
    assert caught.value.args_map["line"] == text.count("\n") + 1


def test_a_prepared_definition_reads_its_document_when_it_is_asked_for():
    name, text = _texts()[0]
    found = prepared.find(text, shipped(), source=name)
    read = load_definition(text, source=name)
    assert (found.schema, found.data) == (read.schema, read.data)
    assert found.document == read.document
    assert (found.prefix, found.suffix, found.layout) == (read.prefix, read.suffix, read.layout)
    first, second = found.data, found.data
    first["name"] = "changed"
    assert second["name"] != "changed"


def test_the_two_kinds_check_a_definition_that_was_not_prepared():
    name, text = next((name, text) for name, text in _texts() if "coypu/assembly/1" in text)
    read = load_definition(text, source=name)
    assert assembly.checked_data(read) == prepared.find(text, shipped(), source=name).data
