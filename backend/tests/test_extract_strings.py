"""tools/extract_strings.py writes client/locale/coypu.pot from the tr() literals (ADR 0019, T-168)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[2]


def load_extractor() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "extract_strings_under_test", REPO / "tools" / "extract_strings.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


EXTRACT = load_extractor()


def plant(root: Path, source: str, name: str = "sample.gd") -> None:
    folder = root / "client" / "addons" / "coypu_shell" / "ui"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(source.encode("utf-8"))


def test_a_planted_literal_is_written_with_its_reference(tmp_path: Path) -> None:
    plant(tmp_path, 'func f() -> void:\n\tbutton.text = tr("Save the project")\n')
    text = EXTRACT.build_template(tmp_path, allow=[])
    assert 'msgid "Save the project"' in text
    assert "#: client/addons/coypu_shell/ui/sample.gd:2" in text


def test_a_plural_is_written_with_both_forms(tmp_path: Path) -> None:
    plant(tmp_path, 'func f(n: int) -> String:\n\treturn tr_n("%s file", "%s files", n) % n\n')
    text = EXTRACT.build_template(tmp_path, allow=[])
    assert 'msgid "%s file"\nmsgid_plural "%s files"\nmsgstr[0] ""\nmsgstr[1] ""' in text


def test_escapes_in_a_literal_are_written_as_gettext_escapes(tmp_path: Path) -> None:
    plant(tmp_path, 'func f() -> void:\n\tbutton.text = tr("Say \\"hi\\"\\nnow")\n')
    text = EXTRACT.build_template(tmp_path, allow=[])
    assert 'msgid "Say \\"hi\\"\\nnow"' in text


def test_a_non_literal_first_argument_is_an_error_unless_it_is_a_passthrough(tmp_path: Path) -> None:
    plant(tmp_path, "func f(key: String) -> void:\n\tbutton.text = tr(key)\n")
    with pytest.raises(EXTRACT.ExtractError, match="literal first argument"):
        EXTRACT.build_template(tmp_path, allow=[])
    allow = [
        EXTRACT.checker.AllowEntry(
            "passthrough", "client/addons/coypu_shell/ui/sample.gd", EXTRACT.re.compile("key")
        )
    ]
    text = EXTRACT.build_template(tmp_path, allow=allow)
    assert 'msgid "key"' not in text


def test_the_same_text_from_two_places_is_one_entry_with_two_references(tmp_path: Path) -> None:
    plant(tmp_path, 'func f() -> void:\n\tbutton.text = tr("Close")\n\tdialog.text = tr("Close")\n')
    text = EXTRACT.build_template(tmp_path, allow=[])
    assert text.count('msgid "Close"') == 1
    assert "#: client/addons/coypu_shell/ui/sample.gd:2 client/addons/coypu_shell/ui/sample.gd:3" in text


def test_the_template_is_the_same_on_every_build(tmp_path: Path) -> None:
    plant(tmp_path, 'func f() -> void:\n\tbutton.text = tr("Open")\n\tbutton.tooltip_text = tr("Save")\n')
    plant(tmp_path, 'func g() -> void:\n\ttitle = tr("Export")\n', "other.gd")
    assert EXTRACT.build_template(tmp_path, allow=[]) == EXTRACT.build_template(tmp_path, allow=[])


def test_check_fails_when_the_template_is_out_of_date(tmp_path: Path) -> None:
    plant(tmp_path, 'func f() -> void:\n\tbutton.text = tr("Open")\n')
    assert EXTRACT.main(["--root", str(tmp_path)]) == 0
    assert EXTRACT.main(["--check", "--root", str(tmp_path)]) == 0
    plant(tmp_path, 'func f() -> void:\n\tbutton.text = tr("Open")\n\tbutton.tooltip_text = tr("Save")\n')
    assert EXTRACT.main(["--check", "--root", str(tmp_path)]) == 1


def test_the_repository_template_is_up_to_date() -> None:
    assert EXTRACT.main(["--check"]) == 0
