"""CSV of the PIs and the VPIs of an alignment design (T-176, `docs/data-contracts/design-csv.md`).

ADR 0012 assigns no package to tabular formats, so this module lives in `io-landxml`, beside the other
exchange format of a design.

Reading is strict. The file is UTF-8, with or without a BOM, with LF or CRLF line ends. Comment lines start
with `#`; before the header they may carry the options `decimal=,`, `order=EN|NE` and
`sign=auto|positive|negative`. The separator is `,` or `;`, detected from the header line. Every refused line
is reported as `file:line: message`, and a file with any refused line gives no rows at all. Files over 10 MiB
or 100 000 lines are refused before they are parsed.

The two coordinate columns are tokens, as `CLAUDE.md` and `dialects.resolve_coordinates` define them: the
order says which column holds the east-axis value, and for a Křovák CRS the sign rule turns positive
(westing, southing) values into (E, N).

Writing gives LF line ends, `,` separators and `.` decimals, and every number as Python's `repr`, which
reads back to the same float.
"""

from __future__ import annotations

import csv
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

import numpy as np

from coypu_design.alignment.alignment_design import (
    NO_TRANSITION,
    PI,
    TRANSITION_KINDS,
    VPI,
    VPI_KINDS,
    AlignmentDesign,
    CurveCant,
    TransitionSpec,
)
from coypu_design.alignment.start import CurveDefaults
from coypu_io_landxml.dialects import resolve_coordinates
from coypu_kernel.crs import ProjectCRS

PI_COLUMNS: Final = ("id", "e", "n", "radius", "l_in", "l_out", "kind_in", "kind_out", "cant_mm")
PI_REQUIRED: Final = ("e", "n")
VPI_COLUMNS: Final = ("id", "station", "height", "radius")
VPI_REQUIRED: Final = ("station", "height")
VPI_KIND_COLUMN: Final = "kind"
"""An optional fifth VPI column: the exchange label of a vertical curve, `circular` or `parabolic`. The export
writes it only when a VPI is labelled `parabolic`, so that the design reads back equal."""
MAX_BYTES: Final = 10 * 1024 * 1024
MAX_LINES: Final = 100_000
ORDERS: Final = ("EN", "NE")
SIGNS: Final = ("auto", "positive", "negative")
OPTION_KEYS: Final = ("decimal", "order", "sign")
SHOWN_LINES: Final = 50
"""The refused lines a message shows; the rest are counted."""

_NUMBER: Final = re.compile(r"[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?")
_OPTION: Final = re.compile(r"([A-Za-z_]+)=(\S+)")
_PI_CURVE_FIELDS: Final = ("radius", "l_in", "l_out", "kind_in", "kind_out", "cant_mm")


class DesignCsvError(ValueError):
    """A CSV file refused: `lines` holds one `file:line: message` per refused line, in file order."""

    def __init__(self, lines: Sequence[str]) -> None:
        self.lines = tuple(lines)
        shown = list(self.lines[:SHOWN_LINES])
        if len(self.lines) > SHOWN_LINES:
            shown.append(f"and {len(self.lines) - SHOWN_LINES} more refused lines")
        super().__init__("\n".join(shown))


@dataclass(frozen=True)
class CsvOptions:
    """What the header comments and the header line set: the separator, the decimal mark, the token order
    and the Křovák sign."""

    delimiter: str = ","
    decimal: str = "."
    order: str | None = None
    sign: str = "auto"


@dataclass(frozen=True)
class PiRow:
    """One PI line. Every value but the position may be missing (None): it then takes a default."""

    line: int
    id: str | None
    e: float
    n: float
    radius: float | None = None
    l_in: float | None = None
    l_out: float | None = None
    kind_in: str | None = None
    kind_out: str | None = None
    cant_mm: float | None = None


@dataclass(frozen=True)
class VpiRow:
    line: int
    id: str | None
    station: float
    height: float
    radius: float | None = None
    kind: str | None = None


@dataclass
class _Reader:
    """The state of one pass over a file: its name for the messages, the refusals so far, and the options."""

    name: str
    errors: list[str] = field(default_factory=list)
    options: CsvOptions = field(default_factory=CsvOptions)

    def refuse(self, line: int, message: str) -> None:
        self.errors.append(f"{self.name}:{line}: {message}")


def native_order(crs: ProjectCRS | None) -> str:
    """The CRS's own axis order: "NE" when its first axis points north or south, "EN" otherwise and without
    a CRS. EPSG:5514 is "EN"; EPSG:5513 (X southing first) is "NE"."""
    if crs is None:
        return "EN"
    axes = crs.crs.axis_info
    if axes and axes[0].direction.lower() in ("north", "south"):
        return "NE"
    return "EN"


# --- reading ----------------------------------------------------------------------------------------------


def _split_lines(path: Path, reader: _Reader) -> list[str]:
    size = path.stat().st_size
    if size > MAX_BYTES:
        raise DesignCsvError(
            [f"{reader.name}:1: the file is {size} bytes, over the cap of {MAX_BYTES} bytes"]
        )
    data = path.read_bytes()
    count = data.count(b"\n") + (0 if data.endswith(b"\n") or not data else 1)
    if count > MAX_LINES:
        raise DesignCsvError([f"{reader.name}:{MAX_LINES + 1}: the file has over {MAX_LINES} lines"])
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        line = data[: exc.start].count(b"\n") + 1
        raise DesignCsvError([f"{reader.name}:{line}: the text is not UTF-8"]) from None
    text = text.removeprefix("\ufeff")
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return [line[:-1] if line.endswith("\r") else line for line in lines]


def _options(text: str, line: int, reader: _Reader, options: dict[str, str]) -> None:
    for key, value in _OPTION.findall(text):
        key = key.lower()
        if key not in OPTION_KEYS:
            reader.refuse(line, f"unknown option '{key}'; the options are {', '.join(OPTION_KEYS)}")
            continue
        if key == "decimal" and value not in (".", ","):
            reader.refuse(line, f"decimal must be '.' or ',', not '{value}'")
        elif key == "order" and value.upper() not in ORDERS:
            reader.refuse(line, f"order must be EN or NE, not '{value}'")
        elif key == "sign" and value.lower() not in SIGNS:
            reader.refuse(line, f"sign must be auto, positive or negative, not '{value}'")
        else:
            options[key] = value.upper() if key == "order" else value.lower() if key == "sign" else value


def detect_delimiter(header: str) -> str:
    """The separator of a file, from its header line: `;` when the header holds one, `,` otherwise."""
    return ";" if ";" in header else ","


def _header(
    lines: list[str], reader: _Reader, columns: tuple[str, ...], required: tuple[str, ...]
) -> tuple[int, list[str]] | None:
    """The index of the header line and its column names; the option comments before it set the options."""
    options: dict[str, str] = {}
    for index, raw in enumerate(lines):
        stripped = raw.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            _options(stripped[1:], index + 1, reader, options)
            continue
        delimiter = detect_delimiter(raw)
        names = [name.strip().lower() for name in next(csv.reader([raw], delimiter=delimiter))]
        line = index + 1
        unknown = [name for name in names if name not in columns]
        if unknown:
            reader.refuse(line, f"unknown column '{unknown[0]}'; the columns are {','.join(columns)}")
        repeated = sorted({name for name in names if names.count(name) > 1})
        if repeated:
            reader.refuse(line, f"the column '{repeated[0]}' appears twice")
        missing = [name for name in required if name not in names]
        if missing:
            reader.refuse(line, f"the header has no '{missing[0]}' column")
        decimal = options.get("decimal", ".")
        if decimal == "," and delimiter != ";":
            reader.refuse(line, "a ',' decimal needs ';' separators")
        reader.options = CsvOptions(
            delimiter=delimiter, decimal=decimal, order=options.get("order"), sign=options.get("sign", "auto")
        )
        return index, names
    reader.refuse(max(len(lines), 1), "the file has no header line")
    return None


def _number(text: str, column: str, line: int, reader: _Reader) -> float | None:
    """The value of a cell, or None when it is empty. A refused cell is reported and gives None."""
    value = text.strip()
    if not value:
        return None
    decimal = reader.options.decimal
    if decimal == ",":
        if "." in value:
            reader.refuse(line, f"{column} '{value}' has a '.', but the file's decimal mark is ','")
            return None
        value = value.replace(",", ".")
    elif "," in value:
        reader.refuse(line, f"{column} '{value}' has a ','; write the decimal mark as '.'")
        return None
    if _NUMBER.fullmatch(value) is None:
        reader.refuse(line, f"{column} '{text.strip()[:40]}' is not a number")
        return None
    number = float(value)
    if not math.isfinite(number):
        reader.refuse(line, f"{column} '{text.strip()[:40]}' is not a finite number")
        return None
    return number


def _cells(raw: str, names: list[str], line: int, reader: _Reader) -> dict[str, str] | None:
    cells = next(csv.reader([raw], delimiter=reader.options.delimiter))
    if len(cells) != len(names):
        reader.refuse(line, f"the line has {len(cells)} fields; the header has {len(names)}")
        return None
    return dict(zip(names, cells, strict=True))


def _data_lines(lines: list[str], start: int) -> list[tuple[int, str]]:
    found = []
    for index in range(start + 1, len(lines)):
        stripped = lines[index].strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            continue
        found.append((index + 1, lines[index]))
    return found


def _late_options(lines: list[str], start: int, reader: _Reader) -> None:
    for index in range(start + 1, len(lines)):
        stripped = lines[index].strip()
        if stripped.startswith("#") and _OPTION.search(stripped[1:]):
            reader.refuse(index + 1, "an option goes before the header line")


def _ids(rows: list[tuple[int, str | None]], reader: _Reader) -> None:
    seen: dict[str, int] = {}
    for line, identifier in rows:
        if identifier is None:
            continue
        if identifier in seen:
            reader.refuse(line, f"the id '{identifier[:40]}' is already used on line {seen[identifier]}")
        else:
            seen[identifier] = line


def _kind(text: str, column: str, line: int, reader: _Reader) -> str | None:
    value = text.strip().lower()
    if not value:
        return None
    if value not in TRANSITION_KINDS:
        reader.refuse(
            line,
            f"{column} '{text.strip()[:40]}' is not a transition kind; use {', '.join(TRANSITION_KINDS)}",
        )
        return None
    return value


def _non_negative(value: float | None, column: str, line: int, reader: _Reader, *, positive: bool) -> None:
    if value is None:
        return
    if positive and value <= 0.0:
        reader.refuse(line, f"{column} {value!r} must be positive")
    elif value < 0.0:
        reader.refuse(line, f"{column} {value!r} must not be negative")


def read_pis_csv(path: Path, *, crs: ProjectCRS | None = None) -> tuple[PiRow, ...]:
    """The PI lines of a CSV file, in file order, with (e, n) as (E, N) in the project CRS. Raises
    `DesignCsvError` listing every refused line; then nothing is returned."""
    path = Path(path)
    reader = _Reader(path.name)
    lines = _split_lines(path, reader)
    found = _header(lines, reader, PI_COLUMNS, PI_REQUIRED)
    if found is None or reader.errors:
        raise DesignCsvError(reader.errors)
    start, names = found
    _late_options(lines, start, reader)
    order = reader.options.order or native_order(crs)
    sign = reader.options.sign
    krovak = crs is not None and crs.is_krovak
    if sign == "positive" and not krovak:
        reader.refuse(start + 1, "sign=positive is for a Křovák CRS only")
    parsed: list[dict] = []
    for line, raw in _data_lines(lines, start):
        cells = _cells(raw, names, line, reader)
        if cells is None:
            continue
        before = len(reader.errors)
        identifier = cells.get("id", "").strip() or None
        e = _number(cells["e"], "e", line, reader)
        n = _number(cells["n"], "n", line, reader)
        if not cells["e"].strip():
            reader.refuse(line, "e is empty; every PI needs e and n")
        if not cells["n"].strip():
            reader.refuse(line, "n is empty; every PI needs e and n")
        values = {
            key: _number(cells.get(key, ""), key, line, reader)
            for key in ("radius", "l_in", "l_out", "cant_mm")
        }
        _non_negative(values["radius"], "radius", line, reader, positive=True)
        _non_negative(values["l_in"], "l_in", line, reader, positive=False)
        _non_negative(values["l_out"], "l_out", line, reader, positive=False)
        if values["cant_mm"] is not None and values["cant_mm"] < 0.0:
            reader.refuse(
                line, f"cant_mm {values['cant_mm']!r} is negative; a cant is a magnitude towards the inside"
            )
        kinds = {key: _kind(cells.get(key, ""), key, line, reader) for key in ("kind_in", "kind_out")}
        texts = {key: cells.get(key, "").strip() for key in _PI_CURVE_FIELDS}
        parsed.append(
            {
                "line": line,
                "id": identifier,
                "e": e,
                "n": n,
                "values": values,
                "kinds": kinds,
                "texts": texts,
                "ok": len(reader.errors) == before,
            }
        )
    if len(parsed) < 2 and not reader.errors:
        reader.refuse(max(start + 1, 1), f"a design needs at least 2 PIs; the file has {len(parsed)}")
    for position in (0, len(parsed) - 1) if len(parsed) >= 2 else ():
        row = parsed[position]
        end = "start" if position == 0 else "end"
        if row["texts"]["radius"]:
            reader.refuse(row["line"], f"the {end} point carries no curve; its radius must be empty")
        for key in ("l_in", "l_out", "cant_mm"):
            if row["texts"][key] and row["values"][key] not in (None, 0.0):
                reader.refuse(row["line"], f"the {end} point carries no curve; its {key} must be empty")
        for key in ("kind_in", "kind_out"):
            if row["kinds"][key] not in (None, "none"):
                reader.refuse(row["line"], f"the {end} point carries no curve; its {key} must be empty")
    _ids([(row["line"], row["id"]) for row in parsed], reader)
    if reader.errors:
        raise DesignCsvError(sorted(reader.errors, key=_line_of))
    tokens = np.array([[row["e"], row["n"]] for row in parsed], dtype=np.float64)
    points = _resolve(tokens, crs, order, sign)
    return tuple(
        PiRow(
            line=row["line"],
            id=row["id"],
            e=float(points[index, 0]),
            n=float(points[index, 1]),
            radius=row["values"]["radius"],
            l_in=row["values"]["l_in"],
            l_out=row["values"]["l_out"],
            kind_in=row["kinds"]["kind_in"],
            kind_out=row["kinds"]["kind_out"],
            cant_mm=row["values"]["cant_mm"],
        )
        for index, row in enumerate(parsed)
    )


def _resolve(tokens: np.ndarray, crs: ProjectCRS | None, order: str, sign: str) -> np.ndarray:
    """(E, N) from the two coordinate columns: the order picks the east-axis column, and for a Křovák CRS the
    sign rule of `dialects.resolve_coordinates` applies (`auto`), or is forced (`positive`, `negative`)."""
    if crs is None or not crs.is_krovak or sign == "auto":
        if crs is None:
            east, north = (tokens[:, 1], tokens[:, 0]) if order == "NE" else (tokens[:, 0], tokens[:, 1])
            return np.column_stack([east, north])
        return resolve_coordinates(tokens, crs, order)
    east, north = (tokens[:, 1], tokens[:, 0]) if order == "NE" else (tokens[:, 0], tokens[:, 1])
    if sign == "positive":
        east, north = -east, -north
    return np.column_stack([east, north])


def _line_of(message: str) -> int:
    match = re.search(r":([0-9]+): ", message)
    return int(match.group(1)) if match else 0


def read_vpis_csv(path: Path) -> tuple[VpiRow, ...]:
    """The VPI lines of a CSV file, in file order: station (absolute metres) and height. Raises
    `DesignCsvError` listing every refused line."""
    path = Path(path)
    reader = _Reader(path.name)
    lines = _split_lines(path, reader)
    found = _header(lines, reader, (*VPI_COLUMNS, VPI_KIND_COLUMN), VPI_REQUIRED)
    if found is None or reader.errors:
        raise DesignCsvError(reader.errors)
    start, names = found
    _late_options(lines, start, reader)
    rows: list[VpiRow] = []
    texts: list[str] = []
    ids: list[tuple[int, str | None]] = []
    for line, raw in _data_lines(lines, start):
        cells = _cells(raw, names, line, reader)
        if cells is None:
            continue
        ids.append((line, cells.get("id", "").strip() or None))
        before = len(reader.errors)
        station = _number(cells["station"], "station", line, reader)
        height = _number(cells["height"], "height", line, reader)
        radius = _number(cells.get("radius", ""), "radius", line, reader)
        kind = cells.get(VPI_KIND_COLUMN, "").strip().lower() or None
        if kind is not None and kind not in VPI_KINDS:
            reader.refuse(line, f"kind '{kind[:40]}' is not a vertical curve kind; use circular or parabolic")
        for key, value in (("station", station), ("height", height)):
            if value is None and not cells[key].strip():
                reader.refuse(line, f"{key} is empty; every VPI needs a station and a height")
        _non_negative(radius, "radius", line, reader, positive=True)
        if len(reader.errors) == before and station is not None and height is not None:
            identifier = cells.get("id", "").strip() or None
            rows.append(VpiRow(line, identifier, station, height, radius, kind))
            texts.append(cells.get("radius", "").strip())
    if len(rows) < 2 and not reader.errors:
        reader.refuse(max(start + 1, 1), f"a design needs at least 2 VPIs; the file has {len(rows)}")
    for position in (0, len(rows) - 1) if len(rows) >= 2 else ():
        if texts[position]:
            end = "first" if position == 0 else "last"
            reader.refuse(rows[position].line, f"the {end} VPI carries no curve; its radius must be empty")
    _ids(ids, reader)
    if reader.errors:
        raise DesignCsvError(sorted(reader.errors, key=_line_of))
    return tuple(rows)


# --- merging with defaults ----------------------------------------------------------------------------------


def _existing_inner(existing: AlignmentDesign | None, k: int, count: int) -> PI | None:
    if existing is None or not 0 < k < len(existing.pis) - 1 or not 0 < k < count - 1:
        return None
    return existing.pis[k]


def _transition(
    kind: str | None,
    length: float | None,
    existing: TransitionSpec | None,
    radius: float | None,
    defaults: CurveDefaults | None,
) -> TransitionSpec:
    if kind is None:
        kind = (
            existing.kind if existing is not None else defaults.transition if defaults is not None else "none"
        )
    if length is None:
        if existing is not None and existing.kind == kind:
            length = existing.length
        elif kind == "none" or radius is None:
            length = 0.0
        elif defaults is not None:
            length = float(defaults.transition_length(radius))
        else:
            length = 0.0
    if kind == "none" and length == 0.0:
        return NO_TRANSITION
    return TransitionSpec(kind, length)


def pis_from_rows(
    rows: Sequence[PiRow],
    *,
    defaults: CurveDefaults | None = None,
    existing: AlignmentDesign | None = None,
) -> tuple[tuple[PI, ...], tuple[CurveCant, ...]]:
    """The PIs and the cant of the PI lines. A missing value takes the existing design's value of the inner
    PI at the same index, then the defaults (a template's): the radius, the transition kinds, and the lengths
    from the template's rule at the radius. The locks and the cant ramps of an existing design are kept when
    the PI count is unchanged. Raises `ValueError` when the length rule has no value."""
    count = len(rows)
    same_count = existing is not None and len(existing.pis) == count
    cant_at = {item.pi_index: item for item in existing.cant} if same_count and existing is not None else {}
    pis: list[PI] = []
    cant: list[CurveCant] = []
    for k, row in enumerate(rows):
        if k in (0, count - 1):
            pis.append(PI(row.e, row.n, None))
            continue
        old = _existing_inner(existing, k, count)
        radius = row.radius
        if radius is None:
            radius = old.radius if old is not None else defaults.radius_m if defaults is not None else None
        entry = _transition(row.kind_in, row.l_in, old.entry if old is not None else None, radius, defaults)
        exit_ = _transition(row.kind_out, row.l_out, old.exit if old is not None else None, radius, defaults)
        locks = old.locks if same_count and old is not None else frozenset()
        pis.append(PI(row.e, row.n, radius, entry, exit_, locks))
        previous = cant_at.get(k)
        if row.cant_mm is not None:
            ramps = (
                (previous.ramp_in, previous.ramp_out)
                if previous is not None
                else ((None, None), (None, None))
            )
            cant.append(CurveCant(k, row.cant_mm, *ramps))
        elif previous is not None:
            cant.append(previous)
    return tuple(pis), tuple(cant)


def vpis_from_rows(
    rows: Sequence[VpiRow],
    *,
    defaults: CurveDefaults | None = None,
    existing: AlignmentDesign | None = None,
) -> tuple[VPI, ...]:
    """The VPIs of the VPI lines. An inner VPI's missing radius takes the existing design's value at the same
    index when the VPI count is unchanged, then the defaults' vertical radius. The kind label of an existing
    VPI is kept when the count is unchanged."""
    count = len(rows)
    same_count = existing is not None and len(existing.vpis) == count
    vpis: list[VPI] = []
    for i, row in enumerate(rows):
        old = existing.vpis[i] if same_count and existing is not None else None
        radius = row.radius
        if i in (0, count - 1):
            radius = None
        elif radius is None:
            radius = old.radius if old is not None else defaults.vertical_radius_m if defaults else None
        kind = row.kind or (old.kind if old is not None else "circular")
        vpis.append(VPI(row.station, row.height, radius, kind))
    return tuple(vpis)


# --- writing ----------------------------------------------------------------------------------------------


def _text(value: float | None) -> str:
    return "" if value is None else repr(float(value))


def _write(path: Path, lines: list[str]) -> None:
    Path(path).write_bytes(("\n".join(lines) + "\n").encode("utf-8"))


def _row(cells: Sequence[str]) -> str:
    for cell in cells:
        if any(ch in cell for ch in ',";\r\n'):
            raise ValueError(f"the value '{cell[:40]}' cannot be written to a CSV cell")
    return ",".join(cells)


def write_pis_csv(
    path: Path, design: AlignmentDesign, *, crs: ProjectCRS | None = None, order: str | None = None
) -> tuple[str, ...]:
    """Write the design's PIs (with each curve's cant) to `path`. Returns warnings for what the file cannot
    hold: explicit cant ramps and locks. For a Křovák CRS the values are written as the CRS holds them, with
    `sign=negative`, so that they read back unchanged."""
    chosen = order or native_order(crs)
    if chosen not in ORDERS:
        raise ValueError(f"order must be EN or NE, not '{chosen}'")
    options = f"# order={chosen}"
    if crs is not None and crs.is_krovak:
        options += " sign=negative"
    lines = ["# COYPU Builder design CSV: PIs", options, ",".join(PI_COLUMNS)]
    cant_at = {item.pi_index: item for item in design.cant}
    warnings: list[str] = []
    last = len(design.pis) - 1
    for k, pi in enumerate(design.pis):
        first, second = (pi.n, pi.e) if chosen == "NE" else (pi.e, pi.n)
        cells = [f"PI{k}", _text(first), _text(second)]
        if k in (0, last):
            cells += ["", "", "", "", "", ""]
        else:
            item = cant_at.get(k)
            cells += [
                _text(pi.radius),
                _text(pi.entry.length),
                _text(pi.exit.length),
                pi.entry.kind,
                pi.exit.kind,
                _text(item.cant_mm) if item is not None else "",
            ]
            if item is not None and (item.ramp_in != (None, None) or item.ramp_out != (None, None)):
                warnings.append(f"the cant ramps of PI {k} are not written: the CSV holds the cant only")
        if pi.locks:
            warnings.append(f"the locks of PI {k} are not written")
        lines.append(_row(cells))
    _write(path, lines)
    return tuple(warnings)


def write_vpis_csv(path: Path, design: AlignmentDesign) -> tuple[str, ...]:
    """Write the design's VPIs to `path`: station (absolute metres), height and radius, and the `kind` column
    when a VPI is labelled `parabolic`. A VPI file holds the whole profile, so there are no warnings."""
    labelled = any(vpi.kind != "circular" for vpi in design.vpis)
    columns = (*VPI_COLUMNS, VPI_KIND_COLUMN) if labelled else VPI_COLUMNS
    lines = ["# COYPU Builder design CSV: VPIs", ",".join(columns)]
    for i, vpi in enumerate(design.vpis):
        cells = [f"VPI{i}", _text(vpi.station), _text(vpi.height), _text(vpi.radius)]
        lines.append(_row([*cells, vpi.kind] if labelled else cells))
    _write(path, lines)
    return ()
