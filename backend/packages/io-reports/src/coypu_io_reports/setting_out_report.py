"""The setting-out table as a report's sections (T-309): the facts, then one table that holds every line.

Every number is rounded once, here, half to even, to the decimals its column shows, and the three writers
(CSV, XLSX and PDF) hold exactly that `Decimal`. So the file on the instrument, the workbook and the paper
give one value. The coordinates, the height, the chainage and the distances take the decimals asked for. A
bearing has 5 decimals (0.00001 gon is 0.02 mm at 100 m), a cant 1, a grade 3 and a radius 3.

`order` YX writes the positive Y and X of the Křovák grid (Y = -E, X = -N) and counts the bearing from the +X
axis, clockwise; EN writes E and N and counts it from grid north.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Final

from coypu_design.setting_out import OFFSET, SettingOutLine
from coypu_io_reports.csv_writer import DECIMAL_MARKS
from coypu_io_reports.model import FIXED, INTEGER, TEXT, Cell, Column, ReportSection, ReportTable
from coypu_io_reports.setting_out_labels import label

EN_ORDER: Final = "EN"
YX_ORDER: Final = "YX"
ORDERS: Final = (EN_ORDER, YX_ORDER)
MAX_DECIMALS: Final = 6


def orders(krovak: bool) -> tuple[str, ...]:
    """The orders that fit a project's grid: only the Křovák grid is written as positive Y and X."""
    return ORDERS if krovak else (EN_ORDER,)


BEARING_DECIMALS: Final = 5
CANT_DECIMALS: Final = 1
GRADE_DECIMALS: Final = 3
RADIUS_DECIMALS: Final = 3
GRID: Final = "grid"
TABLE: Final = "setting_out"


@dataclass(frozen=True)
class SettingOutInfo:
    """What the head of the file says: names, the grid, the height system and the map's scale at the middle of
    the track, mm per km (None where it is not known)."""

    project: str
    track: str
    date: str
    grid: str
    heights: str | None
    scale_mm_per_km: float | None


def fixed(value: float, decimals: int) -> Decimal:
    """`value` with exactly `decimals` places, and never a negative zero."""
    rounded = Decimal(repr(float(value))).quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_EVEN)
    return abs(rounded) if rounded == 0 else rounded


def facts(info: SettingOutInfo, order: str, language: str) -> tuple[tuple[str, str], ...]:
    mark = DECIMAL_MARKS[language]
    scale = label(language, "fact.scale_unknown")
    if info.scale_mm_per_km is not None:
        text = f"{fixed(abs(info.scale_mm_per_km), 1):f}".replace(".", mark)
        key = "fact.scale_longer" if info.scale_mm_per_km >= 0.0 else "fact.scale_shorter"
        scale = label(language, key, mm=text)
    pairs = (
        ("fact.project", info.project),
        ("fact.track", info.track),
        ("fact.date", info.date),
        ("fact.grid", info.grid),
        ("fact.heights", info.heights or label(language, "fact.heights_unnamed")),
        ("fact.scale", scale),
        ("fact.legend", label(language, "fact.legend_value")),
        ("fact.values", label(language, f"fact.values_{order}")),
    )
    return tuple((label(language, key), value) for key, value in pairs)


def columns(order: str, decimals: int, language: str) -> tuple[Column, ...]:
    first, second = ("y", "x") if order == YX_ORDER else ("e", "n")
    kinds = (
        ("line", TEXT, 0),
        ("number", INTEGER, 0),
        ("point", TEXT, 0),
        ("chainage", FIXED, decimals),
        (first, FIXED, decimals),
        (second, FIXED, decimals),
        ("height", FIXED, decimals),
        ("bearing", FIXED, BEARING_DECIMALS),
        ("radius", FIXED, RADIUS_DECIMALS),
        ("cant", FIXED, CANT_DECIMALS),
        ("grade", FIXED, GRADE_DECIMALS),
        ("distance", FIXED, decimals),
    )
    return tuple(Column(key, label(language, f"column.{key}"), kind, places) for key, kind, places in kinds)


def line_name(line: SettingOutLine, language: str) -> str:
    if line.kind != OFFSET:
        return label(language, f"line.{line.kind}")
    text = f"{line.offset_m:+g}".replace(".", DECIMAL_MARKS[language])
    return label(language, "line.offset", offset=text)


def rows(
    lines: Sequence[SettingOutLine], order: str, decimals: int, language: str
) -> tuple[tuple[Cell, ...], ...]:
    out: list[tuple[Cell, ...]] = []
    for line in lines:
        name = line_name(line, language)
        for number, point in enumerate(line.points, start=1):
            names = (label(language, f"point.{kind}") for kind in point.kinds)
            first, second, bearing = point.e, point.n, point.bearing_gon
            if order == YX_ORDER:
                first, second, bearing = -point.e, -point.n, (point.bearing_gon + 200.0) % 400.0
            turned = fixed(bearing, BEARING_DECIMALS)
            out.append(
                (
                    name,
                    number,
                    ", ".join(dict.fromkeys(text for text in names if text)),
                    fixed(point.shown, decimals),
                    fixed(first, decimals),
                    fixed(second, decimals),
                    fixed(point.h, decimals),
                    fixed(0.0, BEARING_DECIMALS) if turned >= 400 else turned,
                    "" if point.radius_m is None else fixed(point.radius_m, RADIUS_DECIMALS),
                    fixed(point.cant_mm, CANT_DECIMALS),
                    fixed(point.grade_permille, GRADE_DECIMALS),
                    fixed(point.distance_m, decimals),
                )
            )
    return tuple(out)


def section(
    lines: Sequence[SettingOutLine], info: SettingOutInfo, order: str, decimals: int, language: str
) -> ReportSection:
    """The facts and the table, as one section: one CSV file, one sheet."""
    head = ReportTable(
        "facts",
        (Column("name", label(language, "title"), TEXT), Column("value", "", TEXT)),
        tuple((name, value) for name, value in facts(info, order, language)),
    )
    body = ReportTable(TABLE, columns(order, decimals, language), rows(lines, order, decimals, language))
    return ReportSection(TABLE, label(language, "title"), (head, body))
