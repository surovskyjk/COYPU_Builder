"""The price lists' and the estimate's wire messages (T-212, ADR 0027 §5): `pricelist.list`,
`pricelist.import`, `pricelist.set_active` and `estimate.get`; and the report's, `report.export` (T-213, ADR
0027 §8). `COST_METHODS` and `REPORT_METHODS` join the method table through `messages.FEATURE_METHODS`. This
module imports `spec.py` and the quantity filters it shares, never `messages.py`.

Money is decimal (ADR 0027 §5): every quantity, unit price, percent and amount of an estimate is a decimal
text, such as `"1250.40"`, never a float, so a client shows exactly what the backend summed.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.messages_quantities import MeasureRulesDTO, QuantityFilterDTO
from coypu_protocol.spec import ErrorCode, MessageRef, MethodSpec, Stability


class PriceListDTO(msgspec.Struct, frozen=True):
    hash: str  # the SHA-256 of the list's text, the key the project stores it under
    name: str
    currency: str  # three upper-case letters
    decimals: int  # the places an amount is rounded to, 0 to 4
    items: int  # the number of price items
    adjustments: int  # the number of adjustments
    source: str  # "project" (embedded in this project) or "builtin" (a shipped example)
    active: bool  # true for the project's active list
    description: str = ""


class PriceListListResult(msgspec.Struct, frozen=True):
    lists: tuple[PriceListDTO, ...]  # the lists the project embeds, by name then hash
    active: str | None  # the hash of the active list; null when none is active
    builtin: tuple[PriceListDTO, ...]  # the shipped examples, synthetic, with made-up prices


class PriceListImportParams(msgspec.Struct, frozen=True):
    """Exactly one of `path` (an absolute path to a `coypu/pricelist/1` file) and `text` is given."""

    path: str | None = None
    text: str | None = None  # a `coypu/pricelist/1` definition, at most 1 MiB


class PriceListImportResult(msgspec.Struct, frozen=True):
    hash: str
    name: str
    currency: str
    items: int
    added: bool  # false when the project holds the list already


class PriceListSetActiveParams(msgspec.Struct, frozen=True):
    hash: str | None  # a list the project embeds or a built-in example; null leaves no list active


class PriceListSetActiveResult(msgspec.Struct, frozen=True):
    hash: str | None
    name: str | None  # the active list's name; null when none is active


class EstimateGetParams(msgspec.Struct, frozen=True):
    variant: str | None = None  # null is the active variant, as `quantities.get`
    group_by: tuple[str, ...] = ()  # the keys of `quantities.get`; empty gives one group
    filters: tuple[QuantityFilterDTO, ...] = ()


class EstimateLineDTO(msgspec.Struct, frozen=True):
    labels: tuple[str, ...]  # the group's label per key of `group_by`
    code: str  # the price item's code
    name: str
    unit: str  # m, m2, m3, t or pcs
    quantity: str  # a decimal text in `unit`, rounded once to 6 decimals
    unit_price: str  # a decimal text
    amount: str  # a decimal text: quantity times unit price, rounded half-even to the list's decimals
    count: int  # the records the line sums
    # the codes of the fill's zones among them that have no price of their own and take the fill's (T-322)
    as_fill: tuple[str, ...] = ()


class EstimateSubtotalDTO(msgspec.Struct, frozen=True):
    labels: tuple[str, ...]
    amount: str  # the exact sum of the group's line amounts


class EstimateAdjustmentDTO(msgspec.Struct, frozen=True):
    code: str
    name: str
    percent: str  # a decimal text
    applies_to: str  # "subtotal" (the priced lines) or "running" (the lines and the adjustments before it)
    base: str  # the amount the percent was taken of
    amount: str


class EstimateUnpricedDTO(msgspec.Struct, frozen=True):
    code: str  # the quantity code no item prices
    dimension: str  # length, area, volume, mass or count
    value: str  # a decimal text in SI units, summed and rounded to 6 decimals
    count: int  # the records


class StatusCountDTO(msgspec.Struct, frozen=True):
    status: str  # existing, new, modified, to_be_removed, or unassigned
    count: int


class EstimateGetResult(msgspec.Struct, frozen=True):
    variant_id: str
    history_position: int  # the position of the quantity result priced
    stale: bool  # passed through from the quantity result: true unless it is of the current position
    pricelist_hash: str
    pricelist_name: str
    currency: str
    decimals: int
    keys: tuple[str, ...]
    lines: tuple[EstimateLineDTO, ...]  # by group, then by item in the list's order
    subtotals: tuple[EstimateSubtotalDTO, ...]  # one per group that holds a line
    priced_total: str  # the exact sum of the lines
    adjustments: tuple[EstimateAdjustmentDTO, ...]  # in the list's order
    total: str  # the priced total and the adjustments
    unpriced: tuple[EstimateUnpricedDTO, ...]  # by code: the records to price that no item prices
    unpriced_counts: tuple[StatusCountDTO, ...]  # the unpriced records by status
    skipped: tuple[StatusCountDTO, ...]  # the records the status rules leave out, by status
    rules: MeasureRulesDTO = MeasureRulesDTO()  # the measuring rules the quantities follow (T-322)


_READ_ERRORS = (
    ErrorCode.NO_SESSION,
    ErrorCode.NO_PROJECT,
    ErrorCode.BAD_PARAMS,
    ErrorCode.NOT_FOUND,
    ErrorCode.INTERNAL,
)
_WRITE_ERRORS = _READ_ERRORS

COST_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="pricelist.list",
        summary=(
            "The price lists (ADR 0027 §5): the lists the project embeds, each with its hash, name, currency "
            "and counts, the hash of the active one, and the built-in examples. The examples are synthetic, "
            "with made-up round prices, not taken from any published price list: your own list governs."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=PriceListListResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.INTERNAL),
    ),
    MethodSpec(
        name="pricelist.import",
        summary=(
            "Import a `coypu/pricelist/1` list, from an absolute `path` or as `text`, as one undoable "
            "command: it is validated and embedded in the project by its hash. A list that does not load is "
            "refused with its key and its line (args `line` and `column`). Importing does not make it active."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=PriceListImportParams,
        result=PriceListImportResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="pricelist.set_active",
        summary=(
            "Make a list the project's active one, the `pricelist.active` setting, as one undoable "
            "command. A built-in example is embedded in the project as it becomes active. A null `hash` "
            "leaves no list active."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=PriceListSetActiveParams,
        result=PriceListSetActiveResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="estimate.get",
        summary=(
            "The estimate of `variant` (null: the active variant): its newest quantity result, as "
            "`quantities.get` answers it, priced with the active list and grouped by `group_by` (ADR 0027 "
            "§5). `stale` passes through from the quantity result. Every amount is a decimal text; a total "
            "is the exact sum of the lines it shows. A variant that holds no quantity result is refused with "
            "`E_NOT_FOUND` and the key `estimate.no_quantities`, and a project with no active list with "
            "`pricelist.none_active`; nothing is computed."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=EstimateGetParams,
        result=EstimateGetResult,
        errors=_READ_ERRORS,
    ),
)


class ReportExportParams(msgspec.Struct, frozen=True):
    path: str  # absolute, outside the repository: a .xlsx file, a .csv file, or an existing folder for CSV
    format: str  # "csv" or "xlsx"
    # a subset of summary, quantities, estimate, unpriced, compare and records, written in that order
    sections: tuple[str, ...] = ("quantities", "estimate")
    group_by: tuple[str, ...] = ()  # the keys of `quantities.get`; the estimate is grouped by them too
    variant: str | None = None  # null is the active variant
    compare_with: str | None = None  # the variant the `compare` section compares with: b in `b − a`
    language: str = "en"  # "en" or "cs": the labels, and for CSV the separator and decimal mark
    overwrite: bool = False  # True replaces existing files
    job_id: str | None = None  # names the request for `job.cancel` and `job.progress` (T-163)


class ReportFileDTO(msgspec.Struct, frozen=True):
    path: str
    bytes: int
    section: str | None = None  # the section a folder's file holds; null for a file that holds them all


class ReportExportResult(msgspec.Struct, frozen=True):
    files: tuple[ReportFileDTO, ...]  # the files written, in the order of the sections
    format: str
    language: str
    sections: tuple[str, ...]  # the sections written, in their order
    variant_id: str
    history_position: int  # the position of the quantity result written
    stale: bool  # true when the result is not of the current history position; the summary says so
    warnings: tuple[str, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()


REPORT_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="report.export",
        summary=(
            "Write the quantity and cost report of `variant` (null: the active variant) as CSV or XLSX (ADR "
            "0027 §8): the `sections` asked, in their fixed order, from its newest quantity result grouped "
            "by `group_by`, the estimate with the active price list, and with `compare_with` the comparison. "
            "Cells hold values, never formulas. Labels are in `language` (English or Czech); codes, item "
            "names, units and numbers are not translated, and a Czech CSV uses a semicolon and a decimal "
            "comma. `path` is absolute and outside the repository: a .xlsx file, a .csv file holding every "
            "section, or an existing folder for one CSV file per section; an existing file is replaced only "
            "with `overwrite`. The files are written beside their targets and renamed on success. A variant "
            "with no quantity result is refused with `report.no_quantities`, XLSX without the `xlsx` extra "
            "with `report.xlsx_unavailable`; a stale result is written with a line saying so in the summary "
            "and the warning `report.stale`. It changes nothing in the document."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ReportExportParams,
        result=ReportExportResult,
        effects=("file_write",),
        errors=(*_READ_ERRORS, ErrorCode.BUSY),
    ),
)
