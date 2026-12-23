# T-293 — The check report: every rule, its source and its result, as a table and a file

**Milestone:** Phase 4, rules. **Findings:** F379, F403 (its keys used here). **Depends on:** T-285, T-242's exports. **ADRs:** 0022, 0030 §6.

## Contract

1. **`checks.report`** (read-only): the rows of ADR 0030 §6 for the open project, one per rule and object group: the check, the rule pack, the parameter, the
   limit with its unit, the measured value (the worst one) with its place (alignment, station), the result (passed, issue, not checked and why), the
   source of the limit and whether it is typical, and the number of issues. Rules that passed and rules that could not be checked are in it: that
   is what an issue list does not say. Built from the checks' own results, computed once and never by a second formula.
2. **The panel.** In the checks dock a second view, *Report*: a table grouped by check, filters by result and by pack, sort by column, a click goes to the place, and
   the totals (passed, issues, not checked) on top. It says when the results are older than the design and offers to run them.
3. **Files.** *Export report…* writes XLSX (one sheet per discipline and a summary with the project, the date for rules, the packs with their hashes) and PDF (A4
   landscape, the table wrapped, page numbers, the project's title block data), in the interface's language, with the libraries the project has.
   As a job with progress and Cancel, atomic, as the other exports.
4. **MCP and CLI:** the tool list gains the read method through the usual table; the CLI's `check` prints the same rows with `--report <file>`.

## Acceptance criteria

1. On scenario 2 the report's issue counts equal the issue list's, every active rule appears once, and each typical value is marked.
2. Tests of the XLSX (openpyxl reads it back) and the PDF (text and page count), a Czech and an English one; the panel's unit tests.
3. A capture of the panel at 1280 × 800 and the first PDF page as a picture, both judged.
4. The manual: a section in chapter 17 (en, cs) with one picture.

## As built

- **The rows** are recorded while the checks run (`coypu_design/checks/outcomes.py`): each check says what it measured
  against which pack entry, and nothing is compared a second time. A full run keeps them in `CheckResult.rules`; a live
  run keeps none. One row is one check, mode and pack entry: a common limit, each speed band's, each track category's,
  or the dated one in force. A limit a check only reads beside another (a reach, a height, the slowest speed) is no row.
- **The object group** of a row is the mode, as a pack is active for a mode. A mode with designs and no active pack has no
  row: the report names it (`modes_without_pack`).
- **Not checked** has a reason: the limit is missing, the corridor is not built, the junction's own geometry, no alignment
  of that speed or category, or nothing in the project to check.
- **No value** is shown for the gauge and clash checks where they pass: past the limit they do not measure a true minimum.
- **Wire:** `checks.report` (a read) and `checks.export_report` (a job), in `messages_check_report.py`.
- **Files:** `coypu_io_reports/check_report.py` holds the content, `check_xlsx.py` the workbook, `check_labels.py` the English
  and Czech labels, and `coypu_io_drawings/table_pdf.py` a general table writer. The notes and sources stay in the pack's
  own language. The title-block values are those of the first sheet set that has any.
- **CLI:** there was no `check` command, so it is new. It builds the corridors first, since the project does not keep them.
- **The panel** is a second tab of the checks dock (`coypu_checks/report/`). It shows four columns; the pack, the place and
  the source of the selected rule are in the text under the table and in the row's tooltip.
- **Open:** the cable checks (`cables.*`) are no part of the check run, so they are not in the report.
