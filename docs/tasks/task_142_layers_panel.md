# T-142 — Layers panel: groups, one row per source, hide, remove, and the selection

**Milestone:** P1.M4 · **Depends on:** T-115, T-135, T-140, T-141, T-157 · **Blocks:** T-143 (Inspector), T-155
(context layers)

## Context

T-140 left the shell's left dock as a placeholder. This task fills it with the Layers panel:
- three groups, **Track**, **Terrain** and **Imagery**, each with a visibility eye that hides the whole group
  in the 3D view (`LayerState`, client only);
- under Track, one row per alignment;
- under Terrain and Imagery, one row per imported source, in precedence order (ADR 0009 decision 6), each with
  its own eye. A source's eye calls `source.update {shown}` (T-157): the backend leaves a hidden source out of
  the fused terrain, the draping and the ground profile;
- a right-click menu and the Delete key to remove a source, after a confirmation.

It also adds the client's **selection**: one small state object that the Layers panel writes and the Inspector
(T-143) reads. A future 3D picker or an MCP tool writes the same object.

The roadmap's M4 defaults (2026-11-27) apply:
- terrain precedence stays automatic and is shown as the order in the panel, with no manual reorder;
- a source can be removed from the project after a confirmation.

Finding F62 is closed here: a keyboard shortcut opens the Data sources popover.

## Preconditions

- **T-157 has landed:**
  - `source.list` returns the sources in precedence order, each with `shown`, `resolution_m` and
    `read_only`;
  - `source.update` returns the new `SourceSummary`;
  - `source.remove` returns `{source_id, kind}`.

  Read `docs/tasks/task_157_document_edits.md`, sections Contract and Effects.
- `client/domain_mirror/layer_state.gd`: `LayerState` with `define`, `set_visible`, `is_visible`, `layers()`
  and `layer_changed`.
  - `scene/main.gd` defines `"track"` ("Track") and `"terrain"` ("Terrain").
  - `scene/terrain/terrain_field.gd` defines `"imagery"` ("Imagery").
  - `Session._on_layer_changed` re-emits as `EventBus.layers_changed`.
- `client/core/session.gd`:
  - `alignments()` (each with `alignment_id`, `name`, `station_start`, `station_end`, `length`);
  - `fetch_source_list()`, which the terrain field uses and which stays as it is;
  - the test seams `set_terrain_request_override` and `set_ground_profile_request_override`.
- `EventBus.sources_changed(kind)`: the import dialog emits it. `TerrainField` relists on it, and `Session`
  clears the ground profiles for `"terrain"`.
- `client/ui/shell/ui_shell.gd`:
  - `PANEL_LAYERS` and `panel(id)`;
  - `DockPanel.body()` and `placeholder_label()`;
  - `shortcuts_allowed()` and `_unhandled_key_input`;
  - `show_message(text)`;
  - `attribution_button()` and the Data sources popover (`_data_popover`).
- `client/ui/profile_panel/profile_panel.gd`: `ProfilePanel.format_km(station)`.
- `client/assets/icons/`: original 24 px line icons with a 2 px stroke, listed in `LICENSE`.
- The focus guard in `client/tests/unit/test_timeline_bar.gd`, from T-141 re-review decision 1: no control in
  the shell takes keyboard focus except text fields and what dialogs and popovers hold. **Every control this
  task adds sets `focus_mode = FOCUS_NONE`.** `_FOCUS_EXCEPTIONS` stays empty.
- **Read first:**
  - `docs/tasks/task_141_timeline_bar.md`, Contract and the decisions;
  - `docs/tasks/task_140_ui_shell.md`, Contract;
  - `docs/adr/0009-context-data-import.md`, the addendum of 2026-12-03.

## Deliverables

| Path | Action |
|---|---|
| `client/domain_mirror/selection_state.gd` (+ `.uid`) | new: `SelectionState` |
| `client/core/session.gd` | `sources()`, `fetch_sources()`, `update_source()`, `remove_source()`, `selection()`, `set_source_request_override()` |
| `client/core/event_bus.gd` | `source_list_changed`, `selection_changed`, `terrain_listed` |
| `client/scene/terrain/terrain_field.gd` | emits `terrain_listed` after each completed listing |
| `client/scene/main.gd` | passes the terrain field to `UiShell.bind_terrain_field` |
| `client/ui/layers_panel/layers_panel.gd` (+ `.uid`) | new: `LayersPanel` |
| `client/ui/dialogs/remove_source_dialog.gd` (+ `.uid`) | new: `RemoveSourceDialog` |
| `client/ui/shell/ui_shell.gd` | mount the panel, the dialog, Delete, Ctrl+Shift+D, `shortcuts_allowed()` |
| `client/ui/theme/engineering_theme.tres`, `client/ui/theme/sandbox_theme.tres` | `LayersPanel/colors/*` |
| `client/assets/icons/eye_open.svg`, `eye_closed.svg` (+ `.svg.import`), `client/assets/icons/LICENSE` | two original icons, listed |
| `client/tools/capture/scenario.gd`, `client/tools/capture/capture_driver.gd` | the shot keys `select_source`, `hidden_sources`, and the dialog `remove_source` |
| `client/tools/capture/scenarios/layers.json` | new |
| `client/tests/unit/test_selection_state.gd`, `test_layers_panel.gd` (+ `.uid`) | new |
| `client/tests/unit/test_capture_scenario.gd`, `test_ui_preset.gd` | additions for the new keys and the shortcut |
| `client/tests/integration/test_layers_live.gd` (+ `.uid`) | new: against the real backend |
| `client/README.md` | the Layers panel and the selection, in the section that lists the shell's parts |
| `client/tests/unit/test_cli_args.gd`, `test_envelope_export.gd`, `test_process_supervisor.gd` | F64: no drive-letter literal; use `/projects/…`, or build a drive path at runtime where the test is about one |
| `backend/tests/test_repo_hygiene.py` | F64: a test that fails on a bidi control, a line or paragraph separator, a zero-width character or a byte-order mark in any tracked text file (`git ls-files`, UTF-8 text only, `client/addons/` excluded), naming file, line and code point |

## Contract

### `SelectionState` (`client/domain_mirror/selection_state.gd`)

```gdscript
class_name SelectionState
extends RefCounted
## The one selected object of the client, or none. Pure state: no scene tree, no backend.

signal changed()

const KIND_NONE := &""
const KIND_ALIGNMENT := &"alignment"
const KIND_SOURCE := &"source"

func select(kind: StringName, id: String) -> void   # emits `changed` only when (kind, id) differs; an empty id clears
func clear() -> void                                # emits `changed` only when something was selected
func kind() -> StringName
func id() -> String
func is_selected(kind: StringName, id: String) -> bool
```

Later kinds (a run, a vehicle, a station) are added as constants. Nothing else changes.

### `Session` additions

```gdscript
## The project's sources as `source.list` last gave them, in its order: each `SourceSummary` as a Dictionary.
func sources() -> Array[Dictionary]

## Coroutine. `source.list`: replaces `sources()` and emits `EventBus.source_list_changed`. Returns false on an
## error, which it reports through `EventBus.backend_error`. Always resolves.
func fetch_sources() -> bool

## Coroutine. `source.update` with `fields` (any of name, attribution, licence, surface_model, shown).
## On success:
##   - replaces that source in `sources()` with the returned summary, and emits `source_list_changed`;
##   - when `fields` holds `shown` or `surface_model`, also emits `EventBus.sources_changed(kind)`, so the
##     terrain field relists and the ground profiles clear.
## Returns the summary, or null on an error, which goes to `backend_error`.
func update_source(source_id: String, fields: Dictionary) -> Variant

## Coroutine. `source.remove`. On success:
##   - drops the source from `sources()`;
##   - clears the selection if it named the source;
##   - emits `source_list_changed`, then `sources_changed(kind)`.
## Returns true, or false on an error, which goes to `backend_error`.
func remove_source(source_id: String) -> bool

func selection() -> SelectionState

## Test seam: `(method: String, params: Dictionary) -> IpcEnvelope or null`, asked first for `source.list`,
## `source.update` and `source.remove` from the functions above. `null` lets the call go to the backend. The
## override may be a coroutine, as the terrain seam's may. Nothing in the application sets it.
func set_source_request_override(override: Callable) -> void
```

- **When `sources()` refreshes:** `fetch_sources()` runs on `EventBus.project_changed`, on
  `EventBus.sources_changed`, and when the backend becomes `READY`. It does not run on its own emissions in
  a loop. A second fetch started while one is in flight supersedes it: the older reply is dropped, as the
  ground-profile cache drops a stale fetch.
- **The selection** is cleared on `project_changed`.
  - After a fetch, a selected source that is no longer listed is cleared.
  - On `alignments_changed`, a selected alignment that is gone is cleared.
- `Session` forwards `SelectionState.changed` to `EventBus.selection_changed`.

### `EventBus` additions

```gdscript
signal source_list_changed()     # Session.sources() replaced or one entry changed (T-142)
signal selection_changed()       # Session.selection() changed (T-142)
signal terrain_listed(terrain_revision: int, imagery_revision: int)  # TerrainField finished a listing (T-142)
```

### `LayersPanel` (`client/ui/layers_panel/layers_panel.gd`)

```gdscript
class_name LayersPanel
extends VBoxContainer

signal remove_requested(source_id: String)   # the context menu's "Remove from project…"; the shell confirms

const EYE_BUTTON_ID := 0
const ROW_LAYER := &"layer"                  # a group row; its id is the LayerState id
const ROW_ALIGNMENT := &"alignment"
const ROW_SOURCE := &"source"

func tree() -> Tree
func hint_label() -> Label
func row(row_kind: StringName, id: String) -> TreeItem      # null when there is no such row
func press_eye(item: TreeItem) -> void                       # what a click on the row's eye does
func select_row(item: TreeItem) -> void                      # what a left click on the row does
func open_context_menu(item: TreeItem, at: Vector2) -> void  # what a right click on a source row does
func context_menu() -> PopupMenu
func is_pending(source_id: String) -> bool                   # a shown change of this source is not settled yet
func bind_terrain_field(field: TerrainField) -> void         # null unbinds
```

**The tree.**
- `hide_root`, one column, `select_mode = SELECT_ROW`, `allow_rmb_select = true` and
  `focus_mode = FOCUS_NONE`.
- Each row's metadata (column 0) is `{"kind": StringName, "id": String}`.
- Each eye is a `TreeItem.add_button(0, icon, EYE_BUTTON_ID, disabled, tooltip)`. The icon is `eye_open` or
  `eye_closed`, and the tooltip is "Hide" or "Show".

**The rows,** top to bottom. The groups come from `Session.layers().layers()` in their defined order, and a
group whose layer is not defined has no row.
1. **Group `"track"`.**
   - Its eye toggles `LayerState` `"track"`.
   - Its children are one row per alignment, in `Session.alignments()` order. The text is the name, or
     "Unnamed alignment" when the name is empty.
   - The tooltip reads "km 0.000 – km 18.185 · 18184.97 m": `ProfilePanel.format_km` for the two ends, then
     the length to 2 decimals.
   - Every alignment row after the first is drawn in `LayersPanel/colors/dimmed`. Its tooltip adds "Not drawn:
     the view draws the project's first alignment."
   - An alignment row has no eye.
2. **Group `"terrain"`.**
   - Its eye toggles `LayerState` `"terrain"`.
   - Its tooltip reads "Where terrain sources overlap, the upper one is used: the finest first, your own files
     before online services, then the newest."
   - Its children are the sources of kind `"terrain"` in `Session.sources()` order.
3. **Group `"imagery"`.** As Terrain, for kind `"imagery"`. Its tooltip reads "Where imagery sources overlap,
   the upper one is used: the finest first, then the newest."

**A source row.**
- **Its text** is the name. When `surface_model` is true, " · surface model" is appended.
- **Its eye** shows `shown`. A click calls `Session.update_source(id, {"shown": not shown})`:
  - while the call is in flight, `is_pending(id)` is true and that eye is disabled;
  - on success, the row follows the returned summary. The change then rebuilds the terrain in the backend
    (T-157 review), which can take seconds on real data, and a superseded build is not cancelled. So
    every source eye of that kind stays disabled, `is_pending(id)` stays true, and the status bar reads
    "Updating terrain…" (or "Updating imagery…") until `EventBus.terrain_listed` reports a terrain
    revision (for an imagery source: an imagery revision) other than the one the field had before the click,
    or 120 s pass. Then the eyes are enabled again and the status text is cleared if it is still this one;
  - on failure, the row keeps its old state and the shell's status bar shows a sentence.
- **A hidden source's text** is drawn in `LayersPanel/colors/dimmed`.
- **An unavailable source** (`available` false) gets `LayersPanel/colors/warning` and a tooltip: "Its files are
  not in this project file. Import it again to use it."
- **Under a hidden group,** every child row is drawn dimmed, whatever its own eye says, and its eye keeps its
  own state.

**Selection.**
- **A left click** on an alignment or source row selects it in `Session.selection()`. A left click on a group
  row clears the selection.
- **The tree follows the selection** when it changes elsewhere: it selects the matching row, or deselects all,
  without emitting a second change.

**Context menu.**
- A right click on a source row opens a `PopupMenu` with one item, "Remove from project…". Choosing it emits
  `remove_requested(id)`.
- A right click on any other row opens nothing.

**Empty state.** When there is no alignment and no source, `hint_label()` shows "Nothing to show yet. Open a
COYPU run, or import terrain and imagery from the Import group." The tree stays, with its group rows. Otherwise
the hint is hidden.

**Rebuild.** The panel rebuilds the tree on `layers_changed`, `alignments_changed`, `source_list_changed` and
`selection_changed`. A rebuild keeps the scroll position. It sends no request of its own, apart from the eye's
`update_source`.

### `TerrainField`

After each completed listing, terrain or imagery, `TerrainField` emits
`EventBus.terrain_listed(revision(), imagery_revision())`. Add `imagery_revision()` if the field has no
public reader for it. A listing that fails or is superseded emits nothing. The panel reads the revisions
it starts from with the same two readers. `scene/main.gd` passes the field to
`UiShell.bind_terrain_field(field)`, as it passes the playback to `bind_playback`, and the shell passes it to
`LayersPanel.bind_terrain_field(field)`. Unbound, the panel waits only for the 120 s.

### `RemoveSourceDialog` (`client/ui/dialogs/remove_source_dialog.gd`)

```gdscript
class_name RemoveSourceDialog
extends ConfirmationDialog

signal removal_confirmed(source_id: String)

func ask(source_id: String, source_name: String) -> void   # sets the text and pops up centred
func source_id() -> String
```

- **Title:** "Remove source". **OK button:** "Remove". **Cancel button:** "Cancel".
- **Text:** "Remove “<name>” from the project?\n\nIts data leaves the project. To get it back, import it again,
  or reopen the project file without saving."

### `UiShell` additions

```gdscript
func layers_panel() -> LayersPanel
func remove_source_dialog() -> RemoveSourceDialog
func request_remove_source(source_id: String) -> void   # asks for a listed source; an unknown id does nothing
func bind_terrain_field(field: TerrainField) -> void    # passed on to the Layers panel
const DATA_SOURCES_SHORTCUT_TEXT := "Ctrl+Shift+D"
```

- **The Layers dock** holds the panel. The placeholder label is hidden.
- **Removal.** `remove_requested` goes to `request_remove_source`, and `removal_confirmed` to
  `Session.remove_source`.
  - On success, the status bar reads "Removed “<name>” from the project."
  - On failure, it gives the backend's message, as other failures do.
- **Delete** (no modifier), while a source is selected and `shortcuts_allowed()` holds, calls
  `request_remove_source`.
- **Ctrl+Shift+D,** while the Sources button is visible and `shortcuts_allowed()` holds, opens the Data sources
  popover as a click on the button does. The button's tooltip ends with " (Ctrl+Shift+D)". This closes F62.
- **`shortcuts_allowed()`** returns false while the remove dialog or the context menu is visible.

### Theme tokens

In both themes:

| Token | Meaning |
|---|---|
| `LayersPanel/colors/dimmed` | the text of a hidden source, of an undrawn alignment, and of rows under a hidden group |
| `LayersPanel/colors/warning` | the text of an unavailable source |

Pick the values from each theme's existing text and warning colours. Both must read clearly on their panel
background.

### Capture

**`scenario.gd`** gains three shot keys. Each needs `"ui": "visible"`.
- **`select_source`:** a source name. The driver selects it through `Session.selection()` before the shot.
- **`hidden_sources`:** an array of source names. The driver hides each one through `Session.update_source`
  before the shot, and waits until the terrain field has a new terrain revision and no tile request is
  pending. After the shot it shows them again.
- **`dialog: "remove_source"`:** opens the remove dialog for the selected source. It needs `select_source`.

Unknown names are scenario errors that name the source, as other bad values are.

**`scenarios/layers.json`:**
- the Kralupy `.coypu` and the three synthetic imports of `terrain_synthetic.json`, at 1280 × 680;
- five shots:
  - `layers_engineering`;
  - `layers_sandbox`;
  - `layers_source_selected` (`"select_source": "Synthetic cutting"`);
  - `layers_cutting_hidden` (`"hidden_sources": ["Synthetic cutting"]`, with a camera that shows where the
    cutting was);
  - `layers_remove_dialog` (`"select_source": "Synthetic orthophoto"`, `"dialog": "remove_source"`).

## Invariants

- **The client computes no geometry.** Hiding a source is the backend's `shown`. The group eyes hide nodes.
  Nothing in the client masks tiles by `source_index`.
- **One autoload per concern.** No new autoload: the selection lives in `Session`, its signal on `EventBus`.
- **No keyboard focus outside text fields and dialogs:** every new control sets `FOCUS_NONE`. The T-141 guard
  test must pass unchanged.
- **Typed GDScript, tabs, no logic in `.tscn`.** Build the panel in code, as `TimelineBar` is built.
- **Notation:** stations read "km 13.000", with decimal points, in English.
- **Privacy:** synthetic names only. No paths that look local, no drive letters, even in made-up sample
  paths. Use `/projects/…` or paths built from `user://` (the user, 2026-12-02).
- **LF line endings.** The `.uid` and `.import` files the editor writes are LF too. Check every new file for
  CR before you report.
- **Scratch:** your files go in `scratchpad/w142/` under the architect's scratchpad directory, which the
  prompt names. Run no script you did not write, and stop no process you did not start.

## Acceptance criteria

1. **`SelectionState`:**
   - `select`, `clear`, `is_selected`;
   - `changed` fires once per real change, never for a repeat;
   - `select(kind, "")` clears.
2. **`Session` with the source seam:**
   - `fetch_sources` fills `sources()` in reply order and emits `source_list_changed` once;
   - `update_source` with `shown` patches the entry and emits `source_list_changed`, then
     `sources_changed("terrain")`;
   - with only a name, it emits no `sources_changed`;
   - an `err` reply returns null, changes nothing and emits `backend_error`;
   - `remove_source` drops the entry, clears a selection that named it, and emits both signals;
   - a stale `fetch_sources` reply that arrives after a newer one is dropped;
   - `project_changed` clears the selection.
3. **The panel's rows,** with `LayerState` defined as the app defines it, two alignments and five sources (two
   terrain, one of them a surface model and one unavailable, two imagery, one hidden, and one of kind
   `"other"`):
   - the group order and the child order follow the inputs;
   - the texts, the " · surface model" suffix, the tooltips, and the dimmed and warning colours are right;
   - the `"other"` source has no row;
   - the second alignment is dimmed, with its tooltip.
4. **The eyes:**
   - a group eye flips `LayerState` and dims the group's children;
   - a source eye calls `update_source` with the flipped `shown` and is disabled while pending. Use a seam
     that holds the reply until the test releases it;
   - on success the row follows the summary, and the eyes of that kind stay disabled, with "Updating
     terrain…" in the status bar, until a `terrain_listed` with a new revision is emitted. A
     `terrain_listed` with the old revision does not enable them;
   - on an `err`, the row is unchanged, the eye is enabled again, and the status bar shows a sentence.
5. **Selection:**
   - a left click on a source row selects it and on a group row clears;
   - a selection set elsewhere selects the row;
   - after a rebuild the row stays selected, and the scroll position is kept.
6. **Removal:**
   - the context menu has exactly "Remove from project…" for a source row and opens nothing for other rows;
   - choosing it opens the dialog with the source's name;
   - confirming calls `remove_source`, and the status text matches;
   - cancelling sends nothing;
   - Delete with a source selected opens the dialog;
   - Delete with nothing or an alignment selected does nothing;
   - Delete inside a `LineEdit` does nothing.
7. **Ctrl+Shift+D** opens the popover when the Sources button is visible. It does nothing when no source is in
   view or a dialog is open. The tooltip ends with the shortcut text.
8. **Focus:**
   - the T-141 guard passes with the panel mounted and populated;
   - after a click on a row or an eye, Space still toggles playback and Right still steps.
9. **The empty state:** the hint shows with no alignment and no source, and hides when either appears.
10. **Against the real backend** (`test_layers_live.gd`), with two synthetic terrain files and one synthetic
    image, as `test_terrain_field.gd` imports them:
    - `fetch_sources` lists them in precedence order;
    - hiding the finer terrain source gives a new terrain revision whose `source_ids` lack it, and showing it
      again restores them;
    - removing the image leaves two sources, and the imagery revision changes.
11. **Capture:**
    - `layers.json` runs with no scenario errors and writes the six shots (review decision 3);
    - in `layers_cutting_hidden` the coarse surface shows where the cutting was;
    - the parser tests cover each new key and its errors.
12. **No regressions:**
    - all gdUnit tests pass, with the executed count equal to the declared count, and no orphans;
    - the editor import is clean;
    - the T-141 timeline shots and the T-135 data-sources shots look as before.
13. **F64:**
    - no tracked file under `client/` or `backend/` holds a drive-letter literal;
    - the new hygiene test passes on the tree;
    - it fails on a planted U+202E in a scratch copy of a tracked file. Show the failure in the report, then
      remove the plant.

## Out of scope

- **The Inspector** (T-143). It reads the selection this task adds.
- **Renaming** in the Layers panel. T-143 edits names.
- **Opacity sliders:** T-144's terrain opacity (F55). `LayerState.opacity` stays unused.
- **Picking in the 3D view, runs and vehicles in the panel, manual precedence and drag and drop.**
- **A keyboard model for panels** (F63): moving focus into the panel and back, and arrows inside the tree.
  The panel is mouse-only, like the timeline's controls.
- **The reason a source is unavailable** (F60, T-156).

## Verification

```powershell
tools\godot\Godot_v4.7.2-stable_win64_console.exe --headless --editor --path client --quit
tools\godot\Godot_v4.7.2-stable_win64_console.exe --headless --path client -s addons/gdUnit4/bin/GdUnitCmdTool.gd -a tests --ignoreHeadlessMode
tools\capture.ps1 -Scenario layers
```

Compare the executed test count with the number of `func test_` in the suites: gdUnit stops a file at its
first failure without saying so. Check the backend suite still passes if you touched nothing there (you
should not).

## Report back

- Any contract deviation first, with its reason.
- The files changed, with every edit outside the Deliverables marked.
- Each acceptance criterion with its test name.
- The executed and declared test counts, before and after.
- The six shots' paths, and one sentence each on what they show.
- A mutation list. For each item below, the removal and the test that fails:
  - the pending guard on the eye;
  - the stale-reply drop in `fetch_sources`;
  - the dimming under a hidden group;
  - `shortcuts_allowed()` in the Delete handler;
  - the `FOCUS_NONE` on the tree.

  Restore each one, and show that the tree is back.

## Round 1 (2026-12-03)

Two workers wrote round 1: the first the code, the second the test fixes. Both handed back before the checks
ran, and the architect ran them. The architect's own edits are the stale tooltip expectation in
`test_ui_preset.gd` and the capture scenario's camera moves. Orbit moves are relative to the previous shot, so
repeating one on every shot put the camera 20 km out.

**Deviations accepted:**
- `fetch_sources` treats `E_NO_PROJECT` and `E_NO_SESSION` as an empty list.
- `main.gd` and the capture driver fetch the sources once at start.
- The groups come in the fixed order Track, Terrain, Imagery. A group whose layer is undefined still has no
  row.
- The scroll position is restored through the Tree's internal `VScrollBar`.
- Tree styles and `LayersPanel/base_type` are added to both themes.
- The session seam tests live in `test_selection_state.gd`.

**Rejected:** tests that emit the Tree's signals by hand. See review decision 1.

## Review decisions (the architect, 2026-12-03)

The review failed round 1 on one blocker. The fix round makes these changes.

1. **Blocker: no rebuild inside the Tree's own signal.**
   - A real click emits `item_mouse_selected` while the Tree is in its mouse-selection state, where
     `clear()` and `create_item()` refuse to run. The selection change rebuilt the tree right there, and
     every real click logged errors and left the highlight stale.
   - **The fix:** every rebuild trigger goes through one coalesced, deferred rebuild: a `_queue_rebuild()` that
     sets a flag and calls `_rebuild` deferred, at most once a frame. That covers `layers_changed`,
     `alignments_changed`, `source_list_changed`, `selection_changed`, settling, and the theme change in
     decision 2. Tests await a frame where they read the tree after a change.
   - **Tests drive real input.**
     1. `Input.warp_mouse(at)`;
     2. two frames;
     3. motion, press and release through `Input.parse_input_event` (not `get_viewport().push_input`);
     4. no hand-emitted `item_mouse_selected` or `button_clicked`.

     A test clicks a source row, an alignment row and a group row this way. It asserts the selection, the
     highlight, and that no error was pushed: `report/godot/push_error` fails the test if one is.
2. **Theme changes.** `NOTIFICATION_THEME_CHANGED` queues a rebuild, so the eye tint and the dimmed and warning
   colours follow a preset switch. A test switches the host theme between the two presets and asserts
   `get_button_color` and a dimmed row's `get_custom_color` equal the new theme's values.
3. **Six shots.**
   - `layers.json` has six shots. `layers_cutting_shown` and `layers_cutting_hidden` are at `time_s: 873.0`.
     The first moves the camera with `orbit_zoom_notches: -9` and `orbit_drag_px: [0, -300]`, from the
     state after `layers_source_selected`, as `synthetic_f_from_above` does. The second does not move.
   - In the hidden shot the rails disappear under the coarse surface where the shown shot has them in the
     cutting.
   - `test_capture_scenario.gd` expects six shots.
   - The driver hides a source by pressing its row's eye through the Layers panel (`press_eye`), not through
     `Session`, so the capture runs the panel's path. It waits until `is_pending` is false.
4. **Tests for the mutations that survived:**
   - `shortcuts_allowed()` is false while the remove dialog is visible, and while the context menu is
     visible;
   - Delete and Ctrl+Shift+D do nothing then, tested through the shell's key path and not through a focused
     control that eats the key;
   - with a bound `TerrainField` (unattached, `_revision` and `_imagery_revision` set), `_revision_of` is read
     and the old revision does not settle;
   - `pending_timeout_s` set short settles a pending eye with no listing;
   - `TerrainField` emits `terrain_listed` after a completed listing. Assert it in `test_terrain_field.gd` or
     the live test.
5. **The remove dialog's default button is Cancel.** After the dialog pops up, the Cancel button has the
   focus, so Enter cancels. Removal has no undo, and Delete then Enter must not remove a source. A test
   presses Enter on the open dialog and asserts nothing was sent.
6. **A right click selects.** A right click on an alignment or source row selects it in `Session`, as a left
   click does, and a source row then opens the menu. A right click on a group row clears the selection.
   The highlight always equals `Session.selection()`.
7. **Tooltips carry the full name.**
   - **A source row's tooltip,** one item per line: its name; "Surface model" when it is one; "Resolution
     1.00 m" for terrain with a resolution; "Hidden: left out of the terrain and the ground profile" (for
     imagery: "…of the draping") when hidden; the unavailable sentence when unavailable.
   - **An alignment row's tooltip** starts with its name, then the km line, then the undrawn sentence.
8. **The pending logic:**
   - **(a)** `_on_terrain_listed` ignores entries still in the call phase.
   - **(b)** When the reply's `shown` equals the value before the click, the entry settles at once (the
     backend gave no new revision).
   - **(c)** When one kind settles and another still waits, the status text becomes the waiting kind's.
   - **(d)** The shell posts "Removed …" through `EventBus.status_message`.
   - **(g)** `project_changed` clears `_pending` and the panel's status text.
   - **Unbound field.** With no bound field, `before` is -1 and the first listing after the reply settles the
     entry. This replaces the Contract's "waits only for the 120 s".
9. **Polish:**
   - `Tree/constants/draw_guides = 0` in both themes, so every row's separator ends at the same place;
   - group rows use a bold font from the theme (`LayersPanel/fonts/group`, falling back to the default font);
   - the context menu item shows Delete as its accelerator;
   - `_on_item_mouse_selected`'s `position` parameter becomes `at`;
   - Delete with a selected id that is not listed is not consumed.
10. **Hygiene test (F64):**
    - the refused set also covers U+0085, U+180E and U+2061–U+2064;
    - `git ls-files -z` output is decoded as UTF-8.

Left as they are:
- The eye glyph matches the Wayside camera icon. The two mean different things. Revisit with the ribbon's icons.
- `GROUP_ORDER` lists three groups. T-155 extends it for context layers.
- A failed `source.list` refresh is silent apart from `backend_error`, as other refreshes are.

## Re-review decisions (the architect, 2026-12-03)

The fix round passed re-review with findings:
- the blocker is gone;
- there are no new defects;
- every review decision holds, each killed by its own mutation;
- 47/47 panel tests pass in 7 runs in a row.

The worker's deviations are accepted:
- the `terrain_listed` test in `test_terrain_field.gd`;
- every click queuing a rebuild;
- `_is_listed_source`;
- the driver hiding through `press_eye`;
- the direct `_unhandled_key_input` calls in the two gate tests, which are the only way past a modal window, and which the reviewer showed really gate.

A last small round makes these changes:

1. **Clicks that do not change the selection.** Add real-click tests:
   - a left click on a group row with nothing selected;
   - a right click on the row that is already selected.

   Each asserts `tree().get_selected()` matches `Session.selection()`. Without the click handler's trailing `_queue_rebuild()`, the Tree kept "Terrain" highlighted while the selection was empty.
2. **The terrain-side `terrain_listed`.** In `test_a_completed_listing_emits_terrain_listed_with_the_field_revisions`, assert the first emission's imagery revision is -1, so removing the terrain listing's emit fails the test.
3. **The group font is a `FontVariation`** with no `base_font` and `variation_embolden` about 0.6, in both themes. It is the body's own typeface (Open Sans) everywhere, and needs no system font. The `SystemFont` naming Segoe UI and Arial goes.
4. **No accelerator on the context menu item.** A standalone `PopupMenu` swallows Delete and never activates the item, so the shown accelerator was false. Drop it. Delete still works from the panel through the shell once the menu is closed. Update or remove `test_the_context_menu_item_shows_delete_as_its_accelerator`.
5. **The Settings dialog gate.** Add a test: with the Settings dialog open, Ctrl+Shift+D through `shell._unhandled_key_input` opens nothing.
6. **The capture driver checks the flag.** After hiding or showing a source, the driver checks the source's `shown` in `Session.sources()` and records a scenario error when it did not change.
7. **Tidy:** drop the redundant `_queue_rebuild()` in `open_context_menu`. Keep the scroll-restore lines, with a one-line comment: Godot keeps the value across a same-frame `clear()` today, and the lines guard a later change.
