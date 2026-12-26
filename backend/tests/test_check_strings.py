"""tools/check_strings.py finds user-visible text that bypasses tr() (ADR 0019, T-168).

Each test plants one source file under a temporary repository, runs the checker with an empty allow-list, and
reads the finding it reports (or the absence of one). The allow-list is exercised with an entry that excuses a
literal.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType

REPO = Path(__file__).resolve().parents[2]


def load_checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "check_strings_under_test", REPO / "tools" / "check_strings.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CHECKER = load_checker()


def plant(root: Path, source: str, name: str = "sample.gd") -> None:
    folder = root / "client" / "addons" / "coypu_shell" / "ui"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(source.encode("utf-8"))


def problems(root: Path, allow: list | None = None) -> list[str]:
    return CHECKER.check_root(root, allow=[] if allow is None else allow)


def test_a_literal_text_property_is_reported_in_each_user_position(tmp_path: Path) -> None:
    cases = {
        "text": 'func f() -> void:\n\tbutton.text = "Save"\n',
        "tooltip_text": 'func f() -> void:\n\tbutton.tooltip_text = "Open a file"\n',
        "title": 'func f() -> void:\n\tdialog.title = "Export"\n',
        "dialog_text": 'func f() -> void:\n\tdialog.dialog_text = "Close the project"\n',
        "placeholder_text": 'func f() -> void:\n\tline.placeholder_text = "Search"\n',
    }
    for name, source in cases.items():
        root = tmp_path / name
        plant(root, source)
        found = problems(root)
        assert found, f"{name} with a literal is not reported"
        assert "reaches a control" in found[0], found


def test_a_sentence_put_together_of_a_literal_and_a_translated_text_is_reported(tmp_path: Path) -> None:
    """T-315: "Ground " + tr("no ground data") reads as two languages in one line."""
    cases = {
        "before": 'func f() -> void:\n\tshow("ground", "Ground " + tr("no ground data"))\n',
        "after": 'func f() -> void:\n\tshow(tr("no ground data") + " below")\n',
        "static": 'func f() -> void:\n\tvar a := "Ground " + TranslationServer.translate("none")\n',
    }
    for name, source in cases.items():
        plant(tmp_path / name, source)
        assert len(problems(tmp_path / name)) == 1, name
    plant(tmp_path / "sign", 'func f() -> void:\n\tshow(tr("none") + " · " + name)\n')
    assert problems(tmp_path / "sign") == []


def test_a_status_line_is_a_user_position_and_another_signal_is_not(tmp_path: Path) -> None:
    plant(tmp_path / "status", 'func f() -> void:\n\tEventBus.status_message.emit("Saved %s." % name)\n')
    assert "reaches a control" in problems(tmp_path / "status")[0]
    plant(tmp_path / "other", 'func f() -> void:\n\tpicked.emit("Terrain")\n')
    assert problems(tmp_path / "other") == []


def test_the_texts_of_a_dialogs_buttons_are_reported(tmp_path: Path) -> None:
    plant(
        tmp_path,
        'func f() -> void:\n\tok_button_text = "Next"\n\tcancel_button_text = "Stop"\n'
        '\t_back = add_button("Back", false, &"back")\n',
    )
    assert len(problems(tmp_path)) == 3


def test_a_literal_in_a_user_call_is_reported(tmp_path: Path) -> None:
    plant(tmp_path, 'func f() -> void:\n\tpopup.add_item("Import", 1)\n')
    assert any("reaches a control" in line for line in problems(tmp_path))


def test_a_constant_that_feeds_a_control_is_reported_at_its_declaration(tmp_path: Path) -> None:
    plant(
        tmp_path,
        'const HINT := "Open a COYPU run to play it here"\n\nfunc f() -> void:\n\tlabel.text = HINT\n',
    )
    found = problems(tmp_path)
    assert any("holds untranslated text" in line for line in found), found


def test_a_translated_text_is_not_reported(tmp_path: Path) -> None:
    plant(
        tmp_path,
        'func f(name: String) -> void:\n\tbutton.text = tr("Save")\n'
        '\tdialog.dialog_text = tr("Save changes to %s?") % name\n'
        '\tdialog.title = tr_n("%s file", "%s files", 2) % "2"\n',
    )
    assert problems(tmp_path) == []


def test_a_percent_inside_tr_is_reported(tmp_path: Path) -> None:
    plant(tmp_path, 'func f(name: String) -> void:\n\tbutton.text = tr("Save %s" % name)\n')
    assert any("'%' inside tr()" in line for line in problems(tmp_path))


def test_a_non_literal_first_argument_of_tr_is_reported(tmp_path: Path) -> None:
    plant(tmp_path, "func f(key: String) -> void:\n\tbutton.text = tr(key)\n")
    assert any("takes a literal first argument" in line for line in problems(tmp_path))


def test_a_ribbon_style_command_label_is_reported(tmp_path: Path) -> None:
    plant(
        tmp_path,
        'static func commands() -> Array[Dictionary]:\n\treturn [{"id": "file.new", "label": "New"}]\n',
        "ribbon.gd",
    )
    assert any("reaches a control" in line for line in problems(tmp_path))


def test_a_literal_that_is_not_user_text_is_not_reported(tmp_path: Path) -> None:
    plant(
        tmp_path,
        'const ICON := "file_new"\nfunc f() -> void:\n\tvar key := "file.save"\n'
        '\tif key == "file.save":\n\t\tpass\n',
    )
    assert problems(tmp_path) == []


def test_an_allow_list_entry_excuses_a_literal_by_pattern(tmp_path: Path) -> None:
    plant(tmp_path, 'func f() -> void:\n\tdialog.title = "COYPU Builder"\n', "window.gd")
    assert problems(tmp_path) != []
    allow = [
        CHECKER.AllowEntry("literal", "client/addons/coypu_shell/ui/window.gd", re.compile("COYPU Builder"))
    ]
    assert problems(tmp_path, allow) == []


def test_the_shipped_allow_list_is_loaded_with_both_sections() -> None:
    entries = CHECKER.load_allow_list()
    sections = {entry.section for entry in entries}
    assert sections <= {"literal", "passthrough"}
    assert "literal" in sections


def test_a_static_function_translates_through_the_translation_server(tmp_path: Path) -> None:
    plant(
        tmp_path,
        "static func commands() -> Array[Dictionary]:\n"
        '\treturn [{"label": TranslationServer.translate("Save"), '
        '"tip": TranslationServer.translate("Save it")}]\n',
    )
    assert problems(tmp_path) == []


def test_a_static_translation_with_a_non_literal_argument_is_reported(tmp_path: Path) -> None:
    plant(tmp_path, "static func label(key: String) -> String:\n\treturn TranslationServer.translate(key)\n")
    assert any("takes a literal first argument" in line for line in problems(tmp_path))


def test_a_static_translation_with_a_percent_inside_is_reported(tmp_path: Path) -> None:
    plant(
        tmp_path,
        "static func label(name: String) -> String:\n"
        '\treturn TranslationServer.translate("Save %s" % name)\n',
    )
    assert any("'%' inside tr()" in line for line in problems(tmp_path))


def test_a_literal_tab_title_in_add_tab_is_reported(tmp_path: Path) -> None:
    plant(tmp_path, 'func f(panel: Control) -> void:\n\ttabs.add_tab("Layers", panel)\n')
    assert any("reaches a control" in line for line in problems(tmp_path))


def test_a_literal_in_set_item_text_is_reported(tmp_path: Path) -> None:
    plant(tmp_path, 'func f() -> void:\n\tlist.set_item_text(0, "Imported")\n')
    assert any("reaches a control" in line for line in problems(tmp_path))


def test_a_literal_in_set_tooltip_text_is_reported(tmp_path: Path) -> None:
    plant(tmp_path, 'func f() -> void:\n\titem.set_tooltip_text(0, "Open a file")\n')
    assert any("reaches a control" in line for line in problems(tmp_path))


def test_a_ribbon_tip_is_reported(tmp_path: Path) -> None:
    ribbon = (
        "static func commands() -> Array[Dictionary]:\n"
        '\treturn [{"id": "file.new", "tip": "Create a project"}]\n'
    )
    plant(tmp_path, ribbon, "ribbon.gd")
    assert any("reaches a control" in line for line in problems(tmp_path))


def test_a_ribbon_full_name_is_reported(tmp_path: Path) -> None:
    ribbon = (
        "static func commands() -> Array[Dictionary]:\n"
        '\treturn [{"id": "file.new", "full": "Open a project file"}]\n'
    )
    plant(tmp_path, ribbon, "ribbon.gd")
    assert any("reaches a control" in line for line in problems(tmp_path))


def test_a_const_that_feeds_a_tooltip_is_reported_at_its_declaration(tmp_path: Path) -> None:
    source = 'const TIP := "Save the run"\n\nfunc f() -> void:\n\titem.set_tooltip_text(0, TIP)\n'
    plant(tmp_path, source)
    found = problems(tmp_path)
    assert any("holds untranslated text" in line for line in found), found


def test_a_translated_tab_title_and_tip_pass(tmp_path: Path) -> None:
    plant(
        tmp_path,
        'func f(panel: Control) -> void:\n\ttabs.add_tab(tr("Layers"), panel)\n'
        '\titem.set_tooltip_text(0, tr("Open a file"))\n',
    )
    assert problems(tmp_path) == []


def test_the_repository_itself_has_no_untranslated_user_text() -> None:
    assert CHECKER.check_root(REPO) == []


def test_a_var_array_of_literal_tab_titles_fed_to_set_tab_title_is_reported(tmp_path: Path) -> None:
    source = (
        "func f(tabs: TabContainer) -> void:\n"
        '\tvar titles := ["Added", tr("Changed")]\n'
        "\tfor index in titles.size():\n"
        "\t\ttabs.set_tab_title(index, titles[index])\n"
    )
    plant(tmp_path, source)
    found = problems(tmp_path)
    assert any("titles holds untranslated text" in line for line in found), found


def test_a_const_array_of_literal_tab_titles_fed_to_add_tab_is_reported(tmp_path: Path) -> None:
    source = (
        'const TAB_TITLES := ["Added", "Changed"]\n\n'
        "func f(tabs: TabContainer, panel: Control) -> void:\n"
        "\ttabs.add_tab(TAB_TITLES[0], panel)\n"
    )
    plant(tmp_path, source)
    found = problems(tmp_path)
    assert any("TAB_TITLES holds untranslated text" in line for line in found), found


def test_a_translated_array_of_tab_titles_fed_to_set_tab_title_passes(tmp_path: Path) -> None:
    source = (
        "func f(tabs: TabContainer) -> void:\n"
        '\tvar titles := [tr("Added"), tr("Changed")]\n'
        "\tfor index in titles.size():\n"
        "\t\ttabs.set_tab_title(index, titles[index])\n"
    )
    plant(tmp_path, source)
    assert problems(tmp_path) == []
