# T-175 — The plan view, VPI editing in the profile, and the bands

**Milestone:** P2.M2 Alignment design. **Depends on:** T-174 (the `coypu_alignment` addon, the preview loop,
span patching), T-173 (the design service).
**ADRs:** 0001, 0012 §3 (one addon per authoring feature: `plan`, and `profile and bands`), 0013 §6 and §7, 0015.

## Context

D15 asks for a 2D plan view and an editable longitudinal profile with bands. The client has the pieces to
start from:
- the Profile tab (`ui/profile_panel/profile_panel.gd`, T-137 B). It draws `alignment.ground_profile`'s ground
  line, rail line, cut and fill, with a window, an exaggeration and a playback cursor.
- T-174's handles, drag tool and preview loop in the 3D view.

This task turns the Profile tab into the profile editor, adds the bands under it, and adds a plan view. The
client still computes no geometry. Every band value comes from the backend.

## Deliverables

- **Backend:**
  - `alignment.bands {alignment_id, station_from?, station_to?}` (read-only), with its protocol struct and
    `docs/protocol/ipc.md` entry;
  - the band computation in the domain or design layer, as ADR 0012 places it;
  - `test_alignment_bands.py`.
- **Client:**
  - `client/addons/coypu_profile/`: the profile panel moves here from `ui/profile_panel/` with T-164's
    restructure script mapping, plus `vpi_handles.gd`, `vpi_drag_tool.gd` and `bands_strip.gd`.
  - `client/addons/coypu_plan/`: `plan_view_mode.gd` (an orthographic top-down view mode),
    `plan_annotations.gd` (chainage ticks and labels, curve labels, a scale bar, a north arrow), `addon.cfg`.
  - Tests: `test_vpi_drag_tool.gd`, `test_bands_strip.gd`, `test_plan_annotations.gd`, and a live integration
    test.
  - Capture scenarios `profile_vpi_drag` and `plan_view`.
- The manual pages, in `en` and `cs`.

## Contract

1. **`alignment.bands`** returns, over the requested range, the rows in station order.
   - **`horizontal`:** per element, `(kind, s0, s1, radius or null, A or null, direction)`. The direction is
     `left`, `right` or `straight`.
   - **`vertical`:** per element, `(kind, s0, s1, grade_permille or null, radius or null)`, where the kind is
     `grade`, `parabola` or `circle`. Also the VPIs: `(station, height)`.
   - **`cant`:** per interval, `(s0, s1, d0_mm, d1_mm, shape)`.
   - **`ticks`:** every 100 m, and at every element boundary: `(station, design_height, ground_height or
     null)`. The ground comes from the same terrain sampling as `alignment.ground_profile`.
   - **`chainage_breaks`:** the design's breaks, if any.
   - The revision it was computed from.

   Values are exact float64 from the evaluated alignment. For the full Kralupy line it must take under 50 ms
   in process.
2. **The profile editor** (`coypu_profile`):
   - **When a design is in edit mode** (T-174), the profile shows:
     - VPI handles at (station, height);
     - the tangent grades between them, thin and dashed;
     - the vertical curves' start and end ticks.
   - **Dragging a VPI.** The drag moves the station and height. Shift locks the station, so only the height
     moves; Ctrl locks the height. It uses the same preview loop as T-174:
     - one preview in flight, coalesced, with sequence numbers;
     - it sends `design.preview {move_vpi}`;
     - the preview's profile polyline is drawn as the ghost, and the readout shows the grades either side, the
       curve length and Δ.

     Release commits one `design.edit`. Esc cancels. A refusal shows its sentence.
   - **The vertical radius.** It is edited by a field in T-174's Inspector section, and by Alt+drag on a VPI.
     The horizontal pointer distance maps to the radius through the preview's readout, not through client
     maths.
   - **Insert and delete.** Ctrl+click on a grade line inserts a VPI. Delete removes the selected inner VPI.
   - **Playback.** Outside edit mode the panel behaves exactly as today. The existing T-137 B tests must pass
     unchanged, apart from paths the move rewrites.
3. **The bands** (`bands_strip.gd`) sit under the profile, share its horizontal scale and window, and scroll
   with it. Each band can be shown or hidden, and the choice is saved with the panel's settings:
   - **Stations:** a label every 100 m, and km marks.
   - **Horizontal alignment:** a curvature diagram with straights on the axis and curves above for left and
     below for right; `R=` and `A=` labels where they fit.
   - **Gradients:** `‰` and the length per grade, with the curve R at each VPI.
   - **Cant:** the cant diagram, `mm` at the curve plateau.
   - **Heights:** design and ground at each tick, and their difference.
   - **Kilometrage:** the chainage breaks, marked.

   Labels never overlap. When labels collide at the current zoom, the band drops the lower-priority ones (the
   intermediate ticks first) and never shrinks the text below the theme's minimum size.
4. **The plan view** (`coypu_plan`):
   - A view mode beside the existing ones. It uses an orthographic camera looking straight down, with north
     up by default and rotation locked to 90° steps.
   - Pan with the middle button or Space+drag; zoom about the pointer.
   - The terrain imagery and context render as in 3D; the track renders as its centreline plus the outline of
     the formation.
   - Annotations are drawn as an overlay in screen space, from `alignment.bands` and the design's `design.get`:
     - a chainage tick every 100 m, labelled every 500 m or 1 km by zoom;
     - TS, SC, CS and ST marks;
     - a label per curve with R and the transition lengths;
     - a scale bar;
     - a north arrow.
   - T-174's handles and drag work unchanged in the plan view.
   - Switching between the plan view and 3D keeps the selection and the cursor station.
5. **The shared cursor.** Hovering the profile at a station shows a station marker in the 3D or plan view, and
   hovering the track in either view moves the profile's cursor. Both go through one signal on the addon
   boundary, not a direct reference.

## Acceptance criteria

1. **Bands correctness.**
   - On the Kralupy-derived design, every band row matches the evaluated alignment: element boundaries
     `==`; R and A `==` the design's; grades within 1e-12; cant values `==`.
   - On the tram-loop fixture, the direction is correct for left and right curves.
2. **VPI drag.** A scripted drag in the profile capture shows at least 30 ghost updates per second and commits
   within 300 ms on a 2 km span, measured as in T-174. A refusal (a VPI dragged past its neighbour) changes
   nothing.
3. **Undo.** A VPI drag followed by Ctrl+Z restores the profile and bands exactly, and Ctrl+Y redoes it.
4. **Labels never overlap.** A unit test lays the bands out at 5 zoom levels on Kralupy and finds no two drawn
   label rects intersecting.
5. **The plan view.** Captures at three zooms show:
   - the ticks and curve labels legible;
   - the handles on the right PIs;
   - north up.
   A drag in the plan view produces the same `design.edit` as in 3D: same edit, same PI, same position.
6. **No regression.** The T-137 B profile tests and the whole client suite pass. `check_deps` passes with the
   new addons.
7. **No geometry in the client.** As in T-174 acceptance 7.

## Out of scope

- Printed sheets and the drawing styles (Phase 4).
- Cross-section views (P2.M3).
- Speed bands (with T-170 Part B).
- DXF base maps in the plan view (the DXF task).

## Verification

The backend suite, the client suite through `tools/run_client_tests.py`, and both capture scenarios with
their timings.
