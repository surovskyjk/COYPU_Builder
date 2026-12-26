"""What a table viewport can list (T-284, contract 2): its sources, their columns and their rows.

A **source** names what the rows are and the columns it offers, each with the kind its values are formatted by
(`COLUMNS`). A viewport's options choose the source (`source`), the columns and their order (`columns`, names
split by commas; empty takes the source's own order) and the heading (`title`).

The rows are values, not texts: numbers in metres, millimetres, degrees or square metres, and texts as they
are read. `viewport` formatting is `views.table`'s. Three kinds of source:

- **the alignment's own** (`alignment_elements`, `key_points`, `profile_points`), read from the design's bands
  over the viewport's target range, whole elements and every point in it. A station is the displayed chainage.
- **the document's** (`junctions`, `structures`, `objects`, `quantities`, `cadastre_parcels`), which the view
  gives as values (`DrawingView.table_records`): a viewport with a range lists those on its track in it, one
  with no target all of the variant's.
- **the sheet set's** (`project_data`, `sheets`), read from the sheet's title-block values and the set layout.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

import numpy as np

from coypu_design.alignment.bands import compute_bands
from coypu_design.alignment.chainage import displayed_station
from coypu_drafting.annotate.curves import horizontal_rows, key_points
from coypu_drafting.formats import DEFAULT_LABELS, project_name, style_label
from coypu_drafting.model import AlignmentRange, Stations, Viewport
from coypu_drafting.titleblock import caption_of
from coypu_drafting.view import ComposeContext, DrawingView, PlanTrack, SheetInfo

Record = Mapping[str, Any]

TRACK_SOURCES: Final = ("alignment_elements", "key_points", "profile_points")
DOCUMENT_SOURCES: Final = ("junctions", "structures", "objects", "quantities", "cadastre_parcels")
SET_SOURCES: Final = ("project_data", "sheets")
SOURCES: Final = (*TRACK_SOURCES, *DOCUMENT_SOURCES, *SET_SOURCES)

COLUMNS: Final[Mapping[str, tuple[tuple[str, str], ...]]] = {
    "alignment_elements": (
        ("number", "integer"),
        ("element", "text"),
        ("station_from", "chainage"),
        ("station_to", "chainage"),
        ("length", "length"),
        ("radius", "radius"),
        ("hand", "text"),
        ("cant", "span"),
        ("parameter", "length"),
        ("easting", "coordinate"),
        ("northing", "coordinate"),
    ),
    "key_points": (
        ("number", "integer"),
        ("point", "text"),
        ("station", "chainage"),
        ("easting", "coordinate"),
        ("northing", "coordinate"),
        ("height", "height"),
    ),
    "profile_points": (
        ("number", "integer"),
        ("station", "chainage"),
        ("height", "height"),
        ("grade", "grade"),
        ("radius", "radius"),
        ("tangent", "length"),
        ("ordinate", "ordinate"),
    ),
    "junctions": (
        ("number", "integer"),
        ("name", "text"),
        ("type", "text"),
        ("track", "text"),
        ("station", "chainage"),
        ("angle", "angle"),
        ("hand", "text"),
    ),
    "structures": (
        ("number", "integer"),
        ("name", "text"),
        ("type", "text"),
        ("track", "text"),
        ("station_from", "chainage"),
        ("station_to", "chainage"),
        ("length", "length"),
    ),
    "objects": (
        ("number", "integer"),
        ("name", "text"),
        ("type", "text"),
        ("track", "text"),
        ("station", "chainage"),
        ("offset", "length"),
    ),
    "quantities": (
        ("wbs", "text"),
        ("item", "text"),
        ("quantity", "amount"),
        ("unit", "text"),
    ),
    "cadastre_parcels": (
        ("number", "integer"),
        ("zone", "text"),
        ("parcel", "text"),
        ("area", "area"),
    ),
    "project_data": (("item", "text"), ("value", "text")),
    "sheets": (
        ("code", "text"),
        ("title", "text"),
        ("scale", "text"),
        ("paper", "text"),
        ("revision", "text"),
        ("date", "date"),
    ),
}
"""Each source's columns in their own order: the column's name and the kind that formats its values."""


@dataclass(frozen=True)
class Column:
    name: str
    kind: str


@dataclass(frozen=True)
class Table:
    """A table's columns and rows, and what it met: the columns the options name that the source lacks."""

    source: str
    columns: tuple[Column, ...]
    rows: tuple[Record, ...]
    unknown: tuple[str, ...] = ()


def source_of(viewport: Viewport) -> str:
    return str(viewport.options.get("source") or SOURCES[0])


def columns_of(source: str, chosen: object) -> tuple[tuple[Column, ...], tuple[str, ...]]:
    """The columns `chosen` names (comma-separated, each once, in its order), and the names the source does
    not have. Nothing known chosen takes every column of the source."""
    offered = {name: Column(name, kind) for name, kind in COLUMNS[source]}
    names = [part.strip() for part in str(chosen or "").split(",") if part.strip()]
    found = tuple(offered[name] for name in dict.fromkeys(names) if name in offered)
    return found or tuple(offered.values()), tuple(name for name in names if name not in offered)


def target_range(viewport: Viewport) -> tuple[str, float, float] | None:
    """The alignment and the station range a viewport's target names; one or more stations give their span."""
    target = viewport.target
    if isinstance(target, AlignmentRange):
        return target.alignment_id, min(target.s_from, target.s_to), max(target.s_from, target.s_to)
    if isinstance(target, Stations) and target.stations:
        return target.alignment_id, min(target.stations), max(target.stations)
    return None


def track_of(view: DrawingView, viewport: Viewport) -> tuple[PlanTrack, float, float] | None:
    """The track of a viewport's target with the target's range cut to the alignment; None without one."""
    span = target_range(viewport)
    if span is None:
        return None
    track = next((item for item in view.plan_tracks() if item.id == span[0]), None)
    if track is None:
        return None
    low = max(span[1], float(track.alignment.station_start))
    high = min(span[2], float(track.alignment.station_end))
    return (track, low, high) if low < high else None


def _text(style: Any, key: str, fallback: str) -> str:
    """A style's text of `key` where the drawing language has the key, else `fallback` read as words."""
    if key in style.labels or key in DEFAULT_LABELS:
        return style_label(style.labels, key, {}, style.number_formats)
    return fallback.replace("_", " ")


def _cant_text(start: float, end: float) -> str:
    """A cant in whole millimetres, or the two a transition runs between."""
    a, b = round(abs(start)), round(abs(end))
    return str(a) if a == b else f"{a} – {b}"


def _point(track: PlanTrack, station: float) -> tuple[float, float]:
    point = np.asarray(track.alignment.horizontal.point(np.array([station])), dtype=np.float64)[0]
    return float(point[0]), float(point[1])


def element_records(view: DrawingView, viewport: Viewport, style: Any) -> tuple[Record, ...]:
    """The lines, arcs and transitions the target range meets, each whole: its number in the alignment, its
    kind, its stations, length, radius and hand, the cant (the two ends of a transition's), a transition's
    parameter A, and the coordinates of its start."""
    found = track_of(view, viewport)
    if found is None:
        return ()
    track, low, high = found
    alignment = track.alignment
    breaks = view.chainage_breaks(track.id)
    every = horizontal_rows(
        alignment, track.evaluation, float(alignment.station_start), float(alignment.station_end)
    )
    out: list[Record] = []
    for number, row in enumerate(every, start=1):
        if row.s1 <= low or row.s0 >= high:
            continue
        cant = np.asarray(alignment.cant.cant(np.array([row.s0, row.s1])), dtype=np.float64)
        easting, northing = _point(track, row.s0)
        out.append(
            {
                "number": number,
                "element": _text(style, f"element.{row.kind}", row.kind),
                "station_from": displayed_station(breaks, row.s0),
                "station_to": displayed_station(breaks, row.s1),
                "length": row.s1 - row.s0,
                "radius": row.radius,
                "hand": None if row.kind == "line" else _text(style, f"hand.{row.direction}", row.direction),
                "cant": _cant_text(float(cant[0]), float(cant[1])),
                "parameter": row.a,
                "easting": easting,
                "northing": northing,
            }
        )
    return tuple(out)


def key_point_records(view: DrawingView, viewport: Viewport, style: Any) -> tuple[Record, ...]:
    """The element boundaries of the target range with the alignment's own ends where the range reaches them:
    kind, station, coordinates and the design height."""
    found = track_of(view, viewport)
    if found is None:
        return ()
    track, low, high = found
    alignment = track.alignment
    start, end = float(alignment.station_start), float(alignment.station_end)
    breaks = view.chainage_breaks(track.id)
    inner = key_points(horizontal_rows(alignment, track.evaluation, start, end), start, end)
    points = [(start, "start"), *((point.station, point.kind) for point in inner), (end, "end")]
    out: list[Record] = []
    for number, (station, kind) in enumerate(points, start=1):
        if not low <= station <= high:
            continue
        easting, northing = _point(track, station)
        out.append(
            {
                "number": number,
                "point": _text(style, f"key_point.{kind}", kind),
                "station": displayed_station(breaks, station),
                "easting": easting,
                "northing": northing,
                "height": float(alignment.vertical.elevation(np.array([station]))[0]),
            }
        )
    return tuple(out)


def profile_records(view: DrawingView, viewport: Viewport, style: Any) -> tuple[Record, ...]:
    """The vertical points (VPI) of the target range: station, height, the grade after the point, and the
    curve's radius, tangent length T and ordinate f = T² / (2R)."""
    from coypu_drafting.views.profile import tangent_and_ordinate, vpi_curve

    found = track_of(view, viewport)
    if found is None:
        return ()
    track, low, high = found
    bands = compute_bands(track.alignment, track.evaluation)
    breaks = view.chainage_breaks(track.id)
    out: list[Record] = []
    for number, vpi in enumerate(bands.vpis, start=1):
        if not low <= vpi.station <= high:
            continue
        curve = vpi_curve(bands.vertical, vpi.station)
        tangent, ordinate = (None, None) if curve is None else tangent_and_ordinate(curve)
        grade = next(
            (row.grade_permille for row in bands.vertical if row.kind == "grade" and row.s1 > vpi.station),
            None,
        )
        last = vpi.station >= float(track.alignment.station_end)
        out.append(
            {
                "number": number,
                "station": displayed_station(breaks, vpi.station),
                "height": vpi.height,
                "grade": None if last else grade,
                "radius": None if curve is None else curve.radius,
                "tangent": tangent,
                "ordinate": ordinate,
            }
        )
    return tuple(out)


PROJECT_FIELDS: Final = ("project.name", "set.name", "variant.name")


def project_records(ctx: ComposeContext, view: DrawingView) -> tuple[Record, ...]:
    """The project data an index sheet heads with: the project's, the set's and the variant's names, then the
    title block's user fields that have a value, in the template's order, and the set's other values."""
    names = {
        "project.name": project_name(str(view.project_fields().get("project.name", "")), ctx.style.language),
        "set.name": ctx.layout.name,
        **{key: str(value) for key, value in view.variant_fields(ctx.sheet.variant_id).items()},
    }
    out: list[Record] = []
    for key in PROJECT_FIELDS:
        if names.get(key, "").strip():
            out.append({"item": caption_of(ctx.style, ctx.template, key), "value": names[key]})
    own = [
        key
        for key, spec in ctx.template.fields.items()
        if spec.source != "derived" and not key.startswith("sheet.")
    ]
    others = [key for key in ctx.layout.fields if key not in own and not key.startswith("sheet.")]
    for key in (*own, *sorted(others)):
        value = ctx.values.get(key, "") or ctx.layout.fields.get(key, "")
        if value.strip():
            out.append({"item": caption_of(ctx.style, ctx.template, key), "value": value})
    return tuple(out)


def scale_text(info: SheetInfo, style: Any) -> str:
    """A sheet's scale as its title block names it: `1:1000`, `1:1000/1:100`, or the style's words for mixed
    scales; empty for a sheet of no scaled viewport."""
    if not info.scales:
        return ""
    if len(info.scales) > 1:
        return style_label(style.labels, "label.scale_mixed", {}, style.number_formats)
    scale_n, vertical_n = info.scales[0]
    return f"1:{scale_n}" if vertical_n is None else f"1:{scale_n}/1:{vertical_n}"


def sheet_records(ctx: ComposeContext) -> tuple[Record, ...]:
    """The sheets of the set in order."""
    return tuple(
        {
            "code": info.label,
            "title": info.title,
            "scale": scale_text(info, ctx.style),
            "paper": info.paper,
            "revision": info.revision,
            "date": info.date,
        }
        for info in ctx.layout.sheets
    )


def _document_records(view: DrawingView, viewport: Viewport, source: str, style: Any) -> tuple[Record, ...]:
    """The view's records of a document source, on the target's track within its range when it names one, with
    the codes of their texts (`type`, `hand`, `unit`) in the style's words and stations as displayed."""
    given: Sequence[Record] = view.table_records(source, str(viewport.options.get("wbs_level") or ""))
    span = target_range(viewport)
    names = {track.id: track.name or track.id for track in view.plan_tracks()}
    out: list[Record] = []
    for raw in given:
        track = raw.get("track")
        if span is not None and "track" in raw:
            low = raw.get("station_from", raw.get("station"))
            high = raw.get("station_to", raw.get("station"))
            if track != span[0] or low is None or high < span[1] or low > span[2]:
                continue
        record = dict(raw)
        if isinstance(track, str):
            breaks = view.chainage_breaks(track)
            for key in ("station", "station_from", "station_to"):
                if isinstance(record.get(key), (int, float)):
                    record[key] = displayed_station(breaks, float(record[key]))
            record["track"] = names.get(track, track)
        for key, prefix in (("type", "type"), ("hand", "hand"), ("item", "quantity")):
            code = record.get(key)
            if isinstance(code, str) and raw.get("coded", False):
                record[key] = _text(style, f"{prefix}.{code}", code)
        if "number" in {name for name, _kind in COLUMNS[source]}:
            record["number"] = len(out) + 1
        out.append(record)
    return tuple(out)


def table_of(view: DrawingView, viewport: Viewport, ctx: ComposeContext) -> Table | None:
    """The table of a viewport: None when its options name no source of `SOURCES`."""
    source = source_of(viewport)
    if source not in COLUMNS:
        return None
    columns, unknown = columns_of(source, viewport.options.get("columns"))
    if source == "alignment_elements":
        rows = element_records(view, viewport, ctx.style)
    elif source == "key_points":
        rows = key_point_records(view, viewport, ctx.style)
    elif source == "profile_points":
        rows = profile_records(view, viewport, ctx.style)
    elif source == "project_data":
        rows = project_records(ctx, view)
    elif source == "sheets":
        rows = sheet_records(ctx)
    else:
        rows = _document_records(view, viewport, source, ctx.style)
    return Table(source, columns, rows, unknown)


def finite(value: object) -> float | None:
    """A number of a cell, or None for a value that is missing or not finite."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)
