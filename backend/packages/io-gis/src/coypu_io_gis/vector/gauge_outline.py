"""A gauge outline from a drawing or a table (T-264 contract 3): the closed polygon `(y, z)` a rule pack's
`gauges` entry holds, y across the track (left positive) and z above the top of rail, in metres.

**A DXF** gives one closed LWPOLYLINE or POLYLINE of its model space: the one on the chosen layer, or the
only closed one in the drawing when no layer is chosen. The drawing's x is the offset and its y the height. A
bulge is flattened to `SAGITTA_M`. The drawing must be in metres: a `$INSUNITS` of metres, or none (unitless),
is read as it is; any other unit is refused by name, so a drawing in millimetres is never scaled by guess.

**A CSV** gives one pair of offset and height per line, in metres, separated by a comma, a semicolon or a
tab. A first line that is not two numbers is a header; a line starting with `#` and an empty line are skipped.
The outline is the points in the file's order, closed back to the first.

**The outline** keeps at least three distinct points and at most `MAX_POINTS`, each value within
`LIMIT_M` of the track, and does not cross itself. A last point equal to the first is dropped, as is a point
equal to the one before it. Every refusal is a `MessageError` with a key of `message_keys` (ADR 0019).

`ezdxf` comes from the optional `gis` extra and is imported when a DXF is read (ADR 0012).
"""

from __future__ import annotations

import csv
import io
import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Final

from coypu_io_gis.message_keys import MESSAGES
from coypu_io_gis.vector import dxf
from coypu_kernel.messages import keyed

DXF_SUFFIX: Final = ".dxf"
CSV_SUFFIXES: Final = (".csv", ".txt")
SAGITTA_M: Final = 0.002
MAX_POINTS: Final = 512
LIMIT_M: Final = 100.0
MAX_CSV_BYTES: Final = 1024 * 1024
METRES_CODES: Final = frozenset({0, 6})
"""The `$INSUNITS` a gauge is read in as it is: unitless and metres."""
TOLERANCE_M: Final = 1e-9

Outline = tuple[tuple[float, float], ...]


def read_outline(path: str | Path, layer: str | None = None) -> Outline:
    """The outline in the file at `path`: a DXF (`.dxf`) or a table of pairs (`.csv`, `.txt`)."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == DXF_SUFFIX:
        return checked(dxf_points(path, layer))
    if suffix in CSV_SUFFIXES:
        return checked(csv_points(path))
    raise keyed(MESSAGES, "gauge.format", name=path.name)


def _polylines(drawing: Any) -> list[tuple[str, bool, list[tuple[float, float, float]]]]:
    """Each LWPOLYLINE and 2D POLYLINE of the model space: its layer, whether it is closed, its vertices."""
    found = []
    for entity in drawing.modelspace():
        kind = entity.dxftype()
        if kind == "LWPOLYLINE":
            vertices = [(float(x), float(y), float(bulge)) for x, y, _s, _e, bulge in entity.lwpoints]
            found.append((str(entity.dxf.layer), bool(entity.closed), vertices))
        elif kind == "POLYLINE" and not (entity.is_poly_face_mesh or entity.is_polygon_mesh):
            vertices = [
                (float(v.dxf.location.x), float(v.dxf.location.y), float(v.dxf.get("bulge", 0.0)))
                for v in entity.vertices
            ]
            found.append((str(entity.dxf.layer), bool(entity.is_closed), vertices))
    return found


def dxf_points(path: Path, layer: str | None) -> list[tuple[float, float]]:
    """The points of the drawing's closed polyline on `layer` (any layer when None), as (offset, height)."""
    drawing = dxf.load_drawing(path, [])
    code = int(drawing.header.get("$INSUNITS", 0) or 0)
    if code not in METRES_CODES:
        units = dxf.UNIT_NAMES.get(code, f"code {code}")
        raise keyed(MESSAGES, "gauge.units", name=path.name, units=units, code=code)
    polylines = _polylines(drawing)
    if layer:
        polylines = [item for item in polylines if item[0].casefold() == layer.casefold()]
    closed = [item for item in polylines if item[1]]
    where = layer or "*"
    if not closed:
        key = "gauge.open" if polylines else "gauge.no_outline"
        raise keyed(MESSAGES, key, name=path.name, layer=where)
    if len(closed) > 1:
        layers = ", ".join(sorted({item[0] for item in closed}))
        raise keyed(MESSAGES, "gauge.ambiguous", name=path.name, count=len(closed), layers=layers)
    _layer, _closed, vertices = closed[0]
    if len(vertices) < 2:
        raise keyed(MESSAGES, "gauge.too_few", count=len(vertices), least=3)
    xy = dxf.flatten_vertices(vertices, True, SAGITTA_M)
    return [(float(x), float(y)) for x, y in xy]


def csv_points(path: Path) -> list[tuple[float, float]]:
    """The pairs of a table, in the file's order."""
    size = path.stat().st_size
    if size > MAX_CSV_BYTES:
        raise keyed(MESSAGES, "gauge.too_large", name=path.name, bytes=size, limit=MAX_CSV_BYTES)
    text = path.read_bytes().decode("utf-8-sig", errors="replace")
    lines = [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    sample = "\n".join(lines[:4])
    delimiter = ";" if ";" in sample else ("\t" if "\t" in sample else ",")
    points: list[tuple[float, float]] = []
    for number, row in enumerate(csv.reader(io.StringIO("\n".join(lines)), delimiter=delimiter), start=1):
        cells = [cell.strip() for cell in row if cell.strip()]
        values = _pair(cells)
        if values is None:
            if number == 1 and not points:
                continue  # a header
            raise keyed(MESSAGES, "gauge.bad_row", name=path.name, line=number)
        points.append(values)
    return points


def _pair(cells: Sequence[str]) -> tuple[float, float] | None:
    if len(cells) != 2:
        return None
    try:
        y, z = float(cells[0]), float(cells[1])
    except ValueError:
        return None
    return (y, z) if math.isfinite(y) and math.isfinite(z) else None


def _distinct(points: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    kept: list[tuple[float, float]] = []
    for point in points:
        if not kept or math.dist(point, kept[-1]) > TOLERANCE_M:
            kept.append(point)
    while len(kept) > 1 and math.dist(kept[0], kept[-1]) <= TOLERANCE_M:
        kept.pop()
    return kept


def _cross(o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _on(p: tuple[float, float], q: tuple[float, float], r: tuple[float, float]) -> bool:
    return min(p[0], r[0]) <= q[0] <= max(p[0], r[0]) and min(p[1], r[1]) <= q[1] <= max(p[1], r[1])


Point = tuple[float, float]


def _meet(a: Point, b: Point, c: Point, d: Point) -> bool:
    """Whether the segments a-b and c-d share a point."""
    d1, d2, d3, d4 = _cross(c, d, a), _cross(c, d, b), _cross(a, b, c), _cross(a, b, d)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and 0 not in (d1, d2, d3, d4):
        return True
    return (
        (d1 == 0 and _on(c, a, d))
        or (d2 == 0 and _on(c, b, d))
        or (d3 == 0 and _on(a, c, b))
        or (d4 == 0 and _on(a, d, b))
    )


def crossing(points: Sequence[tuple[float, float]]) -> int | None:
    """The first edge (by its first point's index) that meets an edge it does not adjoin, or None."""
    count = len(points)
    for i in range(count):
        a, b = points[i], points[(i + 1) % count]
        for j in range(i + 2, count):
            if i == 0 and j == count - 1:
                continue  # the closing edge adjoins the first
            if _meet(a, b, points[j], points[(j + 1) % count]):
                return i
    return None


def checked(points: Sequence[tuple[float, float]]) -> Outline:
    """The outline as a rule pack holds it, or a refusal: too few or too many points, a value out of range, a
    self-crossing or an outline of no area."""
    kept = _distinct(points)
    if len(kept) < 3:
        raise keyed(MESSAGES, "gauge.too_few", count=len(kept), least=3)
    if len(kept) > MAX_POINTS:
        raise keyed(MESSAGES, "gauge.too_many", count=len(kept), limit=MAX_POINTS)
    for y, z in kept:
        if abs(y) > LIMIT_M or abs(z) > LIMIT_M:
            raise keyed(MESSAGES, "gauge.out_of_range", y=y, z=z, limit=LIMIT_M)
    at = crossing(kept)
    if at is not None:
        raise keyed(MESSAGES, "gauge.self_crossing", index=at + 1)
    area = 0.5 * sum(_cross((0.0, 0.0), kept[i], kept[(i + 1) % len(kept)]) for i in range(len(kept)))
    if abs(area) <= TOLERANCE_M:
        raise keyed(MESSAGES, "gauge.self_crossing", index=1)
    return tuple((round(y, 6), round(z, 6)) for y, z in kept)
