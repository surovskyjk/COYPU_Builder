"""The project settings (ADR 0027 §5 and §6, T-210): the one mechanism for a project-level value.

A setting is a row of `project_setting`, written and undone through the change-set recorder by the command
`project.set_setting`. A key may be set only if it is named in `SETTINGS`, and each named key takes one kind
of value:
`sha256` is the SHA-256 of a definition the project holds, as 64 lower-case hexadecimal digits. A null value
removes
the row, so the setting takes its default. A new setting names its key here, with its kind, and nowhere else.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any, Final

from coypu_document.message_keys import MESSAGES
from coypu_kernel.messages import keyed

ACTIVE_WBS: Final = "wbs.active"
"""The active WBS template: the SHA-256 of its `definition` row (ADR 0027 §6)."""

SETTINGS: Final[Mapping[str, str]] = {
    ACTIVE_WBS: "sha256",
}
"""Each settable key and the kind of its value. `sha256` is 64 lower-case hexadecimal digits, or null."""

_SHA256: Final = re.compile(r"[0-9a-f]{64}")


def canonical_text(value: Any) -> str:
    """The JSON text a value is stored as: sorted keys, no spaces, no NaN."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def stored_text(key: str, value: Any) -> str | None:
    """The text a setting is stored as, or None when the value is null (the row is then removed). A key that
    `SETTINGS` does not name, or a value of the wrong kind, raises a keyed `MessageError`."""
    if key not in SETTINGS:
        raise keyed(MESSAGES, "setting.unknown_key", name=key)
    if value is None:
        return None
    if SETTINGS[key] == "sha256" and not (isinstance(value, str) and _SHA256.fullmatch(value)):
        raise keyed(
            MESSAGES, "setting.bad_value", name=key, expected="a SHA-256 as 64 hexadecimal digits, or null"
        )
    return canonical_text(value)


def value_of(text: str) -> Any:
    """The value a stored text holds."""
    return json.loads(text)
