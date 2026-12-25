# T-308 — Small open findings

**Milestone:** Phase 4, repairs. **Depends on:** T-307. **ADRs:** 0007, 0013, 0026. **Findings:** F404, F416, F407, F417, F444, F435.

## Context

Six findings of the Phase 4 reports that need no decision of the owner. Each was reproduced in the code first.

## Preconditions

T-307 is in the tree: a new text needs its Czech entry.

## Deliverables

- F404: `coypu_core/core/session.gd`.
- F416: `coypu_shell/ui/layers_panel/dxf_files.gd`, `coypu_shell/settings/user_settings.gd`, `coypu_shell/ui/shell/ui_shell.gd`.
- F407: `coypu_labels/label_store.gd`, `label_editor.gd`, `coypu_shell/ui/layers_panel/layers_panel.gd`.
- F417: `coypu_viewport/scene/basemap/basemap_layer.gd`.
- F444: `coypu_viewport/scene/terrain/terrain_lod.gd`, `terrain_field.gd`.
- F435: `coypu_cables/cable_meshes.gd`, `cable_editor.gd`, `coypu_viewport/scene/context/context_picker.gd`, `client/scene/main.gd`.
- Their unit tests, and the chapters 4 and 37 of the manual in both languages.

## Contract

1. **F404.** The session owns the frame tables. A table dropped because its alignment changed is requested again at its spacing.
   One request goes out for a table however many wait for it, and an answer from before a change is not kept.
2. **F416.** `[drawings]` in the user's settings holds where the files of a drawing were, by project and source. It is never in a project.
   A project opened again tells the state of the file there, and can refresh and move it.
3. **F407.** The Layers panel lists, under Labels, each place label without a place. A click selects it. VR is not touched.
4. **F417.** A drawing's text is at least 11 px high in the 3D view, and at most four times its own height.
5. **F444.** One place shows one level of the terrain. A coarser tile keeps its place until every finer one is there, with its imagery.
6. **F435.** A click in the 3D view on a cable route, or within 6 px of one, selects it. A route in the ground counts while it is shown.

## Invariants

- No new wire method, no change of a golden file, no engine code.
- Render-space places go through `Origin` (ADR 0026 §3).

## Acceptance criteria

One unit test at least for each item, and the terrain field's live tests stay green.

## Out of scope

Branches of a route, the width of the cable table, labels in VR, and everything that waits for the owner's decision.

## Verification

    uv run --no-sync python ../tools/run_client_tests.py -a tests/unit
    uv run --no-sync python ../tools/run_client_tests.py -a tests/integration/test_terrain_field.gd

## Report back

What was described wrongly, what stays open in each row, and the choices made.

## As built

- **F404** was as described. `fetch_alignment_table` shares a request under way. The refetch is quiet: nobody asked for that table.
- **F416.** The state is found in the client, by the SHA-256 the import recorded, on a worker thread and once per change of the file. The
  backend keeps no list of the user's folders, and the wire did not change. A kept path counts only when the file names agree.
- **F407.** `LabelStore.unplaced_rows` gives the rows, each with the reason as its tooltip. Delete is the Inspector's button, as for any label.
- **F417** was partly wrong: `test_line_design_tool.gd` already tested the four clicks of the move. The pointer's events, Backspace and Esc
  had no test and have one now. There is still no picture of the move.
- **F444.** Both levels were drawn while a part of the finer one was missing, and for good when a tile failed. A tile that failed now leaves
  a gap instead. The two colours were a draped tile beside one whose imagery was on its way, so a draped tile waits for the finer drapes.
  The price: detail appears a group at a time, not tile by tile.
- **F435.** A buried route is drawn over what is above it, so its pick wins too (`on_top` in `ContextPicker.add_source`). A cable is still
  chosen in the table: the scene's groups name the route, not the cable.
