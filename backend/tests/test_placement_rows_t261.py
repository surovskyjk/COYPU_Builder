"""T-261's fields of the placement rows: a rule generator's support offsets per station range and its `avoid`
option, and an object's `text`, each kept through the row's text and refused when malformed. A row without
them reads as before, and its text is unchanged."""

from __future__ import annotations

import json

import pytest

from coypu_design.systems.engine import OffsetRange, RuleSpec, TrackRange
from coypu_document.placement_rows import (
    ObjectRecord,
    PlacementRowError,
    object_of,
    object_text,
    spec_of,
    spec_value,
)
from coypu_model.anchor import LrsAnchor

RULE = "a" * 64


def _spec(**extra: object) -> dict[str, object]:
    return {"kind": "rule", "rule": RULE, "tracks": [["d1", 0.0, 600.0]], "side": 1, **extra}


def test_offsets_and_avoid_survive_the_rows_text():
    spec = RuleSpec(
        RULE, (TrackRange("d1", 0.0, 600.0),), 1, None, (OffsetRange("d1", 400.0, 600.0, 4.5),), True
    )
    value = spec_value(spec)
    assert value["offsets"] == [["d1", 400.0, 600.0, 4.5]] and value["avoid"] is True
    assert spec_of(json.loads(json.dumps(value))) == spec


def test_a_rule_without_offsets_or_avoid_reads_as_before():
    spec = spec_of(_spec())
    assert spec.offsets == () and spec.avoid is False
    assert "offsets" not in spec_value(spec) and "avoid" not in spec_value(spec)


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ({"offsets": [["d1", 0.0, 1.0]]}, "the offsets are not a list of [design, s_from, s_to, offset]"),
        ({"offsets": "d1"}, "the offsets are not a list"),
        ({"avoid": "yes"}, "avoid is true or false"),
        ({"side": 2}, "the side is 1 or -1"),
        ({"tracks": [["d1", 0.0]]}, "the tracks are not a list of [design, s_from, s_to]"),
    ],
)
def test_a_malformed_rule_spec_is_refused(extra, message):
    with pytest.raises(PlacementRowError, match=message.replace("[", r"\[").replace("]", r"\]")):
        spec_of(_spec(**extra))


def _record(text: str) -> ObjectRecord:
    return ObjectRecord("g1", "b" * 64, "item", "post", LrsAnchor("d1", 1000.0, 2.5), text=text)


def test_an_objects_text_survives_its_row_and_an_empty_one_is_not_written():
    shown = object_text(_record("1.0"))
    assert json.loads(shown)["text"] == "1.0"
    assert object_of(shown).text == "1.0"
    plain = object_text(_record(""))
    assert "text" not in json.loads(plain)
    assert object_of(plain).text == ""


def test_an_objects_text_that_is_not_text_is_refused():
    value = json.loads(object_text(_record("1.0")))
    value["text"] = 7
    with pytest.raises(PlacementRowError, match="'text' is not text"):
        object_of(json.dumps(value))
