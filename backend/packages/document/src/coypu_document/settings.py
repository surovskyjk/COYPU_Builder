"""The project settings (ADR 0027 §5 and §6, T-210): the one mechanism for a project-level value.

A setting is a row of `project_setting`, written and undone through the change-set recorder by the command
`project.set_setting`. A key may be set only if it is named in `SETTINGS`, and each named key takes one kind
of value: `sha256` is the SHA-256 of a definition the project holds, as 64 lower-case hexadecimal digits.
`utc` is an ISO 8601 date and time with its zone (T-234), stored in UTC with a trailing Z. `date` is an ISO
8601 calendar date (T-285). `choice` is one of the names `CHOICES` lists for its key (T-322). A null value
removes the row, so the setting takes its default. A new setting names its key here, with its kind, and
nowhere else.
"""

from __future__ import annotations

import json
import logging
import math
import re
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Any, Final

from coypu_document.message_keys import MESSAGES
from coypu_kernel.heights import implied
from coypu_kernel.messages import keyed

log = logging.getLogger(__name__)

ACTIVE_WBS: Final = "wbs.active"
"""The active WBS template: the SHA-256 of its `definition` row (ADR 0027 §6)."""

SUN_UTC: Final = "sun.utc"
"""The time the presentation look's sun is taken at (ADR 0025 §2, T-234). Unset, the default is the June
solstice of 2026 at 14:00 local standard time, computed from the project's longitude
(`kernel.sun.default_utc`)."""

ACTIVE_PRICELIST: Final = "pricelist.active"
"""The active price list: the SHA-256 of its `definition` row (ADR 0027 §5, T-212). Unset, no list is active,
and an estimate is refused."""

IMPORT_KINK_DEG: Final = "import.kink_deg"
"""The heading jump between two imported elements above which it is a kink, in degrees (T-256). Unset, it is
the derivation's default (`coypu_design.alignment.derive.DEFAULT_KINK_DEG`, 0.01°). The import, the
derivation and the check `alignment.heading_kink` read it."""

MATERIALS: Final = "materials.map"
"""The project's material overrides (T-278): a material name to the SHA-256 of its `definition` row. Unset,
every surface looks as it is built."""

MAX_KINK_DEG: Final = 10.0
MAX_MATERIAL_NAMES: Final = 256

RULES_DATE: Final = "rules.date"
"""The date the rule packs are read at (T-285), as `YYYY-MM-DD`: a limit a pack gives from a later date on is
not in force yet. Unset, it is the current date."""

HEIGHT_SYSTEM: Final = "heights.system"
"""The name of the height system the project's heights are in (T-309), such as `Bpv`. Unset, it is the one the
project's grid implies (`coypu_kernel.heights.implied`), or none. Setting it moves no height."""

MAX_NAME: Final = 64

FILL_FROM: Final = "measure.fill_from"
"""The ground a fill's volume is counted from (T-322): the original ground, or the ground after its topsoil is
taken off. It says which of the two volumes a corridor holds is the quantity; no corridor changes."""

BALLAST_SLEEPERS: Final = "measure.ballast_sleepers"
"""Whether a ballast bed's volume holds the space its sleepers take (T-322)."""

CHOICES: Final[Mapping[str, tuple[str, ...]]] = {
    FILL_FROM: ("original_ground", "stripped_ground"),
    BALLAST_SLEEPERS: ("included", "deducted"),
}
"""The values each `choice` setting takes, its default first."""

SETTINGS: Final[Mapping[str, str]] = {
    ACTIVE_WBS: "sha256",
    SUN_UTC: "utc",
    ACTIVE_PRICELIST: "sha256",
    IMPORT_KINK_DEG: "degrees",
    RULES_DATE: "date",
    MATERIALS: "materials",
    HEIGHT_SYSTEM: "name",
    FILL_FROM: "choice",
    BALLAST_SLEEPERS: "choice",
}
"""Each settable key and the kind of its value. `sha256` is 64 lower-case hexadecimal digits, or null.
`degrees` is a number above 0 and at most `MAX_KINK_DEG`. `date` is a calendar date, `YYYY-MM-DD`. `materials`
is a map of at most `MAX_MATERIAL_NAMES` material names, each to a `sha256`. `name` is a text of 1 to
`MAX_NAME` characters with no control character, its outer spaces taken off. `choice` is one of the names of
`CHOICES`."""

_SHA256: Final = re.compile(r"[0-9a-f]{64}")
MATERIAL_NAME: Final = re.compile(r"[^\x00-\x1f\x7f]{1,64}")
"""A material name: an item's, or an imported model's, whose author chose it."""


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
    if SETTINGS[key] == "utc":
        return canonical_text(_utc_text(key, value))
    if SETTINGS[key] == "degrees":
        return canonical_text(_degrees(key, value))
    if SETTINGS[key] == "date":
        return canonical_text(_date_text(key, value))
    if SETTINGS[key] == "name":
        return canonical_text(_name(key, value))
    if SETTINGS[key] == "materials":
        return _materials_text(key, value)
    if SETTINGS[key] == "choice" and value not in CHOICES[key]:
        expected = f"{' or '.join(CHOICES[key])}, or null"
        raise keyed(MESSAGES, "setting.bad_value", name=key, expected=expected)
    return canonical_text(value)


def _materials_text(key: str, value: Any) -> str | None:
    """The text of an override map; an empty map is no setting."""
    good = (
        isinstance(value, dict)
        and len(value) <= MAX_MATERIAL_NAMES
        and all(isinstance(name, str) and MATERIAL_NAME.fullmatch(name) for name in value)
        and all(isinstance(sha, str) and _SHA256.fullmatch(sha) for sha in value.values())
    )
    if not good:
        expected = "a map of material names to SHA-256 hashes, or null"
        raise keyed(MESSAGES, "setting.bad_value", name=key, expected=expected)
    return canonical_text(value) if value else None


def _name(key: str, value: Any) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not 0 < len(text) <= MAX_NAME or any(ord(char) < 32 or 0xD800 <= ord(char) < 0xE000 for char in text):
        expected = f"a name of 1 to {MAX_NAME} characters, or null"
        raise keyed(MESSAGES, "setting.bad_value", name=key, expected=expected)
    return text


def choice(settings: Mapping[str, str], key: str) -> str:
    """The value of the `choice` setting `key`: the project's, else its default. A stored value that is no
    choice of this version, such as one a later version wrote, is warned of and read as the default."""
    text = settings.get(key)
    if text is None:
        return CHOICES[key][0]
    value = value_of(text)
    if value in CHOICES[key]:
        return str(value)
    log.warning("the setting %s holds a value that is no choice of it: the default is taken", key)
    return CHOICES[key][0]


def height_system(settings: Mapping[str, str], epsg: int | None) -> str | None:
    """The name of the project's height system: the setting, else the one its grid implies, else None."""
    text = settings.get(HEIGHT_SYSTEM)
    return implied(epsg) if text is None else str(value_of(text))


def materials_map(settings: Mapping[str, str]) -> dict[str, str]:
    """The project's override map: a material name to the SHA-256 of the definition that stands in for it."""
    text = settings.get(MATERIALS)
    return {} if text is None else dict(value_of(text))


def _degrees(key: str, value: Any) -> float:
    """A number of degrees above 0 and at most `MAX_KINK_DEG`; anything else is refused with
    `setting.bad_value`."""
    number = value if isinstance(value, int | float) and not isinstance(value, bool) else None
    if number is None or not math.isfinite(number) or not 0.0 < number <= MAX_KINK_DEG:
        expected = "a number of degrees above 0 and at most 10, or null"
        raise keyed(MESSAGES, "setting.bad_value", name=key, expected=expected)
    return float(number)


def kink_deg(settings: Mapping[str, str]) -> float | None:
    """The kink threshold a project's settings hold (`import.kink_deg`); None when it is unset, so the
    default applies."""
    text = settings.get(IMPORT_KINK_DEG)
    return None if text is None else float(value_of(text))


def _date_text(key: str, value: Any) -> str:
    """A calendar date as `YYYY-MM-DD`; anything else is refused with `setting.bad_value`."""
    try:
        day = date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        day = None
    if day is None or day.isoformat() != value:
        raise keyed(MESSAGES, "setting.bad_value", name=key, expected="a date, such as 2026-06-21, or null")
    return day.isoformat()


def rules_date(settings: Mapping[str, str], today: date) -> date:
    """The date the rule packs are read at (`rules.date`), else `today`."""
    text = settings.get(RULES_DATE)
    return today if text is None else date.fromisoformat(value_of(text))


def _utc_text(key: str, value: Any) -> str:
    """The UTC text of an ISO 8601 date and time with its zone, `YYYY-MM-DDTHH:MM:SSZ`; a value with no zone,
    or one that is not a date and time, is refused with `setting.bad_value`."""
    expected = "an ISO 8601 date and time with its zone, such as 2026-06-21T13:00:00Z"
    try:
        moment = datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        moment = None
    if moment is None or moment.utcoffset() is None:
        raise keyed(MESSAGES, "setting.bad_value", name=key, expected=expected)
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def value_of(text: str) -> Any:
    """The value a stored text holds."""
    return json.loads(text)
