# T-263 — Sheets after P4-9: the title block filled for a set, structures outlined in plan, unique sheet codes, names instead of ids, the match line (backend, client)

**Milestone:** Phase 4, fix rounds. **Depends on:** batch P4-9 on master (T-258, T-257).
**ADRs:** 0023 (drawings), 0019 (localisation and message keys), 0029 (structures).
**Estimate:** medium to large, M–L, 7–9 h.

## Context

The review of T-258 and the scenario runs found these defects in the drawing sets.

1. **Five title-block issues on every sheet (F347).** A freshly generated sheet has no approver, creator,
   document type, legal owner or checker, so `drawing.titleblock_missing` (`coypu_drafting/titleblock.py`)
   gives five issues per sheet: 130 on scenario 1's 26 sheets. The only way to fill them is sheet by sheet.
2. **Structures in plan are lines (F348).** A tunnel or a wall is drawn in plan as a line, and a bridge deck
   only as its edges, so T-258's hatches by content cannot fill them.
3. **Every set numbers from its own start (F306).** Each drawing set numbers from its prefix's start, so every
   profile set starts at P-001, and the DXF export dedupes its layout names with " (2)".
4. **The title block's number (F257).** Sheets carry their code in `sheet.code` (D-001 …), and T-258 prints it
   as the identification number. Check that no template still prints `sheet.number` where the code is meant.
5. **Ids where names belong (F323, F294).** `drawing.sections_unavailable` says "the design bab37e45-… has no
   sections to draw"; the History tab says "Generate the drawing set of 35ec64fd-…" and cuts its By column to
   "Command …".
6. **The match line crosses the frame (F319).** A plan sheet's match line runs across the whole frame (344 mm
   on A3), not across the corridor band.
7. **A detail that does not fit (F258).** Scenario 1's station detail, a 160 m platform at 1:200, does not fit
   an A1 sheet (`drawing.detail_too_large`), and `drawing.text_cut` cuts one sheet title.

## Deliverables

- `backend/packages/drafting/src/coypu_drafting/` (title block, sets, plan view, numbering, the detail's
  scale) and its tests; the built-in templates and styles under `catalogue/` if a field moves (re-pin their
  digests in `backend/tests/test_drafting_point_table.py`; regenerate the sheet golden with
  `tools/make_golden.py`).
- `backend/packages/server/src/coypu_server/drawing_views.py` and the sheet-set commands (contract 1);
  `backend/packages/protocol/` and the generated docs.
- `backend/packages/io-drawings/` if the DXF layout names change (contract 3).
- `client/addons/coypu_sheets/` (a Title block dialog for the set; contract 1); the History tab
  (`client/addons/coypu_shell/`) for contract 5.
- Manual chapter 25 (en, cs).

## Contract

1. **The title block filled for a set.**
   - A drawing set holds title-block values (`title_block`: approver, creator, checker, document type, legal
     owner, and any other field the template names), set with one undoable command (for example
     `sheet_set.update` with `title_block`, or a new `sheet_set.set_title_block`; name it in the report).
   - A sheet's own value wins over the set's; an empty sheet value takes the set's.
   - A missing field is one `drawing.titleblock_missing` issue per set and field, naming the field and how
     many sheets lack it, not one per sheet.
   - The Sheets page has **Title block…** for the set, a form of the template's fields with the set's values.
   - No value is invented: a field nobody filled stays empty and is reported.
2. **Structures outlined in plan.** A plan view draws each structure as a closed outline in plan: a bridge's
   deck, a tunnel's or cut-and-cover's footprint, a wall's or noise wall's footprint, an underpass's box. Each
   outline is on its structure's layer and takes the content hatch of its material (T-258). The legend lists
   them.
3. **Unique sheet codes.** A sheet's code is unique in the project. A set whose prefix another set already
   uses continues that prefix's numbers after the highest one used. Regenerating a set keeps its sheets'
   codes. DXF layout names are the codes, so none is deduped.
4. **The identification number is the code.** Every built-in template prints `sheet.code` as the
   identification number, and `sheet.of` as the sheet field (T-258's "n/N").
5. **Names, not ids.** `drawing.sections_unavailable` names the alignment; History names the drawing set; the
   By column shows the whole name or a tooltip with it.
6. **The match line.** A plan sheet's match line crosses the corridor band (the plan window's band width, or a
   style length), with its label naming the next sheet's code.
7. **A detail that fits.** A detail too large for its sheet at its scale takes the next smaller preferred
   scale that fits (T-258's series) and says so with an info issue; a title that does not fit wraps to two
   lines before it is cut.

## Acceptance criteria

1. Scenario 1's set, with Title block… filled once, gives no `drawing.titleblock_missing` issue; with one
   field left empty, one issue names it and the 26 sheets. A sheet's own value overrides the set's in the PDF.
2. The title-block command is one undo step; its wire shape is documented (`gen_protocol_docs`,
   `gen_messages_doc`).
3. A plan sheet over a bridge, a tunnel and a noise wall draws three closed outlines, hatched by their
   materials, listed in the legend (a test and the `sheets_standards_1280` capture).
4. Two profile sets give P-001 … P-n and P-(n+1) …; the DXF has no " (2)" layout.
5. The messages of contract 5 name the alignment and the set (tests).
6. The match line is no longer than the band plus its label (a test on the plan view's geometry).
7. Scenario 1's station detail is placed at a scale that fits, with the info issue; no `drawing.text_cut` on
   its titles.
8. The scenario suite (`pytest -m scenario`) passes, with its expectations updated where the drawings changed.

## Out of scope

- Default values for the title block from the project or the user's settings (asked of the user).
- Structures in the drafting cross-section views.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply. The drafting, drawing and sheet tests; the sheet
golden regenerated with `tools/make_golden.py` and its change explained; the scenario suite; the client suites
of the Sheets page and History; the captures `sheets`, `sheets_1600` and `sheets_standards_1280` on screen 0.

## Report back

Deviations first; the title-block command's name and shape; the digests re-pinned; the golden change; the
detail's chosen scale on scenario 1.

## As built

- **The set's title block** (contract 1): a new command, `sheet_set.set_title_block {sheet_set_id, title_block:
  {field: value}}` → `{sheet_set_id}` (`coypu_server/sheet_commands.py`, `messages_drawings.py`), one history
  entry labelled "Fill a sheet set's title block". It merges `title_block` into the set's existing
  `SheetSetRecord.fields` (no document schema change): a value is set, an empty one removes the field, and a
  field not given is kept. It refuses `sheet.code` (`sheet_set.title_block_code`), a `sheet.date` that is not
  YYYY-MM-DD (`sheet_set.title_block_date {value}`) and a bad key or value as `sheet.set` does.
  `compose.field_values` takes a user field from the sheet when its value is not blank, else from the set
  (`filled_value`). The derived `sheet.date` (the date of issue), empty for a sheet with no revision row, takes
  the sheet's or the set's `sheet.date`, so a set can be filled completely. `drawing.titleblock_missing` now
  carries `{field, label, sheets, set}`: `sheets` is 1 on a sheet's own composition, and the export merges
  the issues of each set into one per field with the count of its sheets (`titleblock.merged_missing`, called
  in `drawing_export.export_sheets` with the sheet's set from `ExportSheet.set_id`). Nothing is filled in for
  the user.
- **Client**: `TitleBlockDialog` (`coypu_sheets/title_block_dialog.gd`) lists the user fields of the templates
  the set's sheets use, each once and without `sheet.code`, then the date of issue, with the set's values, and
  sends every listed field (an emptied one empty). It opens from **Title block…** in the sheet list's menu (the
  selection's set, else the shown sheet's) and from **Title block of the set…** in Edit sheet ▾.
- **Structures outlined in plan** (contract 2): `views/plan.py`'s `structure_outline` draws one closed path
  per structure on `structure.<kind>`, keyed `structure.<kind>:<lineage>:<id>.area`: the ring between the two
  lines of a deck, a tunnel or a cut-and-cover box, or the structure's own `PlanStructure.outline` (new
  member). The server gives a retaining wall and a noise wall an outline from their face and `thickness_m` on
  their `side` (`drawing_context.wall_outline`). The underpass box, the portals and the piers were already
  closed hulls. The tunnel's outline takes its hidden (dashed) pen. Both neutral styles gain `hatch_by` for
  `structure.noise_wall` (concrete), `structure.portal` and `structure.box` (reinforced concrete), and legend
  labels for the three layers.
- **Unique codes** (contract 3), decided per variant: a variant copies its parent's sheet rows
  (`_variant_create`), so a project-wide rule would refuse every variant's copied set. `drawing.generate_set`
  starts after the highest number the variant's other sheets use with the numbering's prefix
  (`drawing_sets.set_numbers`, `plan_set(first=, kept=)`). A new member `replace` (a set of the variant)
  regenerates a set in place: its row, its name and its title block are kept, its sheets are replaced, and the
  new sheets keep the old codes in order, the rest numbering on after the highest code used. `sheet.create`,
  and `sheet.set` when the code changes, refuse a code another sheet of the variant has (`sheet.code_taken
  {code}`); an unchanged repeated code from an older project still edits. The DXF writer's " (n)" dedup is kept
  as a fallback for such projects.
- **The identification number** (contract 4): the built-in templates already printed `sheet.code` and
  `sheet.of`; a test now pins it for all seven.
- **Names** (contract 5): `drawing.sections_unavailable {name}` names the design; the generate command's
  history label is "Generate the drawing set '<name>'" (or "Regenerate …"); the History tab's By column is as
  wide as "Command line" in the Tree's font and its cell's tooltip names the origin.
- **The match line** (contract 6): it runs across the corridor's band (its widest section over the sheet's
  range plus `CORRIDOR_MARGIN_M`, 10 m, which moved to `plan_layers.py` with `corridor_extents` and
  `band_half_width`), then on, on the side with more room, by its label's width and two gaps. The label names
  the adjoining sheet's `sheet.code` (`SheetInfo.code`, new; `SheetInfo.label` falls back to the number). The
  set layout's digest now holds the codes, so a neighbour's code change recomposes the sheet.
- **A detail that fits** (contract 7): `sets.detail_scale` steps through `next_preferred_scale` (1, 2, 5 × 10ⁿ)
  until the cluster plus its margin fits, and the plan reports `drawing.detail_rescaled {label, wanted, scale}`
  (info). It cuts with `drawing.detail_too_large` only when nothing up to 1:1 000 000 fits. Scenario 1's
  station detail goes from 1:200 to 1:500. A title-block field whose value does not fit on one line wraps to
  two lines at the most even space, stepping down the EN ISO 3098 series to one step below the role's least
  height (3.5 mm for a title), before it is cut (`titleblock.place_field`, `wrap_text`).
- **A fix found on the way**: `sheet_commands._refuse` passed its message arguments through `keyed(…,
  key, **args)`, so every refusal whose message names an argument `key` (`sheet.field_key`,
  `sheet.field_value`) failed as an internal error. The refusal's error is now made directly.
- **Captures**: a sheet shot may place structures first (`sheet_structures`, `scenario.gd` and
  `capture_driver.gd`). `sheets_standards_1280` places a bridge, a tunnel and a noise wall on scenario 2's
  Track 1 and shows the first plan sheet whole (`sheets_standards_structures`), then closer over the bridge
  (`sheets_standards_bridge`) and over the noise wall (`sheets_standards_noise_wall`). At 1:500 the noise
  wall's 0.2 m footprint is 0.4 mm on paper, so its hatch cannot be told from its outline there.
