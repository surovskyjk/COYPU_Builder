"""The quantity and cost reports (ADR 0027 §8, T-213): the section model, the CSV writer and the XLSX writer.

`build_sections` turns a quantity result, its estimate and a comparison into sections of tables whose cells
are values (text, integers, floats and decimals) and whose labels come from the keyed tables of `labels`, in
English or Czech. The CSV writer uses the standard library; the XLSX writer imports openpyxl, the `xlsx`
extra, only when it runs, so importing this package loads no spreadsheet library."""

from coypu_io_reports.model import (
    SECTIONS,
    Column,
    ReportInfo,
    ReportSection,
    ReportTable,
    build_sections,
)

__all__ = [
    "SECTIONS",
    "Column",
    "ReportInfo",
    "ReportSection",
    "ReportTable",
    "build_sections",
]
