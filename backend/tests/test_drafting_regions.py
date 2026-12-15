"""Model regions (T-215 A, contract A13): crs regions keep their offset, local regions are placed in a row
that
overlaps neither each other nor the CRS bounds."""

from __future__ import annotations

import numpy as np

from coypu_drafting.model import ComposedSheet, ComposedViewport, ViewportFrame
from coypu_drafting.regions import layout_regions

CRS_BOUNDS = (500_000.0, 1_100_000.0, 510_000.0, 1_110_000.0)


def _viewport(identifier: str, space: str, bounds, items: int) -> ComposedViewport:
    frame = ViewportFrame(
        viewport_id=identifier,
        kind="plan",
        rect=(10.0, 10.0, 100.0, 100.0),
        scale_n=1000,
        vertical_n=None,
        model_origin=(0.0, 0.0),
        rotation_rad=0.0,
        space=space,
    )
    return ComposedViewport(frame=frame, model_items=(object(),) * items, model_bounds=bounds)


def _sheet(sheet_id: str, viewports) -> ComposedSheet:
    return ComposedSheet(
        sheet_id=sheet_id,
        paper=(841.0, 594.0),
        layers=(),
        pens=(),
        linetypes=(),
        paper_items=(),
        viewports=tuple(viewports),
        unplaced=(),
        issues=(),
        digest="0" * 64,
    )


def _overlaps(first, second) -> bool:
    return not (
        first[2] <= second[0] or second[2] <= first[0] or first[3] <= second[1] or second[3] <= first[1]
    )


def test_a_crs_region_sits_at_zero_offset_with_its_bounds() -> None:
    bounds = (500_100.0, 1_100_100.0, 500_900.0, 1_100_900.0)
    regions = layout_regions([_sheet("s1", [_viewport("p", "crs", bounds, 3)])], CRS_BOUNDS)
    assert len(regions) == 1
    assert regions[0].kind == "crs" and regions[0].offset == (0.0, 0.0) and regions[0].bounds == bounds


def test_a_viewport_without_model_items_has_no_region() -> None:
    regions = layout_regions([_sheet("s1", [_viewport("e", "local", None, 0)])], CRS_BOUNDS)
    assert regions == ()


def test_local_regions_are_placed_east_of_the_crs_bounds_and_do_not_overlap() -> None:
    rng = np.random.default_rng(15)
    sheets = []
    for index in range(30):
        viewports = []
        for position in range(int(rng.integers(1, 4))):
            width = float(rng.uniform(50, 900))
            height = float(rng.uniform(50, 400))
            bounds = (0.0, 0.0, width, height)
            viewports.append(_viewport(f"v{index}-{position}", "local", bounds, 2))
        sheets.append(_sheet(f"s{index}", viewports))
    regions = layout_regions(sheets, CRS_BOUNDS)
    local = [region for region in regions if region.kind == "local"]
    assert len(local) == sum(len(sheet.viewports) for sheet in sheets)
    east = CRS_BOUNDS[2]
    for region in local:
        assert region.bounds[0] >= east + 1000.0 - 1e-9
        assert not _overlaps(region.bounds, CRS_BOUNDS)
        assert region.bounds[1] == CRS_BOUNDS[1]
    for index, region in enumerate(local):
        for other in local[index + 1 :]:
            assert not _overlaps(region.bounds, other.bounds)
            assert (
                other.bounds[0] - region.bounds[2] >= 100.0 - 1e-9
                or region.bounds[0] - other.bounds[2] >= 100.0 - 1e-9
            )


def test_a_local_region_offset_moves_its_bounds_to_their_place() -> None:
    bounds = (10.0, 20.0, 110.0, 70.0)
    regions = layout_regions([_sheet("s1", [_viewport("v", "local", bounds, 1)])], CRS_BOUNDS)
    region = regions[0]
    assert region.bounds[0] == CRS_BOUNDS[2] + 1000.0
    assert region.bounds[1] == CRS_BOUNDS[1]
    assert abs(region.offset[0] - (region.bounds[0] - bounds[0])) < 1e-9
    assert abs(region.offset[1] - (region.bounds[1] - bounds[1])) < 1e-9
