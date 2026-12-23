"""The titles of the shipped items and assemblies (T-289), read once from two tables beside them: the built-in
catalogue's `placement/titles.json` (`{name: {en, cs}}`) and the bundled packs' `packs/titles.json`, by pack.

They are found by the definition's name, so a project that keeps an older text of a shipped item shows its
title too, and a new wording moves no hash. A definition's own `title` wins over the tables. The tables are
JSON, because the restricted YAML of the definitions takes tens of milliseconds a file to read.
"""

from __future__ import annotations

import json
from functools import lru_cache
from importlib import resources
from importlib.resources.abc import Traversable
from typing import Any

from coypu_design.placement.assembly import Definitions
from coypu_design.placement.title import Title, title_of

BUILTIN_FOLDER = "placement"
PACKS_FOLDER = "packs"
FILE = "titles.json"


def _table(folder: str) -> dict[str, Any]:
    file: Traversable = resources.files("coypu_design") / folder / FILE
    return json.loads(file.read_bytes().decode("utf-8"))


@lru_cache(maxsize=1)
def builtin_titles() -> dict[str, Title]:
    """The title of each built-in definition, by its name."""
    found = {name: title_of(raw) for name, raw in _table(BUILTIN_FOLDER).items()}
    return {name: title for name, title in found.items() if title is not None}


@lru_cache(maxsize=1)
def pack_titles() -> dict[str, tuple[str, Title]]:
    """The bundled pack and the title of each definition the bundled packs ship, by its name."""
    found: dict[str, tuple[str, Title]] = {}
    for pack, items in _table(PACKS_FOLDER).items():
        for name, raw in items.items():
            title = title_of(raw)
            if title is not None:
                found[name] = (pack, title)
    return found


def title_for(definition: Definitions) -> Title | None:
    """What the interface calls `definition`: its own title, else the shipped one of its name, else None."""
    if definition.title is not None:
        return definition.title
    if definition.name in builtin_titles():
        return builtin_titles()[definition.name]
    return pack_titles().get(definition.name, ("", None))[1]


def pack_of(definition: Definitions) -> str:
    """The bundled pack that ships a definition of this name, or ""."""
    return pack_titles().get(definition.name, ("", None))[0]
