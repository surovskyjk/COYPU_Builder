"""Model regions for the DXF (ADR 0023 §9; contract A13).

A plan viewport (and a plan detail) is a `crs` region at offset zero: its model is the project's
coordinates. Every other viewport with model items gets a `local` region. The local regions are placed in
one row, in sheet and viewport order, 100 m apart, starting 1 000 m east of the CRS bounds and level with
their south edge, so no two of them overlap and none overlaps the CRS bounds.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from coypu_drafting.model import Box, ComposedSheet, ModelRegion

START_EAST_M: Final = 1000.0
GAP_M: Final = 100.0


def layout_regions(sheets: Sequence[ComposedSheet], crs_bounds: Box) -> tuple[ModelRegion, ...]:
    _, south, east, _ = crs_bounds
    cursor = east + START_EAST_M
    regions: list[ModelRegion] = []
    for sheet in sheets:
        for viewport in sheet.viewports:
            if not viewport.model_items or viewport.model_bounds is None:
                continue
            bounds = viewport.model_bounds
            identifier = viewport.frame.viewport_id
            if viewport.frame.space == "crs":
                regions.append(ModelRegion(sheet.sheet_id, identifier, "crs", (0.0, 0.0), bounds))
                continue
            width = bounds[2] - bounds[0]
            height = bounds[3] - bounds[1]
            offset = (cursor - bounds[0], south - bounds[1])
            placed = (cursor, south, cursor + width, south + height)
            regions.append(ModelRegion(sheet.sheet_id, identifier, "local", offset, placed))
            cursor += width + GAP_M
    return tuple(regions)
