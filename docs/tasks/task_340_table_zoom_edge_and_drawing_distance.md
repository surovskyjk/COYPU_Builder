# T-340: The table's scale and edge, and the drawing distance

**Milestone:** M13 (VR), with a part for the desktop
**Decisions this implements:** [ADR 0026](../adr/0026-xr-and-precision.md) §4 (the table-top) and §5 (the VR look and its budget);
[ADR 0025](../adr/0025-rendering-and-output.md) §3 (the looks and their haze). Both get a short addition.
**Language of the work:** British English. Every new text in the interface has its Czech in `client/locale/cs.po`.

## Context

The user decides how close the model on the table can come and how far the app draws, in every mode, in VR and on the PC.

1. **Scale.** The table's scale stops at 1:100. At 1:20 or 1:10 a user can look at the rails, the sleepers and the fastenings.
2. **Edge.** The table hides whole tiles beyond the table plus 256 m, so the model spreads far over the edge. It should end at the edge.
3. **Drawing distance.** The far limit is fixed at 20 km for every camera, and cables, labels and trees have limits of their own. A
   shorter distance should save work, and the land should end in haze, not at a line.

## How the model is cut: a comparison

Measured with the software renderer (no graphics card in the cloud), one eye of 1032 × 1104 px, MSAA 2×, the sun's shadow, terrain tiles
of 128 × 128 cells. The numbers compare the ways with each other. They are not headset times.

| Way | Time | What it does to the picture |
|---|---:|---|
| No cut: the model spreads (100 tiles drawn) | 738 ms a frame | The present state |
| A test in every material's shader, tiles off the table hidden (20 tiles) | 249 ms a frame | Exact on every kind of surface; the shadow pass is cut too |
| The same test only in the tiles that cross the edge (14 of 20) | 250 ms a frame | The same picture, no gain |
| Cutting the triangles on the processor | 4.2 ms **a tile and plane**, on every moved frame | Exact, but far over the budget while the model moves |
| A stencil window | not built | It masks an area of the screen, not a volume: a hill behind the edge still shows over it, and the shadows are not cut |

**Chosen: the shader test**, together with hiding what lies wholly off the table. It is exact to the pixel, it also runs in the shadow
pass, and it costs less than the spreading model does. It needs no change to the shaders in the repository: a variant with the test is made
from each material's own shader while the table is in use, and taken off again after.

## Preconditions

T-238 B (the table-top), T-313, T-318 and T-325 are in `master`. T-326 (VR repairs), T-327 (cab) and T-328 (map) run at the same time, so
edits of shared files stay small, and new behaviour goes into new files.

## Deliverables

New:

| Path | What it holds |
|---|---|
| `client/addons/coypu_viewport/view/draw_distance.gd` | `DrawDistance`: the modes, the presets, the reach, the limits that follow it, the haze |
| `client/addons/coypu_viewport/view_looks/drawn_place.gdshaderinc` | The place in the world of a drawn place, for the patterns |
| `client/addons/coypu_xr/modes/table_cut.gd` | `XrTableCut`: what is on, over and off the table |
| `client/addons/coypu_xr/modes/table_cut_shaders.gd` | `XrTableCutShaders`: the shader variants with the test |
| `client/addons/coypu_xr/modes/table_sides.gd`, `table_ground.gd`, `table_sides.gdshader` | The closed sides, and the ground they reach up to |
| `client/addons/coypu_shell/ui/dialogs/draw_distance_box.gd` | The Drawing distance block of Settings |
| `client/scene/distance_wiring.gd` | The composition root's part: which mode is in use, and who follows it |
| `client/tools/capture/table_distance_capture.gd`, `scenarios/table_distance_1280.json` | The pictures and the measurements |
| tests | `test_draw_distance.gd`, `test_table_cut.gd`, `test_table_sides.gd`, `test_distance_settings.gd`, `test_vr_table_edge.gd` |

Changed: `table_gesture.gd`, `table_mode.gd`, `xr_rig.gd`, `xr_pointer.gd`, `panel_ui.gd`, `user_settings.gd`, `settings_dialog.gd`,
`vr_settings_row.gd`, `main.gd` (one call), `terrain_lod.gd`, `terrain_field.gd`, `context_field.gd`, `context_tile.gd`, `view_look.gd`,
`surface_globals.gd`, `track_corridor.gd`, `capture_driver.gd`, `scenario.gd`, `test_output_live.gd`, `test_terrain_field.gd`, the sky and pattern shaders, `cable_meshes.gd`, `label_layer.gd`, the manual (`04`, `30`, both languages), the
catalogue, ADR 0025 and ADR 0026, `docs/xr/headset_sessions.md`, and the tests of these.

## Contract

### 1. The closest scale

- `UserSettings.table_closest() -> int`, one of `TABLE_CLOSEST_CHOICES = [10, 20, 50, 100]`, default **10**; kept as `[xr] table_closest`.
- `TableGesture.min_denominator` is the closest scale of one gesture; `PRESETS` is `[10, 20, 50, 100, 200, 500, 1000, 2000, 5000]`. A preset
  closer than the setting is disabled on the panel and says why. A setting that is changed while the model is closer takes the model back.
- One and two hands stay exact: the world point under the hand, or under the middle of the two hands, stays there in plan at every scale.
  Hands closer than 0.05 m to each other neither turn nor scale.
- The focus follows the ground under the table's centre, so that the model neither climbs nor sinks as it is moved: it moves only when the
  ground is more than 0.02 m from the table's top in the room, and then smoothly.
- The patterns of the ground, the walls, the water and the materials are laid in metres of the world at every scale.

### 2. The table's edge

- `UserSettings.xr_flag(&"table_edge")`, default **on**.
- On: nothing drawn under the world node, or on the layers beside it, shows outside the table's top in plan. That covers solid, see-through
  and always-on-top surfaces, and shadows. A text (`Label3D`) shows whole when its anchor is on the table, else not at all.
- The hands, the panel, the pointer and the table itself are never cut.
- The cut sides of the ground and of the earthworks are closed by a wall that follows the ground's line, with the stone of the track's bed
  where the edge cuts it. The table's own box sinks a little where the ground at the edge is lower, so that the model stands as a block.
- The pointer finds nothing outside the cut, nor through a cut side.
- Off: the model spreads as it did before this task.
- Leaving the table gives every material its own shader back.

### 3. The drawing distance

- `DrawDistance.MODES = [&"view", &"cab", &"walk", &"table"]`: the 3D view on the PC, the cab (PC and VR), the walk (the wayside camera on
  the PC and Walk in VR; VR before a mode is chosen counts as it), and the table.
- `PRESETS = {near: 1500, medium: 5000, far: 20000}` metres; any whole number from 500 to 20 000 can be typed.
  Default: 20 000 in every mode (changed on 2026-12-27, see As built). Kept as `[view] draw_distance_<mode>`.
- The distance is measured from the eye. The orbit camera adds its distance to what it looks at, so that zooming out never empties the
  view. The table measures it from the middle of the table: the model ends there in a circle when the circle is smaller than the table.
- `DrawDistance.limit(own_m)` is the limit of a thing that has one of its own (cables, labels, trees, buildings): `own_m` times the cube root
  of the setting over the mode's default, and never more than the setting. At the defaults every limit is what it was.
- Terrain and surroundings beyond the reach are not asked for, and are freed when they are 15 % beyond it. A view with all its terrain beyond
  the reach counts as settled.
- The land fades fully into the colour of the horizon at the reach, in every look. The plan view and the drawings do not change.

### 4. Settings

Settings has a **Drawing distance** block with a choice and a field in metres for each mode, and the VR block gets the closest scale and the
table's edge. The wrist panel's Settings page has the drawing distance of the present mode, the closest scale and the table's edge. Every
change shows at once and is kept for the next start.

## Invariants

- The client computes no geometry the backend owns. The side walls are a display of the drawn heights and are never exported or measured.
- Only the world node, and the layers beside it, may be transformed; placement goes through `Origin`; no RPC in `_process`.
- The VR budget of ADR 0026 §5 holds. The cut of 1 500 drawn parts takes at most 1.5 ms of the main thread at the median in a frame in which
  the model moves (`test_the_cut_of_many_parts_is_cheap`; 0.8 ms measured in the cloud), and next to nothing while it stands.
- The cut never writes a node's own `visible`, `layers` or materials: another feature may change them at any time. It works on the renderer's
  side alone, and gives back what the nodes say when it ends.
- `coypu_viewport` knows nothing of `coypu_xr` or `coypu_shell`; `tools/check_deps.py` passes.

## Acceptance criteria

1. A pinch at 1:10 keeps the point under the hands' middle to 1e-6 m in the room, and stops at the closest scale chosen.
2. With the edge on, a picture of the table shows no pixel of the model outside the table at 1:10, 1:100, 1:500 and 1:5000.
3. A shader variant exists for every material shader in the repository, and each compiles.
4. A pointer ray that meets the model only off the table hits nothing.
5. Leaving the table, or switching the edge off, restores every shader and shows every part again; what its owner hid meanwhile stays hidden.
6. In every mode a new distance changes the far plane, the haze, the selection of tiles and the separate limits in the same frame.
7. With a distance of 1 500 m the terrain field holds fewer tiles than with 20 000 m on the same view; the report gives tiles, memory and
   frame time for near, medium and far.
8. The choices are back after a restart, and a damaged value in the file is ignored.

## Out of scope

A cut of the desktop's 3D view, sections through the model on the table, a table of another size, and new detail in the track's model.

## Verification

The gates of `CLAUDE.md` and of the CI workflow, the tests of the touched addons, the scenario `table_distance_1280`, and the headset
checklist in `docs/xr/headset_sessions.md`, which only a user with a headset can run.

## Report back

The comparison above with any change of mind, the decisions taken, the measurements for near, medium and far, what was seen in pictures and
what nobody has seen yet, the proposed roadmap rows, and the findings from F590 on.

## As built

Repairs of 2026-12-27, after the review.

- **Every default is the full 20 km**, so whoever chooses nothing sees as far as before this task, in the cab and beside the track too.
- **The cut changes nothing that is drawn elsewhere.** Every material, a `ShaderMaterial` too, gets a twin that the renderer draws on the
  world's own instances; no shared material or mesh is written. The renderer has no surface material for a `MultiMesh`, so one whose mesh has
  several surfaces draws a copy of that mesh while the table is in use. A twin takes its material's values at a change of the look, the
  layers or the render origin at once, and else within a pass of the sweep.
- **Finding F594**: thumbnails made at the table could be cut and saved. Their folder is now `library_thumbnails_3`, so all are made anew.
- **A text** that comes back over the table with its tile is judged by its own anchor in the same frame.
- **The work per frame.** Parts are judged in blocks, so only those at the edge are looked at one by one. The sweep ends after 0.2 ms. Of more
  than 128 parts that show, 128 a frame are watched for another mesh or material; all are after a change of the look or the layers. Measured on
  the PC with 1 500 parts, the model moving, other work running: median 0.9 to 1.3 ms at 1:500 and 0.9 to 1.4 ms at 1:5 000, where all show; before
  3.0 and 9.4 ms. The test had not moved the model.
- **Opening the table** cost one frame of 1.0 s in scenario 1, and 0.14 s without the cut. Most of it was the renderer compiling: 18 shaders
  with the cut, and the shader of the table's box, which had cost those 0.14 s too. Now both are made ahead while VR is in another mode, a shader
  every tenth frame at most (`XrTableCutWarmup`, about 0.06 ms in a frame); nothing is made while VR is off. The rest is spread: up to 9 ms a
  frame, under the black of the walk's jump, and the model shows whole after about 20 frames. A small scene opens at once, without the black.
  Opened in the first seconds of VR, before the shaders are ready, the black lasts longer.
- **The limits of the parts** count from the place the 3D view looks at, up to each part's own limit: at Near and Medium the track stays as far
  out as at Far, which is 3 km from the eye, as before this task. The way to that place counts in steps of a quarter.
- **What is loaded stays** at the table within the user's distance, or 0.6 m of the room beyond the edge where that is more; nearer, the caches'
  own limits free it. A pan of 30 cm there and back at 1:500 on the test's terrain asked for 6 tiles at the start and 2 again on the way back
  before, and for none again now. A tile that is only kept does not show.
- **A typed distance** counts on Enter and on leaving the field. One outside the range becomes the nearest in it, and the field shows it.
- **The horizon's dip** is meant: the haze has the horizon's colour, which must reach down to where the land ends. Its step was rounded up, so
  the least dip was 2.9 degrees; it is now the nearest step of 0.02, and none for an eye lower than 0.01 of the reach (200 m at Far).
