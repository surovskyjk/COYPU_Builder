# T-214 — Quantities and cost in the app: the panel, the WBS editor, the estimate and the export (client)

**Milestone:** P4.M0 Quantities and cost (its exit). **Depends on:** Part A: T-211 (`quantities.compute`,
`quantities.get`), T-212 A (`estimate.get`, price lists). Part B: T-210 (WBS methods), T-212 B
(`quantities.compare`), T-213 (`report.export`).
**ADRs:** 0027, 0001 (the client is a view), 0019 (`tr()`, `Fmt`), 0012 (feature addons).
**Estimate:** Part A high, L, 8–10 h; Part B medium, M, 6–8 h.

## Context

P4.M0 ends when a user can see quantities and a rough cost by WBS, station range and variant, and export them.
The backend computes everything (T-210–T-213); the app shows what it is given, lets the user choose the grouping,
and sends commands. No quantity, sum or amount is computed in GDScript: the client never adds two numbers it shows.

## Parts

- **A**: the new addon `coypu_quantities`; the Quantities group on the Review tab (Compute, the active price list);
  the Quantities panel (grouping, filters, the table, the estimate view); selection both ways; staleness.
- **B**: the WBS editor (tree, template, assignment from the selection); the station-range breakpoints; the
  comparison view; the export dialog; the Inspector's WBS row.

## Deliverables

- **A — `client/addons/coypu_quantities/`** (new; `addon.cfg` depends on `coypu_core`, `coypu_viewport`,
  `coypu_shell`):
  - `quantities_session.gd`: the state (newest result per variant, stale flag, active price list), the requests,
    the `quantities.updated` event;
  - `quantities_group.gd`: the ribbon group;
  - `quantities_panel.gd`: the dock panel with the grouping bar, the filter bar, the table and the estimate tab;
  - `quantities_editor.gd`: the node `main.gd` adds, as `SystemsEditor` is.
- **A — `client/addons/coypu_shell/ui/top_bar/ribbon.gd`**: the `QUANTITIES_GROUP` id on the Review tab, after
  T-230's Topics group, which follows Checks (the minimal edit; amended 2026-12-19); **`client/scene/main.gd`**:
  adds the editor.
- **B — `coypu_quantities/`:** `wbs_editor.gd`, `breakpoints_bar.gd`, `compare_view.gd`, `report_export_dialog.gd`.
- **B — the shell:** one placer for the side cards in `client/addons/coypu_shell/` (contract 10; added
  2026-12-19).
- **B — the Inspector:** a WBS row in the inspector section `coypu_quantities` contributes (effective code and its
  reason; a picker that sends `entity.set_wbs`).
- **Tests:**
  - A: `client/tests/unit/test_quantities_session.gd`, `test_quantities_panel.gd`;
    `client/tests/integration/test_quantities_live.gd`;
  - B: `test_wbs_editor.gd`, `test_quantities_compare_view.gd`, `test_report_export_dialog.gd`.
- **Capture:** `client/tools/capture/scenarios/quantities.json` (A, extended in B): the panel grouped by WBS with
  the estimate tab, at 1280×800 and 1600×900.
- **Docs:** the manual chapter `24-quantities-and-cost.md` in `docs/manual/en/` and
  `docs/manual/cs/`, as Phase 3's chapters are; the translation template regenerated.

## Contract

1. **A — The session.** `QuantitiesSession` holds, per variant, the newest `quantities.get` answer, and emits
   `result_changed(variant_id)` and `stale_changed(variant_id, stale)`. It asks again when `quantities.updated`
   arrives, when the active variant changes, and when the grouping or filters change. It never asks for
   `include_records` except for "Select in view" (contract A4).
2. **A — The group** on the Review tab: **Compute quantities** (Cancel with progress while the job runs), a
   **Price list** dropdown (the embedded lists, the example, "Import price list…", "None"), and a stale marker (a dot
   with the tooltip "Quantities are out of date: compute again"). Its controls take no keyboard focus, as the
   ribbon's do not.
3. **A — The panel** docks with the other panels:
   - **Group by**: up to three keys from WBS (with a depth 1–3), track, station range, status, stage, mode, code,
     each a dropdown, applied in order;
   - **Filters**: status, stage and mode as toggle chips; a track filter;
   - **Table**: a `Tree` with one level per key and the codes under the last level, columns Code, Description
     (keyed label), Quantity, Unit, and — with a price list active — Unit price and Amount. Numbers through `Fmt`
     with the units' decimals; money as the backend's strings, unchanged. The total row is the backend's;
   - **Estimate tab**: lines, subtotals, adjustments and total from `estimate.get`, and an **Unpriced** section with
     its count in the tab title.
   Empty states: no project, nothing computed ("Compute quantities to see them"), no price list ("Choose a price
   list to see costs").
4. **A — Selection both ways.** Selecting a row selects its entities in the views (from `include_records`, asked
   once per selection), and "Select in view" frames them. Selecting entities in a view highlights the rows that hold
   them, without changing the grouping.
5. **A — Keyboard.** The panel is a focus region (`FocusRegions`): Tab moves between the grouping bar, filters and
   table; arrows move in the table; Enter selects in view; Escape returns the focus. No new global shortcut.
6. **B — The WBS editor**, a dialog from the group's menu: the tree from `wbs.list` with add, rename, move (drag
   and keyboard: Alt+Up/Down/Left/Right) and delete (with "Move its objects to…" when in use); **Apply template…**
   with the example and a file; **Assign selection** sends `entity.set_wbs` for the selected entities; one Ctrl+Z
   undoes each action.
7. **B — Station ranges.** With "station range" among the keys, a bar above the table edits breakpoints on one
   track (typed stations through `Fmt`, or "Add at cursor" from the station cursor), sent as `breakpoints` to
   `quantities.get`. The breakpoints are remembered per project in the user settings, not in the document.
8. **B — Comparison.** A **Compare with…** dropdown shows `quantities.compare` against another variant: columns A,
   B, Difference, and with a price list ΔAmount. Rows only in one variant are marked as the Compare dialog marks
   them.
9. **B — Export.** **Export report…** opens a dialog: format (CSV, XLSX), sections (checkboxes, the default two
   ticked), group-by taken from the panel, compare-with taken from the panel, a path through the file dialog, and
   overwrite confirmation. It sends `report.export` and shows the paths written, with "Open folder".

10. **B — One placer for the side cards** (F229; added 2026-12-19).
    - The shell places the side cards (the quantities panel, the library dock, the review card and the
      cross-section card) in one column, so no two overlap.
    - The quantities table is readable while docked: a wider column while the panel is open, or the floating card
      in both styles.
    - No card's width is matched by hand to another's.

## Acceptance criteria

1. **A — No client arithmetic.** A unit test feeds a recorded `quantities.get` answer and checks that every number
   shown equals the backend's value formatted by `Fmt`, and that a grep test finds no `+=` on a quantity or amount
   in the addon (a static check in the test, as in T-190).
2. **A — Live.** Against a real backend on Kralupy's design: Compute shows progress, the table fills, grouping by
   WBS then track shows the same total as ungrouped, and an edit to a VPI shows the stale marker within 200 ms of the
   reply and clears it after Compute.
3. **A — Estimate.** With the example list active: the estimate tab's total equals `estimate.get`'s string exactly;
   the Unpriced count equals the backend's.
4. **A — Selection.** Selecting the `item.catenary_mast_h.count` row selects all 50 masts of the array; selecting one
   mast highlights that row.
5. **B — WBS.** Creating a node, assigning the selection, and undoing restores `wbs.list` and the effective codes;
   the Inspector row shows `explicit` or `rule <n>` as the backend says.
6. **B — Ranges and compare.** Two breakpoints split the Kralupy corridor into three rows whose backend sums equal
   the unsplit total; a comparison of two variants marks an added turnout as only in B.
7. **B — Export.** The dialog writes both formats to a temporary folder in the live test, refuses to overwrite
   without confirmation, and shows `report.xlsx_unavailable` as a readable message when the extra is missing (a fake
   backend answer).
8. **Layout and translation.** The capture scenario passes the reviewer's check at 1280×800 and 1600×900 (no
   clipped labels, no overlap with the dock); every user-visible string goes through `tr()`; the template has the new
   keys.
9. **B — Side cards.** With the quantities panel, the library dock and the review card open together, in both
   styles at 1280 × 800 and 1600 × 900, their rectangles are disjoint and inside the view.
10. **Mutants:**
   - A: the total row computed in GDScript; a stale event ignored; money parsed to float and formatted;
   - B: `entity.set_wbs` sent without the selection's ids; breakpoints stored in the document.

   Each must be killed by a named test.

## Out of scope

- Editing price lists in the app (they are files).
- Charts of quantities or cost.
- Quantities in VR (T-238 shows only what the review modes need).

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- The client suite in an isolated run: `uv run python ../tools/run_client_tests.py -a tests`, and
  `check_strings.py` for new user-visible text.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.

## Report back

Deviations from the contract first, each with its reason; files changed outside the deliverables;
each acceptance criterion with its evidence (a test name or a measured number); the mutant table.

## As built, Part A (2026-12-19)

The review accepted these readings of the contract:

- Records are asked for a selection only, and filtered again in the client by the engine's rules.
- The estimate is read three times, for its lines per item. Money and quantities are never added or parsed in the
  client.
- The panel reads again after every document change; choosing a price list makes it stale.
- The panel docks under Layers in engineering and floats as a card in the sandbox, leaving 396 px for the review
  card (F229, contract 10).
- The Quantities group follows Topics on the Review tab, before Measure. The sandbox's Review tab is 1201 of
  1280 px.
- Criterion 3's live unpriced count is 0 on Kralupy without a corridor on terrain. A unit test covers a non-zero
  count.

## As built, Part B (2026-12-19)

The review accepted these readings of the contract:

- Breakpoints are kept per project in the user settings (`[quantities]`, up to 64 projects and 64 stations), and
  sent only while `range` is a grouping key.
- The side-card placer is `SideCards` in `coypu_shell`, with `SideCards.Column` (LEFT, RIGHT): Godot has a global
  `Side`. The docked view keeps the larger of 560 px and the timeline's least width.
- **Compare with** sits at the top of the Compare tab, so the Quantities tab fits its docked card at 1280 px.
- The export also sends the shown variant; Alt+arrows send one `wbs.move` per step; the WBS editor reads the tree
  again after an undo from the shell.
- A grouping whose read was superseded by an event's read waits for `read_settled`, so `set_grouping` returns with
  the grouped answer (F242).
- At 1280 × 800 in engineering with three cards in the left column, the quantities card is 195 px tall (F244).
