"""The keys of the sentences still raised as plain English (T-315): `coypu_server.plain_messages`."""

from __future__ import annotations

import ast
import re
from pathlib import Path

from coypu_protocol.codec import decode_frame
from coypu_server import app
from coypu_server.plain_messages import MESSAGES, recognised

REPO = Path(__file__).resolve().parents[2]
_FIELD = re.compile(r"\{[^{}]*\}")


def _template(node: ast.AST) -> str | None:
    """The text of a string or f-string with `{}` for every value; None for anything else."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
    return None


def test_every_template_still_matches_a_sentence_of_the_code() -> None:
    """A sentence that was reworded or keyed leaves its line here behind: the line is then corrected or
    removed. A constant of the code (a limit, a suffix) may stand where the template has a field."""
    sites: set[str] = set()
    for path in REPO.glob("backend/packages/*/src/**/*.py"):
        if path.name == "plain_messages.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            text = _template(node)
            if text and " " in text:
                sites.add(text)
    stale = [
        f"{key}: {english}"
        for key, english in MESSAGES.items()
        if _FIELD.sub("{}", english) not in sites
        and not any(re.fullmatch(".*".join(map(re.escape, _FIELD.split(english))), site) for site in sites)
    ]
    assert stale == []


def test_a_sentence_gives_its_key_and_its_raw_values() -> None:
    assert recognised("there is nothing to undo") == ("history.no_undo", {})
    assert recognised("no section is assigned at station 1234.5") == (
        "region.no_section",
        {"station": 1234.5},
    )
    assert recognised("PI 7 does not exist") == ("design.no_pi", {"pi": 7})
    assert recognised("the points moved to somewhere else") == ("", {})


def test_the_most_literal_template_wins() -> None:
    """Both "'{name}' is damaged: SQLite reports '{reason}'" and shorter ones could take the sentence."""
    key, args = recognised("'a.coypub' is damaged: SQLite reports 'row 3 missing from index'")
    assert (key, args) == ("open.damaged_reports", {"name": "a.coypub", "reason": "row 3 missing from index"})


def test_a_reason_that_is_a_sentence_brings_its_own_key() -> None:
    key, args = recognised("parameter 'w' of 'Track': unknown name 'q'")
    assert key == "section.parameter_wrong"
    assert args == {
        "name": "w",
        "section": "Track",
        "reason": "unknown name 'q'",
        "keyed": "formula.unknown_name",
    }


def test_an_unkeyed_refusal_leaves_the_server_with_its_key_and_its_english() -> None:
    message = "division by zero"
    frame = app._error_frame("r1", "object.place", "E_BAD_PARAMS", message)
    envelope, _blobs = decode_frame(frame)
    assert (envelope.error.key, envelope.error.message) == ("formula.division", "division by zero")
    keyed = decode_frame(app._error_frame("r1", "x", "E_BAD_PARAMS", message, key="own.key", args={"a": 1}))[
        0
    ]
    assert (keyed.error.key, keyed.error.args) == ("own.key", {"a": 1})
