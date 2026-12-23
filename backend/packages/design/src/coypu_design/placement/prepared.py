"""The shipped items and assemblies, read beforehand (F429, F438, F448).

A definition is YAML with the caps of ADR 0016, and the reader is pure Python: 40 to 90 ms an item, 7 s for
the starter catalogue and nearly as long for the largest bundled pack. Their texts never change in a release,
so `tools/gen_prepared_items.py` reads and checks them once and keeps the values beside them, by the SHA-256
of the text. The server reads those files and gives them to `load_any`, which reads any other text as before:
a changed or an imported file is never taken for a shipped one.

The YAML stays the source. A `Prepared` definition reads it when something asks for its document, and the
assembly editor always does.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from typing import Any, Final

from coypu_params.loader import Definition, load, parse_schema_id

FILES: Final = {
    "placement/prepared_items.json": ("placement/catalogue",),
    "packs/prepared_items.json": (
        "packs/cz_rail/items",
        "packs/cz_rail/assemblies",
        "packs/cz_street/items",
    ),
}
"""Each file of prepared values, and the folders of definitions it covers, both within `coypu_design`."""

_KEY_START: Final = 1
_KEY_END: Final = 65


class Prepared(Definition):
    """A definition whose values are known. `document` and what frames it are read on first use."""

    def __init__(self, text: str, source: str, line: str) -> None:
        self.source = source
        self._text = text
        self._line = line
        self._read: Definition | None = None
        self.schema = parse_schema_id(self.data["schema"])

    @property
    def data(self) -> dict[str, Any]:
        """A fresh copy of the values, as `Definition.data` gives one."""
        found = json.loads(self._line)
        if not isinstance(found, dict):
            raise TypeError("a definition document is a mapping")
        return found

    def _definition(self) -> Definition:
        if self._read is None:
            self._read = load(self._text, source=self.source)
        return self._read

    @property
    def document(self) -> Any:
        return self._definition().document

    @property
    def prefix(self) -> str:
        return self._definition().prefix

    @property
    def suffix(self) -> str:
        return self._definition().suffix

    @property
    def layout(self) -> tuple[int, int, int]:
        return self._definition().layout


def text_of(entries: Mapping[str, Mapping[str, Any]]) -> str:
    """The text of a file of prepared values: a JSON object with one definition a line, by its hash."""
    lines = [
        f'"{sha256}":{json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)}'
        for sha256, data in sorted(entries.items())
    ]
    return "{\n" + ",\n".join(lines) + "\n}\n"


def lines_of(text: str) -> Iterable[tuple[str, str]]:
    """Each hash of such a text with its values, still as JSON: a definition is decoded when asked for."""
    for line in text.splitlines():
        if line.startswith('"'):
            yield line[_KEY_START:_KEY_END], line[_KEY_END + 2 :].removesuffix(",")


def find(text: str, shipped: Mapping[str, str], *, source: str) -> Prepared | None:
    """The prepared definition of a shipped text, or None for any other text. `shipped` holds the pairs of
    `lines_of`."""
    try:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    except UnicodeEncodeError:
        return None
    line = shipped.get(digest)
    return None if line is None else Prepared(text, source, line)
