"""The export table (ADR 0028 §2, the T-231 contract A4): each export kind, its option type and its
function over the
in-process session.

An export reads the project the build made and writes a file the recipe names. Every export that a later
task adds
is one row here (`EXPORTS`), so the recipe runner and the CLI's `export` pick it up without code of their
own. The
functions call the export's own method on the session, which runs the same code the app runs."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Final

import msgspec


class LandxmlOptions(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    """`landxml`: the designs written as LandXML 1.2 (`design.export_landxml`)."""

    path: str
    design_ids: tuple[str, ...]
    krovak_tokens: str = "positive"


def _landxml(session: Any, options: LandxmlOptions) -> dict[str, Any]:
    return session.call(
        "design.export_landxml",
        {
            "design_ids": list(options.design_ids),
            "path": options.path,
            "krovak_tokens": options.krovak_tokens,
        },
    )


@dataclass(frozen=True)
class ExportSpec:
    """One row of the export table: the option type a recipe's export is checked against, and the function
    that
    writes the file over the in-process session."""

    kind: str
    options: type[msgspec.Struct]
    run: Callable[[Any, Any], dict[str, Any]]


EXPORTS: Final[dict[str, ExportSpec]] = {
    "landxml": ExportSpec("landxml", LandxmlOptions, _landxml),
}
"""The export kinds a recipe may name and the CLI's `export` may run. A row per export task (T-231 A)."""


class ExportOptionsError(ValueError):
    """The options of an export do not check against its type; the message says how."""


def options_of(kind: str, raw: Mapping[str, Any]) -> msgspec.Struct:
    """The options of export `kind` as its type checks them."""
    try:
        return msgspec.convert(dict(raw), EXPORTS[kind].options)
    except msgspec.ValidationError as error:
        raise ExportOptionsError(str(error)) from None
