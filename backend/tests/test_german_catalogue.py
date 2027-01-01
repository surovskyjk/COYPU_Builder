"""client/locale/de.po is a correct translation of the part of the template it holds (T-356)."""

from __future__ import annotations

import re

from test_czech_catalogue import CHECK, REPO, TEMPLATE

ENGINE = REPO / "client" / "locale" / "de_engine.po"
CZECH_ENGINE = REPO / "client" / "locale" / "cs_engine.po"
PARTIAL = """
# check: what the file's state is called
msgctxt "status"
msgid "Open"
msgstr "Offen"

msgid "%s file"
msgid_plural "%s files"
msgstr[0] "%s Datei"
msgstr[1] "%s Dateien"
"""


def partial_problems(catalogue: str) -> list[str]:
    return CHECK.problems_of(
        CHECK.parse(TEMPLATE), CHECK.parse(catalogue), CHECK.GERMAN_FORMS, complete=False
    )


def test_the_german_catalogue_has_no_fault_and_is_in_the_templates_order() -> None:
    template, catalogue = CHECK.read(CHECK.TEMPLATE), CHECK.read(CHECK.GERMAN)
    assert CHECK.problems_of(template, catalogue, CHECK.GERMAN_FORMS, complete=False) == []
    written = CHECK.GERMAN.read_bytes().decode("utf-8")
    assert written == CHECK.render(
        template, catalogue, CHECK.GERMAN_HEADER, CHECK.GERMAN_FORMS, complete=False
    )


def test_a_missing_text_is_no_fault_of_an_unfinished_catalogue_but_a_wrong_one_is() -> None:
    assert partial_problems(PARTIAL) == []
    assert partial_problems(PARTIAL.replace("%s Datei", "Datei", 1)) != []


def test_an_update_keeps_the_marks_and_leaves_out_what_is_not_translated() -> None:
    written = CHECK.render(
        CHECK.parse(TEMPLATE),
        CHECK.parse(PARTIAL),
        CHECK.GERMAN_HEADER,
        CHECK.GERMAN_FORMS,
        complete=False,
    )
    assert "# check: what the file's state is called\nmsgctxt" in written
    assert [entry.msgid for entry in CHECK.parse(written)] == ["Open", "%s file"]


def test_the_german_texts_use_german_quotation_marks_and_dashes() -> None:
    texts = [text for entry in CHECK.read(CHECK.GERMAN) for text in entry.forms.values()]
    assert [text for text in texts if re.search(r'["”’—]', text)] == []
    assert [text for text in texts if text.count("„") != text.count("“")] == []


def test_the_engines_texts_are_the_same_as_the_czech_ones() -> None:
    engine = CHECK.read(ENGINE)
    assert [entry.msgid for entry in engine] == [entry.msgid for entry in CHECK.read(CZECH_ENGINE)]
    assert [entry.msgid for entry in engine if not entry.forms.get(0)] == []
