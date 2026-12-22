# T-266 — The Czech heavy-rail pack bundled with the app, and every value's source shown where a design is checked (backend, client)

**Milestone:** Phase 4, real assets. **Depends on:** batch P4-10 on master (T-262's fill and station
variables, T-264's gauge import).
**ADRs:** 0021 (rules and checks), 0018 (sections and corridors), 0022 (placed objects and generators),
0019 (localisation and message keys), 0001 (the client and backend split); a new ADR 0030.
**Estimate:** large, L, 9–12 h.

## Context

The app's built-in sections, rule packs, items and layout rules are synthetic examples (Phase 4 decision
P4-D6). A pack of Czech heavy-rail assets was built outside the repository from Czech rule books and
standards: eight sections (single and double track, two rail and four sleeper types, station tracks with
550 mm and 760 mm platforms), eleven items, two assemblies, four layout rules, a partial rule pack and a
recipe. Each value carries a comment that names its source document and article, or says that no source
read gives it.

On 2026-12-22 the user decided:

- the Czech pack may go into the repository;
- no original document (a standard, a rule book, a guideline) may, nor its figures, page images or text;
- where each value comes from may go in and may be shown in the app, to check a design against it (the ballast
  slope, the gauge, the widths and the like).

The user also gave the Czech ballast bed's slope: 1:1.25. The pack now has it, and with it every section keeps
the formation edges of 3.0 m and 3.2 m (6.20 m in all) that its source gives.

Gaps:

1. **Sources are comments.** The loaders drop YAML comments, so the app cannot say where a parameter or a
   limit comes from, and a value that no source gives looks like one that a source does.
2. **Issues do not name their limit.** A check issue holds the value and the limit, but neither the limit's
   key (`cant.max`) nor its source, so a designer cannot check the rule behind it.
3. **No pack ships with the app.** A user imports the Czech pack from a folder they were given.
4. **No gauge in the Czech pack (F339).** Its sources give the structure gauge outlines only as drawings.
   Since T-264 a gauge is a point list a pack can hold, and an outline read off a dimensioned drawing is such
   a list.
5. **Earthworks the pack could not express (F331, the rest after T-262).** High fills with a broken slope and
   a formation cross-fall that follows the curve; T-262 adds the variables for both.

## Deliverables

- The loaders and JSON Schemas of `section/1`, `rules/1`, `item/1`, `assembly/1` and `layout/1` in
  `backend/packages/design/src/coypu_design/` (`sections/`, `rules/`, `placement/`, `systems/`); the checks in
  `checks/` that compare against a limit.
- `backend/packages/protocol/src/coypu_protocol/messages.py` and the generated protocol docs; the server's
  checks, catalogue and pack import commands in `coypu_server`; `docs/mcp.md` if the tools change.
- The bundled pack: `backend/packages/design/src/coypu_design/packs/cz_rail/` (contract 4), package data like
  the built-in catalogues.
- `docs/adr/0030-values-and-their-sources.md`; `docs/data-contracts/sections.md` and the rule-pack contract
  page, amended.
- The client: the Checks and Issues panels, a pack details dialog, the Import pack dialog
  (`client/addons/coypu_library/pack_import_dialog.gd`), the section regions panel's parameter rows.
- Manual chapter 35 (en, cs), with pictures from a capture scenario `tutorial_35_czech_pack`; chapter 33 gets
  a line pointing to it.
- `client/locale/coypu.pot` and the message catalogues, regenerated.

## Contract

1. **Sources in definitions (ADR 0030).**
   - Each of the five kinds takes an optional top-level `sources:` map. A key names a value the file defines:
     - a section's parameter;
     - a rule pack's limit, as `<limit>` for `common` and `bands.<v_max_kmh>.<limit>` for a band;
     - a rule pack's gauge, as `gauges.<name>`;
     - an item's, an assembly's or a layout rule's parameter or field, by the path the loader already uses in
       its error messages.
   - An entry is a string (the reference), or a map with `ref` (string), `typical` (boolean) and `note`
     (string). `typical: true` marks a value no cited source gives, so the app shows it as typical.
   - Limits: `ref` at most 200 characters, `note` at most 500, at most 1024 entries in a file.
   - A key that names no value is refused with a keyed definition error naming its line.
   - The schemas stay `coypu/<kind>/1`; a file without `sources` loads as before, and its SHA-256 is
     unchanged.
   - The built-in example files stay byte-identical (F341: their digests are pinned).
2. **Sources in checks.**
   - `CheckIssueDTO` gains `rule: str = ""` (the limit key the issue compares against, as in contract 1) and
     `source: str = ""` and `typical: bool = False` (that limit's entry in the active pack). Every check that
     compares against a pack limit fills `rule`; `source` and `typical` come from the pack.
   - The Issues panel shows the rule and its source under an issue's message, on one line with an ellipsis;
     the tooltip holds the whole reference and the note. A typical limit reads "typical value".
   - The exported check report (every format it has) gains Rule and Source columns.
3. **Sources in the app.**
   - **Pack details…** (the rule-pack menu of the Checks panel) lists the active pack: each limit, its value,
     unit and source, the gauges by name with their source, and the pack's description. Read-only, with a Copy
     button that puts the table on the clipboard as tab-separated text.
   - The section regions panel's parameter rows show a parameter's source as a tooltip and a small tag for a
     typical value. An override keeps the source of the value it replaces, marked "overridden".
   - The library's item and assembly views show their parameters' sources the same way, where they list
     parameters.
4. **The Czech pack bundled.**
   - The pack's files go into `coypu_design/packs/cz_rail/` with the same folder layout that T-261's import
     reads (`sections/`, `items/`, `assemblies/`, `layouts/`, `rules/`) and its recipe.
   - Every value's comment becomes its `sources` entry; "NOT IN SOURCES" becomes `typical: true` with the
     note. A file keeps only short comments that are not sources.
   - The files and the README say nothing of who built the pack or from whose copies. They carry no folder,
     path, e-mail or person's name, and no "not for redistribution". The README states that the cited
     documents are not included, that the values were read from the editions it names, and that a designer
     checks them against the edition in force.
   - **Import pack…** lists the bundled packs (a protocol command listing them, with their name and
     description) beside Choose…; importing one is T-261's import of that folder.
   - **The gauge (F339).** The pack's rule pack gains the structure gauge outline (or outlines) that the
     sources give as dimensioned drawings, as points in metres from the track centre and the top of rail, with
     `gauge.default`, `clearance.min` and `gauge.widening` where the sources give them. Each entry's source
     names the document, the annex or figure, and "read off the dimensioned drawing". A value the drawing does
     not dimension is `typical`, or the outline is left out and the report says why.
   - **F331's rest.** Where the sources give them, the sections use T-262's broken fill slope and the
     cross-fall that follows the curve; otherwise the README's open points list them.
   - The two worked numbers stay: every single-track section's formation edges are 3.0 m and 3.2 m, and the
     double-track outer edges 3.2 m, at the pack's parameters on a straight.
5. **Manual chapter 35** shows importing the bundled pack, a section's parameter with its source, an issue
   with its rule and source, and Pack details…. The pictures come from `tutorial_35_czech_pack` on the
   synthetic Kralupy fixture, loopback only.

## Acceptance criteria

1. Every file of the bundled pack loads with the app's own loaders; the recipe builds a project holding every
   item, assembly and layout rule; each section's key points at one station on a straight match the pinned
   numbers of contract 4 (a backend test).
2. A file with a `sources` key that names no value is refused with the keyed error and its line; a string
   entry and a map entry load; a file without `sources` keeps its SHA-256; the built-in example files are
   unchanged (tests).
3. A design that breaks a limit of the bundled pack gets an issue whose `rule`, `source` and `typical` match
   the pack's entry; the report export holds the Rule and Source columns (backend tests for each check
   family).
4. Client tests: the Issues panel's source line and tooltip, the typical tag, Pack details… and its Copy, the
   bundled list in Import pack…, the parameter tooltip and the overridden mark.
5. A hygiene test over the bundled pack: no drive-letter or home-folder path, no e-mail, no "user's own", no
   "not for redistribution", and every `sources` entry has a non-empty `ref` unless it is `typical`.
6. Manual chapter 35 in both languages, its pictures from the capture.

## Out of scope

- Any document, page image, figure or quoted passage from a source. Values and short references only.
- Other countries' packs; a pack editor; signing or versioning packs.
- Changing the built-in example packs.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply. The section, rules, placement, systems, checks, pack
and protocol tests; the scenario suite (`-m scenario`, since the checks' DTO changes); the client suites of
the Checks, Issues and section regions panels, the pack dialogs and the library views; the captures
`tutorial_33_packs`, `tutorial_35_czech_pack` and `corridor_pick_1280` on screen 0.

## Report back

Deviations first. The `sources` keys of each kind as built. Each gauge outline taken in: its source, its
points and how it was read. The values left typical, and the open points the README keeps.

## As built (2026-12-22)

- **Sources (ADR 0030).** `coypu_design.sources` holds the shared schema fragment (`SOURCES_SCHEMA`), `Source(ref,
  typical, note)`, `read_sources`, `unknown_key` and `field_path_known`; the refusal key is `sources.unknown_key`
  (`'{name}'`), at the key's line and column. A section raises `SectionDefinitionError`, a rule pack
  `KeyedDefinitionError` (a `DefinitionError` with `key` and `message_args`), an item or assembly
  `PlacementError`, a layout rule `RuleError`. `Section`, `RulePack`, `Item`, `Assembly` and `Layout` gain
  `sources`. The keys as built:
  - section: a parameter's name;
  - rules: every `common` entry (a limit, `gauge.default`, `gauge.widening`, an `x_` extension), every band's
    entry as `bands.<v_max_kmh>.<name>` (the speed as `:g`, so `bands.160.radius.min`), and `gauges.<name>`;
  - item, assembly, layout: a path of `/`-separated keys that exists in the file's data, other than `schema`
    and `sources` (in practice `parameters/<name>`).
  - `RulePack.limit_key(name, mode, speed)` gives the key `limit()` reads (the band's when the band defines the
    limit, else the common one, `""` for a mode the pack does not cover); `RulePack.source_of(key)` its entry.
- **Issues.** `Issue` gains `rule`, `source`, `typical` and `source_note`; each family passes `rule` and
  `registry.run` fills the rest from the pack of the issue's mode (`registry.sourced`). `CheckIssueDTO` gains the
  same four fields (the spec's three plus `source_note`, for the tooltip). The gauge check's rule is
  `gauges.<outline>`; the clash check's `clash.tolerance`; spacing reads the band at the issue's station.
  - The gauge check's rectangle prefilter compared `gap < clearance`, so with `clearance.min: 0 m` (the Czech
    pack's) it skipped every box that met the outline and reported nothing; it is now `<=` in both places.
- **The report.** The app has no tabular check report: check issues leave it as BCF topics and through the MCP
  resource `coypu://issues`. The BCF description gains `Rule: …` and `Source: …` lines (`typical value` for a
  typical limit, the note after a `;`), and `coypu://issues` lists `rule`, `source` and `typical`.
- **Protocol.** `coypu_protocol/messages_sources.py`: `rules.details {hash}` (read-only; limits with `key`,
  `name`, `text`, `value`, `unit`, `v_max_kmh`, `source`; gauges with `name`, `points`, `default`, `source`) and
  `catalogue.bundled_packs` (no params; `name`, `title`, `description`, `path`). `SectionInfo.sources` and
  `ParameterDTO.source` carry the sources of `section.list`, the catalogue's parameters and the layout rules'
  parameters. Handlers in `coypu_server/source_views.py`.
- **Client.** `IssueList.source_line` (`rule · source`, at most 72 characters, ending in `…` when cut), cut
  again to the row's width (`IssueList.fitted`, rerun when the list is resized) so it stays one line, and
  `row_tooltip` with the whole reference and note. `PackDetailsDialog` (Checks group, **Pack details…** while a
  pack is active; **Copy** through a `copier` seam, a header line and one tab-separated line per row).
  `PackImportDialog`'s **Bundled ▾** beside **Choose…**. `SourceText` in `coypu_core` gives the tooltip and the
  **typical** and **overridden** tags of the section regions panel's override rows (whose names are now cut
  with an ellipsis, the tooltip naming them whole) and of the object Inspector's parameter rows, where an
  object's value other than the definition's default is "overridden". The section parameter form, the
  assembly editor and the layout-rule dialog do not show sources yet.
- **Manual.** Chapter 35 (en, cs) with five pictures from `tutorial_35_czech_pack` (a `czech_pack` block in
  the capture scenarios); chapter 33 points to it, and its `33-pack-summary.png` is captured again, since the
  dialog now shows **Bundled ▾**.
- **The pack.** `coypu_design/packs/cz_rail/` with `README.md`; files `licence: CC0-1.0`. `cz_contact_wire`
  has no `sources` (all its values are set by the layout rule). Every section gains `fill_break_height: 6 m`
  and `fill_lower_slope: 1:1.75` (typical); the single-track sections gain `fall_here`, the cross-fall turned
  inward in a curve and its transition (KTD Ž1 (2025) čl. 2.3.1). Five gauges, the recording envelopes of SŽ S11
  (Přílohy A to E), `gauge.default: ep_2_2_45`, `clearance.min: 0 m` (typical), no `gauge.widening`.
