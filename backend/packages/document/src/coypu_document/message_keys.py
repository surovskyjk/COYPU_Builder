"""The keyed sentences of coypu_document (ADR 0019, T-210): the refusals of a project setting.

Each key is a stable dotted name and its template holds the English of the sentence; `{name}` fields are the
named arguments, with raw values. The server sends them on the wire through
`coypu_server.message_keys.refusal`.
"""

from __future__ import annotations

from typing import Final

MESSAGES: Final[dict[str, str]] = {
    "setting.unknown_key": "'{name}' is not a project setting",
    "setting.bad_value": "the project setting '{name}' takes {expected}",
    "sheet.row_shape": "the sheet row is not valid: {what}",
}
