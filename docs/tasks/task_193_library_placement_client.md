# T-193 — The library browser and the placement tools (client)

**Milestone:** P3.M1 Library and placement. **Depends on:** T-191 (objects, generators, snapping, instances),
T-192 (model import), T-174/T-175 (ghost and readout patterns, plan view), T-182 (Inspector sections), T-162
(focus).
**ADRs:** 0022, 0013, 0012, 0001.

## Context

T-191 and T-192 make placement a backend service. This task is section 4.3's "Library and placement" tool:
- browse, search and favourites;
- import models;
- place single objects, arrays and scatter;
- edit with a gizmo.

The client draws instances and sends commands. Every snapped position comes from `object.preview`.

## Deliverables

- **A new addon, `client/addons/coypu_library/`** (depends on core and viewport). It holds:
  - `library_panel.gd`: a dock panel in Engineering and a pop-over in Sandbox. It has search, filters by kind
    and mode, favourites saved in user settings, and the licence on each entry. Thumbnails are rendered once
    per mesh key in an off-screen `SubViewport` and cached under `user://`.
  - `place_tool.gd`: the single placement tool with its ghost.
  - `array_tool.gd` and `scatter_tool.gd`.
  - `object_layer.gd`: draws instances, as one `MultiMesh` per mesh key, and handles selection.
  - `object_gizmo.gd`:
    - for LRS objects, the station along the track, the offset across it, and the height;
    - for world objects, the plane and the yaw.

    Drags go through `object.preview` and commit with `object.move`.
  - `object_inspector_section.gd`: the parameters (`object.set`), the placement fields, and the generator
    fields for generated objects and their generator.
  - `model_import_dialog.gd`: the file, the up axis, the unit, the licence (required) and the attribution. It
    runs `model.import` as a job with progress and cancel, then `model.make_item`.
- **Shell:**
  - a ribbon tab "Model" (D14) holding Library, Place, Array, Scatter, "Import model…" and the snap toggles
    (track, height reference, attach points);
  - a Layers group "Objects", by kind.
- **Tests:**
  - `client/tests/unit/test_library_panel.gd`;
  - `test_place_tool.gd`;
  - `test_array_tool.gd`;
  - `test_scatter_tool.gd`;
  - `test_object_layer.gd`;
  - `test_object_gizmo.gd`;
  - `client/tests/integration/test_placement_live.gd`.
- **Captures:** `client/tools/capture/scenarios/placement.json`.
- **Docs:**
  - the manual chapter "Library and placement" in en and cs;
  - `docs/architecture/client-addons.md`;
  - `coypu.pot`.

## Contract

1. **The place tool.**
   - The pointer's hit on the terrain, a track or an object is sent as `object.preview` with the snap
     settings, with at most one in flight and the newest winning.
   - The ghost draws the returned instances, semi-transparent.
   - R rotates by 15° (5° with Shift). The height reference cycles with H.
   - A click places the object. Ctrl+click places it and keeps the tool active. Esc cancels.
   - The readout shows the snap kind, then `(km, offset, height)` for LRS or `(E, N, H)` for world, then the
     yaw.
2. **The array tool.**
   - The first click picks the track and the start station, and the second click the end station.
   - The side and offset follow the pointer, and a spacing field (constant or table) is editable in the
     readout card.
   - The ghost shows every slot through a `generator` preview: `object.preview` with `generator: spec` returns
     every slot's transforms. If T-191 lacks that, add it there, with a test, and report it.
   - Enter commits `generator.create`.
3. **The scatter tool.** Clicks draw a polygon on the terrain, and Enter closes it. The density, minimum
   distance and seed are fields. The preview shows the points, and Enter commits.
4. **Instances.**
   - `object.instances` fills one MultiMesh per mesh key per tile, and `object.mesh` is fetched once per key.
   - A commit's reply patches only the objects it changed. A follow after a track edit is one patch.
5. **The gizmo and the Inspector.**
   - Moving an LRS object's station handle keeps its offset.
   - Every edit is one command, so Ctrl+Z works.
   - A flagged object shows a marker, and its reason in the Inspector.
6. **Width.** The Model tab fits the ribbon limits at 1280 px in both presets.

## Acceptance criteria

1. **P3.M1's exit, in the client.** In the integration test, through the tools with scripted pointer events:
   - build an array of `catenary_mast_assembly` along Kralupy's curve with the spacing table;
   - place a world-anchored fence row with Ctrl+click;
   - drag a PI of the track through T-174's tool.

   The masts follow the track (the drawn transforms equal `object.instances`) and the fence is unchanged.
   Undo restores both.
2. **Ghost budget.** Over a 2 s scripted hover, the single-object ghost updates at least 30 times per second.
   A place commits and draws within 300 ms. An array of 400 masts commits and draws within 500 ms. Report
   the frame p50 and p95.
3. **Draw cost.** Drawing 5000 scattered trees costs at most 4 ms of frame time at p95 on the capture machine,
   and uses one MultiMesh draw per mesh key and tile.
4. **Library:** search, filters, favourites that persist across a restart (user settings), thumbnails cached,
   and the licence shown.
5. **Import model.** The dialog refuses an empty licence. Progress and cancel work. The imported item appears
   in the library and places.
6. **Plan view.** Placement and gizmo edits work in the plan view and send the same commands as in 3D. The test
   compares them.
7. **No geometry in the client.** The ghost and the instances draw exactly the backend's transforms. Snapping
   is never computed in the client.
8. **Ribbon width**, the captures, and `tr()` strings.
9. **Mutants:**
   - two previews in flight;
   - the MultiMesh rebuilt on every frame;
   - the gizmo's station drag changing the offset;
   - the licence check removed from the dialog;
   - favourites not persisted.

   Each must be killed by a named test.

## Out of scope

- The assembly editor (D21's object assemblies built in the app). It follows as its own task: in the MVP,
  assemblies are files.
- Rule-driven layout (P3.M2).
- Clashes.
