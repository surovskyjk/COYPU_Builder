"""client/locale/cs.po is a complete translation of the template, and the check sees each fault (T-307)."""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[2]
ENGINE = REPO / "client" / "locale" / "cs_engine.po"


def load_checker() -> ModuleType:
    path = REPO / "tools" / "check_catalogue.py"
    spec = importlib.util.spec_from_file_location("check_catalogue_under_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CHECK = load_checker()
TEMPLATE = """
msgid "Saved %s"
msgstr ""

msgid "Open"
msgstr ""

msgctxt "status"
msgid "Open"
msgstr ""

msgid "%s file"
msgid_plural "%s files"
msgstr[0] ""
msgstr[1] ""

msgid "{a} and {b}\\n"
msgstr ""
"""
COMPLETE = """
msgid "Saved %s"
msgstr "Uloženo %s"

msgid "Open"
msgstr "Otevřít"

msgctxt "status"
msgid "Open"
msgstr "Otevřeno"

msgid "%s file"
msgid_plural "%s files"
msgstr[0] "%s soubor"
msgstr[1] "%s soubory"
msgstr[2] "%s souborů"

msgid "{a} and {b}\\n"
msgstr "{b} a {a}\\n"
"""


def problems(catalogue: str) -> list[str]:
    return CHECK.problems_of(CHECK.parse(TEMPLATE), CHECK.parse(catalogue))


def test_the_czech_catalogue_translates_every_entry_of_the_template() -> None:
    template, catalogue = CHECK.read(CHECK.TEMPLATE), CHECK.read(CHECK.CZECH)
    assert len(template) > 3000
    assert CHECK.problems_of(template, catalogue) == []


def test_the_czech_catalogue_is_in_the_templates_order() -> None:
    template, catalogue = CHECK.read(CHECK.TEMPLATE), CHECK.read(CHECK.CZECH)
    assert CHECK.CZECH.read_bytes().decode("utf-8") == CHECK.render(template, catalogue)


def test_a_complete_catalogue_has_no_problem() -> None:
    assert problems(COMPLETE) == []


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ('msgid "Saved %s"\nmsgstr "Uloženo %s"\n', "", "missing: 'Saved %s'"),
        ('"Otevřeno"', '""', "not translated: 'Open' (status)"),
        ('msgstr[2] "%s souborů"\n', "", "not translated: '%s file'"),
        ('"Uloženo %s"', '"Uloženo"', "other placeholders: 'Saved %s'"),
        ('"%s soubory"', '"%d soubory"', "other placeholders: '%s file'"),
        ('"{b} a {a}\\n"', '"{b} a {c}\\n"', "other placeholders: '{a} and {b}"),
        ('"{b} a {a}\\n"', '"{b} a {a}"', "other line breaks or outer spaces: '{a} and {b}"),
        ('msgid "Open"\nmsgstr "Otevřít"', 'msgid "Shut"\nmsgstr "Zavřít"', "left over: 'Shut'"),
    ],
)
def test_each_fault_is_named(old: str, new: str, problem: str) -> None:
    assert old in COMPLETE
    assert any(found.startswith(problem) for found in problems(COMPLETE.replace(old, new, 1)))


def test_an_update_keeps_what_is_translated_and_leaves_new_entries_empty() -> None:
    template = CHECK.parse(TEMPLATE + '\nmsgid "New one"\nmsgstr ""\n')
    updated = CHECK.parse(CHECK.render(template, CHECK.parse(COMPLETE + '\nmsgid "Gone"\nmsgstr "Pryč"\n')))
    assert CHECK.problems_of(template, updated) == ["not translated: 'New one'"]


def test_the_czech_texts_use_czech_quotation_marks_and_dashes() -> None:
    texts = [text for entry in CHECK.read(CHECK.CZECH) for text in entry.forms.values()]
    assert [text for text in texts if re.search(r'["”’—]', text)] == []
    assert [text for text in texts if text.count("„") != text.count("“")] == []


def test_the_engines_texts_are_translated_once() -> None:
    engine = CHECK.read(ENGINE)
    template = {entry.key for entry in CHECK.read(CHECK.TEMPLATE)}
    assert engine
    assert [entry.msgid for entry in engine if entry.key in template] == []
    assert [entry.msgid for entry in engine if not entry.forms.get(0)] == []
