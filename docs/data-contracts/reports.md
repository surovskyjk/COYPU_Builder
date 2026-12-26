# Quantity and cost reports

ADR 0027 §8, task T-213. A report writes a variant's quantities and its estimate to CSV or XLSX, for the user
to hand on. It reads the same records the client shows: the newest quantity result of the variant
(`quantities.md`), its estimate with the active price list (`pricelist.md`), and the comparison with another
variant. The package `io-reports` (tier 4) builds the report and writes it; the server's `report.export` and the
CLI's `report` call it.

## Sections

A report holds the sections asked for, always in this order. `quantities` and `estimate` are the default.

| Section | Tables |
|---|---|
| `summary` | `captions`: the project, the variant and its id, the history position, the report's date, a `Stale` line when the result is not of the current history position, the grouping, the number of records; with a price list, its name, SHA-256 and currency, the priced total and the total, and the unpriced and skipped record counts; with a comparison, the variant compared with. `totals`: the total of each quantity code. |
| `quantities` | `groups`: one row per group of `group_by` and code (the group's labels, code, dimension, unit, quantity, records). `total`: one row per code. |
| `estimate` | `lines`, `subtotals`, `adjustments`, `totals` (the priced total and the total, each beside the grouping it was made with) and `counts` (the unpriced and skipped records by status). |
| `unpriced` | One row per unpriced code and dimension: the value in SI units, the records, and the entities, at most 20, then `+N`. |
| `compare` | `captions` (variant A, the report's variant, and variant B, `compare_with`), `groups` and `total` (A, B and B − A per code), and with a price list `amounts` and `amount_totals`. |
| `records` | Every quantity record, one row each, for audit. A missing value is an empty cell. |

An estimate's total depends on the grouping it was made with (an amount is rounded once per line, and a line is
an item within a group), so every estimate total is shown beside its grouping (`track, code`, or `none`).

**The measuring rules** (`quantities.md`, T-322). By the default rules a CSV report holds nothing of them. By another rule each table that
lists quantities has one more column at its end, `Measured`, which says the rule of a row's value and is empty where no rule applies; the
heads stay in the first row. The workbook always ends with the sheet `Measuring rules` when a quantity follows one: the rules, and
the volume of the turnouts' own beds where the sleepers are taken off the rest. An estimate with a zone that the fill's price prices has
a last column `Note` with `priced as fill`.

## Cells

A cell holds a text, an integer, a float or a decimal, never a formatted number and never a formula. A unit and
a currency are columns of their own. A quantity is the engine's float in SI units (m, m2, m3, kg, pcs); an
estimate's quantity, unit price and amount are the estimate's decimals, as `estimate.get` answers them. Nothing
is rounded by the writers.

## CSV

- UTF-8 with a byte-order mark, rows ended by CR LF, RFC 4180 quoting where a field needs it.
- English: a comma between fields and a decimal point. Czech: a semicolon and a decimal comma.
- A float is written by `repr` (so `0.30000000000000004` and `1e-07` keep their value); a decimal as it is
  (`1250.40`); no digit grouping.
- A `.csv` path gets one file holding every section, each after a `# <section>` line, the sections separated
  by a blank line. An existing folder gets one file per section, `<stem>_<section>.csv`, the stem being the
  project's name (`Untitled` before the first save; a character no file name may hold becomes `_`).
- Within a section, the tables follow each other, separated by a blank line, each with its header row.
- A text cell whose first character is `=`, `+`, `-`, `@`, a tab or a carriage return is written after an
  apostrophe (`=SUM(A1)` becomes `'=SUM(A1)`, `-` becomes `'-`), so that a spreadsheet program shows it as a
  text instead of running it as a formula. A text can come from a file someone else made: an imported price
  list's item names, a shared project's track or entity names. Every other text is written as it is, and a
  number is never guarded: a negative number stays `-12.50` (`-12,50` in Czech).

## XLSX

- One sheet per section, named by its key in English. The tables of a section stand one below the other, a
  blank row between two, each header row bold; the first header row is frozen.
- Numbers are numbers in both languages. A number's text is written as a float's `repr` or a decimal's own
  text, since openpyxl alone writes 16 significant digits.
- Column widths come from the column's kind. Number formats: `0.000` for quantities and stations, `#,##0.00`
  for money with the price list's decimals (`#,##0` for none), the same with up to eight places for a unit
  price, `0` for counts.
- A text that begins with `=` is written as a text. No cell holds a formula.
- The document properties carry the fixed date 1980-01-01 and no user name, and the zip entries are written
  again with that date, so two exports of one state on one date are byte-identical. Exports on two dates differ
  only in the summary's date cell.
- XLSX needs the `xlsx` extra (openpyxl, MIT), imported only when a workbook is written:
  `uv sync --extra xlsx`.

## Labels

Column labels, section titles and captions come from the keyed tables in `coypu_io_reports.labels`, English
(`en`, the default) and Czech (`cs`), which hold the same keys. Codes, item names, units, statuses and numbers are
never translated. The placeholders `unassigned` and `no station` of a group are words, and are translated. This
is the exception to ADR 0019 that ADR 0027 §8 names: IPC replies stay in English with their keys.

## `report.export`

A job (`job_id`), with the `file_write` effect, so a read-only connection may not call it.

| Param | Meaning |
|---|---|
| `path` | Absolute and outside the repository: a `.xlsx` file, a `.csv` file, or an existing folder for CSV |
| `format` | `csv` or `xlsx` |
| `sections` | A subset of the sections above; default `quantities`, `estimate` |
| `group_by` | The keys of `quantities.get` (`wbs`, `wbs:<n>`, `track`, `range`, `variant`, `status`, `stage`, `mode`, `code`) |
| `variant` | Null is the active variant |
| `compare_with` | The variant the `compare` section compares with: `b` in `b − a`, the report's variant being `a` |
| `language` | `en` or `cs` |
| `overwrite` | True replaces existing files |

The answer lists the files written with their sizes (and each folder file's section), the sections, the variant,
the history position of the result, and `stale`. A stale result is written, with the `Stale` line in the
summary, and answered with the warning `report.stale`.

| Refusal | Key |
|---|---|
| A relative path, a path inside the repository | `output.path_not_absolute`, `output.path_in_repository` |
| A wrong extension (`.exe`; `.csv` for XLSX) | `report.path_suffix` |
| A folder where a file is needed | `report.target_is_folder` |
| A path whose folder does not exist or is a file | `report.no_folder` |
| An existing file without `overwrite` | `report.overwrite_refused` |
| An unknown format, language or section, or no section | `report.bad_format`, `report.bad_language`, `report.unknown_section`, `report.no_sections` |
| XLSX without the `xlsx` extra | `report.xlsx_unavailable` (`E_BAD_PARAMS`) |
| No quantity result for the variant | `report.no_quantities` (`E_NOT_FOUND`) |
| `estimate` or `unpriced` with no active price list | `pricelist.none_active` (`E_NOT_FOUND`) |
| `compare` without `compare_with`; a variant with no result | `report.compare_needs_variant`; `quantities.compare_missing` |
| A file that cannot be written | `report.cannot_write` (`E_INTERNAL`) |

The request is checked and the result priced on the event loop; the sections are built and written on a worker
thread. Each file is written to a temporary file beside its target and renamed once all are complete, so a
cancel or a failure leaves no file and no temporary file.

## CLI

```
coypu-builder-backend report <project.coypub> --out <path> [--format csv|xlsx] [--sections …] [--variant ID]
    [--group-by KEY …] [--compare-with ID] [--language en|cs] [--force] [--json]
```

It opens the project read-only (unless `--variant` activates a variant, which needs its lock), runs
`quantities.compute` in process, prices with the project's active list and calls `report.export`. The format
defaults to `xlsx` for a `.xlsx` path and to `csv` otherwise. Exit codes: 0 done; 1 the project did not open or
the session failed; 2 a usage or file error, a write failure included.

The export table (`recipes/exports.py`, T-231) has a `report` row with the same options, so a build recipe and
the CLI's `export --report PATH` write a report after computing the active variant's quantities.
