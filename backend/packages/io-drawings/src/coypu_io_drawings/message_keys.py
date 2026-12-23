"""The keyed sentences of io-drawings (ADR 0019, T-219 A).

Each key is a stable dotted name, its template holds the English, and its `{name}` fields are the named
arguments. A key is never reused for another meaning."""

from __future__ import annotations

from typing import Final

from coypu_kernel.extras import SYNC_COMMAND

MESSAGES: Final[dict[str, str]] = {
    "drawing.pdf_unavailable": (
        f"PDF output needs the optional reportlab, which is not installed: run {SYNC_COMMAND}"
    ),
    "drawing.cannot_write": "cannot write {path}: {reason}",
    "drawing.region_missing": "the viewport {viewport_id} has model items but no model region",
    "drawing.layer_unknown": "the layer {layer} is not a layer of the drawing style",
    "drawing.layer_conflict": "the layer {layer} is defined twice, with different pens",
    "drawing.linetype_conflict": "the line type {linetype} is defined twice, with different dashes",
    "drawing.symbol_unknown": "the symbol {name} is not in the drawing style's symbol library",
    "drawing.image_not_png": "the image {name} is not a PNG file",
    # T-283: the model as one DXF
    "dxf_model.layer_name": (
        "'{name}' cannot be a DXF layer name: it is empty, too long, or has one of < > / \\ \" : ; ? * | = `"
    ),
    "dxf_model.layer_colour": "the layer '{name}' has the colour '{colour}', which is not #rrggbb",
    "dxf_model.layer_two_colours": "the layer '{name}' is given twice with different colours",
    "dxf_model.too_large": (
        "the model has {vertices} vertices, more than the limit of {limit}: choose a shorter range or fewer "
        "layers"
    ),
    "drawing.png_dpi": "a picture of a sheet has {allowed} dots per inch, not {dpi}",
}
