"""The built-in starter catalogue (T-191, ADR 0022 §3): the items and the assembly shipped in
`coypu_design.placement/catalogue`, read once, each as its `definition` record and its parsed definition.

They are original, procedural and CC0-1.0. A project that places one keeps its text in its own `definition`
table, so the file reopens with no catalogue installed.
"""

from __future__ import annotations

import threading
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

from coypu_design.placement import prepared
from coypu_design.placement.assembly import Definitions, load_any
from coypu_design.placement.item import Item
from coypu_document.definitions import DefinitionRecord, record_of

BUILTIN = "builtin"
PROJECT = "project"
SCHEMA_VERSION = "1"


@dataclass(frozen=True)
class Entry:
    record: DefinitionRecord
    definition: Definitions


@lru_cache(maxsize=1)
def shipped() -> Mapping[str, str]:
    """The prepared values of every item and assembly this release ships, by the hash of its text (T-288)."""
    root = resources.files("coypu_design")
    return {
        sha: line
        for name in prepared.FILES
        for sha, line in prepared.lines_of((root / name).read_text("utf-8"))
    }


def entry_of(text: str, source: str) -> Entry:
    """A definition from its text: parsed and checked (`PlacementError` with its key otherwise), and its
    record keyed by the SHA-256 of its UTF-8 bytes."""
    definition = load_any(text, source=source, shipped=shipped())
    kind = "item" if isinstance(definition, Item) else "assembly"
    return Entry(record_of(kind, definition.name, SCHEMA_VERSION, text), definition)


_LOCK = threading.Lock()
_BUILTIN: dict[str, Entry] | None = None


def builtin() -> dict[str, Entry]:
    """The starter catalogue by SHA-256, in the order of the files' names."""
    global _BUILTIN
    with _LOCK:
        if _BUILTIN is None:
            folder = resources.files("coypu_design.placement") / "catalogue"
            found: dict[str, Entry] = {}
            for path in sorted(folder.iterdir(), key=lambda item: item.name):
                if not path.name.endswith(".yaml"):
                    continue
                entry = entry_of(path.read_bytes().decode("utf-8"), path.name)
                found[entry.record.sha256] = entry
            _BUILTIN = found
        return _BUILTIN


def builtin_by_name(kind: str, name: str) -> Entry | None:
    for entry in builtin().values():
        if entry.record.kind == kind and entry.record.name == name:
            return entry
    return None
