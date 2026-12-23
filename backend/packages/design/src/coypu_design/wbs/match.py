"""The `match` of a WBS rule and of a price item (ADR 0027 §2 and §5, contract 2 of T-210).

A match selects entities, and later quantity records, by their facts. Every key is optional, and every key
that is given must hold. `matches` is pure and total: a fact that is missing, or of the wrong type, makes the
key that names it fail, and never raises. `parse_match` reads a match written as a mapping (from a definition
file) and refuses each unknown key and each value of the wrong form, with a key (ADR 0019).

A text value may end with `*`, which matches any text that starts with the rest (`catenary_mast*`). A list
matches when the fact is one of its items.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from coypu_design.message_keys import MESSAGES
from coypu_design.rules.schema import MODES
from coypu_design.wbs.schema import MATCH_KEYS, STATUSES, STRUCTURE_KINDS
from coypu_kernel.messages import keyed

WILDCARD: Final = "*"
"""The suffix that makes a text value a prefix."""


@dataclass(frozen=True)
class Match:
    """A match. A key that is None is not given. `kind`, `mode` and `status` are tuples of the values one of
    which the fact must be; `item`, `track_type` and `quantity` may end with `*`."""

    kind: tuple[str, ...] | None = None
    item: str | None = None
    ifc_class: str | None = None
    mode: tuple[str, ...] | None = None
    status: tuple[str, ...] | None = None
    structure_kind: str | None = None
    track_type: str | None = None
    quantity: str | None = None


def _text_or_list(key: str, value: Any, allowed: tuple[str, ...] | None = None) -> tuple[str, ...]:
    """A value that is one text or a list of texts, each non-empty and, when `allowed` is given, one of it."""
    items: list[Any] = [value] if isinstance(value, str) else list(value) if isinstance(value, list) else []
    if not items or not all(isinstance(item, str) and item for item in items):
        raise keyed(MESSAGES, "wbs.match_value", name=key, expected="a text or a list of texts")
    if allowed is not None and any(item not in allowed for item in items):
        raise keyed(MESSAGES, "wbs.match_value", name=key, expected=f"one of {', '.join(allowed)}")
    return tuple(items)


def _text(key: str, value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise keyed(MESSAGES, "wbs.match_value", name=key, expected="a text")
    return value


def _one_of(key: str, value: Any, allowed: tuple[str, ...]) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise keyed(MESSAGES, "wbs.match_value", name=key, expected=f"one of {', '.join(allowed)}")
    return value


def parse_match(data: Mapping[str, Any]) -> Match:
    """The match a mapping names. An unknown key, or a value of the wrong form, raises a `MessageError` with
    its key and the named values (`key`, `expected`)."""
    if not isinstance(data, Mapping):
        raise keyed(MESSAGES, "wbs.match_value", name="match", expected="a mapping of match keys")
    for key in data:
        if key not in MATCH_KEYS:
            raise keyed(MESSAGES, "wbs.unknown_match_key", name=str(key))
    values: dict[str, Any] = {}
    if "kind" in data:
        values["kind"] = _text_or_list("kind", data["kind"])
    if "item" in data:
        values["item"] = _text("item", data["item"])
    if "ifc_class" in data:
        values["ifc_class"] = _text("ifc_class", data["ifc_class"])
    if "mode" in data:
        values["mode"] = _text_or_list("mode", data["mode"], MODES)
    if "status" in data:
        values["status"] = _text_or_list("status", data["status"], STATUSES)
    if "structure_kind" in data:
        values["structure_kind"] = _one_of("structure_kind", data["structure_kind"], STRUCTURE_KINDS)
    if "track_type" in data:
        values["track_type"] = _text("track_type", data["track_type"])
    if "quantity" in data:
        values["quantity"] = _text("quantity", data["quantity"])
    return Match(**values)


def _text_fact(value: object, pattern: str) -> bool:
    if not isinstance(value, str):
        return False
    if pattern.endswith(WILDCARD):
        return value.startswith(pattern[:-1])
    return value == pattern


def _any_of(values: object, pattern: str) -> bool:
    return isinstance(values, tuple) and any(_text_fact(value, pattern) for value in values)


def _in(value: object, options: tuple[str, ...]) -> bool:
    return isinstance(value, str) and value in options


def matches(match: Match, facts: Mapping[str, object]) -> bool:
    """Whether every key `match` gives holds for `facts`. A missing fact fails the key that names it."""
    if match.kind is not None and not _in(facts.get("kind"), match.kind):
        return False
    if match.item is not None and not _text_fact(facts.get("item"), match.item):
        return False
    if match.ifc_class is not None and facts.get("ifc_class") != match.ifc_class:
        return False
    if match.mode is not None and not _in(facts.get("mode"), match.mode):
        return False
    if match.status is not None and not _in(facts.get("status"), match.status):
        return False
    if match.structure_kind is not None and facts.get("structure_kind") != match.structure_kind:
        return False
    if match.track_type is not None and not _any_of(facts.get("track_types"), match.track_type):
        return False
    if match.quantity is not None and not _text_fact(facts.get("quantity"), match.quantity):
        return False
    return True
