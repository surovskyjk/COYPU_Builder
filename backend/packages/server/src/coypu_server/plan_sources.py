"""The sources a plan draws beneath its design (T-259): `base_map_sources` and `basemap_records`.

`held_sources` reads, on the event loop, the sources a sheet's plan viewports name: an imagery source as its
layers (`layer_for_payload`, which touch no network until they render) with its attribution, and a base-map
source as its records, without the layers the user hid. `PlanSources` draws them on the composition's worker
thread: an imagery source over the box at print resolution, at most `MAX_SIDE_PX` a request (a WMS layer
splits a larger box itself), within `SHEET_DEADLINE_S` for every source of the sheet together. A source whose
requests fail, or that the deadline cuts off, gives no image, so the sheet renders without it. An overlay (the
cadastral map) is an RGBA image on the style layer `basemap.cadastre`, other imagery an RGBA image on
`basemap`. The records of a `cuzk-parcels` source are the parcels' boundaries on `basemap.parcels` and their
numbers on `basemap.parcel_numbers`; a drawing's records go on a layer for each of its layers
(`coypu_drafting.underlay`, T-283), and a viewport may choose among them. On paper the overlay is drawn as the
service gives it, not at the opacity the 3D view uses.
"""

from __future__ import annotations

import math
import time
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

import numpy as np

from coypu_drafting.underlay import drawing_layer, paper_colour
from coypu_drafting.view import PlanImagery, PlanRecords, PlanRecordText
from coypu_io_gis.imagery import layer_for_payload
from coypu_io_gis.imagery.basemap import rgba_png
from coypu_io_gis.providers.cuzk_parcels import BOUNDARY_LAYER, NUMBER_LAYER
from coypu_io_gis.providers.cuzk_parcels import FORMAT_ID as PARCELS_FORMAT
from coypu_kernel.imagery import is_overlay
from coypu_model.basemap import BaseMapPolyline, BaseMapText
from coypu_model.sources import SourceKind

SHEET_DEADLINE_S: Final = 60.0
MAX_SIDE_PX: Final = 4096
OVERLAY_LAYER: Final = "basemap.cadastre"
IMAGERY_LAYER: Final = "basemap"
PARCEL_LAYERS: Final[Mapping[str, str]] = {
    BOUNDARY_LAYER: "basemap.parcels",
    NUMBER_LAYER: "basemap.parcel_numbers",
}
IMAGERY_OPTION: Final = "base_map_sources"
RECORDS_OPTION: Final = "basemap_records"
_clock = time.monotonic


def option_ids(options: Sequence[Mapping[str, Any]], name: str) -> tuple[str, ...]:
    """The source ids the viewports' option `name` lists, each once: comma-separated text (a sheet row's
    options hold scalars) or a list."""
    found: list[str] = []
    for held in options:
        value = held.get(name)
        if isinstance(value, str):
            found.extend(part.strip() for part in value.split(",") if part.strip())
        elif isinstance(value, (list, tuple)):
            found.extend(str(part) for part in value)
    return tuple(dict.fromkeys(found))


@dataclass(frozen=True, eq=False)
class HeldImagery:
    layers: tuple[Any, ...]
    overlay: bool
    attribution: str


@dataclass(frozen=True, eq=False)
class HeldRecords:
    payloads: tuple[object, ...]
    parcels: bool
    attribution: str


def held_sources(
    project: Any, options: Sequence[Mapping[str, Any]]
) -> tuple[dict[str, HeldImagery], dict[str, HeldRecords]]:
    """The imagery and base-map sources the viewports' options name, read on the event loop. An id the
    project does not hold, or holds as another kind, is left out (the plan reports it unavailable)."""
    imagery: dict[str, HeldImagery] = {}
    for source_id in option_ids(options, IMAGERY_OPTION):
        entry = project.sources.get(source_id)
        if entry is None or entry.dataset.kind != SourceKind.IMAGERY:
            continue
        layers = []
        for payload in entry.payloads.values():
            try:
                layers.append(layer_for_payload(source_id, payload))
            except ValueError:
                continue
        if layers:
            overlay = any(is_overlay(layer) for layer in layers)
            imagery[source_id] = HeldImagery(tuple(layers), overlay, entry.dataset.attribution or "")
    records: dict[str, HeldRecords] = {}
    for source_id in option_ids(options, RECORDS_OPTION):
        entry = project.sources.get(source_id)
        if entry is None or entry.dataset.kind != SourceKind.BASEMAP:
            continue
        hidden = set(entry.dataset.settings.hidden_layers or ())
        payloads = tuple(
            payload
            for payload in entry.payloads.values()
            if isinstance(payload, (BaseMapPolyline, BaseMapText)) and payload.layer not in hidden
        )
        parcels = entry.dataset.format_id == PARCELS_FORMAT
        records[source_id] = HeldRecords(payloads, parcels, entry.dataset.attribution or "")
    return imagery, records


def sources_identity(project: Any) -> tuple:
    """What the drawn sources add to a composition's content key: every imagery and base-map source with its
    generation and the settings that change how it is drawn."""
    found = []
    for source_id, entry in sorted(project.sources.items()):
        settings = entry.dataset.settings
        if entry.dataset.kind in (SourceKind.IMAGERY, SourceKind.BASEMAP):
            found.append(
                (source_id, entry.generation, tuple(settings.hidden_layers or ()), entry.dataset.attribution)
            )
    return tuple(found)


def _square_render(layer: Any, box: tuple[float, float, float, float], width: int, height: int) -> tuple:
    """An `ImageryLayer` (it renders squares) over a box of any shape: a square that covers the box, sampled
    at the box's pixel centres."""
    e0, n0, e1, n1 = box
    edge = max(e1 - e0, n1 - n0)
    size = min(max(width, height), MAX_SIDE_PX)
    square = (e0, n1 - edge, e0 + edge, n1)
    rgb, valid = layer.render(square, size)
    east = e0 + (np.arange(width) + 0.5) * ((e1 - e0) / width)
    north = n1 - (np.arange(height) + 0.5) * ((n1 - n0) / height)
    cols = np.clip(np.floor((east - e0) / edge * size).astype(np.int64), 0, size - 1)
    rows = np.clip(np.floor((n1 - north) / edge * size).astype(np.int64), 0, size - 1)
    return rgb.take(rows, axis=0).take(cols, axis=1), valid.take(rows, axis=0).take(cols, axis=1)


class PlanSources:
    """The held sources of one sheet, drawn on its worker thread within one deadline."""

    def __init__(self, imagery: Mapping[str, HeldImagery], records: Mapping[str, HeldRecords]) -> None:
        self._imagery = dict(imagery)
        self._records = dict(records)
        self._deadline: float | None = None

    def _end(self) -> float:
        if self._deadline is None:
            self._deadline = _clock() + SHEET_DEADLINE_S
        return self._deadline

    def imagery(
        self, source_id: str, box: tuple[float, float, float, float], width: int, height: int
    ) -> PlanImagery | None:
        held = self._imagery.get(source_id)
        if held is None:
            return None
        layer_name = OVERLAY_LAYER if held.overlay else IMAGERY_LAYER
        end = self._end()
        if _clock() >= end or width <= 0 or height <= 0:
            return PlanImagery(None, layer_name, held.attribution)
        rgb = np.full((height, width, 3), 255, dtype=np.uint8)
        alpha = np.zeros((height, width), dtype=np.uint8)
        for layer in held.layers:
            if _clock() >= end:
                return PlanImagery(None, layer_name, held.attribution)
            window = getattr(layer, "render_window", None)
            if callable(window):
                drawn = window(box, width, height, end)
                if drawn.missing:
                    return PlanImagery(None, layer_name, held.attribution)
                fresh = (drawn.alpha > 0) & (alpha == 0)
                rgb[fresh] = drawn.rgb[fresh]
                alpha[fresh] = drawn.alpha[fresh]
            else:
                part_rgb, valid = _square_render(layer, box, width, height)
                fresh = valid & (alpha == 0)
                rgb[fresh] = part_rgb[fresh]
                alpha[fresh] = 255
        rgb[alpha == 0] = 255
        return PlanImagery(rgba_png(rgb, alpha), layer_name, held.attribution)

    def drawing_layers(self) -> tuple[tuple[str, str], ...]:
        """The sheet layers of the held drawings, each with the drawing's own name for it."""
        names = {
            payload.layer  # type: ignore[attr-defined]
            for held in self._records.values()
            if not held.parcels
            for payload in held.payloads
        }
        found: dict[str, str] = {}
        for name in sorted(names):
            found.setdefault(drawing_layer(name), name)
        return tuple(found.items())

    def records(
        self,
        source_id: str,
        box: tuple[float, float, float, float],
        chosen: Collection[str] | None = None,
    ) -> PlanRecords | None:
        held = self._records.get(source_id)
        if held is None:
            return None
        e0, n0, e1, n1 = box
        lines: list[tuple[str, np.ndarray]] = []
        texts: list[PlanRecordText] = []
        colours: list[str] = []
        layers: dict[str, str] = {}
        for payload in held.payloads:
            name = payload.layer  # type: ignore[attr-defined]
            if chosen is not None and name not in chosen:
                continue
            if name not in layers:
                layers[name] = PARCEL_LAYERS.get(name, IMAGERY_LAYER) if held.parcels else drawing_layer(name)
            layer = layers[name]
            if isinstance(payload, BaseMapPolyline):
                points = payload.points[:, :2]
                low = points.min(axis=0)
                high = points.max(axis=0)
                if low[0] > e1 or high[0] < e0 or low[1] > n1 or high[1] < n0:
                    continue
                lines.append((layer, np.ascontiguousarray(points)))
                colours.append(paper_colour(payload.colour))
            elif isinstance(payload, BaseMapText):
                e, n = float(payload.anchor[0]), float(payload.anchor[1])
                if e0 <= e <= e1 and n0 <= n <= n1 and math.isfinite(payload.rotation_deg):
                    texts.append(PlanRecordText(layer, (e, n), payload.text, float(payload.rotation_deg)))
        return PlanRecords(tuple(lines), tuple(texts), held.attribution, tuple(colours))
