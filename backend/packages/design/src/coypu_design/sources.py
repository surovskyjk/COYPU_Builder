"""Where a definition's values come from (ADR 0030): the optional top-level `sources:` map of the five kinds a
pack holds, `section/1`, `rules/1`, `item/1`, `assembly/1` and `layout/1`.

A key names a value the file defines. Each kind says which keys it knows (its loader calls `unknown_key` with
a predicate), and a key that names no value is refused with `sources.unknown_key` at its line. An entry is a
string, the reference, or a map with `ref`, `typical` and `note`; `typical: true` marks a value that no cited
source gives, which the app shows as typical. A map without `ref` must be typical.

The map is data only: no check reads it, and a file without it loads as before, its SHA-256 unchanged.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from coypu_design.message_keys import MESSAGES
from coypu_kernel.messages import MessageError, keyed
from coypu_params.errors import DefinitionError
from coypu_params.loader import locate

SOURCES_KEY: Final = "sources"
MAX_REF: Final = 200
MAX_NOTE: Final = 500
MAX_ENTRIES: Final = 1024
UNKNOWN_KEY: Final = "sources.unknown_key"
PATH_SEPARATOR: Final = "/"

SOURCES_SCHEMA: Final[Mapping[str, Any]] = {
    "type": "object",
    "maxProperties": MAX_ENTRIES,
    "propertyNames": {"minLength": 1, "maxLength": MAX_REF},
    "additionalProperties": {
        "anyOf": [
            {"type": "string", "minLength": 1, "maxLength": MAX_REF},
            {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "ref": {"type": "string", "minLength": 1, "maxLength": MAX_REF},
                    "typical": {"type": "boolean"},
                    "note": {"type": "string", "maxLength": MAX_NOTE},
                },
                "anyOf": [
                    {"required": ["ref"]},
                    {"required": ["typical"], "properties": {"typical": {"const": True}}},
                ],
            },
        ]
    },
}
"""The JSON Schema of a `sources:` map, the same in every kind's schema."""


@dataclass(frozen=True)
class Source:
    """One value's source: the reference (a document, its edition and the article, table, figure or annex),
    whether no cited source gives the value (`typical`), and a note."""

    ref: str = ""
    typical: bool = False
    note: str = ""


def read_sources(raw: Mapping[str, Any] | None) -> dict[str, Source]:
    """The entries of a schema-checked `sources:` map, by key, in the file's order."""
    out: dict[str, Source] = {}
    for name, entry in (raw or {}).items():
        if isinstance(entry, str):
            out[str(name)] = Source(ref=entry)
        else:
            out[str(name)] = Source(
                ref=str(entry.get("ref", "")),
                typical=bool(entry.get("typical", False)),
                note=str(entry.get("note", "")),
            )
    return out


def unknown_key(raw: Mapping[str, Any] | None, known: Callable[[str], bool]) -> str | None:
    """The first key of a `sources:` map that `known` refuses, or None."""
    for name in raw or {}:
        if not known(str(name)):
            return str(name)
    return None


def unknown_message(name: str) -> MessageError:
    """The keyed sentence of a key that names no value (`sources.unknown_key`)."""
    return keyed(MESSAGES, UNKNOWN_KEY, name=name)


def key_position(document: Any, name: str) -> tuple[int, int]:
    """The line and column of the key `name` of the `sources:` map."""
    return locate(document, (SOURCES_KEY, name), at_key=True)


class KeyedDefinitionError(DefinitionError):
    """A definition refused for a reason with a key (ADR 0019): `key` names the sentence and `message_args`
    holds its raw values; the message is the English, with the position in front."""

    def __init__(self, source: str, line: int, column: int, error: MessageError) -> None:
        super().__init__(source, line, column, error.message)
        self.key = error.key
        self.message_args = dict(error.message_args)


def path_exists(data: Any, path: Sequence[str]) -> bool:
    """Whether `path` (keys of maps, decimal indexes of lists) names a node of the plain `data`."""
    node = data
    for segment in path:
        if isinstance(node, Mapping) and segment in node:
            node = node[segment]
        elif isinstance(node, list) and segment.isdecimal() and int(segment) < len(node):
            node = node[int(segment)]
        else:
            return False
    return True


def field_path_known(data: Mapping[str, Any]) -> Callable[[str], bool]:
    """The keys an item, an assembly or a layout rule knows: the path the loader uses in its error messages,
    `/`-separated (`parameters/height`, `geometry/0/box/size`), naming a node of the file other than its
    `schema` and its `sources`."""

    def known(name: str) -> bool:
        path = name.split(PATH_SEPARATOR)
        if not path or any(not part for part in path) or path[0] in (SOURCES_KEY, "schema"):
            return False
        return path_exists(data, path)

    return known
