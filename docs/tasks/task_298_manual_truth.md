# T-298 — The manual tells the truth again

**Milestone:** Phase 4, documentation. **Depends on:** everything landed up to T-288.

## Why

An audit of the manual found statements the code no longer bears out: features said to be missing that exist, a false safety statement on the AI
assistant, wrong default values, and an installation that leaves add-ons out.

## Contract

In `docs/manual/en` and `docs/manual/cs`, each statement checked against the code first:

- The safety statement on the AI assistant comes first: what the MCP server changes, when, and what `--allow-writes` means.
- The index tells what the app can do today.
- Installation: the add-ons a user needs, in one command, for a new install and for an update.
- The command-line chapter lists every subcommand, with one example each.
- Numbers in tables come from the code. A list that grows is described in words, not by a count.
- At most four pictures are taken again, the ones that mislead most.
- Chapters 5, 17, 22 and 24 get corrected sentences only; other tasks add sections there.

## Acceptance criteria

1. Every link and anchor of the manual resolves, and both languages have the same headings, pictures, tables and code blocks.
2. The documented command examples run.
3. Hygiene, prose and the gates pass. No code changes.

## As built

- **Assistant (chapter 8).** With the app running, the server joins the open project. A table says what it may do with and without
  `--allow-writes`, with and without the app.
- **Add-ons (chapters 1, 6, 8, 10).** One command with all five add-ons, and a warning: `uv sync` removes each add-on the command does not name. The
  app's own messages still name the short command, so troubleshooting says to run the whole one.
- **Features said to be missing.** Editing, computing runs and choosing one, From LandXML and From IFC, a structure's parameters and range, a
  region's own values, and items and rules imported as a pack.
- **Values.** The Diagnostics limits, the import formats and online sources, the ribbon's tabs, the bottom tabs and the keys.
- **Chapter 9** lists the formats added since: IFC, GeoPackage, OSM, glTF, BCF, CSV, XLSX, YAML.
- **Kept, because still true:** no tool for a structure's status, a stage's dates, a design's own stops, a design in another mode than the
  project's template, a design from a leg's end, or a glTF or LandXML export in the window.
- **Pictures taken again at 1280 × 800:** the main window, the view mode menu, the Settings window and the online sources of the import.
- **Not taken again, from an older look:** `20-street-signs`, `20-level-crossing`, `25-viewport-options`, `25-arrange` and `31-station`.
- **The check** of links, anchors and the two languages' structure was a script outside the repository; the repository has no such test.
