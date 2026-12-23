"""A DXF drawing as it would be placed, for a look before the import (T-283, contract 1).

`preview_drawing` walks the drawing as the base-map import does (`vector.dxf.Walker`), with no clip, and
keeps the counts of each layer and thinned lines for a small picture. The limits of the import hold: the
file's size, the vertices, the points and the texts. A parse is shared with the import through the parse
scope, so the import after a look parses nothing again.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import numpy as np

from coypu_io_gis.message_keys import MESSAGES
from coypu_io_gis.vector.dxf import (
    DWG_SIGNATURE,
    BaseMapCollector,
    Batch,
    Walker,
    drawing_scale,
    is_dxf_head,
    load_drawing,
    unit_name,
)
from coypu_io_gis.vector.placement import placed
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import keyed
from coypu_model.basemap import BaseMapPoint, BaseMapPolyline, BaseMapText
from coypu_model.sources import ImportSettings

PICTURE_LINES: Final = 4_000
"""The most lines the picture keeps: the longest ones."""
PICTURE_VERTICES: Final = 40
"""The most vertices a line of the picture keeps, evenly over its vertices, with both ends."""
HEAD_BYTES: Final = 64


@dataclass(frozen=True)
class PreviewLayer:
    name: str
    colour: tuple[int, int, int]
    lines: int
    points: int
    texts: int


@dataclass(frozen=True, eq=False)
class DrawingPreview:
    unit: str
    layers: tuple[PreviewLayer, ...]  # by name
    extent: tuple[float, float, float, float]
    lines: int
    picture: tuple[tuple[int, np.ndarray], ...]  # the layer's index and the (n, 2) E, N points
    height_from_file: bool


def is_dxf(path: Path) -> bool:
    """Whether a file starts as a DXF does, or as a DWG, which the loader refuses with its own reason."""
    with open(path, "rb") as stream:
        head = stream.read(HEAD_BYTES)
    return is_dxf_head(head) or DWG_SIGNATURE.match(head) is not None


def preview_drawing(
    path: Path, settings: ImportSettings, transform: Callable, token: CancelToken
) -> DrawingPreview:
    messages: list = []
    name = Path(path).name
    if not is_dxf(path):
        raise keyed(MESSAGES, "dxf.not_dxf", name=name)
    drawing = load_drawing(path, messages, token)
    collector = BaseMapCollector(None)
    walker = Walker(
        drawing,
        settings,
        Batch(placed(transform, settings.placement), collector.emit, token),
        token,
        messages,
    )
    collector.layers = walker
    walker.run(drawing_scale(drawing, settings.drawing_unit_m, messages, name))
    walker.batch.flush()
    counts = {kind: Counter() for kind in (BaseMapPolyline, BaseMapPoint, BaseMapText)}
    low, high = np.full(2, np.inf), np.full(2, -np.inf)
    raised = False
    lines: list[tuple[float, int, BaseMapPolyline]] = []
    for index, item in enumerate(collector.objects):
        payload = item.payload
        counts[type(payload)][payload.layer] += 1
        if isinstance(payload, BaseMapPolyline):
            points = payload.points
            size = float(np.ptp(points[:, :2], axis=0).max())
            lines.append((-size, index, payload))
        else:
            points = (payload.point if isinstance(payload, BaseMapPoint) else payload.anchor)[None, :]
        low, high = np.minimum(low, points[:, :2].min(axis=0)), np.maximum(high, points[:, :2].max(axis=0))
        raised = raised or bool(np.any(points[:, 2] != 0.0))
    if not collector.objects:
        raise keyed(MESSAGES, "dxf.no_geometry", name=name)
    names = sorted(collector.layers_used)
    place = {layer: index for index, layer in enumerate(names)}
    lines.sort(key=lambda item: item[:2])
    return DrawingPreview(
        unit=unit_name(drawing),
        layers=tuple(
            PreviewLayer(
                layer,
                walker.layer_colour(layer),
                counts[BaseMapPolyline][layer],
                counts[BaseMapPoint][layer],
                counts[BaseMapText][layer],
            )
            for layer in names
        ),
        extent=(float(low[0]), float(low[1]), float(high[0]), float(high[1])),
        lines=len(lines),
        picture=tuple(
            (place[line.layer], thinned(line.points)) for _size, _index, line in lines[:PICTURE_LINES]
        ),
        height_from_file=raised,
    )


def thinned(points: np.ndarray) -> np.ndarray:
    plan = points[:, :2]
    if len(plan) <= PICTURE_VERTICES:
        return plan
    return plan[np.unique(np.linspace(0, len(plan) - 1, PICTURE_VERTICES).round().astype(np.int64))]
