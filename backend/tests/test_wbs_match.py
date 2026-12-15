"""T-210 (ADR 0027 §6): a rule's match. A key the match gives must hold; a missing fact fails the key that
names it; a trailing `*` is a prefix of the item's name. A seeded run of 500 random subjects compares
`matches` with a plain reference reading of the same rule, for three seeds."""

from __future__ import annotations

import random

import pytest

from coypu_design.wbs.match import Match, matches, parse_match
from coypu_design.wbs.schema import MODES, STATUSES, STRUCTURE_KINDS
from coypu_kernel.messages import MessageError

KINDS = ("object", "generator", "structure", "alignment_design", "junction", "entity")
ITEMS = ("Rail_UIC60", "Rail_S49", "Signal_post_A", "Signal", "Sleeper", "")
CLASSES = ("IfcRail", "IfcRailway", "IfcBridge")
MATCH_KEYS = ("kind", "item", "ifc_class", "mode", "status", "structure_kind")


def test_an_unknown_key_is_refused_with_its_name():
    with pytest.raises(MessageError) as refused:
        parse_match({"colour": "red"})
    assert refused.value.key == "wbs.unknown_match_key"
    assert refused.value.message_args == {"name": "colour"}


def test_a_status_outside_the_allowed_values_is_refused():
    with pytest.raises(MessageError) as refused:
        parse_match({"status": ["draft"]})
    assert refused.value.key == "wbs.match_value"
    assert refused.value.message_args["name"] == "status"


def test_a_structure_kind_outside_the_allowed_values_is_refused():
    with pytest.raises(MessageError) as refused:
        parse_match({"structure_kind": "viaduct"})
    assert refused.value.key == "wbs.match_value"


def test_an_empty_match_matches_every_subject():
    assert matches(parse_match({}), {}) is True
    assert matches(parse_match({}), {"kind": "object"}) is True


def test_a_kind_list_holds_when_the_fact_is_one_of_its_values():
    match = parse_match({"kind": ["object", "generator"]})
    assert matches(match, {"kind": "generator"}) is True
    assert matches(match, {"kind": "structure"}) is False


def test_a_missing_fact_fails_the_key_that_names_it():
    assert matches(parse_match({"kind": "object"}), {}) is False
    assert matches(parse_match({"item": "Rail*"}), {}) is False
    assert matches(parse_match({"ifc_class": "IfcRail"}), {}) is False
    assert matches(parse_match({"structure_kind": "bridge"}), {}) is False
    assert matches(parse_match({"mode": ["heavy_rail"]}), {}) is False


def test_a_fact_of_the_wrong_type_fails():
    assert matches(parse_match({"item": "Rail*"}), {"item": 7}) is False
    assert matches(parse_match({"kind": "object"}), {"kind": ["object"]}) is False


def test_a_trailing_star_is_a_prefix_of_the_item_name():
    match = parse_match({"item": "Signal*"})
    assert matches(match, {"item": "Signal_post_A"}) is True
    assert matches(match, {"item": "Signal"}) is True
    assert matches(match, {"item": "Sig"}) is False


def test_an_item_without_a_star_is_an_exact_name():
    match = parse_match({"item": "Signal"})
    assert matches(match, {"item": "Signal"}) is True
    assert matches(match, {"item": "Signal_post_A"}) is False


def test_the_ifc_class_is_compared_exactly_and_not_as_a_prefix():
    match = parse_match({"ifc_class": "IfcRailway"})
    assert matches(match, {"ifc_class": "IfcRailway"}) is True
    assert matches(match, {"ifc_class": "IfcRailwayPart"}) is False


def test_the_quantity_key_is_parsed_and_its_refusal_belongs_to_the_rule_loader():
    assert parse_match({"quantity": "Cut*"}).quantity == "Cut*"


def _reference(match: Match, facts: dict[str, object]) -> bool:
    """A plain reading of the rule: each given key must hold; a missing fact fails its key."""

    def one_of(key: str, options: tuple[str, ...] | None) -> bool:
        if options is None:
            return True
        value = facts.get(key)
        return isinstance(value, str) and value in options

    def prefix_or_exact(key: str, pattern: str | None) -> bool:
        if pattern is None:
            return True
        value = facts.get(key)
        if not isinstance(value, str):
            return False
        if pattern.endswith("*"):
            return value.startswith(pattern[:-1])
        return value == pattern

    return (
        one_of("kind", match.kind)
        and prefix_or_exact("item", match.item)
        and (match.ifc_class is None or facts.get("ifc_class") == match.ifc_class)
        and one_of("mode", match.mode)
        and one_of("status", match.status)
        and (match.structure_kind is None or facts.get("structure_kind") == match.structure_kind)
    )


def _random_match(rng: random.Random) -> dict[str, object]:
    data: dict[str, object] = {}
    if rng.random() < 0.5:
        data["kind"] = rng.sample(KINDS, rng.randint(1, 2)) if rng.random() < 0.5 else rng.choice(KINDS)
    if rng.random() < 0.5:
        data["item"] = rng.choice(("Rail*", "Signal*", "Signal", "Rail_UIC60", "S*"))
    if rng.random() < 0.3:
        data["ifc_class"] = rng.choice(CLASSES)
    if rng.random() < 0.3:
        data["mode"] = rng.choice(tuple(MODES))
    if rng.random() < 0.3:
        data["status"] = [rng.choice(tuple(STATUSES))]
    if rng.random() < 0.3:
        data["structure_kind"] = rng.choice(tuple(STRUCTURE_KINDS))
    return data


def _random_facts(rng: random.Random) -> dict[str, object]:
    facts: dict[str, object] = {}
    if rng.random() < 0.9:
        facts["kind"] = rng.choice(KINDS)
    if rng.random() < 0.8:
        facts["item"] = rng.choice(ITEMS)
    if rng.random() < 0.6:
        facts["ifc_class"] = rng.choice(CLASSES)
    if rng.random() < 0.6:
        facts["mode"] = rng.choice(tuple(MODES))
    if rng.random() < 0.6:
        facts["status"] = rng.choice(tuple(STATUSES))
    if rng.random() < 0.6:
        facts["structure_kind"] = rng.choice(tuple(STRUCTURE_KINDS))
    return facts


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_matches_agrees_with_the_reference_on_500_seeded_subjects(seed):
    rng = random.Random(seed)
    for _ in range(500):
        match = parse_match(_random_match(rng))
        facts = _random_facts(rng)
        assert matches(match, facts) == _reference(match, facts), (match, facts)


@pytest.mark.parametrize("seed", [4, 5])
def test_a_given_key_with_no_fact_never_matches(seed):
    rng = random.Random(seed)
    for _ in range(500):
        match = parse_match(_random_match(rng))
        facts = _random_facts(rng)
        for key in MATCH_KEYS:
            if getattr(match, key) is not None and key not in facts:
                assert matches(match, facts) is False, (key, match, facts)
