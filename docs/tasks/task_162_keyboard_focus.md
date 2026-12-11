# T-162 — A keyboard focus model for the shell (F63, F74)

**Milestone:** P2.M0 (runway). **Depends on:** T-164 (the client is in addons). **ADRs:** 0001, 0012 §3.

## Context

T-141 made every control in the shell's panels `FOCUS_NONE`. The transport's Space and arrow keys are global
shortcuts, and Godot's focus navigation would otherwise take them. As a result:
- the Layers panel, the Inspector's buttons and the timeline are mouse-only (F63);
- the run picker cannot be reached from the keyboard (F74).

P2.M2 adds many editing panels (alignment, profile, plan, cross-section), and each needs keyboard use. This
task gives the shell a focus model first, so those panels inherit it.

What exists, per the architect's survey of the post-restructure tree:
- **The shortcut gate.** `UiShell._unhandled_key_input` (`coypu_shell/ui/shell/ui_shell.gd`) runs the File
  shortcuts, the source keys (Delete, Ctrl+Shift+D), V, and the hard-coded transport keys, behind
  `shortcuts_allowed()`. The gate knows about text fields and open dialogs, but not about panels.
- **Camera keys outside the gate.** 1, 2, 3 and F go through `CameraManager._unhandled_input`
  (`coypu_viewport/cameras/camera_manager.gd`), which the gate does not cover.
- **A second key path.** Ribbon buttons get Godot `Shortcut`s from `InputMap` (`ribbon.gd`), also outside the
  gate.
- **`FOCUS_NONE` everywhere.** The view container, the Layers tree, the Inspector's buttons, the profile
  selectors, the timeline's controls and the ribbon buttons are all `FOCUS_NONE`.

## Deliverables

- `client/addons/coypu_shell/ui/shell/focus_regions.gd` (new): the region model.
- In `coypu_shell`:
  - `ui_shell.gd`, `ribbon.gd`;
  - the Layers panel, the Inspector panel, the profile panel, `timeline_bar.gd`, `timeline_scrub.gd`;
  - the run picker.
- `client/addons/coypu_viewport/cameras/camera_manager.gd`: the camera keys go through the gate.
- `client/project.godot`: the new input actions.
- Tests:
  - `client/tests/unit/test_focus_regions.gd` (new);
  - an integration test `client/tests/integration/test_keyboard_walkthrough.gd` (new);
  - the existing focus-guard tests, rewritten to the new rule (see acceptance 6).
- The manual: a "Keyboard" page in `docs/manual/en` and `docs/manual/cs`, with the region keys and the key
  table.

## Contract

1. **Regions.** The shell has these focus regions, in this order:
   1. view;
   2. Layers;
   3. Inspector;
   4. the bottom dock's current tab (Timeline or Profile).

   Each region has a root control. A region is focused when the focus owner is its root or inside it.
   `FocusRegions` exposes:
   - `current() -> StringName` (`&"view"`, `&"layers"`, `&"inspector"`, `&"bottom"`);
   - `focus(region)`, `next()`, `previous()`;
   - a `region_changed(region)` signal.

   A later addon's panel registers itself as a region with `register(name, root, order)`. T-174 and later
   use this; do not hard-code the list.
2. **Keys.**
   - **F6 and Shift+F6** move to the next and previous region. They work from anywhere except an open modal
     dialog, including from a text field, which then loses focus without committing.
   - **Esc**:
     - inside an edited field, it cancels the edit, as today;
     - otherwise, inside a region, it returns focus to the view;
     - in the view, it does what it does today.
   - **Clicks.** A click in the view focuses the view. A click in a panel focuses that panel's region, at
     the clicked control when it takes focus.
   - **At startup**, after a project opens and after a dialog closes, the view has focus, unless the dialog
     returned focus to a field it came from.
3. **The view region.**
   - The view container takes focus (`FOCUS_ALL`) and draws no focus ring inside the 3D view itself. The
     status bar shows a small "View" focus indicator.
   - **Which keys need the view focused.** These act only while the view has focus:
     - the transport keys: Space; the arrows with Shift and Ctrl; Home and End; `[` and `]`;
     - V;
     - Delete and Ctrl+Shift+D;
     - the camera keys: 1, 2, 3, F.
   - **Which keys work from anywhere.** The File shortcuts and the ribbon shortcuts work from any region,
     except while a text field has focus or a dialog is open. That is today's gate, and it is unchanged for
     these keys.
   - All of these keys go through one gate in `ui_shell.gd`, and that includes the ribbon `Shortcut`s and the
     camera keys.
4. **Rebindable keys.** The transport keys become `InputMap` actions with today's keys as defaults:
   - `transport_toggle`;
   - `transport_step_back` and `transport_step_forward`;
   - `transport_jump_back` and `transport_jump_forward`;
   - `transport_stop_previous` and `transport_stop_next`;
   - `transport_start` and `transport_end`;
   - `transport_rate_down` and `transport_rate_up`.

   Behaviour does not change.
5. **Inside a region.**
   - Tab and Shift+Tab, and the arrows where Godot's controls use them, move between the region's controls.
     **They never leave the region**: at the last control, Tab wraps to the first. Only F6, Esc and the mouse
     change regions.
   - Enter and Space activate the focused button or toggle.
   - **Layers:**
     - Up and Down move the selection, and the Inspector follows as it does for a click;
     - Left and Right collapse and expand;
     - Space toggles visibility;
     - Enter flies to the item, as a double-click does.
   - **Inspector:** Tab moves through fields and buttons in reading order. Enter in a field commits it, as
     today.
   - **Timeline:** the controls are reachable by Tab. Left and Right on the focused scrub step as the
     transport does.
   - **The run picker** opens with Enter or Space when focused (F74). Its popup is navigable with the arrows
     and Enter, and closes with Esc.
   - **Profile:** its selectors and Retry are reachable by Tab.
6. **Focus is visible.** The focused region's root shows a 1 px accent outline from the theme. Its focused
   control shows the theme's focus style. Both are legible in the light and dark presets.

## Invariants

- ADR 0001: no new behaviour beyond input routing. The mouse works exactly as before.
- The shortcut gate's existing refusals stay: text fields, the listed dialogs, menus, the popover, a project
  switch.
- A panel's key handling never reaches the transport, and the transport never acts on a key that a focused
  panel control used.

## Acceptance criteria

1. **The keyboard walkthrough**, as an integration test with a real backend and a project with a run.
   Starting in the view:
   1. Space plays, and Space pauses.
   2. F6 goes to Layers. Down twice selects the second row, and the Inspector shows it. Space hides it.
   3. F6 goes to the Inspector. Tab reaches a numeric field; typing and Enter commit.
   4. Esc returns to the view, and Space plays again.
   5. F6 three times reaches the timeline. Tab reaches the run picker, Enter opens it, Down and Enter choose
      another run, and the run changes.
   6. Shift+F6 goes back to the Inspector.

   The test asserts each step's effect, not only the focus owner.
2. **No leaks.**
   - With Layers focused, Space, the arrows, V, 1, 2, 3 and F do not reach the transport, the view or the
     cameras.
   - With the view focused, the arrows step the run and never move GUI focus.
   - Tab never leaves the focused region.
3. **Text fields and dialogs.**
   - With a field focused, F6 leaves it without committing.
   - Every shortcut that a field blocks today is still blocked.
   - An open dialog blocks F6.
4. **Registration.** A test panel registered with `register` joins the F6 cycle at its order, and leaves it
   when freed.
5. **Rebinding.** Rebinding `transport_toggle` to P in `InputMap` makes P play and Space do nothing.
6. **The guard tests.** The `FOCUS_NONE` guard tests of T-141 and its successors change to these rules:
   - no transport control takes focus by a mouse click while the view is focused;
   - no key in the view moves GUI focus;
   - every interactive control in a region is reachable by Tab.

   Remove no guard without a replacement that would catch the same regression.
7. **Capture.** The scenario `keyboard_focus` captures the shell with each region focused, in the light and
   dark presets. The reviewer judges whether the outline is legible.
8. **Mutants**, each failing a test:
   - the transport acts with Layers focused;
   - Tab leaves the region;
   - F6 works with a dialog open;
   - a camera key bypasses the gate.

## Out of scope

- Shortcuts for the editing tools (T-174 and later register their own, in their regions).
- A key-binding editor in Settings: Phase 5.
- Screen-reader support.

## Verification

- The whole client suite through `tools/run_client_tests.py`.
- `tools/check_deps.py`.
- The capture scenario.
- The backend suite only if a backend file changed (none should).

## Report back

- Deviations first.
- Each criterion with its evidence.
- The guard tests changed, each with its replacement.
- The mutant table.
- The files changed, with the diff stat.
