"""The keyed sentences of io-drawings (ADR 0019, T-219 A).

Each key is a stable dotted name, its template holds the English, and its `{name}` fields are the named
arguments. A key is never reused for another meaning."""

from __future__ import annotations

from typing import Final

MESSAGES: Final[dict[str, str]] = {
    "drawing.pdf_unavailable": (
        "PDF output needs the optional reportlab, which is not installed: run uv sync --extra pdf"
    ),
    "drawing.cannot_write": "cannot write {path}: {reason}",
    "drawing.region_missing": "the viewport {viewport_id} has model items but no model region",
    "drawing.layer_unknown": "the layer {layer} is not a layer of the drawing style",
    "drawing.layer_conflict": "the layer {layer} is defined twice, with different pens",
    "drawing.linetype_conflict": "the line type {linetype} is defined twice, with different dashes",
    "drawing.symbol_unknown": "the symbol {name} is not in the drawing style's symbol library",
    "drawing.image_not_png": "the image {name} is not a PNG file",
    "drawing.png_dpi": "a picture of a sheet has {allowed} dots per inch, not {dpi}",
}
