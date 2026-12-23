"""Place labels (T-275): the spec of a `place_label`, a name shown in the 3D view, and its checks.

A label holds one line of text and an optional second line, a category, an anchor, its height above the
anchor, a colour of its own or none (the category's), an importance from 1 to 3 (3 is seen from farthest), and
the name of its layer. The anchor is a point of the project CRS (`WorldAnchor`), whose height is given or was
read from the ground when the label was placed, or a station and an offset on a design (`LrsAnchor`), whose
place follows the design.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Final

from coypu_design.message_keys import MESSAGES
from coypu_kernel.messages import MessageError, keyed
from coypu_model.anchor import LrsAnchor, Placement, WorldAnchor

KIND: Final = "place_label"
CATEGORIES: Final = ("place", "station", "stop", "structure", "road", "water", "note")
ABSOLUTE: Final = "absolute"
GROUND: Final = "ground"
HEIGHT_REFS: Final = (ABSOLUTE, GROUND)
"""What the height of a world anchor is: a given height, or the ground's under it when it was placed."""
MAX_TEXT_CHARS: Final = 80
MAX_LAYER_CHARS: Final = 100
DEFAULT_HEIGHT_M: Final = 8.0
MAX_HEIGHT_M: Final = 500.0
IMPORTANCES: Final = (1, 2, 3)
DEFAULT_IMPORTANCE: Final = 2
MAX_ABS_COORDINATE: Final = 1.0e8
_COLOUR = re.compile(r"#[0-9a-f]{6}")


@dataclass(frozen=True)
class PlaceLabel:
    text: str
    anchor: Placement
    category: str = "place"
    detail: str = ""  # the second line
    height_ref: str = ABSOLUTE  # of a world anchor; "absolute" for one on a design
    height_m: float = DEFAULT_HEIGHT_M  # the label above its anchor
    colour: str | None = None  # "#rrggbb"; None is the category's
    importance: int = DEFAULT_IMPORTANCE
    layer: str = ""


def _refuse(key: str, **args: Any) -> MessageError:
    return keyed(MESSAGES, key, **args)


def _record(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _refuse("place_label.not_record", name=name)
    return value


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _refuse("place_label.not_number", name=name)
    number = float(value)
    if not math.isfinite(number) or abs(number) > MAX_ABS_COORDINATE:
        raise _refuse("place_label.not_number", name=name)
    return number


def _line(value: Any, name: str, limit: int, *, allow_empty: bool) -> str:
    """One trimmed line of at most `limit` characters with no control character."""
    line = value.strip() if isinstance(value, str) else None
    if line is None or len(line) > limit or any(ord(c) < 32 or ord(c) == 127 for c in line):
        raise _refuse("place_label.bad_line", name=name, limit=limit)
    if not line and not allow_empty:
        raise _refuse("place_label.no_text")
    return line


def _anchor_of(value: Any) -> tuple[Placement, str]:
    raw = _record(value, "anchor")
    if raw.get("kind") == "lrs":
        design = raw.get("alignment_id")
        if not isinstance(design, str) or not design:
            raise _refuse("place_label.not_record", name="alignment_id")
        s, y, z = (_number(raw.get(name, 0.0), name) for name in ("s", "y", "z"))
        return LrsAnchor(design, s, y, z), ABSOLUTE
    if raw.get("kind") != "world":
        raise _refuse("place_label.bad_anchor")
    height_ref = raw.get("height_ref", ABSOLUTE)
    if height_ref not in HEIGHT_REFS:
        raise _refuse("place_label.bad_height_ref", value=str(height_ref))
    e, n, h = (_number(raw.get(name, 0.0), name) for name in ("e", "n", "h"))
    return WorldAnchor(e, n, h), height_ref


def label_of(data: Any) -> PlaceLabel:
    """The checked label of a JSON record (the wire's, or a row's), refused with a keyed `MessageError`."""
    raw = _record(data, "spec")
    category = raw.get("category", "place")
    if category not in CATEGORIES:
        raise _refuse("place_label.bad_category", category=str(category), choices=", ".join(CATEGORIES))
    importance = raw.get("importance", DEFAULT_IMPORTANCE)
    if isinstance(importance, bool) or importance not in IMPORTANCES:
        raise _refuse("place_label.bad_importance")
    height = _number(raw.get("height_m", DEFAULT_HEIGHT_M), "height_m")
    if not 0.0 <= height <= MAX_HEIGHT_M:
        raise _refuse("place_label.bad_height", limit=MAX_HEIGHT_M)
    colour = raw.get("colour")
    if colour is not None:
        colour = colour.lower() if isinstance(colour, str) else ""
        if not _COLOUR.fullmatch(colour):
            raise _refuse("place_label.bad_colour")
    anchor, height_ref = _anchor_of(raw.get("anchor"))
    return PlaceLabel(
        text=_line(raw.get("text"), "text", MAX_TEXT_CHARS, allow_empty=False),
        detail=_line(raw.get("detail", ""), "detail", MAX_TEXT_CHARS, allow_empty=True),
        category=category,
        anchor=anchor,
        height_ref=height_ref,
        height_m=height,
        colour=colour,
        importance=int(importance),
        layer=_line(raw.get("layer", ""), "layer", MAX_LAYER_CHARS, allow_empty=True),
    )


def anchor_data(label: PlaceLabel) -> dict[str, Any]:
    anchor = label.anchor
    if isinstance(anchor, LrsAnchor):
        return {
            "kind": "lrs",
            "alignment_id": str(anchor.alignment_id),
            "s": float(anchor.s),
            "y": float(anchor.y),
            "z": float(anchor.z),
        }
    return {
        "kind": "world",
        "e": float(anchor.e),
        "n": float(anchor.n),
        "h": float(anchor.h),
        "height_ref": label.height_ref,
    }


def label_data(label: PlaceLabel) -> dict[str, Any]:
    """The JSON record of a checked label, every field written, so it reads back as the same label."""
    return {
        "text": label.text,
        "detail": label.detail,
        "category": label.category,
        "anchor": anchor_data(label),
        "height_m": float(label.height_m),
        "colour": label.colour,
        "importance": label.importance,
        "layer": label.layer,
    }
