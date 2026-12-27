"""The report's sections (ADR 0027 §8, T-213 contracts 1 and 2): pure, from the records the client shows.

`build_sections` turns a quantity result, its estimate and a variant comparison into `ReportSection`s, in the
order of `SECTIONS`. A section holds one or more `ReportTable`s, each a header of `Column`s and rows of cells.
A cell is a `str`, an `int`, a `float` or a `Decimal`, never a formatted number: a float is the engine's own
value, and a `Decimal` is the estimate's amount as it was rounded once per line (T-212), so a writer formats
it and never rounds again. A unit or a currency is a column of its own. A missing value is the empty text.

The labels come from `labels.tr` in the report's language; codes, item names, units and statuses stay as they
are. Every total that depends on the grouping (the estimate's) is shown beside the grouping it was made with.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Final

from coypu_design.cost.estimate import UNPRICED, ZONE_PREFIX, Estimate, EstimateLine, classify
from coypu_design.cost.pricelist import PriceList
from coypu_design.quantities.compare import Comparison
from coypu_design.quantities.group import NO_STATION, UNASSIGNED, GroupSum, Key, group
from coypu_design.quantities.records import (
    Quantity,
    QuantityResult,
    junction_beds,
    rule_totals,
)
from coypu_design.quantities.rules import DEDUCTED, DEFAULT_RULES
from coypu_io_reports.labels import CS_WORDS, ENGLISH, tr

SECTIONS: Final = ("summary", "quantities", "estimate", "unpriced", "compare", "records", "parcels")
"""Every section, in the order a report holds them."""
DEFAULT_SECTIONS: Final = ("quantities", "estimate")
PRICED_SECTIONS: Final = frozenset({"estimate", "unpriced"})
"""The sections that read the estimate, so they need an active price list."""

TEXT: Final = "text"
INTEGER: Final = "integer"
QUANTITY: Final = "quantity"
MONEY: Final = "money"
PRICE: Final = "price"
PERCENT: Final = "percent"
VALUE: Final = "value"
FIXED: Final = "fixed"
"""The column kinds. A writer takes its width and number format from the kind; `VALUE` holds a caption's
value of any type, and a writer formats each of its cells by the cell's type. `FIXED` is a number with the
column's decimals and no grouping, as a coordinate is written (T-309)."""
KINDS: Final = (TEXT, INTEGER, QUANTITY, MONEY, PRICE, PERCENT, VALUE, FIXED)

SI_UNITS: Final[Mapping[str, str]] = {
    "length": "m",
    "area": "m2",
    "volume": "m3",
    "mass": "kg",
    "count": "pcs",
}
"""The SI unit of each record dimension: a record's value is in it (ADR 0027 §1)."""
ENTITIES_PER_ROW: Final = 20
"""The entities an unpriced row names; the rest are counted as `+N`."""
_RANGE: Final = re.compile(r"^(\S+) to (\S+)$")

Cell = str | int | float | Decimal


@dataclass(frozen=True)
class ParcelRow:
    """A cadastral parcel the corridor crosses (T-259): its number, its cadastral zone's code, its national
    reference and its area [m²] within the corridor's footprint."""

    number: str
    zone: str
    reference: str
    area_m2: float


@dataclass(frozen=True)
class Column:
    """One column: its label key, its label in the report's language, its kind, and for money and prices the
    decimals of the price list."""

    key: str
    label: str
    kind: str = TEXT
    decimals: int = 2


@dataclass(frozen=True)
class ReportTable:
    """A header and its rows. Every row has one cell per column."""

    key: str
    columns: tuple[Column, ...]
    rows: tuple[tuple[Cell, ...], ...]


@dataclass(frozen=True)
class ReportSection:
    """One section of `SECTIONS`: its key (the sheet's name and the CSV file's suffix), its title in the
    report's language, its tables, and the name of its sheet where that is not the key (T-315: in Czech)."""

    key: str
    title: str
    tables: tuple[ReportTable, ...]
    sheet: str = ""


def _in_words(section: ReportSection, locale: str) -> ReportSection:
    """`section` with the words among its values in Czech (`CS_WORDS`), and its sheet named by its title."""
    if locale == ENGLISH:
        return section
    tables = []
    for table in section.tables:
        words = [CS_WORDS.get(column.key.rsplit(".", 1)[-1], {}) for column in table.columns]
        rows = tuple(
            tuple(
                known.get(cell, cell) if known and isinstance(cell, str) else cell
                for known, cell in zip(words, row, strict=True)
            )
            for row in table.rows
        )
        tables.append(replace(table, rows=rows))
    return replace(section, tables=tuple(tables), sheet=section.title)


@dataclass(frozen=True, eq=False)
class ReportInfo:
    """What the summary names besides the records: the project and variant names, the report's date (from the
    caller's clock, never read here), whether the result is stale, the price list the estimate was made with,
    the compared variant's name and whether its result is stale, and labels for entity ids (an id without one
    is shown as it is). `unmeasured` names each design whose corridor the result does not hold, with the
    reason (T-317): the summary and the quantities list them first, so no total passes for a complete one."""

    project: str = ""
    variant_name: str = ""
    date: str = ""
    stale: bool = False
    pricelist: PriceList | None = None
    compare_name: str = ""
    compare_stale: bool = False
    entity_labels: Mapping[str, str] = field(default_factory=dict)
    unmeasured: tuple[tuple[str, str], ...] = ()


def key_text(key: Key) -> str:
    """A grouping key as a request names it: `wbs:<depth>` for a WBS depth, else its name."""
    return key if isinstance(key, str) else f"{key[0]}:{key[1]}"


def _key_name(key: Key) -> str:
    return key if isinstance(key, str) else key[0]


def _key_column(key: Key, locale: str) -> Column:
    if isinstance(key, str):
        return Column(f"key.{key}", tr(f"key.{key}", locale))
    return Column("key.wbs_depth", tr("key.wbs_depth", locale, depth=key[1]))


def _label(text: str, locale: str) -> str:
    """A group's label in the report's language: the engine's placeholders and a station range are words, a
    value is kept as it is."""
    if locale == ENGLISH:
        return text
    if text == UNASSIGNED:
        return tr("value.unassigned", locale)
    if text == NO_STATION:
        return tr("value.no_station", locale)
    matched = _RANGE.match(text)
    if matched is not None:
        return tr("value.range", locale, start=matched.group(1), end=matched.group(2))
    return text


def _labels(labels: Sequence[str], locale: str) -> tuple[str, ...]:
    return tuple(_label(text, locale) for text in labels)


def _grouping(keys: Sequence[Key], locale: str) -> str:
    return ", ".join(key_text(key) for key in keys) if keys else tr("value.no_grouping", locale)


def _column(key: str, locale: str, kind: str = TEXT, decimals: int = 2) -> Column:
    return Column(key, tr(key, locale), kind, decimals)


def _text(value: object) -> str:
    return "" if value is None else str(value)


def _number(value: float | None) -> float | str:
    return "" if value is None else value


def _caption(key: str, value: Cell, locale: str, unit: str = "") -> tuple[Cell, ...]:
    return (tr(key, locale), value, unit)


def _summary(
    result: QuantityResult,
    estimate: Estimate | None,
    compare: Comparison | None,
    keys: Sequence[Key],
    locale: str,
    info: ReportInfo,
) -> ReportSection:
    decimals = estimate.decimals if estimate is not None else 2
    rows: list[tuple[Cell, ...]] = [
        _caption("caption.project", info.project, locale),
        _caption("caption.variant", info.variant_name, locale),
        _caption("caption.variant_id", result.variant_id, locale),
        _caption("caption.history_position", result.history_position, locale),
        _caption("caption.date", info.date, locale),
    ]
    if info.stale:
        rows.append(_caption("caption.stale", tr("value.stale", locale), locale))
    rows.append(_caption("caption.grouping", _grouping(keys, locale), locale))
    rows.append(_caption("caption.records", len(result.records), locale))
    if estimate is not None:
        currency = estimate.currency
        rows += [
            _caption("caption.pricelist", "" if info.pricelist is None else info.pricelist.name, locale),
            _caption("caption.pricelist_hash", estimate.pricelist_hash, locale),
            _caption("caption.currency", currency, locale),
            _caption("caption.priced_total", estimate.priced_total, locale, currency),
            _caption("caption.total", estimate.total, locale, currency),
            _caption(
                "caption.unpriced_records", sum(item.count for item in estimate.unpriced_counts), locale
            ),
            _caption("caption.skipped_records", sum(item.count for item in estimate.skipped), locale),
        ]
    if compare is not None:
        rows.append(_caption("caption.compare_with", info.compare_name or compare.variant_b, locale))
    captions = ReportTable(
        "captions",
        (
            _column("column.caption", locale),
            _column("column.value", locale, VALUE, decimals),
            _column("column.unit", locale),
        ),
        tuple(rows),
    )
    total = group(result.records, (), variant_id=result.variant_id).total
    measured = _Measured(result, locale)
    totals = ReportTable(
        "totals",
        (
            _column("column.code", locale),
            _column("column.dimension", locale),
            _column("column.unit", locale),
            _column("column.quantity", locale, QUANTITY),
            _column("column.records", locale, INTEGER),
            *measured.columns,
        ),
        tuple(
            (
                item.code,
                item.dimension,
                SI_UNITS[item.dimension],
                item.value,
                item.count,
                *measured.of_sum(item),
            )
            for item in total
        ),
    )
    tables = (captions, *_unmeasured(locale, info), totals)
    return ReportSection("summary", tr("section.summary", locale), tables)


class _Measured:
    """The last column of a table of quantities, "Measured" (T-322): by which measuring rule each row's value
    is measured, empty where no rule changes it. There is one only where the project follows another rule than
    the default, so a report by the default rules is what it was before there was a choice."""

    def __init__(self, result: QuantityResult, locale: str) -> None:
        self.locale = locale
        self.shown = result.rules != DEFAULT_RULES
        self.by_code = {record.code: record.basis for record in result.records if record.basis}

    @property
    def columns(self) -> tuple[Column, ...]:
        return (_column("column.measured", self.locale),) if self.shown else ()

    def cells(self, bases: Sequence[str], beds: float = 0.0) -> tuple[Cell, ...]:
        """The cell of a row whose quantities follow `bases`, with `beds` cubic metres of junctions' own
        ballast among them."""
        if not self.shown:
            return ()
        words = [tr(f"measured.{basis}", self.locale) for basis in bases if basis]
        if beds and DEDUCTED in bases:
            words.append(tr("measured.junction_beds", self.locale, volume=_cubic(beds, self.locale)))
        return ("; ".join(words),)

    def of_code(self, code: str) -> tuple[Cell, ...]:
        return self.cells((self.by_code.get(code, ""),))

    def of_sum(self, item: GroupSum) -> tuple[Cell, ...]:
        return self.cells((item.basis,), item.junction_beds)

    def of_record(self, record: Quantity) -> tuple[Cell, ...]:
        if self.shown and self.by_code.get(record.code) == DEDUCTED and junction_beds((record,)):
            return (tr("measured.with_bearers", self.locale),)
        return self.cells((record.basis,))


def _cubic(value: float, locale: str) -> str:
    text = f"{value:.3f} m3"
    return text if locale == ENGLISH else text.replace(".", ",")


def rules_section(result: QuantityResult, locale: str = ENGLISH) -> tuple[ReportSection, ...]:
    """The workbook's last sheet (T-322): each measuring rule a quantity depends on, what it is and its volume
    of all records, and the junctions' own ballast beds, which hold their bearers' space by either rule. None
    when no quantity depends on one."""
    totals = {item.basis: item.value for item in rule_totals(result.records)}
    rules = {"rule.fill": result.rules.fill_from, "rule.ballast": result.rules.ballast_sleepers}
    unit = SI_UNITS["volume"]
    rows: list[tuple[Cell, ...]] = [
        (tr(rule, locale), tr(f"measured.{basis}", locale), totals[basis], unit)
        for rule, basis in rules.items()
        if basis in totals
    ]
    beds = junction_beds(result.records)
    if beds and result.rules.ballast_sleepers in totals:
        rows.append((tr("rule.junction_beds", locale), tr("measured.with_bearers", locale), beds, unit))
    if not rows:
        return ()
    table = ReportTable(
        "rules",
        (
            _column("column.rule", locale),
            _column("column.measured", locale, VALUE),
            _column("column.quantity", locale, QUANTITY),
            _column("column.unit", locale),
        ),
        tuple(rows),
    )
    title = tr("section.rules", locale)
    return (ReportSection("rules", title, (table,), sheet=title),)


def _unmeasured(locale: str, info: ReportInfo) -> tuple[ReportTable, ...]:
    """The designs without a measured corridor and why; no table when there is none."""
    if not info.unmeasured:
        return ()
    table = ReportTable(
        "not_measured",
        (_column("column.not_measured", locale), _column("column.reason", locale)),
        tuple((name, tr(f"reason.{reason}", locale)) for name, reason in info.unmeasured),
    )
    return (table,)


def _quantities(result: QuantityResult, keys: Sequence[Key], locale: str, info: ReportInfo) -> ReportSection:
    grouping = group(result.records, keys, variant_id=result.variant_id)
    key_columns = tuple(_key_column(key, locale) for key in keys)
    measured = _Measured(result, locale)
    value_columns = (
        _column("column.code", locale),
        _column("column.dimension", locale),
        _column("column.unit", locale),
        _column("column.quantity", locale, QUANTITY),
        _column("column.records", locale, INTEGER),
        *measured.columns,
    )
    groups = ReportTable(
        "groups",
        key_columns + value_columns,
        tuple(
            (
                *_labels(part.labels, locale),
                item.code,
                item.dimension,
                SI_UNITS[item.dimension],
                item.value,
                item.count,
                *measured.of_sum(item),
            )
            for part in grouping.groups
            for item in part.sums
        ),
    )
    total = ReportTable(
        "total",
        value_columns,
        tuple(
            (
                item.code,
                item.dimension,
                SI_UNITS[item.dimension],
                item.value,
                item.count,
                *measured.of_sum(item),
            )
            for item in grouping.total
        ),
    )
    tables = (*_unmeasured(locale, info), groups, total)
    return ReportSection("quantities", tr("section.quantities", locale), tables)


def _estimate(estimate: Estimate, locale: str, result: QuantityResult) -> ReportSection:
    keys = estimate.keys
    decimals = estimate.decimals
    currency = estimate.currency
    key_columns = tuple(_key_column(key, locale) for key in keys)
    money = _column("column.amount", locale, MONEY, decimals)
    currency_column = _column("column.currency", locale)
    measured = _Measured(result, locale)
    noted = any(line.as_fill for line in estimate.lines)
    lines = ReportTable(
        "lines",
        (
            *key_columns,
            _column("column.item_code", locale),
            _column("column.item_name", locale),
            _column("column.unit", locale),
            _column("column.quantity", locale, QUANTITY),
            _column("column.unit_price", locale, PRICE, decimals),
            money,
            currency_column,
            _column("column.records", locale, INTEGER),
            *((_column("column.note", locale),) if noted else ()),
            *measured.columns,
        ),
        tuple(
            (
                *_labels(line.labels, locale),
                line.code,
                line.name,
                line.unit,
                line.quantity,
                line.unit_price,
                line.amount,
                currency,
                line.count,
                *((_as_fill(line, locale),) if noted else ()),
                *measured.cells(line.measured),
            )
            for line in estimate.lines
        ),
    )
    subtotals = ReportTable(
        "subtotals",
        (*key_columns, _column("column.subtotal", locale, MONEY, decimals), currency_column),
        tuple((*_labels(item.labels, locale), item.amount, currency) for item in estimate.subtotals),
    )
    adjustments = ReportTable(
        "adjustments",
        (
            _column("column.adjustment_code", locale),
            _column("column.adjustment_name", locale),
            _column("column.percent", locale, PERCENT),
            _column("column.applies_to", locale),
            _column("column.base", locale, MONEY, decimals),
            money,
            currency_column,
        ),
        tuple(
            (item.code, item.name, item.percent, item.applies_to, item.base, item.amount, currency)
            for item in estimate.adjustments
        ),
    )
    grouping = _grouping(keys, locale)
    totals = ReportTable(
        "totals",
        (_column("column.caption", locale), _column("column.grouping", locale), money, currency_column),
        (
            (tr("caption.priced_total", locale), grouping, estimate.priced_total, currency),
            (tr("caption.total", locale), grouping, estimate.total, currency),
        ),
    )
    counts = ReportTable(
        "counts",
        (
            _column("column.kind", locale),
            _column("column.status", locale),
            _column("column.records", locale, INTEGER),
        ),
        tuple((tr("value.unpriced", locale), item.status, item.count) for item in estimate.unpriced_counts)
        + tuple((tr("value.skipped", locale), item.status, item.count) for item in estimate.skipped),
    )
    tables = (lines, subtotals, adjustments, totals, counts)
    return ReportSection("estimate", tr("section.estimate", locale), tables)


def _as_fill(line: EstimateLine, locale: str) -> str:
    """What a line says of the fill's zones that take the fill's price (T-322)."""
    zones = ", ".join(code.removeprefix(ZONE_PREFIX) for code in line.as_fill)
    return tr("value.as_fill", locale, zones=zones) if zones else ""


def _entities(ids: Sequence[str], locale: str, info: ReportInfo) -> str:
    shown = [info.entity_labels.get(entity, entity) for entity in ids[:ENTITIES_PER_ROW]]
    if len(ids) > ENTITIES_PER_ROW:
        shown.append(tr("value.more", locale, count=len(ids) - ENTITIES_PER_ROW))
    return "; ".join(shown)


def _unpriced_entities(
    result: QuantityResult, pricelist: PriceList | None
) -> dict[tuple[str, str], list[str]]:
    """The entities of the unpriced records, by code and dimension, each once, sorted."""
    found: dict[tuple[str, str], set[str]] = {}
    if pricelist is None:
        return {}
    for record in result.records:
        if classify(pricelist, record)[0] == UNPRICED:
            found.setdefault((record.code, record.dimension), set()).add(record.entity_id)
    return {key: sorted(ids) for key, ids in found.items()}


def _unpriced(result: QuantityResult, estimate: Estimate, locale: str, info: ReportInfo) -> ReportSection:
    entities = _unpriced_entities(result, info.pricelist)
    measured = _Measured(result, locale)
    table = ReportTable(
        "unpriced",
        (
            _column("column.code", locale),
            _column("column.dimension", locale),
            _column("column.unit", locale),
            _column("column.quantity", locale, QUANTITY),
            _column("column.records", locale, INTEGER),
            _column("column.entities", locale),
            *measured.columns,
        ),
        tuple(
            (
                item.code,
                item.dimension,
                SI_UNITS[item.dimension],
                item.value,
                item.count,
                _entities(entities.get((item.code, item.dimension), []), locale, info),
                *measured.of_code(item.code),
            )
            for item in estimate.unpriced
        ),
    )
    return ReportSection("unpriced", tr("section.unpriced", locale), (table,))


def _compare(compare: Comparison, locale: str, info: ReportInfo, result: QuantityResult) -> ReportSection:
    key_columns = tuple(_key_column(key, locale) for key in compare.keys)
    rows: list[tuple[Cell, ...]] = [
        (tr("caption.variant_a", locale), info.variant_name or compare.variant_a),
        (tr("caption.variant_b", locale), info.compare_name or compare.variant_b),
    ]
    if info.compare_stale:
        rows.append((tr("caption.stale", locale), tr("value.stale", locale)))
    captions = ReportTable(
        "captions", (_column("column.caption", locale), _column("column.value", locale, VALUE)), tuple(rows)
    )
    measured = _Measured(result, locale)
    sum_columns = (
        _column("column.code", locale),
        _column("column.dimension", locale),
        _column("column.unit", locale),
        _column("column.a", locale, QUANTITY),
        _column("column.b", locale, QUANTITY),
        _column("column.difference", locale, QUANTITY),
        *measured.columns,
    )
    groups = ReportTable(
        "groups",
        key_columns + sum_columns,
        tuple(
            (
                *_labels(part.labels, locale),
                item.code,
                item.dimension,
                SI_UNITS[item.dimension],
                item.a,
                item.b,
                item.difference,
                *measured.of_code(item.code),
            )
            for part in compare.groups
            for item in part.sums
        ),
    )
    total = ReportTable(
        "total",
        sum_columns,
        tuple(
            (
                item.code,
                item.dimension,
                SI_UNITS[item.dimension],
                item.a,
                item.b,
                item.difference,
                *measured.of_code(item.code),
            )
            for item in compare.total
        ),
    )
    tables = [captions, groups, total]
    if compare.estimate_a is not None and compare.estimate_b is not None:
        decimals = compare.estimate_a.decimals
        currency = compare.estimate_a.currency
        currency_column = _column("column.currency", locale)
        followed: dict[str, set[str]] = {}
        for line in (*compare.estimate_a.lines, *compare.estimate_b.lines):
            followed.setdefault(line.code, set()).update(line.measured)
        amount_columns = (
            _column("column.amount_a", locale, MONEY, decimals),
            _column("column.amount_b", locale, MONEY, decimals),
            _column("column.difference", locale, MONEY, decimals),
        )
        tables.append(
            ReportTable(
                "amounts",
                (
                    *key_columns,
                    _column("column.item_code", locale),
                    _column("column.item_name", locale),
                    _column("column.unit", locale),
                    _column("column.quantity_a", locale, QUANTITY),
                    _column("column.quantity_b", locale, QUANTITY),
                    *amount_columns,
                    currency_column,
                    *measured.columns,
                ),
                tuple(
                    (
                        *_labels(item.labels, locale),
                        item.code,
                        item.name,
                        item.unit,
                        item.quantity_a,
                        item.quantity_b,
                        item.amount_a,
                        item.amount_b,
                        item.difference,
                        currency,
                        *measured.cells(sorted(followed.get(item.code, ()))),
                    )
                    for item in compare.amounts
                ),
            )
        )
        total_a, total_b = compare.estimate_a.total, compare.estimate_b.total
        tables.append(
            ReportTable(
                "amount_totals",
                (
                    _column("column.caption", locale),
                    _column("column.grouping", locale),
                    *amount_columns,
                    currency_column,
                ),
                (
                    (
                        tr("caption.total", locale),
                        _grouping(compare.keys, locale),
                        total_a,
                        total_b,
                        total_b - total_a,
                        currency,
                    ),
                ),
            )
        )
    return ReportSection("compare", tr("section.compare", locale), tuple(tables))


def _records(result: QuantityResult, locale: str) -> ReportSection:
    measured = _Measured(result, locale)
    table = ReportTable(
        "records",
        (
            _column("column.entity", locale),
            _column("column.lineage", locale),
            _column("column.code", locale),
            _column("column.dimension", locale),
            _column("column.unit", locale),
            _column("column.quantity", locale, QUANTITY),
            _column("column.track", locale),
            _column("column.station_from", locale, QUANTITY),
            _column("column.station_to", locale, QUANTITY),
            _column("column.status", locale),
            _column("column.stage", locale),
            _column("column.wbs", locale),
            _column("column.mode", locale),
            _column("column.source", locale),
            *measured.columns,
        ),
        tuple(
            (
                record.entity_id,
                record.lineage,
                record.code,
                record.dimension,
                SI_UNITS[record.dimension],
                record.value,
                _text(record.track_id),
                _number(record.s_from),
                _number(record.s_to),
                _text(record.status),
                _text(record.stage_id),
                _text(record.wbs_code),
                _text(record.mode),
                record.source,
                *measured.of_record(record),
            )
            for record in result.records
        ),
    )
    return ReportSection("records", tr("section.records", locale), (table,))


def _parcels(rows: Sequence[ParcelRow], locale: str) -> ReportSection:
    table = ReportTable(
        "parcels",
        (
            _column("column.parcel_number", locale),
            _column("column.cadastral_zone", locale),
            _column("column.parcel_reference", locale),
            _column("column.area_in_footprint", locale, QUANTITY),
            _column("column.unit", locale),
        ),
        tuple((row.number, row.zone, row.reference, row.area_m2, SI_UNITS["area"]) for row in rows),
    )
    return ReportSection("parcels", tr("section.parcels", locale), (table,))


def chosen_sections(sections: Sequence[str]) -> tuple[str, ...]:
    """The sections asked for, each once, in the order of `SECTIONS`. Raises `KeyError` with the name of a
    section that is not one."""
    for name in sections:
        if name not in SECTIONS:
            raise KeyError(name)
    return tuple(name for name in SECTIONS if name in sections)


def build_sections(
    result: QuantityResult,
    estimate: Estimate | None,
    compare: Comparison | None,
    *,
    sections: Sequence[str] = DEFAULT_SECTIONS,
    group_by: Sequence[Key] = (),
    locale: str = ENGLISH,
    info: ReportInfo | None = None,
    parcels: Sequence[ParcelRow] = (),
) -> tuple[ReportSection, ...]:
    """The sections asked for, in the order of `SECTIONS` (contract 2). Pure: it reads only its arguments.

    `estimate` must have been made from `result` with `group_by`, and `compare` must have `result`'s variant
    as its `a`. The `estimate` and `unpriced` sections need `estimate`, and the `compare` section needs
    `compare`: without it, a `ValueError` names the section. An unknown section raises `KeyError`, and an
    unknown key a keyed `MessageError` of the grouping. The `parcels` section lists `parcels` (T-259), which
    is empty without a parcels source."""
    held = info if info is not None else ReportInfo()
    keys = tuple(group_by)
    built: list[ReportSection] = []
    for name in chosen_sections(sections):
        if name in PRICED_SECTIONS and estimate is None:
            raise ValueError(name)
        if name == "compare" and compare is None:
            raise ValueError(name)
        if name == "summary":
            built.append(_summary(result, estimate, compare, keys, locale, held))
        elif name == "quantities":
            built.append(_quantities(result, keys, locale, held))
        elif name == "estimate":
            assert estimate is not None
            built.append(_estimate(estimate, locale, result))
        elif name == "unpriced":
            assert estimate is not None
            built.append(_unpriced(result, estimate, locale, held))
        elif name == "compare":
            assert compare is not None
            built.append(_compare(compare, locale, held, result))
        elif name == "parcels":
            built.append(_parcels(parcels, locale))
        else:
            built.append(_records(result, locale))
    return tuple(_in_words(section, locale) for section in built)
