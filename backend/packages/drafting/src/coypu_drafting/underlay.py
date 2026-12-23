"""How a plan viewport draws the attached drawings of its `basemap_records` (T-283, contract 2).

A viewport's options hold scalars, so the choice is three of them:

- `basemap_layers`: JSON text, the drawing layers to draw by source id, `{"<id>": ["PLAN", "NAMES"]}`; a
  source it does not name is drawn whole;
- `basemap_colours`: `grey` (the pen of the style's `basemap` layer, the default) or `own`, the colours of the
  drawing;
- `basemap_weight`: a factor on that pen's width, `WEIGHT_RANGE`.

Each layer of a drawing has a layer of the sheet, `basemap.dxf.<name>` (`drawing_layer`), so a DXF or a PDF of
the sheet switches them one by one.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any, Final

from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.model import Pen

DRAWING_LAYER_PREFIX: Final = "basemap.dxf."
LAYERS_OPTION: Final = "basemap_layers"
COLOURS_OPTION: Final = "basemap_colours"
WEIGHT_OPTION: Final = "basemap_weight"
COLOUR_MODES: Final = ("grey", "own")
WEIGHT_RANGE: Final = (0.25, 8.0)
MAX_WIDTH_MM: Final = 5.0
LAYER_CHARACTERS: Final = 48
OTHER: Final = re.compile(r"[^a-z0-9_-]+")
PAPER_WHITE: Final = 230
"""A colour whose every part is at least this would vanish on paper: it is drawn black, as DXF colour 7 is."""


def drawing_layer(name: str) -> str:
    """The sheet's layer for the drawing layer `name`: its letters without accents, in lower case. A name that
    loses more than that keeps a short digest, so two names do not meet on one layer."""
    folded = unicodedata.normalize("NFKD", name.strip().lower())
    plain = "".join(char for char in folded if not unicodedata.combining(char))
    slug = OTHER.sub("_", plain)
    if slug != plain or len(slug) > LAYER_CHARACTERS or not slug:
        digest = hashlib.sha256(name.encode("utf-8", "replace")).hexdigest()[:6]
        slug = f"{slug[: LAYER_CHARACTERS - 7]}_{digest}"
    return DRAWING_LAYER_PREFIX + slug


def paper_colour(colour: tuple[int, int, int]) -> str:
    red, green, blue = (0, 0, 0) if min(colour) >= PAPER_WHITE else colour
    return f"#{red:02x}{green:02x}{blue:02x}"


@dataclass(frozen=True)
class Underlay:
    layers: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    own_colours: bool = False
    weight: float = 1.0
    unreadable: str = ""
    """The first option that cannot be read; it is taken as if it were absent."""

    def pen(self, style: DrawingStyle, layer: str, colour: str) -> Pen | None:
        """The pen of a line, or None for its layer's own pen."""
        own = self.own_colours and colour != ""
        if not layer.startswith(DRAWING_LAYER_PREFIX) or not (own or self.weight != 1.0):
            return None
        if not style.has_layer(layer):
            return None
        base = style.layer(layer).pen
        width = min(base.width_mm * self.weight, MAX_WIDTH_MM)
        return replace(base, width_mm=width, colour=colour if own else base.colour)


def underlay_of(options: Mapping[str, Any]) -> Underlay:
    """The underlay of a viewport's options."""
    unreadable = ""
    layers: dict[str, tuple[str, ...]] = {}
    text = options.get(LAYERS_OPTION, "")
    if text:
        try:
            found = json.loads(text)
            if not isinstance(found, dict) or not all(isinstance(names, list) for names in found.values()):
                raise ValueError(LAYERS_OPTION)
            layers = {str(key): tuple(str(name) for name in names) for key, names in found.items()}
        except (TypeError, ValueError, RecursionError):
            unreadable = LAYERS_OPTION
    mode = options.get(COLOURS_OPTION, COLOUR_MODES[0])
    if mode not in COLOUR_MODES:
        unreadable = unreadable or COLOURS_OPTION
    weight = options.get(WEIGHT_OPTION, 1.0)
    low, high = WEIGHT_RANGE
    if isinstance(weight, bool) or not isinstance(weight, (int, float)) or not math.isfinite(weight):
        weight, unreadable = 1.0, unreadable or WEIGHT_OPTION
    elif not low <= weight <= high:
        weight, unreadable = min(max(float(weight), low), high), unreadable or WEIGHT_OPTION
    return Underlay(layers, mode == "own", float(weight), unreadable)
