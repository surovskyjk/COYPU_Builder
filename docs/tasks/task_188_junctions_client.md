# T-188 — Placing and editing junctions in the client

**Milestone:** P3.M0 Junctions. **Depends on:** T-187 (the junction methods and meshes), T-174 (the alignment
editor's patterns: coalesced ghost, readout card, picks), T-175 (the plan view and the shared station cursor),
T-182 (the Inspector's design sections).
**ADRs:** 0020, 0013 (ghosts and commits), 0012 (client addons), 0001 (the client is view and interaction only).

## Context

T-187 makes junctions a backend service. This task is the tool D25 and section 4.3 of the definition describe:
"pick a family; place on a track by station; crossovers between two tracks; diamonds and slips at a crossing".
It works in the 3D view and in the plan view, and the client computes no junction geometry: every line it
draws comes from `junction.preview` or `junction.mesh`.

## Deliverables

- **A new addon, `client/addons/coypu_junctions/`.** It depends on core and viewport, and on alignment only if
  it reuses its pick helpers; if so, report it. It holds:
  - `junction_tool.gd`: the placement state machine;
  - `junction_ghost.gd`: draws the preview's legs and component outlines;
  - `junction_layer.gd`: the placed junctions' meshes from `junction.mesh`, and their selection;
  - `junction_inspector_section.gd`;
  - `family_picker.gd`.
- **Shell:**
  - a ribbon tab "Junctions" in both presets, holding:
    - the family picker;
    - the tools Turnout, Crossover, Scissors, Diamond and Slip, each enabled only when the picked family is
      of its kind;
    - "Import family…";
    - "Validate topology";
  - the compact ribbon's tab headers as one menu button (see contract 9);
  - a Layers group "Junctions";
  - a dialog listing topology warnings.
- **`client/scene/main.gd`** installs the addon, as it installs `coypu_alignment`.
- **Tests:**
  - `client/tests/unit/test_junction_tool.gd`;
  - `test_junction_ghost.gd`;
  - `test_junction_layer.gd`;
  - `test_family_picker.gd`;
  - `client/tests/integration/test_junction_placement_live.gd`, against the real backend.
- **Captures:** `client/tools/capture/scenarios/junction_place.json`, at 1600 and 1280, in both presets.
- **Docs:**
  - the manual chapter "Junctions" in en and cs, with the next free number after the existing chapters;
  - `docs/architecture/client-addons.md`;
  - `client/locale/coypu.pot`, through `extract_strings.py`.

## Contract

1. **The family picker** lists `junction.families` for the selected track's mode, or for every mode when no
   track is selected. Its entries are grouped by kind, and each shows its name with R and 1:n. The choice
   persists in user settings. "Import family…" opens a file dialog, reads the file's text and sends
   `junction.family_import`. A refusal shows its translated sentence.
2. **The placement tool** is a state machine: `idle`, then `hover`, then (crossovers only) `second`, then
   `commit`.
   - **Hover.** The pointer on a track picks the track and the station, through the existing track pick, in
     both the 3D and the plan view.
     - The station snaps to a 1 m grid. Holding Shift gives 0.1 m, and holding Alt turns snapping off.
     - The hand follows the pointer's side of the track.
     - The direction is towards increasing stations, and Tab flips it.
     - Each pointer move sends `junction.preview` with a rising `seq`, taken from the same monotonic clock that
       T-175 uses. At most one preview is in flight, and the newest pointer position wins.
   - **Crossovers and scissors.** The first click fixes the main track and the station. The second track is
     the one under the pointer next, and the ghost shows the whole crossover.
   - **Diamonds and slips.** The tool snaps to the nearest intersection of two tracks within 20 m of the
     pointer, and the ghost appears there.
   - **Click.** Sends `junction.place`. A refusal keeps the tool in `hover` and shows the sentence in the
     readout.
   - **Esc** cancels to `idle`.
3. **The ghost** draws the preview's leg centre lines, rails and bearers, in the theme's ghost colour.
   - A refused preview draws only the extent, in the refusal colour, with the sentence in the readout.
   - **Warnings** (reverse cant, a vertical curve) show as an amber line in the readout.
   - **The readout card** (T-174's) shows the family, the station in km as the bands format it, the hand, the
     direction, R, 1:n, and for crossovers the measured spacing.
4. **Placed junctions:**
   - `junction_layer` draws each junction's `junction.mesh`, with a material per role from the theme.
   - The legs are designs, so they draw as tracks through the existing design path.
   - A click selects a junction.
   - A flagged junction shows a warning marker at its node, and its Layers row has a warning icon. The tooltip
     gives the reason's translated sentence.
5. **The Inspector** for a junction shows:
   - the family;
   - the station, editable and sent as `junction.set`;
   - flip hand and flip direction;
   - the status, with the reason;
   - the legs, each a link that selects that design;
   - Delete.

   Every field change is one undoable command, so Ctrl+Z works with no client-side undo.
6. **The plan view** (T-175) annotates each junction with a short symbol at its start (a fork for a turnout, an
   X for a diamond), the family name and the station. Labels follow T-175's no-overlap placement.
7. **"Validate topology"** sends `topology.validate` for the active mode and lists the warnings. A click on one
   selects its node or link and moves the station cursor there.
8. **Width.** The Junctions tab fits within the ribbon limits at 1280 px in both presets (Engineering 1256 px,
   Sandbox 1280 px), measured by `test_ribbon_tabs.gd`.

9. **The compact ribbon's tab headers.**
   - In Sandbox the tab headers share the row with the commands. Since integration 7's Review tab, Home is
     1274 px of its 1280, so the Junctions tab header alone pushes it over.
   - In the compact preset, show the tab headers as one menu button that names the current tab and lists the
     others. Engineering keeps its tab strip.
   - The keyboard reaches the menu as it reached the strip.

## Acceptance criteria

1. **Placing every kind.**
   - The integration test places one junction of each built-in kind through the tool, with scripted pointer
     events, on Kralupy's derived design, its parallel track and a synthetic crossing design.
   - Each placement is one history entry. Undo removes it, and redo restores it.
2. **Ghost budget.**
   - Over a scripted hover lasting at least 2 s, the ghost updates at least 30 times per second, measured as in
     T-175.
   - A click commits and the mesh is drawn within 300 ms.
   - Report the frame p50 and p95.
3. **Plan view.** The same placement made in the plan view gives the same `junction.place` parameters as in 3D.
   The test compares the sent parameters.
4. **Snapping and keys:**
   - the 1 m, 0.1 m and free snapping;
   - the hand by side, and Tab for direction;
   - Esc;
   - a diamond's snap to an intersection.

   Each has a unit test on the tool's state machine, driven by fake previews.
5. **Flagged.** After a main-track edit that flags a junction (through the backend, in the integration test),
   the marker, the Layers icon and the Inspector reason all appear. Undo clears them.
6. **Inspector edits.** Editing the station, flipping the hand and deleting each send exactly one command. The
   view follows each command's reply.
7. **Ribbon width** (every Sandbox tab at least 150 px within its limit, after contract 9) at 1280 px in both presets, and the captures at 1600 and 1280. The architect reviews the
   captures.
8. **No geometry in the client.** Every drawn point comes from a preview or a mesh. A test asserts that the
   ghost draws exactly the preview's points, mapped to pixels or to the view.
9. **Strings.** Every visible string goes through `tr()`, and `check_strings.py` passes.
10. **Mutants:**
    - two previews in flight at once;
    - the hand taken from the wrong side;
    - Tab ignored;
    - an Inspector edit sending two commands;
    - the flagged marker hidden.

    Each must be killed by a named test.

## Out of scope

- Editing a family's parameters in the app (families are files).
- Junction quantities.
- Signals and point machines (P3.M2).
