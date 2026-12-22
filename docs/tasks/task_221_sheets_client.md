# T-221 — Sheets in the app: the Sheets page, preview, set generation, export, and editing on paper (client)

**Milestone:** P4.M1 Drawings. **Depends on:** Part A: T-215 B (sheets, `drawing.compose`, `drawing.font`), T-219,
T-220 (`drawing.generate_set`, `drawing.export`). Part B: T-221 A, T-216 B (`drawing.pick`, dimensions, label
overrides).
**ADRs:** 0023 (§1 the client previews), 0001 (the client is a view), 0013 (commands, undo), 0019 (`tr()`, `Fmt`),
0012 (feature addons).
**Estimate:** Part A medium, L, 8–10 h; Part B medium, M, 7–9 h.

## Context

The backend composes every sheet; the app shows it on paper, lets the user organise sheets, generate a set, export
it, and edit what a sheet holds. ADR 0023 §1 keeps the client a viewer:
- it draws the composed sheet as it arrives, in paper millimetres;
- it never maps model coordinates, places a label, dashes a line, hatches a fill or computes a value it shows;
- the backend sends dashes, hatches and symbols already drawn (T-215 contract 16);
- for a point on the model, it asks the backend (`drawing.pick`).

## Parts

- **A**: the addon `coypu_sheets`; the Sheets page (sheet list, canvas, issues); the Drawings ribbon group; set
  generation, export and template import.
- **B**: editing viewports on paper and in an inspector; title-block fields and revisions; the dimension tool; moving
  and hiding labels.

## Deliverables

- **A — `client/addons/coypu_sheets/`** (new; `addon.cfg` depends on `coypu_core` and `coypu_shell`):
  - `sheets_session.gd`: the state (the set list, the newest composition per sheet by digest, the font), the
    requests, staleness;
  - `sheet_canvas.gd`: draws one composed sheet; pan and zoom;
  - `sheets_page.gd`, `sheet_list.gd`, `issues_strip.gd`: the page;
  - `set_generation_dialog.gd`, `drawing_export_dialog.gd`, `template_import.gd`;
  - `sheets_editor.gd`: the node `main.gd` adds, routing the ribbon's commands, as `SystemsEditor` does.
- **A — the shell (minimal edits):**
  - `ribbon.gd`: a Drawings tab (`TAB_DRAWINGS`) with `SHEETS_GROUP`;
  - `ui_shell.gd`: `add_view_page(id, control)` and `show_view_page(id)`. A page covers the 3D view area while
    shown, and `&"world"` is the 3D view;
  - `client/scene/main.gd` adds the editor;
  - `project.godot`: the input actions `sheets_fit`, `sheets_zoom_in`, `sheets_zoom_out`.
- **B — `coypu_sheets/`:** `viewport_tool.gd`, `viewport_inspector.gd`, `title_block_form.gd`, `dimension_tool.gd`,
  `label_tool.gd`.
- **Tests:**
  - A: `client/tests/unit/test_sheets_session.gd`, `test_sheet_canvas.gd`, `test_set_generation_dialog.gd`,
    `test_drawing_export_dialog.gd`; `client/tests/integration/test_sheets_live.gd`;
  - B: `test_viewport_tool.gd`, `test_viewport_inspector.gd`, `test_title_block_form.gd`, `test_dimension_tool.gd`,
    `test_label_tool.gd`; `client/tests/integration/test_sheet_editing_live.gd`.
- **Capture:** `client/tools/capture/scenarios/sheets.json`, at 1280×800 and 1600×900:
  - A: a plan sheet and a profile sheet of the generated set;
  - B: a selected viewport with its inspector, and a dimension being placed.
- **Docs:** the manual chapter `25-drawings.md` in `docs/manual/en/` and `docs/manual/cs/`; the
  translation template regenerated.

## Contract

1. **A — The session.** `SheetsSession` holds `sheet_set.list`'s answer, and per sheet the newest `drawing.compose`
   answer. Signals: `sets_changed`, `composition_changed(sheet_id)`, `compose_busy(sheet_id, busy)`.
   - While the page is shown, each document revision event makes it ask again for the list and the shown sheet. The
     backend's cache answers unchanged sheets at once.
   - One compose is in flight at a time: showing another sheet cancels the previous one (`job.cancel`).
   - The font comes once per session from `drawing.font` (both faces), loaded into `FontFile.data` with kerning off
     (`opentype_feature_overrides` `kern` = 0).
2. **A — The canvas** draws exactly the composition:
   - the paper as a white rectangle;
   - paths with `draw_polyline` (width in paper mm, at least one pixel), and filled ones with
     `draw_colored_polygon`;
   - texts with `draw_string` at their `origin`, size `em_mm`, and rotation;
   - images in their quadrilaterals.
   - Items of a viewport sit under a child whose rectangle clip is the viewport's frame.
   - Pan and zoom change the canvas's transform only; nothing is re-issued. Commands: wheel zoom about the pointer,
     pan with the middle button or Space and drag, Fit, 100 % (one paper mm is one screen mm at the screen's DPI).
   - Texts smaller than 1.5 px are skipped at that zoom (drawing only).
   - The draw list is a function of the composition alone, testable without rendering.
3. **A — The page.**
   - **The sheet list**: a `Tree` of sets and their sheets, each sheet with its number, title, a stale dot and the
     unplaced count.
     - Its menu: New set, New sheet (template and style from `drawing.templates`), Rename (`sheet_set.set {name}` / `sheet.set {title}`), Delete (confirmed), Move
       up and down (`sheet.reorder`); dragging also reorders.
     - Double-click shows the sheet.
   - **The issues strip**: the shown sheet's issues through `tr(key)` with their arguments, and the unplaced labels
     with their count.
4. **A — The Drawings group**: **Sheets** (shows or hides the page), **Generate set…**, **New sheet**,
   **Export…**, **Import template…**. Each has a tooltip and an input action; the controls take no keyboard focus,
   as the ribbon's do not.
5. **A — Generate set.** The drawing set (built-in or imported, from `drawing.templates`), the alignment (the
   active variant's designs), and the range in displayed chainage through `Fmt`, entered as the alignment inspector
   enters stations (D42). The default is the whole alignment. Then a name. It sends `drawing.generate_set`, shows the
   returned issues, and opens the first sheet.
6. **A — Export.**
   - Scope: the selected sheets or the set. Formats: PDF, DXF, SVG, several at once, one job each in turn.
   - A path from a `FileDialog`, the extension following the format. For several SVG sheets the dialog says that one
     file per sheet is written beside the path.
   - An overwrite check box.
   - It sends `drawing.export` with progress and Cancel. Then it lists the files, with "Show in folder".
7. **A — Import template.** A file dialog; the file's text is sent with `drawing.import_definition`. A refusal is
   shown with its line and column.
8. **B — Viewports on paper.**
   - A click selects the viewport under the pointer (its frame from the composition), and shows handles at its
     corners and edges.
   - Dragging moves or resizes the frame's outline only: nothing is recomposed during the drag.
   - Snapping: to a 5 mm paper grid (Shift: 1 mm; Alt: none), and to other frames' and the drawing area's edges
     within 3 mm.
   - Release sends one `viewport.set {rect}`; Escape cancels the drag.
   - **Add viewport**: choose a kind, drag a rectangle; it sends `viewport.add` with the active alignment's whole
     range. **Delete** removes the viewport.
9. **B — The viewport inspector.** Every field sends a partial `viewport.set`:
   - kind; scale: presets 1:50, 1:100, 1:200, 1:250, 1:500, 1:1000, 1:2000, 1:2500, 1:5000, or custom; a profile's
     vertical scale: 1:50, 1:100, 1:200, 1:500;
   - target: the alignment and its range, entered as in contract A5;
   - orientation; the layer filter (a check list of the style's layers from `drawing.templates`), the status filter
     and the stage filter; the kind's options.
   - **Fit range** takes `fits_to` from a `drawing.viewport_overflow` issue. The client never computes it.
10. **B — Title block and revisions.**
    - A form of the template's user fields, with their labels from `drawing.templates`. A sheet's own value shows
      normally; a value it inherits from its set shows greyed. Edits send `sheet.set {fields}`, or with "For the
      whole set" `sheet_set.set {fields}`.
    - Derived fields show read-only.
    - The revision table: add a row (the next revision letter and today's date, both editable), edit or delete
      rows. Each change sends `sheet.set {revisions}`.
11. **B — The dimension tool.**
    - Kinds: linear (horizontal or vertical), aligned, radius, angle, offset, station.
    - Each click sends `drawing.pick` with the snap toggles. The returned `paper` point is marked, and the returned
      `anchor` is kept as it is.
    - After the last point, moving the pointer sets `offset_mm`: a distance on paper, which is interaction.
    - A click commits `viewport.set {dimensions}` with the new dimension added.
    - Selecting a dimension (by its `dim:` key) offers Delete and a text override.
12. **B — Labels.**
    - Dragging a placed label (a text with a key and an `anchor`) sends
      `viewport.set {label_overrides: {key: {offset_mm: drop − anchor}}}`.
    - The menu has Hide and Reset (the override removed).
13. **Text and numbers** go through `tr()` and `Fmt` everywhere. The sheet's own texts are the backend's, in the
    style's language (ADR 0023 §6), and are shown as they come.

## Acceptance criteria

1. **A — Fidelity.** For a recorded composition of a plan sheet, the canvas's draw list holds one entry per path,
   text and image, with the coordinates as received, and each viewport's entries under its clip.
2. **A — Text.** For 20 strings with Czech letters, the width `Font.get_string_size` gives at `em_mm` equals the
   backend's `text_width` within 0.05 mm.
3. **A — Performance**, on the target PC, reported:
   - panning and zooming an A1 sheet of 200 000 points keeps frames at 16 ms or less;
   - the first draw takes at most 500 ms after the composition arrives.
4. **A — Live.** Against the backend:
   - generate the example set on the Kralupy fixture and show its first plan sheet;
   - export SVG and PDF to a temporary folder outside the repository: the files exist;
   - a Cancel during an export leaves no file;
   - showing another sheet during a compose cancels the first.
5. **A — Staleness.** After a design edit the shown sheet recomposes, and the others show the stale dot until shown.
6. **B — Undo.** Every edit of contracts B8 to B12 is one undo step, and undo brings back the earlier composition
   (the same digest).
7. **B — Snapping.** A frame moved within 3 mm of another's edge snaps to it; with Shift it moves in 1 mm steps.
8. **B — Dimensions.**
   - An aligned dimension between two key points of a plan sheet shows the backend's value, which equals their
     distance within 0.001 m.
   - After a design edit that moves the track, the dimension follows it.
9. **B — Labels.** An override survives a recompose and an undo/redo. A hidden label is neither drawn nor counted as
   unplaced.
10. **B — Fields.** An over-long field shows as the backend fitted it, and its issue is listed.
11. **Capture.** The scenario's screenshots are judged by the reviewer.
12. **Mutants:**
    - A: a canvas that leaves out a viewport's clip; two composes in flight after a sheet switch; an export sending a
      relative path;
    - B: a `viewport.set` on every mouse move; dimension anchors computed in GDScript from the viewport's transform
      instead of `drawing.pick`; a label offset measured from the placed position instead of the anchor.

    Each must be killed by a named test.

## Out of scope

- Editing templates and styles in the app (they are files; import only).
- Placing an unplaced label from the list.
- Printing from the app (the PDF is printed outside it).
- A side-by-side 3D and sheet view.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis --extra pdf`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- The client suite in an isolated run: `uv run python ../tools/run_client_tests.py -a tests`, and
  `check_strings.py` for new user-visible text.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.

## Report back

Deviations from the contract first, each with its reason; files changed outside the deliverables;
each acceptance criterion with its evidence (a test name or a measured number); the composition times
against ADR 0023's budgets; the mutant table.

## Part B, revised (2026-12-22)

T-258 and T-263 built part of Part B under other names, so Part B is narrowed. This section is binding where it
differs from the contracts above.

- **Already built, not to be done again:**
  - B10 (title block and revisions): `sheet_properties_dialog.gd` (T-258: a sheet's fields and revision rows,
    `sheet.set`) and `title_block_dialog.gd` (T-263: the set's values, `sheet_set.set_title_block`).
  - Part of B9: `viewport_options_dialog.gd` (T-258) edits a viewport's scale, base map, context, legend and
    notes options; the Sheets page's menu adds a notes viewport.
- **Still to build:** B8 (viewports on paper), the rest of B9, B11 (dimensions) and B12 (labels), as contracts
  8, 9, 11 and 12 say, with these changes:
  1. **The viewport inspector is the Viewport options… dialog, extended**, not a new file. It gains the kind
     (for a viewport without model content only: a frame's kind is changed by deleting and adding), the
     target and its range (entered as the set generation dialog enters them), the orientation (along the
     alignment, north up, or an angle in degrees), the profile's vertical scale, and the layer, status and
     stage filters (the style's layers from `drawing.templates`). Each field still sends a partial
     `viewport.set`. **Fit range** takes `fits_to` from the viewport's `drawing.viewport_overflow` issue
     and is offered only while that issue is listed.
  2. **Selecting and editing on paper** (`viewport_tool.gd`): an **Arrange** mode, off by default, so
     panning and zooming stay as they are. It is a toggle on the page's toolbar, or a checkable item of the
     existing Edit sheet ▾ menu, whichever keeps the toolbar inside its fit area at 1280 px
     (`test_sheets_view_page` asserts it). The mode ends when the page hides. In the mode a click selects the frame
     under the pointer (frames from the composition, the topmost first), shows its handles, and a double
     click opens its options. Dragging moves or resizes the outline only; release sends one
     `viewport.set {rect}`; Escape cancels. Snapping as contract 8 and acceptance criterion 7 say. Delete
     sends `viewport.delete` after a confirmation that names the viewport. **Add viewport** (plan, profile,
     cross-section, detail, legend, notes) drags a rectangle and sends `viewport.add`: a plan or profile
     targets the active alignment's whole range; a cross-section the station in the middle of the
     viewport's range of the sheet's first plan, or the alignment's middle without one.
  3. **The dimension tool and the label tool** as contracts 11 and 12, in the same mode: Dimension ▾ (the
     seven kinds) and a label's drag, with Hide and Reset in its context menu. A hidden label can be shown
     again from the viewport options (a list of the viewport's hidden labels, each with Show).
  4. **Undo**: each release, add, delete, dimension and label change is one `viewport.*` command, so one undo
     step, as acceptance criterion 6 says. The page does nothing of its own for undo.
  5. **Captures**: the `sheets` scenario (1280 × 800) and `sheets_1600` gain the shots of contract
     "Capture" B: a selected viewport with its handles and its options, a dimension being placed, and a
     dragged label. Chapter 25 of the manual (en, cs) describes the mode, with these pictures.
- **Acceptance** as criteria 6 to 12 above, B parts. The mutants of criterion 12 B stand, and two more: a frame
  moved by a click without a drag, and the edit mode left on after the page hides.
- **Out of scope**, besides the list above: rotating a frame; editing several frames at once; copying a
  viewport to another sheet; any backend change unless a contract cannot be met without one (report it first).

## As built, Part A (2026-12-21)

- **Contract changes.**
  - `drawing.templates` lists no built-in set yet (F272), so the generation dialog offers it by its name
    `default`, labelled "Example drawing set (built-in)".
  - The sheet list selects several rows, for an export of the selection.
  - `SetGenerationDialog.update_alignments()` follows `alignments_changed` while the dialog is open.
  - The issues strip reads an issue's `message`, when it has one, through `Messages`.
- **Goldens.** `shared/golden/sheet_composition.json` and `sheet_text.json` come from `tools/make_golden.py`,
  and both suites read them. The canvas's text widths match the composer's within 0.03 mm.
- **Keys.** `sheets_toggle` is Ctrl+Shift+P, and fit and zoom are Ctrl+0, Ctrl+= and Ctrl+-.
- **Times.** An A1 sheet of 200 000 points draws first in 48 ms of 500 and pans at 6.9 ms a frame. Kralupy's
  plan sheet composes in 67 ms. An export is cancelled in 7 ms. The example set of 50 sheets is written as SVG
  and PDF in 3.5 s.
- **Captures.** `sheets` and `sheets_1600`.

## As built, Part B (2026-12-22)

- **Arrange** is a checkable item of the Edit sheet ▾ menu ("Arrange viewports and labels"), not a toolbar
  toggle. The page's toolbar is unchanged: its least width at 1280 px is 376 px, against a fit area of 442 px
  (Engineering) and 498 px (Sandbox). The menu also holds New viewport ▸ (the six kinds) and Dimension ▸
  (the seven kinds), with explicit item ids. The mode ends on `NOTIFICATION_VISIBILITY_CHANGED` when the page
  is no longer visible in the tree.
- **Snapping** uses the edges of the other frames, the sheet frame's closed paths and the title block's bounds.
  The style's drawing area is not on the wire, so it is not a snap line. Alt turns all snapping off, the edges
  included, not only the grid.
- **Add viewport.** A plan or profile targets the alignment chosen by `ViewportTool.chosen_alignment`: the
  selected design, else the sheet's first plan's alignment, else any viewport's, else the first design. A
  detail is targeted like a cross-section, at one station (a `stations` target). A legend and notes get the
  `none` target.
- **Dimensions** are placed on plan viewports only, because `drawing.pick` answers for plans only. A station
  dimension is added at its one click. A dimension on the sheet is selected by its `dim:<viewport>:<id>` items,
  and its context menu has Delete and Text….
- **Labels.** The drop is sent as `offset_mm = origin + Δ − anchor`, where `origin` is the text's baseline start,
  and the text's rotation is kept. A label's viewport is the one its key names, else the topmost frame holding
  its anchor (a text's `viewport` is null on the wire). The context menu has Hide and Reset. Show, in the
  viewport options' list of hidden labels, sends at once.
- **The viewport options** dialog is two columns, 860 px wide: the view on the left, the content on the right.
  It sends a partial `viewport.set` holding only the changed members. The kind is offered for legend and notes
  viewports only. The target is an alignment and its range, or one station for a single section or a detail.
- **Tests.**
  - `tests/helpers/sheet_editing_fixture.gd` builds a synthetic sheet and a stub session for the unit suites.
  - `tests/integration/test_sheet_editing_live.gd` runs on the Kralupy fixture. It uses a north-up plan at
    1:2000 on one straight, because an along-the-alignment view rotates and re-centres with the track and would
    hide the dimension's move. Its aligned dimension shows 336.044, and the straight's stations give
    336.044064 m. It drops a chainage label once (the composer justifies those `ml` or `mr`), and the drawn
    origin is the drop point within 0.01 mm.
- **Label overrides, in the backend** (contract 12, "a dropped label lands where it was dropped"; the architect's
  follow-up of 2026-12-22). Before it, the composer only tried an override first, so a drop on an obstacle was
  silently moved back. It also measured the offset to the first candidate's justification point, not to the
  baseline start the wire gives.
  - `annotate/labels.py: apply_overrides` justifies an offset override `bl`: the offset runs from the anchor to
    the text's baseline start, so the client's `origin + Δ − anchor` is exact. The rotation is unchanged.
  - An override wins. `place_labels` places the overridden requests first, each exactly where its override puts
    it, and the other labels avoid them.
  - One that overlaps what a label avoids stays there, and the sheet lists the new drafting issue
    `drawing.label_override_overlaps {text, viewport}`. `compose.py` gained one line that adds the placement's
    issues to the sheet's.
  - A hidden label stays hidden and is not counted.
  - `docs/data-contracts/drawings.md` describes it, and `docs/protocol/messages.md` is regenerated.
- **Findings.**
  - The style's drawing area is not on the wire, so the frames cannot snap to it.
