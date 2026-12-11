# T-174 — Editing an alignment design in the client: PI handles, drag with a live ghost, readouts, numeric edits

**Milestone:** P2.M2 Alignment design. **Depends on:** T-164 Part B (the client addons), T-166 (undo and redo,
Ctrl+Z and Ctrl+Y), T-173 (the design service).
**ADRs:** 0001 (the client is view and interaction only), 0012 §3 (feature addons), 0013 §6 and §7 (ghosts
and span-local deltas), 0015 (the design model).

## Context

T-173 gives the backend alignment designs, `design.get`, the design commands and `design.preview`. This task
is the client half of P2.M2's exit criterion: "A PI drag shows its ghost at 30 to 60 Hz and commits within
300 ms on a 2 km span". The client computes no geometry. Every position, ghost and readout comes from the
backend (ADR 0001, ADR 0013 §6). The plan and profile views are T-175. Here the editing happens in the 3D view
and in the Inspector.

## Deliverables

- `client/addons/coypu_alignment/` (new feature addon):
  - `addon.cfg` that depends on `coypu_core`, `coypu_viewport` and `coypu_shell`;
  - `design_session.gd`: the client state of the design being edited, from `design.get`, refreshed on
    `document.changed`;
  - `pi_handles.gd`: the handle layer in the 3D view;
  - `pi_drag_tool.gd`: the drag, its preview loop, commit and cancel;
  - `ghost_line.gd`: the ghost polyline;
  - `readout_card.gd` and its scene;
  - `design_inspector_section.gd`: the PI, VPI and cant fields in the Inspector.
- The composition root: `client/scene/main.tscn` and the ribbon entry, the smallest edits that wire the addon
  in.
- `client/tests/unit/test_pi_drag_tool.gd`, `test_design_session.gd`, `test_ghost_line.gd`, and
  `client/tests/integration/test_alignment_editing_live.gd`, which runs against a real backend.
- A capture scenario in `client/tools/capture/`: `alignment_drag`, which drags a PI on the Kralupy-derived
  design.
- `docs/manual/en/` and `docs/manual/cs/`: a short "Editing an alignment" page.

## Contract

1. **Entering edit mode.**
   - The ribbon's Alignment tab has "Edit design". It is enabled when the selection is a design, or an
     imported alignment that has one.
   - For an imported alignment with no design, the button reads "Derive design…". It sends `design.derive`.
     On success, the new design is selected. On refusal, a dialog lists the report's sentences.
   - Esc, or the button again, leaves edit mode. While a drag is in flight, Esc cancels the drag first.
2. **Handles** (`pi_handles.gd`), drawn from `design.get`:
   - a PI handle at each PI: a screen-constant-size marker, with the two ends drawn distinctly;
   - the tangent polygon between PIs as a thin dashed line;
   - tick marks at TS, SC, CS and ST.
   Handles draw on top of terrain and context: no depth test, in their own render layer. Picking a handle
   uses a screen-space radius of 10 px. Hovering highlights a handle, and its tooltip gives the PI number,
   R and the deflection.
3. **Dragging a PI** (`pi_drag_tool.gd`):
   - The pointer ray hits the horizontal plane through the PI's height. The PI follows that hit point.
   - Shift constrains the movement to the incoming tangent's direction, Ctrl to the outgoing one.
   - **The preview loop** (ADR 0013 §6):
     - at most one `design.preview` is in flight;
     - when its reply arrives, the tool sends the newest pointer state only if the pointer has moved since;
     - each preview carries an increasing sequence number;
     - a reply older than the newest one drawn is dropped, and a `superseded` reply is ignored.
   - **The ghost** (`ghost_line.gd`) draws the preview's span polyline over the existing track, in the ghost
     colour, as one reusable mesh updated in place, with no node churn per frame. When the preview carries an
     `error` issue, the ghost turns the warning colour and the card shows the sentence. A `warning` issue
     leaves the ghost in its normal colour, and the card shows the sentence with a warning icon.
   - **Release** sends one `design.edit {move_pi}`. On success, the view patches the span (item 5). On
     refusal, the ghost disappears, the design is unchanged, and a toast shows the sentence.
   - **Esc during a drag** sends nothing more, hides the ghost, and puts the handle back.
4. **The readout card** follows the pointer, offset so the ghost is never hidden. It shows what the preview
   returns:
   - length and its Δ;
   - R;
   - A, where it applies;
   - the deflection;
   - for a VPI, the grades either side and the curve length.
   Units and decimals follow the settings. The client never computes a readout.
5. **Span-local patching** (ADR 0013 §7). The commit's reply names the changed station span and Δ. The client
   then:
   - fetches `alignment.frame_table` for that station range and splices it into the baked table;
   - refetches the track-mesh chunks that overlap the span. When Δ ≠ 0 and chainage is not kept, it also
     refetches every chunk after the span;
   - refreshes `design.get`.
   Measure the time from release to the patched view on a 2 km span of the Kralupy-derived design, both
   over IPC and in the capture. The target is 300 ms. Report the figure, and what dominates it if it is
   missed.
6. **Numeric edits** (`design_inspector_section.gd`). When a PI is selected, the Inspector shows:
   - E and N;
   - R;
   - the entry and exit transition kinds and lengths;
   - the cant and the ramp shapes.
   For a VPI it shows the station, height and vertical radius. Each field commits one `design.edit` on Enter
   or focus-out (`set_radius`, `set_transition`, `move_pi`, `move_vpi`, `set_vertical_radius`, `set_cant`). A
   refusal shows its sentence under the field and keeps the old value. Kinds the build cannot evaluate are not
   offered: T-177 decides whether Bloss and cubic parabola are in the list.
7. **Insert and delete.**
   - Ctrl+click on a tangent segment sends `insert_pi` at the hit point.
   - Delete on a selected inner PI sends `delete_pi`.
   - The end PIs cannot be deleted. Their Delete is disabled, and the tooltip says why.
8. **Undo and redo** are T-166's Ctrl+Z and Ctrl+Y. After either one, `document.changed` with its span drives
   the same patching as a commit, so the handles and the track follow.
9. **`keep_chainage`.** A checkbox in the card and the Inspector, defaulting to `design.get`'s
   `keep_chainage_default`, is sent with every edit.

## Acceptance criteria

1. **Ghost rate.**
   - In the capture scenario, a scripted drag of 3 s on the Kralupy-derived design shows at least 30 distinct
     ghost updates per second.
   - The frame time stays under 16.7 ms at the 95th percentile.
   - No preview is ever more than one ahead of the last reply.
   Report the numbers.
2. **Commit.** Release to the patched view is within 300 ms on a 2 km span, measured as above. The patched
   frame table equals a full refetch bit for bit, which the live integration test asserts.
3. **Refusal.** Dragging a PI so that its transitions overlap shows the warning ghost and the sentence.
   Release changes nothing: the revision is unchanged, and `design.get` is equal before and after.
4. **Cancel.** Esc mid-drag leaves the revision unchanged and sends no `design.edit`.
5. **Undo.** Drag, release, Ctrl+Z gives the pre-drag frame table and handles. Ctrl+Y gives the post-drag
   ones, bit-identical.
6. **Coalescing unit test.** With a fake backend that answers after 50 ms and a pointer that moves every
   5 ms:
   - never more than one preview is in flight;
   - the last pointer position is always previewed;
   - stale replies are never drawn.
7. **No geometry in the client.** A test greps the addon for trigonometry on positions (`sin`, `cos`,
   `atan2` on design data) and finds none outside the screen-space handle picking. Report each grep hit and
   why it is allowed.
8. **Addon boundaries.** `tools/check_deps.py` passes, and `coypu_alignment` uses only its declared addons.
9. **Captures.** Captures at rest, mid-drag (normal and warning), and after commit, judged by the reviewer for
   legibility. The handles are distinguishable from the track and the context at both default zooms.

## Out of scope

- The plan and profile views, VPI dragging and the bands: T-175.
- The four ways to start and CSV import and export: T-176.
- Speed readouts: when T-170 Part B lands.
- Variants: T-167.
- Translations beyond `tr()` wrapping: T-168.

## Verification

- The whole client suite through `tools/run_client_tests.py`, including the live integration test.
- The capture scenario, with the timing numbers from its log.
