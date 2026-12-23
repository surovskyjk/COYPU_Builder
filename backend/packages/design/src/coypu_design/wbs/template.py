"""A `coypu/wbs/1` template (ADR 0027 §6) and the effective WBS of an entity (contract 3 of T-210).

`load_template` reads a template through the definition language (`coypu_params`), so its caps, its banned
constructs and its schema hold. Then it checks what a schema cannot: the codes are unique, each child's code
starts with its parent's code and a dot, each rule names a node of the template, and no rule matches a
quantity. A refusal of these is a `WbsDefinitionError`, which names its key (ADR 0019), its line and its
column.

`Resolver` gives the effective code of each entity: its own explicit node, else the first rule of the template
whose match holds and whose code is a node of the project, else none (`unassigned`). The caller passes the
entity's `wbs_id` already resolved to its owner's, when the entity is generated (a mast of a generator, a leg
of a junction).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Final

from coypu_design.message_keys import MESSAGES
from coypu_design.wbs.match import Match, matches, parse_match
from coypu_design.wbs.schema import KIND, MAJOR, registry
from coypu_kernel.messages import MessageError, keyed
from coypu_params.errors import DefinitionError
from coypu_params.loader import Definition, load, locate
from coypu_params.schema import LazySchema

UNASSIGNED: Final = "unassigned"
EXPLICIT: Final = "explicit"
_REGISTRY: Final = LazySchema(registry)


class WbsDefinitionError(DefinitionError):
    """A template refused for a reason with a key. `key` names the sentence and `message_args` are its raw
    named values; the message is the English of that key, with the position in front (`source:line:column:
    message`)."""

    def __init__(self, source: str, line: int, column: int, error: MessageError) -> None:
        super().__init__(source, line, column, error.message)
        self.key = error.key
        self.message_args = dict(error.message_args)


@dataclass(frozen=True)
class TemplateNode:
    """One node of a template, in file order: its code, its name and the code of its parent (None for a top
    node)."""

    code: str
    name: str
    parent: str | None


@dataclass(frozen=True)
class TemplateRule:
    """One rule: the match, and the code of the node it assigns to."""

    match: Match
    code: str


@dataclass(frozen=True)
class WbsTemplate:
    """A loaded and checked `coypu/wbs/1`. `hash` is the SHA-256 of `text`, the key the project stores it
    under."""

    name: str
    nodes: tuple[TemplateNode, ...]
    rules: tuple[TemplateRule, ...]
    hash: str
    text: str
    source: str = "wbs"
    codes: frozenset[str] = field(default=frozenset())


def template_hash(text: str) -> str:
    """The SHA-256 of a template's text, as its UTF-8 bytes."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


_DIGITS: Final = re.compile(r"(\d+)")


def natural_key(code: str) -> tuple[tuple[int, int, str], ...]:
    """The sort key of a node code in its natural order: runs of digits compare by value, so `3.2` sorts
    before `3.10`, and a parent (`3`) before its children (`3.1`). Each part is `(0, number, "")` for digits
    and `(1, 0, text)` for text, so the parts of two codes always compare alike."""
    parts: list[tuple[int, int, str]] = []
    for piece in _DIGITS.split(code):
        if not piece:
            continue
        parts.append((0, int(piece), "") if piece.isdigit() else (1, 0, piece))
    return tuple(parts)


def _refuse(definition: Definition, path: tuple[str | int, ...], error: MessageError) -> WbsDefinitionError:
    line, column = locate(definition.document, path)
    return WbsDefinitionError(definition.source, line, column, error)


def _check_nodes(
    definition: Definition,
    nodes: list[Any],
    path: tuple[str | int, ...],
    parent: str | None,
    seen: dict[str, TemplateNode],
    out: list[TemplateNode],
) -> None:
    for index, node in enumerate(nodes):
        here = (*path, index)
        code = node["code"]
        if code in seen:
            raise _refuse(definition, (*here, "code"), keyed(MESSAGES, "wbs.duplicate_code", code=code))
        if parent is not None and not code.startswith(parent + "."):
            raise _refuse(
                definition,
                (*here, "code"),
                keyed(MESSAGES, "wbs.code_outside_parent", code=code, parent=parent),
            )
        found = TemplateNode(code, node["name"], parent)
        seen[code] = found
        out.append(found)
        _check_nodes(definition, node.get("children", []), (*here, "children"), code, seen, out)


def load_template(text: str, *, source: str = "wbs") -> WbsTemplate:
    """Read a template from `text`. Every refusal is a `DefinitionError`: the language's caps and banned
    constructs and the schema, unchanged; a refusal of the tree or the rules is a `WbsDefinitionError` with
    its
    key and position."""
    definition = load(text, source=source)
    if definition.schema.kind != KIND or definition.schema.major != MAJOR:
        line, column = locate(definition.document, ("schema",))
        error = keyed(MESSAGES, "wbs.not_a_template", schema=str(definition.schema))
        raise WbsDefinitionError(source, line, column, error)
    data = _REGISTRY.validate(definition)
    seen: dict[str, TemplateNode] = {}
    nodes: list[TemplateNode] = []
    _check_nodes(definition, data["nodes"], ("nodes",), None, seen, nodes)
    rules: list[TemplateRule] = []
    for index, rule in enumerate(data.get("rules", [])):
        here = ("rules", index)
        if "quantity" in rule["match"]:
            raise _refuse(definition, (*here, "match", "quantity"), keyed(MESSAGES, "wbs.match_quantity"))
        if rule["wbs"] not in seen:
            raise _refuse(definition, (*here, "wbs"), keyed(MESSAGES, "wbs.unknown_code", code=rule["wbs"]))
        try:
            match = parse_match(rule["match"])
        except MessageError as error:
            raise _refuse(definition, (*here, "match"), error) from error
        rules.append(TemplateRule(match, rule["wbs"]))
    return WbsTemplate(
        name=data["name"],
        nodes=tuple(nodes),
        rules=tuple(rules),
        hash=template_hash(text),
        text=text,
        source=source,
        codes=frozenset(seen),
    )


@dataclass(frozen=True)
class Subject:
    """An entity as the WBS sees it: its id, the explicit `wbs_id` (its own, or its owner's when it is
    generated), and its facts, the keys of `match` (`kind`, `item`, `ifc_class`, `mode`, `status`,
    `structure_kind`, `track_types`)."""

    id: str
    wbs_id: str | None
    facts: Mapping[str, object]


@dataclass(frozen=True)
class Assignment:
    """Where an entity is: its effective code (None when unassigned) and why (`explicit`, `rule <index>` or
    `unassigned`)."""

    code: str | None
    why: str


class Resolver:
    """The effective WBS for one project and one active template. `nodes` maps each node's id to its code.
    Build it once per request: each `assign` is then a few lookups and the rules' matches."""

    def __init__(self, nodes: Mapping[str, str], template: WbsTemplate | None) -> None:
        self._nodes = dict(nodes)
        self._codes = frozenset(self._nodes.values())
        self._rules = template.rules if template is not None else ()

    def assign(self, subject: Subject) -> Assignment:
        if subject.wbs_id is not None and subject.wbs_id in self._nodes:
            return Assignment(self._nodes[subject.wbs_id], EXPLICIT)
        for index, rule in enumerate(self._rules):
            if rule.code in self._codes and matches(rule.match, subject.facts):
                return Assignment(rule.code, f"rule {index}")
        return Assignment(None, UNASSIGNED)


def effective_wbs(entity: Subject, nodes: Mapping[str, str], template: WbsTemplate | None) -> str | None:
    """The code of the node an entity is in: its explicit node, else the first matching rule's, else None."""
    return Resolver(nodes, template).assign(entity).code
