"""The example drawing set in Czech (T-315): its sheets hold no word of the English style, and the list of
definitions says the language of each built-in style and set."""

from __future__ import annotations

import re
from collections.abc import Iterator

import pytest

from coypu_drafting.definitions import BUILTIN_STYLES
from coypu_drafting.sets import BUILTIN_SETS, load_drawing_set
from coypu_io_drawings.catalogue import read_catalogue
from drawing_set_support import S_FROM, Scenario, build

LABEL = re.compile(r'^  ([a-z][\w.]*): "(.*)"$', re.MULTILINE)
WORD = re.compile(r"[A-Za-z]{4,}")


def _labels(style: str) -> dict[str, str]:
    text = read_catalogue(BUILTIN_STYLES[style])
    return dict(LABEL.findall(text[text.index("\nlabels:") :]))


def _words(text: str) -> set[str]:
    return set(WORD.findall(re.sub(r"\{[^}]*\}", " ", text)))


def _english_words() -> set[str]:
    """The words of the English labels and titles that no Czech one has."""
    english = {word for text in _labels("neutral").values() for word in _words(text)}
    czech = {word for text in _labels("neutral_cs").values() for word in _words(text)}
    english |= {word for sheet in _series("default") for word in _words(sheet)}
    return english - czech


def _series(name: str) -> list[str]:
    definition = load_drawing_set(read_catalogue(BUILTIN_SETS[name]), source=name)
    return [text for item in definition.series for text in (item.title, item.notes or "")]


@pytest.fixture(scope="module")
def scenario(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Scenario]:
    built = build(tmp_path_factory.mktemp("czech_drawing"))
    try:
        yield built
    finally:
        built.close()


def test_the_czech_set_has_the_sheets_of_the_english_one() -> None:
    def shape(name: str) -> list[tuple]:
        definition = load_drawing_set(read_catalogue(BUILTIN_SETS[name]), source=name)
        return [(item.kind, item.template, item.scale_n) for item in definition.series]

    assert shape("default_cs") == shape("default")
    assert not {word for text in _series("default_cs") for word in _words(text)} & _english_words()


def test_the_two_styles_have_the_same_labels() -> None:
    """The Czech style may name more: the words of the area codes, which the English shows as they are."""
    english, czech = _labels("neutral"), _labels("neutral_cs")
    assert set(english) <= set(czech)
    assert all(key.startswith(("area.", "legend.symbol.vpi")) for key in set(czech) - set(english))


def test_the_list_says_the_language_of_the_built_in_styles_and_sets(scenario: Scenario) -> None:
    listed = scenario.call("drawing.templates", {})["templates"]
    for kind in ("drawing_style", "drawing_set"):
        assert [item["language"] for item in listed if item["kind"] == kind and item["builtin"]] == [
            "en",
            "cs",
        ]
    assert {item["language"] for item in listed if item["kind"] == "sheet"} == {None}


def test_the_sheets_of_the_czech_set_hold_no_english_word(scenario: Scenario) -> None:
    made = scenario.call(
        "drawing.generate_set",
        {
            "drawing_set": "default_cs",
            "alignment": scenario.design_id,
            "s_from": S_FROM,
            "s_to": S_FROM + 1500.0,
            "index_sheet": True,
        },
    )
    shown: set[str] = set()
    for sheet_id in made["sheet_ids"]:
        shown |= {text["text"] for text in scenario.call("drawing.compose", {"sheet_id": sheet_id})["texts"]}
    assert any(text.startswith("Situace km ") for text in shown)
    assert any(text.startswith("Kolejové lože ") and text.endswith(" m²") for text in shown)
    assert any(text.startswith("Most ") and text.endswith(": bez zemních prací") for text in shown)
    assert "Bez názvu" in shown and "Untitled" not in shown
    english = _english_words()
    # names from the project's own data: the tracks, the sections in brackets, the junction and the variant
    names = re.compile(r"\(.*\)|^Track \d+|\bheavy_rail_turnout\w* \w+|^Base$")
    left = {text: found for text in shown if (found := _words(names.sub(" ", text)) & english)}
    assert left == {}
