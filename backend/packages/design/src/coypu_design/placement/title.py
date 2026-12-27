"""The display title of an item or an assembly (T-289): `title {en, cs}`, one short text in each language of
the interface. The `name` stays the identity: a part, a rule and a project refer to it, and a title changes
nothing they find. The shipped definitions keep their titles in `titles.json` beside the catalogue and in
`packs/titles.json`, by name, so that a better wording moves no hash.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

MAX_TITLE_LENGTH: Final = 60
_TEXT: Final = {"type": "string", "minLength": 1, "maxLength": MAX_TITLE_LENGTH, "pattern": r"\S"}
TITLE_SCHEMA: Final[Mapping[str, Any]] = {
    "type": "object",
    "required": ["en", "cs"],
    "additionalProperties": False,
    "properties": {"en": _TEXT, "cs": _TEXT},
}


@dataclass(frozen=True)
class Title:
    en: str
    cs: str


def title_of(raw: Mapping[str, Any] | None) -> Title | None:
    return None if raw is None else Title(str(raw["en"]), str(raw["cs"]))
