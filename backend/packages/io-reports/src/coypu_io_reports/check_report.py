"""The content of the check report's files (T-293, ADR 0030 §6): what the XLSX and the PDF both show.

`build_report` turns the rows of a full run (`coypu_design.checks.outcomes`) into a summary and one section
per discipline, in the asked language. A line keeps its numbers, so the workbook writes numbers; `*_text` give
the words of the page. Nothing is computed: a value, a limit and a count are the run's.

A number of the page is rounded for reading only: a speed to a whole km/h, a cant to 0.1 mm, a grade and an
angle to a hundredth, a length to a millimetre; a slope is written 1:n.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

from coypu_design.checks.outcomes import ISSUE, NOT_CHECKED, PASSED, RuleOutcome
from coypu_design.rules.pack import GAUGES_PREFIX
from coypu_io_reports.check_labels import label, limit_name, name_of
from coypu_io_reports.labels import CZECH

SLOPES: Final = frozenset({"cut_slope.max", "fill_slope.max"})
PLACES: Final[Mapping[str, int]] = {"km/h": 0, "mm": 1, "‰": 2, "°": 2, "m": 3}
FIELDS: Final = ("legal_owner", "drawn_by", "checked_by", "approved_by")
"""The title-block fields of a sheet set the report shows, in this order."""
MAX_NAMES: Final = 5
"""The most names a remark lists of what a check left out."""


@dataclass(frozen=True)
class CheckReportInfo:
    """What the summary says beside the rows. `packs` are (mode, name, hash); `names` maps an id of a design
    or an object to its name; `fields` are the project's title-block values."""

    project: str
    date: str
    rules_date: str
    revision: int
    stale: bool
    packs: tuple[tuple[str, str, str], ...] = ()
    modes_without_pack: tuple[str, ...] = ()
    names: Mapping[str, str] = field(default_factory=dict)
    fields: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class CheckLine:
    """One rule as the files show it: its words in the report's language, and its numbers."""

    row: RuleOutcome
    result: str
    severity: str
    check: str
    mode: str
    pack: str
    parameter: str
    applies: str
    design: str
    typical: str
    remark: str
    limit_text: str
    value_text: str
    place_text: str


@dataclass(frozen=True)
class CheckSection:
    family: str
    title: str
    lines: tuple[CheckLine, ...]


@dataclass(frozen=True)
class CheckReport:
    """`facts` are the summary's lines (a label, a value); `sections` the disciplines in the run's order."""

    language: str
    title: str
    project: str
    date: str
    stale: str  # the sentence of a run older than the project, or ""
    facts: tuple[tuple[str, str | int], ...]
    sections: tuple[CheckSection, ...]


def number_text(value: float, places: int, language: str) -> str:
    """A number for reading: at most `places` decimals, without the zeros at its end, with the language's
    decimal mark."""
    text = f"{value:.{places}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if text == "-0":
        text = "0"
    return text.replace(".", ",") if language == CZECH else text


def quantity_text(name: str, value: float | None, unit: str, language: str) -> str:
    """A limit or a value with its unit; a slope as 1:n."""
    if value is None:
        return ""
    if name in SLOPES and value > 0.0:
        return f"1:{number_text(1.0 / value, 2, language)}"
    number = number_text(value, PLACES.get(unit, 3), language)
    if not unit:
        return number
    return f"{number}{unit}" if unit == "°" else f"{number} {unit}"


def station_text(station: float, language: str) -> str:
    text = f"{station / 1000.0:.3f}"
    return f"km {text.replace('.', ',') if language == CZECH else text}"


def _place(row: RuleOutcome, design: str, language: str) -> str:
    if row.s_from is None:
        return design
    first = station_text(row.s_from, language)
    last = first if row.s_to is None else station_text(row.s_to, language)
    stations = first if last == first else f"{first} – {last}"
    return ", ".join(part for part in (design, stations) if part)


def _applies(row: RuleOutcome, language: str) -> str:
    parts = []
    if row.v_max_kmh is not None:
        parts.append(label(language, "applies.band", speed=number_text(row.v_max_kmh, 0, language)))
    if row.category:
        category = name_of(language, "category", row.category)
        parts.append(label(language, "applies.category", category=category))
    if row.valid_from:
        parts.append(label(language, "applies.from", day=row.valid_from))
    return ", ".join(parts)


def _remark(row: RuleOutcome, names: Mapping[str, str], language: str) -> str:
    parts = []
    if row.reason:
        parts.append(label(language, f"reason.{row.reason}", missing=row.missing))
    if row.left_out and row.left_out_reason and row.result != NOT_CHECKED:
        shown = [names.get(item, item) for item in row.left_out[:MAX_NAMES]]
        listed = ", ".join(shown) + ("…" if len(row.left_out) > MAX_NAMES else "")
        why = label(language, f"reason.{row.left_out_reason}", missing="")
        parts.append(label(language, "left_out", names=listed, reason=why))
    if row.source_note:
        parts.append(row.source_note)
    return "; ".join(parts)


def _line(row: RuleOutcome, info: CheckReportInfo, packs: Mapping[str, str], language: str) -> CheckLine:
    design = info.names.get(row.design, row.design)
    parameter = row.rule if row.rule.startswith(GAUGES_PREFIX) else limit_name(language, row.name) or row.rule
    return CheckLine(
        row=row,
        result=label(language, f"result.{row.result}"),
        severity=name_of(language, "severity", row.severity) if row.severity else "",
        check=name_of(language, "check", row.check),
        mode=name_of(language, "mode", row.mode) if row.mode else "",
        pack=packs.get(row.mode, ""),
        parameter=parameter,
        applies=_applies(row, language),
        design=design,
        typical=label(language, "yes") if row.typical else "",
        remark=_remark(row, info.names, language),
        limit_text=quantity_text(row.name, row.limit, row.unit, language),
        value_text=quantity_text(row.name, row.value, row.unit, language),
        place_text=_place(row, design, language),
    )


def _facts(
    rows: Sequence[RuleOutcome], info: CheckReportInfo, language: str
) -> tuple[tuple[str, str | int], ...]:
    counts = {result: sum(row.result == result for row in rows) for result in (PASSED, ISSUE, NOT_CHECKED)}
    facts: list[tuple[str, str | int]] = [(label(language, "summary.project"), info.project)]
    for key in FIELDS:
        if info.fields.get(key):
            facts.append((label(language, f"field.{key}"), info.fields[key]))
    facts += [
        (label(language, "summary.date"), info.date),
        (label(language, "summary.rules_date"), info.rules_date),
        (label(language, "summary.revision"), info.revision),
        (label(language, "summary.rules"), len(rows)),
        (label(language, "summary.passed"), counts[PASSED]),
        (label(language, "summary.with_issues"), counts[ISSUE]),
        (label(language, "summary.not_checked"), counts[NOT_CHECKED]),
        (label(language, "summary.issues"), sum(row.issues for row in rows)),
    ]
    for mode, name, digest in info.packs:
        shown = name_of(language, "mode", mode)
        facts.append((label(language, "summary.pack", mode=shown), name))
        facts.append((label(language, "summary.hash", mode=shown), digest))
    for mode in info.modes_without_pack:
        shown = name_of(language, "mode", mode)
        facts.append((label(language, "summary.pack", mode=shown), label(language, "summary.no_pack")))
    return tuple(facts)


def build_report(rows: Sequence[RuleOutcome], info: CheckReportInfo, language: str) -> CheckReport:
    """The report's content: the rows of `rows` in their order, by discipline."""
    packs = {mode: name for mode, name, _digest in info.packs}
    families = list(dict.fromkeys(row.family for row in rows))
    return CheckReport(
        language=language,
        title=label(language, "title"),
        project=info.project,
        date=info.date,
        stale=label(language, "summary.stale") if info.stale else "",
        facts=_facts(rows, info, language),
        sections=tuple(
            CheckSection(
                family=family,
                title=name_of(language, "family", family),
                lines=tuple(_line(row, info, packs, language) for row in rows if row.family == family),
            )
            for family in families
        ),
    )
