"""The common property sets of design objects (D53, ADR 0014 §5, T-167 contract item 5).

Every design kind declares its property sets as data, in `KindProps`. Each kind also has the common sets: the
classification (code and system), the material, the manufacturer, the product type, and the free user
properties. A property set is a JSON object of `{key: value}`, where a value is text (at most 500 characters),
a finite number or a boolean. The free user properties live under the set `user`, with at most 200 keys that
match `KEY_PATTERN`. The validated set is stored as canonical JSON: sorted keys and no NaN.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from typing import Any

TEXT_MAX = 500
"""The longest text value, in characters."""
USER_MAX = 200
"""The most free user properties one object holds."""
USER_SET = "user"
"""The name of the free user property set."""
KEY_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$")
"""The keys of a free user property."""


@dataclass(frozen=True)
class PropSet:
    """A property set: its name, and the keys it declares. A free set (`user`) declares none and takes any key
    that matches `KEY_PATTERN`."""

    name: str
    fields: tuple[str, ...] = ()

    @property
    def free(self) -> bool:
        return self.name == USER_SET


@dataclass(frozen=True)
class KindProps:
    """The property sets a design kind declares, beside the common ones."""

    kind: str
    sets: tuple[PropSet, ...] = ()


COMMON_SETS: tuple[PropSet, ...] = (
    PropSet("classification", ("code", "system")),
    PropSet("material", ("name",)),
    PropSet("manufacturer", ("name",)),
    PropSet("product_type", ("name",)),
    PropSet(USER_SET),
)
"""The sets every design kind has (D53)."""

_DECLARED: dict[str, KindProps] = {}


class PropsRefusal(ValueError):
    """A property value the declaration does not accept. The message is one sentence naming the key and the
    rule it breaks."""


def declare(declaration: KindProps) -> None:
    """Declare the property sets of a design kind. A kind declared twice keeps the second declaration."""
    _DECLARED[declaration.kind] = declaration


def undeclare(kind: str) -> None:
    _DECLARED.pop(kind, None)


def sets_of(kind: str) -> tuple[PropSet, ...]:
    """The sets of a kind: the common ones, then the kind's own."""
    own = _DECLARED.get(kind)
    return COMMON_SETS + (own.sets if own is not None else ())


def _check_value(where: str, value: Any) -> Any:
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise PropsRefusal(f"'{where}' is not a finite number")
        return value
    if isinstance(value, str):
        if len(value) > TEXT_MAX:
            raise PropsRefusal(f"'{where}' is longer than {TEXT_MAX} characters")
        return value
    raise PropsRefusal(f"'{where}' must be text, a finite number or a boolean")


def validate(kind: str, props: Any) -> str:
    """The canonical JSON of a property value of `kind`. Raises `PropsRefusal` naming the first key that
    breaks a rule. The result is a JSON object of the sets, with sorted keys and no NaN."""
    if not isinstance(props, dict):
        raise PropsRefusal("props must be an object of property sets")
    sets = {item.name: item for item in sets_of(kind)}
    checked: dict[str, dict[str, Any]] = {}
    for set_name, values in props.items():
        declared = sets.get(set_name)
        if declared is None:
            raise PropsRefusal(f"'{set_name}' is not a property set of this kind")
        if not isinstance(values, dict):
            raise PropsRefusal(f"'{set_name}' must be an object of properties")
        if declared.free and len(values) > USER_MAX:
            raise PropsRefusal(f"'{set_name}' holds more than {USER_MAX} user properties")
        entries: dict[str, Any] = {}
        for key, value in values.items():
            where = f"{set_name}.{key}"
            if declared.free:
                if not KEY_PATTERN.match(key):
                    raise PropsRefusal(
                        f"'{where}' is not a valid key: start with a letter, then letters, digits, '_', '.' "
                        "or '-', at most 64 characters"
                    )
            elif key not in declared.fields:
                raise PropsRefusal(f"'{where}' is not a declared property of this kind")
            entries[key] = _check_value(where, value)
        checked[set_name] = entries
    return json.dumps(checked, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
