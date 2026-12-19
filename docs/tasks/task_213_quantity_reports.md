# T-213 — Quantity and cost reports: CSV and XLSX (backend)

**Milestone:** P4.M0 Quantities and cost. **Depends on:** T-211 (quantities), T-212 A (the estimate), T-212 B (the
comparison, for its section). The new XLSX dependency is approved (P4-D11, P4-D13).
**ADRs:** 0027 §8 (reports), 0012 (packages and extras), 0010 (file-write rules), 0019 (keyed text).
**Estimate:** medium, M, 6–8 h (including the Czech report).

## Context

D45's quantities and estimate end in a report the user can hand on, in CSV and XLSX. ADR 0027 §8 decides:
- a new I/O package, `io-reports`, writes CSV with the standard library and XLSX with one small library imported
  lazily behind an `xlsx` extra;
- cells hold values, not formulas, so that the file reads the same in every spreadsheet program and its bytes
  repeat;
- one call writes the sections the user picks, each from the same records the client shows.

The new dependency (`openpyxl`, MIT) is approved (P4-D11). The committing agent pushes it, with its licence
notice, once this task passes review (P4-D13).

## Deliverables

- **`backend/packages/io-reports/`** (new, tier 4, not pure; ADR 0012's table gains its row, R6). This task adds its
  `PINNED` line in `tools/check_deps.py`:
  - `pyproject.toml` with the `xlsx` extra (openpyxl, imported lazily);
  - `src/coypu_io_reports/model.py`: `ReportSection`, `ReportTable`, `Column`, `build_sections(...)`;
  - `src/coypu_io_reports/csv_writer.py`, `xlsx_writer.py`;
  - `src/coypu_io_reports/labels.py`: the keyed label tables, one per language. The backend never calls `tr`; these
    files are the exception ADR 0027 §8 names (it amends ADR 0019).
- **`backend/pyproject.toml`**: the workspace member and the extra; `uv.lock` updated.
- **`.github/workflows/ci.yml`** and **`CLAUDE.md`**: the `uv sync` lines gain `--extra xlsx`, so the XLSX tests run in CI
  and do not skip.
- **`protocol` and `server`:** `report.export` in `messages_cost.py` and `coypu_server/report_jobs.py`.
- **Methods.** Add the feature's tuple to `FEATURE_METHODS` (T-208 D), its server module (`report_jobs.py`) to T-208 C's
  map, and every new error sentence to its package's `message_keys` table (ADR 0019; T-184 C's walk checks every module).
- **`cli`:** `coypu-builder-backend report <project> --out <path> [--format csv|xlsx] [--sections …] [--variant …]`
  (T-231 adds `build` and `export`; this task adds `report` alone).
- **Tests:** `backend/tests/test_reports_model.py`, `test_reports_csv.py`, `test_reports_xlsx.py`,
  `test_report_export.py`.
- **Docs:** `docs/data-contracts/reports.md`, new; the protocol and CLI pages.

## Contract

1. **Sections.** `sections` is a subset, in this order:

   | Section | Content |
   |---|---|
   | `summary` | Project, variant, history position, date of the report (from a clock passed in), price list name and hash, currency, the totals. |
   | `quantities` | The grouping asked (`group_by`), one row per group and code: keys, code, dimension, unit, value. |
   | `estimate` | The estimate's lines, subtotals, adjustments and total; the unpriced and skipped counts. |
   | `unpriced` | Every unpriced record group: code, dimension, value, and the entities' labels (at most 20 per row, then `+N`). |
   | `compare` | `quantities.compare` against `compare_with`, with amounts. |
   | `records` | Every record of T-211's contract 1, one row each, for audit. |

   `quantities` and `estimate` are the default.
2. **The model.** `build_sections(result, estimate, compare, *, sections, group_by, locale) -> tuple[ReportSection, …]`
   is pure. Every cell is a `str`, `int`, `float` or `Decimal`; a unit is a column of its own, never part of a
   number. The labels resolve through `tr`; codes stay as they are.
3. **CSV.** One file per section when the path is a folder (`<stem>_<section>.csv`), or one file with blank-line
   separated sections and a `# <section>` line before each when it is a file. UTF-8 with BOM (so a spreadsheet
   program opens it with the right encoding), comma separator, `\r\n` row ends as RFC 4180 asks, numbers with a dot
   and no grouping. A float is written by `repr`; a `Decimal` as is.
4. **XLSX.** One sheet per section, named by its key in English. Values only, no formulas. Fixed column widths from
   the column type; a bold header row; a frozen header; number formats from the column type (`0.000` for
   quantities, `#,##0.00` for money with the list's decimals). Document properties are fixed (no creation time, no
   user name), so two exports of the same state are **byte-identical**. The writer also sets the workbook's
   `properties.created` and `properties.modified` to a fixed date, and rewrites the zip entries with
   `ZipInfo(date_time=(1980, 1, 1, 0, 0, 0))`, since openpyxl stamps the clock into both.
5. **`report.export {path, format, sections, group_by, variant?, compare_with?, language?, overwrite}`** (job):
   - `language`: `en` (the default) or `cs` (P4-D12). Column labels, section names and the summary's captions
     come from a keyed label table in `io-reports`, one per language with identical keys; codes, item names and
     units stay as they are. A Czech CSV uses `;` as the separator and a decimal comma; an English CSV keeps the
     comma and the decimal point of contract 3. XLSX numbers are numbers in both. The backend never translates a message
     (ADR 0019); these files are the exception that ADR 0027 §8 names;
   - ADR 0010's write rules: an absolute path, an allowed extension (`.csv`, `.xlsx`, or a folder for CSV),
     `overwrite` needed to replace, written through a temporary file and a rename;
   - `xlsx` without the extra installed answers `E_BAD_PARAMS`, key `report.xlsx_unavailable` (no new error code);
   - needs computed quantities for the variant; a stale result is written with a `stale` line in the summary and a
     warning in the answer;
   - answers the paths written and their sizes.
6. **CLI.** `report` opens the project read-only, runs `quantities.compute` in process, prices with the active list
   and writes; exit code 0 done, 2 a usage or file error (a write failure included).

## Acceptance criteria

1. **Same numbers everywhere.** On Kralupy's design with the example list: every number of the `quantities` and
   `estimate` sections equals what `quantities.get` and `estimate.get` answer for the same arguments (floats by
   `repr`, money as strings exactly).
2. **CSV.** The files parse with `csv` back into the same values; the BOM, separators and row ends are as contract 3;
   a label with a comma and a quote round-trips.
3. **XLSX.** Read back with the same library: one sheet per section, values equal to the CSV's, no cell with a
   formula, number formats as contract 4. Two exports of the same state are byte-identical; exports on two dates
   differ only in the summary's date cell.
4. **Write rules.** A relative path, a `.exe` extension, an existing file without `overwrite`, and a path whose
   parent is a file are each refused with their keys; a cancelled export leaves no file and no temporary file.
5. **Localisation.** With `language: cs`, every column label and caption is the Czech table's, and the numbers
   do not change: XLSX cells are equal to the English export's, and a Czech CSV parsed with `;` and a decimal
   comma gives the English CSV's values. The two label tables have the same keys (a parity test).
6. **Budget.** The XLSX of the default sections with the `records` section on the scenario-1-sized model takes at
   most 5 s.
7. **Packaging.** `tools/check_deps.py` passes with the new package; `coypu_io_reports` imports no XLSX library at
   module import (a test checks `sys.modules`).
8. **Mutants:**
   - a float written by `str` with rounding;
   - a creation timestamp left in the XLSX properties;
   - a formula written for a subtotal;
   - `overwrite` ignored.

   Each must be killed by a named test.

## Out of scope

- PDF reports (the drawings milestone has a PDF writer; a report sheet is a later idea).
- Charts in the spreadsheet; templates of the user's own.
- The client's export dialog (T-214 B).

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis --extra xlsx`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.

## Report back

Deviations from the contract first, each with its reason; files changed outside the deliverables;
each acceptance criterion with its evidence (a test name or a measured number); the mutant table.

## As built (2026-12-18)

The review accepted these readings of the contract:

- `io-reports` writes CSV with the standard library and XLSX with openpyxl 3.1.5 and et-xmlfile 2.0.0, behind
  the `xlsx` extra. CI and `CLAUDE.md` sync it.
- `build_sections` takes a keyword-only `ReportInfo`. A report section may hold several tables. A comparison is
  B − A.
- `report.cannot_write` is an `E_INTERNAL` error. The folder mode writes CSV only. The recipes' `EXPORTS` table
  has a `report` row.
- A CSV text cell that starts with `=`, `+`, `-`, `@`, a tab or a carriage return is written with a leading `'`
  (`text_guarded_from_formulas`), so no spreadsheet program reads it as a formula. Criterion 2's round trip
  holds for every other text.
- openpyxl writes a float with `%.16g`, which can lose its last bit. The writer bypasses that, and
  `test_a_float_keeps_its_last_bit` guards it.
