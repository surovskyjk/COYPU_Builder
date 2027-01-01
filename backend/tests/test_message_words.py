"""T-305: no sentence a user reads names a method, a field or a key by its internal name.

A dotted or an underscored word in the English of a message, or of a client string, is an internal name:
"call project.new first" tells the user of the app nothing. The few that are right stand in `ALLOWED`, each
with why.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import gen_messages_doc  # noqa: E402
from coypu_server import plain_messages  # noqa: E402

WORD = re.compile(r"(?<![\w./{\\-])[A-Za-z][A-Za-z0-9]*(?:[._][A-Za-z0-9]+)+(?![\w}])")
FIELD = re.compile(r"\{[^}]*\}")

ALLOWED = {
    "e.g": "an abbreviation",
    "a.s.l": "an abbreviation, above sea level",
    "bcf.version": "a file of a BCF archive",
    "frame_000000.png": "the name of a rendered picture",
    "FID_ZBG": "an attribute of a data set",
    "COYPU_DATA": "an environment variable the user sets",
    # the user writes these words in a section's text, so the sentence names what to change
    "break_height": "a word of a section's fill rule",
    "lower_slope": "a word of a section's fill rule",
    "berm_every_m": "a word of a section's fill rule",
    "sleeper_volume": "a parameter of a section",
    # names the user types as examples, and the columns of a file the user writes
    "mast_height": "a parameter of an assembly",
    "wide_box": "an example of a name",
    "l_in": "a column of a point file",
    "l_out": "a column of a point file",
    "kind_in": "a column of a point file",
    "kind_out": "a column of a point file",
    "cant_mm": "a column of a point file",
    # the reader of these is an assistant that calls the tools by these names
    "checks_run": "a tool of the MCP server",
    "quantities_compute": "a tool of the MCP server",
}


def _words(sentence: str) -> set[str]:
    return set(WORD.findall(FIELD.sub("{}", sentence)))


def _client_strings() -> list[str]:
    text = (ROOT / "client/locale/coypu.pot").read_text("utf-8")
    return [
        re.sub(r'"\n"', "", body) for body in re.findall(r'^msgid(?:_plural)? "((?:.|\n")*?)"\n', text, re.M)
    ]


def test_no_message_and_no_client_string_names_an_internal_word() -> None:
    # `plain_messages` repeats word for word what older code still raises
    tables = [table for _package, table in gen_messages_doc._tables() if table != plain_messages.MESSAGES]
    sentences = {key: text for table in tables for key, text in table.items()}
    sentences |= {text: text for text in _client_strings()}
    assert len(sentences) > 3000
    found = {key: words for key, text in sentences.items() if (words := _words(text) - set(ALLOWED))}
    assert found == {}


def test_every_allowed_word_is_still_used() -> None:
    sentences = [text for _package, table in gen_messages_doc._tables() for text in table.values()]
    used = set().union(*map(_words, [*sentences, *_client_strings()]))
    assert sorted(set(ALLOWED) - used) == []


def test_the_rule_finds_a_method_and_a_field_and_passes_a_template_a_number_and_a_file_type() -> None:
    assert _words("no project open; call project.new first") == {"project.new"}
    assert _words("buffer_m must be above 0") == {"buffer_m"}
    assert _words("{alignment_id} is 3.5 m long, in a .glb file at EPSG:5514") == set()
