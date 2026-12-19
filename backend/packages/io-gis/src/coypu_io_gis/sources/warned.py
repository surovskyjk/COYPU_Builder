"""Keyed import warnings (T-250, F214, ADR 0019).

Every warning a built-in importer returns is a `MessageRef`: its key, its raw named values and its English,
rendered from the key's template. `warned` renders from io-gis's table, `warned_in` from another package's. A
report's or an outcome's `warnings` keep the English (`texts`), and its `warning_refs` the references, so the
two lists stay parallel. A plugin reader may still give a bare sentence: `as_ref` gives it an unkeyed
reference.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from coypu_io_gis.message_keys import MESSAGES
from coypu_kernel.messages import render
from coypu_protocol.messages import MessageRef


def warned_in(table: Mapping[str, str], key: str, /, **args: Any) -> MessageRef:
    """The warning `key` of `table` with its named values; the English is the template filled with them."""
    return MessageRef(key=key, args=dict(args), message=render(table, key, args))


def warned(key: str, /, **args: Any) -> MessageRef:
    """The warning `key` of io-gis's table with its named values."""
    return warned_in(MESSAGES, key, **args)


def as_ref(warning: str | MessageRef) -> MessageRef:
    """A warning as a reference: a keyed one as it is, a bare sentence (a plugin's) with no key."""
    return warning if isinstance(warning, MessageRef) else MessageRef(key="", message=warning)


def texts(refs: Iterable[MessageRef]) -> tuple[str, ...]:
    """The English of each reference, in order."""
    return tuple(ref.message for ref in refs)


def reported(refs: Iterable[MessageRef]) -> dict[str, tuple[Any, ...]]:
    """An inspect report's `warnings` and `warning_refs`, parallel: `InspectReport(..., **reported(refs))`."""
    held = tuple(refs)
    return {"warnings": texts(held), "warning_refs": held}
