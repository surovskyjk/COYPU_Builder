"""Request boxes for the tiled WFS providers (T-154 A).

A box is `(min_e, min_n, max_e, max_n)` in the provider's CRS. `grid` cuts a region into square boxes of
one edge length and keeps those that touch the clip polygon; `halve` splits one box into four, for a server
that refuses a box as too large. shapely is imported inside `grid`, as the other `io/` modules import their
optional GIS dependencies.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

Box = tuple[float, float, float, float]


MAX_GRID_BOXES = 10_000  # no plan this large could fit the request budget of a fetch


def grid(bounds: Sequence[float], edge_m: float, clip: object | None = None) -> list[Box]:
    """Square boxes of `edge_m` that cover `bounds`, in row order, on a lattice of multiples of `edge_m`
    from 0 in the provider's CRS, so similar clips share cached boxes. With `clip` (a shapely geometry in
    the same CRS), only the boxes that intersect it are kept: a box that only touches the clip counts. Raises
    `ValueError` for a non-positive or non-finite edge, empty bounds, or more than `MAX_GRID_BOXES` boxes."""
    if not (math.isfinite(edge_m) and edge_m > 0.0):
        raise ValueError(f"the box edge must be a finite length above zero, got {edge_m}")
    min_e, min_n, max_e, max_n = (float(v) for v in bounds)
    if not all(math.isfinite(v) for v in (min_e, min_n, max_e, max_n)) or max_e < min_e or max_n < min_n:
        raise ValueError(f"the bounds {tuple(bounds)} are not a finite box")
    first_column = math.floor(min_e / edge_m)
    end_column = max(first_column + 1, math.ceil(max_e / edge_m))
    first_row = math.floor(min_n / edge_m)
    end_row = max(first_row + 1, math.ceil(max_n / edge_m))
    count = (end_column - first_column) * (end_row - first_row)
    if count > MAX_GRID_BOXES:
        raise ValueError(
            f"the clip needs {count} boxes of {edge_m:g} m, more than the limit of {MAX_GRID_BOXES}; "
            "import a narrower clip"
        )
    if clip is not None:
        import shapely

    boxes: list[Box] = []
    for row in range(first_row, end_row):
        for column in range(first_column, end_column):
            box = (column * edge_m, row * edge_m, (column + 1) * edge_m, (row + 1) * edge_m)
            if clip is None or shapely.intersects(shapely.box(*box), clip):
                boxes.append(box)
    return boxes


def halve(box: Box) -> list[Box]:
    """The four boxes that cover `box`, south-west first, then south-east, north-west and north-east."""
    min_e, min_n, max_e, max_n = box
    mid_e = (min_e + max_e) / 2.0
    mid_n = (min_n + max_n) / 2.0
    return [
        (min_e, min_n, mid_e, mid_n),
        (mid_e, min_n, max_e, mid_n),
        (min_e, mid_n, mid_e, max_n),
        (mid_e, mid_n, max_e, max_n),
    ]
