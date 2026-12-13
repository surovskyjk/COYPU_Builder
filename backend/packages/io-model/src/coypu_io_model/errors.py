"""The refusals of the model readers (T-192): a stable message key, its raw arguments and the English sentence
(ADR 0019).

A reader runs in the server's killable worker, a child process, and only a `ValueError`'s text crosses its
pipe. `refusal_text` writes a refusal as that text, and `refusal_of` reads it back in the parent. It accepts
only a known key and plain scalar arguments, so a child cannot make the parent show anything but a refusal.
"""

from __future__ import annotations

import json
import math
from typing import Final

PATH_OUTSIDE: Final = "model.path_outside"
MALFORMED: Final = "model.malformed"
TRUNCATED: Final = "model.truncated"
TOO_MANY_TRIANGLES: Final = "model.too_many_triangles"
BUFFERS_TOO_LARGE: Final = "model.buffers_too_large"
HIERARCHY_TOO_DEEP: Final = "model.hierarchy_too_deep"
ACCESSOR_RANGE: Final = "model.accessor_range"
INDEX_RANGE: Final = "model.index_range"
EXTENSION_UNSUPPORTED: Final = "model.extension_unsupported"
EMPTY: Final = "model.empty"
TOO_MANY_MATERIALS: Final = "model.too_many_materials"
NOT_FINITE: Final = "model.not_finite"
UP_AXIS: Final = "model.up_axis"
UNIT: Final = "model.unit"
FORMAT: Final = "model.format"
NOT_FOUND: Final = "model.not_found"
IFC_UNAVAILABLE: Final = "model.ifc_unavailable"
IFC_ELEMENT: Final = "model.ifc_element"
BLOB: Final = "model.blob"
LICENCE_REQUIRED: Final = "model.licence_required"
ATTRIBUTION_REQUIRED: Final = "model.attribution_required"
UNKNOWN_MODEL: Final = "model.unknown"
MISSING_BLOB: Final = "model.missing"
WORKER_FAILED: Final = "model.worker_failed"
READ_FAILED: Final = "model.read_failed"
ITEM_FIELD: Final = "model.item_field"
CREDIT_TOO_LONG: Final = "model.credit_too_long"

KEYS: Final = frozenset(
    {
        PATH_OUTSIDE,
        MALFORMED,
        TRUNCATED,
        TOO_MANY_TRIANGLES,
        BUFFERS_TOO_LARGE,
        HIERARCHY_TOO_DEEP,
        ACCESSOR_RANGE,
        INDEX_RANGE,
        EXTENSION_UNSUPPORTED,
        EMPTY,
        TOO_MANY_MATERIALS,
        NOT_FINITE,
        UP_AXIS,
        UNIT,
        FORMAT,
        NOT_FOUND,
        IFC_UNAVAILABLE,
        IFC_ELEMENT,
        BLOB,
    }
)
"""The keys a reader may raise, and so the only keys `refusal_of` accepts from a child."""

_PREFIX: Final = "coypu-model-refusal:"
_MAX_TEXT: Final = 4096


class ModelError(ValueError):
    """A model is refused. `key` is stable and `args` holds the raw values the sentence names."""

    def __init__(self, key: str, message: str, **args: str | int | float) -> None:
        super().__init__(message)
        self.key = key
        self.message = message
        self.args_map: dict[str, str | int | float] = dict(args)


def refusal_text(error: ModelError) -> str:
    """The text a child raises for `error`: one line of JSON behind a fixed prefix."""
    body = {"key": error.key, "message": error.message, "args": error.args_map}
    return _PREFIX + json.dumps(body, ensure_ascii=True, allow_nan=False, sort_keys=True)


def _scalar(value: object) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, float):
        return math.isfinite(value)
    return isinstance(value, int | str)


def refusal_of(text: str) -> ModelError | None:
    """The refusal a child's text carries, or None when the text is not one: an unknown key, a message that is
    not text, or arguments that are not plain scalars are all None."""
    if not text.startswith(_PREFIX) or len(text) > _MAX_TEXT:
        return None
    try:
        body = json.loads(text[len(_PREFIX) :])
    except ValueError:
        return None
    if not isinstance(body, dict) or set(body) != {"key", "message", "args"}:
        return None
    key, message, args = body["key"], body["message"], body["args"]
    if key not in KEYS or not isinstance(message, str) or not isinstance(args, dict):
        return None
    if not all(isinstance(name, str) and _scalar(value) for name, value in args.items()):
        return None
    return ModelError(key, message, **args)
