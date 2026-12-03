# T-143 — Inspector panel: the selected object's properties, a few edits, details on demand

**Milestone:** P1.M4 · **Depends on:** T-140, T-142, T-157 · **Blocks:** nothing in M4

## Context

T-140 left the shell's right dock as a placeholder. This task fills it with the Inspector. It shows the object
that T-142's selection names, or the project when nothing is selected:
- the main facts first;
- a **Details** section, closed by default, with the full provenance. This is the progressive disclosure the
  roadmap asks for.

The roadmap's M4 defaults (2026-11-27) set what may be edited: names, the alignment's "vertical profile is
idealised" flag, and a source's attribution, licence and surface-model flag. Nothing geometric. T-157 gives the
backend methods. A provider's source keeps its attribution, licence and surface-model flag, and `read_only`
says which.

The idealised flag is today set only at import, or by the capture's `--profile-idealised`. After this task the
user can set it on an imported alignment.

## Preconditions

- **T-157:** `source.update`, `source.get`, `alignment.update`, and `SourceSummary.read_only`. Read
  `docs/tasks/task_157_document_edits.md`, Contract.
- **T-142:**
  - `Session.selection()` (`SelectionState`), `Session.sources()`, `Session.update_source()` and
    `Session.set_source_request_override()`;
  - `EventBus.selection_changed` and `EventBus.source_list_changed`;
  - `UiShell.request_remove_source(id)`.

  Read `docs/tasks/task_142_layers_panel.md`, Contract.
- `Session`:
  - `alignments()`;
  - `project_state()` (`name`, `path`, `dirty`);
  - `project_info()` (`crs`, `base_point`);
  - `crs()`, `runs()` and `project_warnings()`.
- `ProfilePanel.format_km(station)` and `ProfilePanel.is_idealised(entries, id)`. The Profile tab shows its
  idealised note from `Session.alignments()` on `alignments_changed`.
- `TerrainField` reads the source names and licences once per listing (`_read_source_names`), and a relist at
  an unchanged revision fetches no tile.
- `NumberField` is the client's exact numeric input (T-136 B). This task needs none.
- The focus guard (T-141): **every control this task adds sets `FOCUS_NONE`**, except `LineEdit`s, which are
  text fields and may take focus. `UiShell.shortcuts_allowed()` is already false while a `LineEdit` has focus.
- **Read first:** `docs/tasks/task_142_layers_panel.md` and `docs/adr/0009-context-data-import.md`, the
  addendum of 2026-12-03.

## Deliverables

| Path | Action |
|---|---|
| `client/ui/inspector_panel/inspector_panel.gd` (+ `.uid`) | new: `InspectorPanel` |
| `client/core/session.gd` | `update_alignment()`, `fetch_source_detail()`; the source seam also answers `alignment.update` and `source.get` |
| `client/scene/terrain/terrain_field.gd` | relist on `EventBus.source_list_changed`, so a new name or attribution reaches the Data sources popover |
| `client/ui/shell/ui_shell.gd` | mount the panel and wire `remove_requested` |
| `client/ui/theme/engineering_theme.tres`, `client/ui/theme/sandbox_theme.tres` | `InspectorPanel/colors/*`, `InspectorPanel/constants/*` |
| `client/tools/capture/scenario.gd`, `client/tools/capture/capture_driver.gd` | the shot keys `select_alignment` and `inspector_details` |
| `client/tools/capture/scenarios/inspector.json` | new |
| `client/tests/unit/test_inspector_panel.gd` (+ `.uid`) | new |
| `client/tests/unit/test_capture_scenario.gd` | the new keys |
| `client/tests/integration/test_inspector_live.gd` (+ `.uid`) | new: against the real backend |
| `client/README.md` | the Inspector, beside the Layers panel |

## Contract

### `Session` additions

```gdscript
## Coroutine. `alignment.update` with `fields` (`name`, `profile_idealised`). On success, replaces that entry of
## `alignments()` with the returned summary and emits `EventBus.alignments_changed`. Returns the summary, or
## null on an error, which goes to `backend_error`.
func update_alignment(alignment_id: String, fields: Dictionary) -> Variant

## Coroutine. `source.get`: the `SourceDatasetDTO` as a Dictionary, or an empty Dictionary on an error, which
## goes to `backend_error`. Cached per id. A `source_list_changed` drops the cache, and `project_changed` clears
## it.
func fetch_source_detail(source_id: String) -> Dictionary
```

The T-142 seam (`set_source_request_override`) is asked first for these two methods as well.

### `InspectorPanel` (`client/ui/inspector_panel/inspector_panel.gd`)

```gdscript
class_name InspectorPanel
extends VBoxContainer

signal remove_requested(source_id: String)

const SUBJECT_PROJECT := &"project"
const SUBJECT_ALIGNMENT := &"alignment"
const SUBJECT_SOURCE := &"source"

func subject() -> StringName                         # what the panel shows now
func subject_id() -> String                          # "" for the project
func heading() -> Label
func field(key: StringName) -> Control               # the value control of a row, or null
func error_label(key: StringName) -> Label           # the inline error under an editable row
func details_toggle() -> Button
func details_open() -> bool
func set_details_open(open: bool) -> void
func remove_button() -> Button                       # null unless a source is shown
func is_pending(key: StringName) -> bool             # an edit of that row is in flight
```

**Layout.** Each row is a caption over its value, because the dock is 260 to 300 px wide:
- the caption is a small `Label` in `InspectorPanel/colors/caption`;
- the value is a `Label` with word wrap, a `LineEdit` (editable text), or a `CheckBox`.

`InspectorPanel/constants/row_gap` separates rows. The panel scrolls in the dock's `ScrollContainer`.

**Row keys,** for `field()` and `error_label()`. Values that are missing read "—".

| Subject | Key | Shows | Editable |
|---|---|---|---|
| project | `name` | the project's name | no |
| project | `file` | the file name, with the full path as its tooltip; "Not saved yet" with no path | no |
| project | `crs` | `Session.crs()`, or "Not set" | no |
| project | `base_point` | "E <easting> · N <northing> · H <height>", each to 3 decimals, from `project_info().base_point`; "Not set" without one | no |
| project | `contents` | "1 alignment · 2 runs · 3 sources", singular and plural right | no |
| project | `warnings` | the open's warnings, one per line, or no row when there are none | no |
| alignment | `name` | the name | `LineEdit` |
| alignment | `mode` | "Heavy rail", "Tram", "Trolleybus" or "Service road", for `heavy_rail`, `light_rail_tram`, `trolleybus` and `road_service`; an unknown value as it is | no |
| alignment | `stations` | "km 0.000 – km 18.185" (`ProfilePanel.format_km`) | no |
| alignment | `length` | "18184.97 m" | no |
| alignment | `profile_idealised` | `CheckBox` "Vertical profile is idealised", with the hint "The heights are a design approximation, not measured. The Profile tab says so." | `CheckBox` |
| alignment | `warnings` | the alignment's warnings, or no row | no |
| source | `name` | the name | `LineEdit` |
| source | `kind` | "Terrain · <format_id>" or "Imagery · <format_id>" | no |
| source | `state` | "Hidden in the view" when `shown` is false, "Its files are not in this project file" when `available` is false, both when both, or no row | no |
| source | `attribution` | the attribution | `LineEdit`, unless in `read_only` |
| source | `licence` | the licence; placeholder "e.g. CC BY 4.0" | `LineEdit`, unless in `read_only` |
| source | `surface_model` | terrain only: `CheckBox` "Surface model", with the hint "Treetops and rooftops, not bare ground. Earthworks ignore it." | `CheckBox`, unless in `read_only` |
| source | `imported` | "2026-12-03 10:15 UTC", from `imported_at` | no |
| source | `read_only_note` | "Set by the data provider: attribution, licence, surface model.", naming the `read_only` fields, or no row | no |

When a field is in `read_only`, its row shows a `Label`, not a `LineEdit` or an enabled `CheckBox`.

**Details**: a `Button` ("Details ▸" when closed, "Details ▾" when open), then the rows below. It starts closed.
The panel remembers its state for the session, per subject kind.
- **Project:** `project_id`, and the base point's full precision.
- **Alignment:**
  - `alignment_id` in a read-only `LineEdit`, so it can be copied;
  - `station_start` and `station_end` in metres, to 3 decimals.
- **Source.** On opening, the panel calls `fetch_source_detail(id)` and shows "Loading…" until the reply comes.
  - **Origin:**
    - for files, one line per file name;
    - for a provider, "Provider: <provider_id>", then the query's keys, one `key: value` per line, values as
      compact JSON.
  - **Coordinates:**
    - `declared_crs`, `effective_crs`;
    - `transformation`, with "± <accuracy> m" when `transformation_accuracy_m` is set.
  - **Settings:** `coordinate_order`, `linear_unit_m`, the clip ("Corridor, <buffer> m" or "Box"),
    `point_classes`, `display_resolution_m` and `nodata`. A setting that is `null` reads "—".
  - **Resolution:** "<r> m" for terrain, with 2 decimals.
  - **Objects:** their count.
  - **Tool version** and the **source id** (read-only `LineEdit`).
  - **Warnings:** one per line.
  - An error reply shows "Details could not be loaded." and the shell's status bar shows the backend's
    message.

**Remove**: a source subject ends with a `Button` "Remove from project…" in `InspectorPanel/colors/danger`. It
emits `remove_requested(id)`, and the shell calls `request_remove_source`.

**Editing a `LineEdit`.**
- **Commit** on `text_submitted` (Enter) and on `focus_exited`.
  - The text is stripped first.
  - If it equals the stored value, nothing is sent.
- **Check before sending,** with T-157's rules: a name of 1 to 120 characters, an attribution of 0 to 500 and a
  licence of 0 to 120, none with a control character.
  - **An invalid Enter** keeps the text and the focus, and shows the reason in `error_label(key)`. For a name:
    "A name needs 1 to 120 characters, with no line breaks or control characters."
  - **An invalid focus loss** restores the stored value and keeps the reason shown until the next edit or
    subject change.
- **While the request is in flight,** the field is not editable and `is_pending(key)` is true.
  - On success the row shows the returned value.
  - On an error the stored value comes back, and the status bar shows the backend's message.
- **After Enter,** whether the text was sent or unchanged, the field releases the focus, so Space and the
  arrows go back to the transport.
- **Esc** (`ui_cancel`) restores the stored value, clears the error and releases the focus.

**A `CheckBox` toggle** sends at once:
- `profile_idealised` through `update_alignment`;
- `surface_model` through `update_source`.

It is disabled while pending. On an error it flips back.

**Refresh.**
- **What triggers it:** the panel rebuilds for `selection_changed`; for `source_list_changed` while a source is
  shown; for `alignments_changed` while an alignment is shown; and for `project_state_changed`,
  `project_changed` and `runs_changed` while the project is shown.
- **A focused field is not lost.** If one of the panel's `LineEdit`s has focus and the subject is the same, the
  rebuild waits until the focus leaves.
- **A subject that disappears** (a removed source, a replaced project) shows the project.

### `TerrainField`

`TerrainField` connects `EventBus.source_list_changed` to `relist()`. At an unchanged revision a relist sends
`terrain.tiles`, `source.list` and `imagery.tiles`, and no tile request, so a renamed source or a new attribution
shows in the Data sources popover.

### `UiShell`

- The Inspector dock holds the panel, and the placeholder label is hidden.
- `remove_requested` calls `request_remove_source`.
- Add `func inspector_panel() -> InspectorPanel`.

### Theme tokens

In both themes:

| Token | Meaning |
|---|---|
| `InspectorPanel/colors/caption` | the caption above each value |
| `InspectorPanel/colors/error` | the inline error |
| `InspectorPanel/colors/danger` | the remove button's text |
| `InspectorPanel/constants/row_gap` | the space between rows, in px |

### Capture

**`scenario.gd`** gains two shot keys. Each needs `"ui": "visible"`.
- **`select_alignment`:** an alignment index (0 is the first).
- **`inspector_details`:** `true` opens Details before the shot, and waits for a source's detail reply.

`select_alignment` and T-142's `select_source` exclude each other.

**`scenarios/inspector.json`:**
- the Kralupy `.coypu` and the three synthetic imports, at 1280 × 680;
- shots:
  - `inspector_project`;
  - `inspector_alignment` (`select_alignment: 0`);
  - `inspector_source` (`select_source: "Synthetic cutting"`);
  - `inspector_source_details` (the same, with `inspector_details: true`);
  - `inspector_source_sandbox` (sandbox preset).
- One shot at 1600 × 900 belongs in a second file, `inspector_1600.json`, as T-141 split its timeline
  scenarios.

## Invariants

- **The client computes nothing the backend owns.** The Inspector shows what `source.list`, `source.get` and
  `project.get` say, and its edits go through T-157's methods.
- **No keyboard focus outside text fields and dialogs.** Every `Button` and `CheckBox` sets `FOCUS_NONE`. The
  `LineEdit`s release focus after Enter and Esc. The T-141 guard test passes unchanged.
- **One autoload per concern; typed GDScript, tabs; no logic in `.tscn`.** Build the panel in code.
- **Notation:** stations read "km 13.000", with decimal points everywhere, in English, and no thousands
  separator.
- **Privacy:** synthetic names only. No paths that look local, no drive letters, even in made-up sample
  paths. Use `/projects/…` or paths built from `user://` (the user, 2026-12-02). The capture shows "Not saved
  yet" because the scenario opens a run, not a saved project.
- **LF line endings**, including the files the editor writes.
- **Scratch:** your files go in `scratchpad/w143/` under the architect's scratchpad directory, which the
  prompt names. Run no script you did not write, and stop no process you did not start.

## Acceptance criteria

1. **Subjects:**
   - with nothing selected the panel shows the project's rows, with the right values from a seeded `Session`;
   - selecting an alignment or a source shows its rows;
   - clearing returns to the project;
   - the heading reads "Project", "Alignment", "Terrain source" or "Imagery source".
2. **Read-only fields:**
   - a provider source (`read_only` with all three) shows attribution, licence and surface model as labels,
     with the note naming them;
   - an imagery file source has no surface-model row;
   - a terrain file source has all three editable.
3. **Name editing,** through the seam:
   - Enter sends `alignment.update {name}` once, with the stripped text;
   - an unchanged name sends nothing;
   - an empty, 121-character or newline-holding name sends nothing and shows the error;
   - Esc restores and releases the focus;
   - focus loss commits;
   - a held reply keeps the field non-editable and `is_pending` true until it is released;
   - an `err` reply restores the stored value.

   The same for a source's name, attribution and licence, through `source.update`.
4. **Check boxes:**
   - toggling `profile_idealised` sends `alignment.update` and, on success, the Profile tab's idealised note
     follows;
   - toggling `surface_model` sends `source.update`;
   - an `err` flips the box back.
5. **Details:**
   - closed by default;
   - opening a source's Details calls `fetch_source_detail` once, shows "Loading…", then the origin,
     coordinate, settings, resolution, object, version and id rows from a seeded `SourceDatasetDTO` for both
     a file origin and a provider origin;
   - reopening within the session uses the cache;
   - an error shows the fallback sentence;
   - the open state survives a subject change of the same kind.
6. **Remove:** the button emits `remove_requested` with the id, the shell's dialog opens with the name, and
   confirming removes the source and returns the panel to the project.
7. **Refresh:**
   - a `source_list_changed` that renames the shown source updates the heading's row;
   - a rebuild while the name field has focus waits until the focus leaves;
   - a removed source returns the panel to the project.
8. **Focus:**
   - the T-141 guard passes with the panel mounted, showing a source with Details open;
   - after Enter in the name field, Space toggles playback.
9. **Against the real backend** (`test_inspector_live.gd`), with one synthetic terrain file:
   - renaming it in the Inspector changes `source.list` and the Data sources entry, and no `terrain.tile`
     request follows;
   - setting the licence and the attribution reaches `source.get`;
   - toggling `profile_idealised` on the Kralupy alignment reaches `project.get`;
   - each marks the project unsaved.
10. **Capture:**
    - `inspector.json` and `inspector_1600.json` run with no scenario errors and write their shots;
    - the parser tests cover the new keys and their errors.
11. **No regressions:**
    - every gdUnit test passes, with the executed count equal to the declared count, and no orphans;
    - the editor import is clean;
    - the T-142 layers shots and the T-141 timeline shots look as before.

## Out of scope

- **Editing geometry, CRS, clips or import settings,** and re-importing (T-156).
- **Runs, trainsets, vehicles and stops as subjects.** Add them when the selection gains those kinds.
- **Undo** (Phase 2).
- **A keyboard model for panels** (F63).
- **Picking in the 3D view.**

## Verification

```powershell
tools\godot\Godot_v4.7.2-stable_win64_console.exe --headless --editor --path client --quit
tools\godot\Godot_v4.7.2-stable_win64_console.exe --headless --path client -s addons/gdUnit4/bin/GdUnitCmdTool.gd -a tests --ignoreHeadlessMode
tools\capture.ps1 -Scenario inspector
tools\capture.ps1 -Scenario inspector_1600
```

Compare the executed test count with the declared `func test_` count.

## Report back

- Any contract deviation first, with its reason.
- The files changed, with every edit outside the Deliverables marked.
- Each acceptance criterion with its test name.
- The executed and declared test counts, before and after.
- The shots' paths, and one sentence each on what they show.
- A mutation list. For each item below, the removal and the test that fails:
  - the unchanged-value check;
  - the client-side name rule;
  - the pending guard;
  - the focus-deferred rebuild;
  - the `read_only` handling;
  - the detail cache drop on `source_list_changed`.

  Restore each one, and show that the tree is back.

## Amendments before launch (the architect, 2026-12-03, from T-142)

1. **A subject change commits a pending edit.** The Layers tree takes no focus, so a click on another row leaves
   the Inspector's `LineEdit` focused while the selection, and with it the subject, changes. Before the panel
   rebuilds for a new subject, a field with changed text is committed exactly as a focus loss would commit it:
   sent if valid, restored with the inline error if not. The text is never silently dropped. A test types a
   new name, changes the selection through `Session.selection()` without touching the field, and asserts that
   the old subject received the `update` and the new subject is shown.
2. **Rebuilds are deferred and coalesced,** as T-142's are (`_queue_rebuild`). A rebuild never runs inside a
   signal that the control being rebuilt is emitting.
3. **Tests drive real input:**
   - clicks through `Input.warp_mouse` plus `Input.parse_input_event` (two frames between the warp and the
     events);
   - typing and keys through `Input.parse_input_event` with `InputEventKey`;
   - no hand-emitted `pressed`, `toggled`, `text_submitted` or `focus_exited`, except where a test proves the
     handler's logic and a real-input test covers the same path.

   `report/godot/push_error=true` fails a run on an engine error.
4. **The hygiene tests now enforce two rules** (F64): no literal hidden characters and no drive-letter
   literals. Write such characters only as escapes, and build a path from `/projects/…` or `user://`.
5. **Mouse:** a test run never moves the user's real pointer. Real input belongs in headless runs only. The
   capture script drives no OS input.

## Review decisions (the architect, 2026-12-03)

Round 1 passed review with findings. All 50 panel tests pass, and the screenshots match the Contract except
the Origin row.

**The worker's deviations, accepted:**
- the source-detail cache and its generation counter;
- the panel's extra methods;
- `_input` taking Esc only for the panel's own editors;
- the wider set of rebuild triggers;
- the status bar for a commit forced by a subject change;
- the `text == baseline` rule;
- the read-only note;
- `free()` after `remove_child`. It is safe, because `_rebuild` runs only from `_ready` and the deferred
  runner;
- the detail error in the status bar;
- the hand-emitted `confirmed`.

**Not accepted:** full paths in the Origin row (decision 1).

The amendment-1 gap is explained. Godot emits `focus_exited` when the rebuild removes the focused `LineEdit`,
so the edit was committed anyway, one frame later. The explicit commit stays, because it is deterministic.

The fix round makes these changes.

1. **The Origin row shows file names.** Each line is `String(path).get_file()`, and the full path is the
   label's tooltip. A user's screenshot then carries no local folder names, and the long path no longer
   wraps. The test feeds `/projects/in/synthetic_cutting.xml` and asserts that only the name is shown.
2. **No focus trap.**
   - A left press anywhere outside the focused panel `LineEdit` releases its focus, which commits through
     `focus_exited`. The press itself is not consumed.
   - Esc releases a read-only Id row's focus too.
   - Real-input tests: click the name field, click the 3D view area, then Space toggles the playback and
     `shortcuts_allowed()` is true. Click an Id row, press Esc, and `shortcuts_allowed()` is true.
3. **Tests for the additions that survived mutation:**
   - in the focus-deferred rebuild test, assert that no `source.update` was sent;
   - after a refused Enter, typing one character hides the error;
   - a held `source.get`, then `source_list_changed`, then the release: a second fetch reaches the backend,
     so the stale reply was not cached.
4. **Check-box pending state.** Hold the reply, click, and assert `is_pending` and `disabled`. A second click
   sends nothing. Release the reply, and the box is enabled again.
5. **The live test goes through the Inspector.** It mounts an `InspectorPanel` and renames a source through a
   real field, by typing and Enter. Each live edit asserts that the project became unsaved.
6. **The theme change.** A test switches the host theme and asserts that the caption colour follows, as T-142
   re-review decision 2 did for the Layers panel.
7. **Amendment 1's test** asserts `_count("alignment.update") == 1` before its first await after
   `Session.selection().select(...)`, so it proves the explicit commit.
8. **Small fixes:**
   - `_plain()` uses `String.num(value)`, not `%f`;
   - "Transformation" omits "± … m" when the transformation is "none" or the accuracy is 0;
   - the Attribution field gets the placeholder "Who to credit when the data is shown";
   - a commit forced by a subject change prefixes its status sentence with the old subject's name;
   - the client refuses a name with no visible character, as the backend does, so that error shows inline;
   - an Enter that sends nothing still shows the stripped text;
   - the test file's header comment names the one hand-emitted signal.

**Left as they are:**
- An unrelated `backend_error` during a pending edit can become that edit's status message.
- A surface-model toggle shows no "Updating terrain…": the Layers panel's wait covers `shown` only. Revisit
  with F63's panel model.
- The 1280 × 680 Details shot shows only the first rows. The 1600 × 900 shot covers the rest.

## Fix round verified (the architect, 2026-12-03)

The fix round made decisions 1 to 8, each with a test, and the round's mutation checks failed those tests.

**The architect's own checks:**
- the editor import is clean;
- 842 of 842 gdUnit tests ran, with 0 failures and 0 orphans;
- the hygiene tests pass;
- no file has a CR;
- no mutation is left in the tree;
- the Details shot at 1600 × 900 shows the Origin row as a file name, with no accuracy for "none".

The click-away handler acts only while a `LineEdit` inside the panel has focus, and it never consumes the
press. No second re-review was run, because every review finding has a test that fails under its mutation.

**The worker's deviations, accepted:**
- a separate message for a name with no visible character;
- `_plain` strips a trailing ".0";
- the stripped text is shown on a focus loss that sends nothing, as well as on Enter;
- the status prefix also on a refused commit for a subject that is not on screen;
- the live test types its own licence and attribution.
