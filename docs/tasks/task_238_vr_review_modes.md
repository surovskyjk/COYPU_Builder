# T-238 — VR review: the wrist panel, cab ride, walkthrough with teleport, the table-top model and measuring (client)

**Milestone:** P4.M4 Presentation and VR. **Depends on:** T-237 (`coypu_xr`, `XrRig`, `XrInput`, comfort,
`MockXRInterface`), T-233 Part B (`Origin`, float64 trainset poses). Part B needs Part A.
**ADRs:** 0026 §3 and §4 (review tools) and §8 (comfort); 0011 (a small panel in the world); 0007 (collision
from data the backend sent, as the heightfield is); 0019; 0001.
**Estimate:** Part A high, L, 8–10 h; Part B medium, M, 6–8 h.

## Context

D16 asks for review-only VR: a cab ride, a walkthrough with teleport, a table-top model, measuring, and markups
(T-239). ADR 0026 §4 decides how each works:
- **The wrist panel** sits on the left hand and is pointed at with the right hand's ray. It calls the same APIs
  the desktop does.
- **The cab ride**: the XR origin rides the lead car at the cab's eye point, and the head moves freely from there.
- **The walkthrough**: teleport with an arc to valid ground, and snap turns. Valid ground comes from ray casts
  against collision built from the displayed tiles and the nearby meshes, and that collision is used for
  pointing only.
- **The table-top**: the scene at 1:500 on a virtual table at waist height, turned, moved and scaled with both
  hands, and always level.
- **Measuring**: two points picked by the ray, with the distance and its horizontal and vertical parts from
  float64 positions.

## Deliverables

**Part A: the panel, the pointer, the cab and the walkthrough.**
- `client/addons/coypu_xr/`:
  - `wrist_panel.gd` (`XrWristPanel`) and `panel_ui.gd` (`XrPanelUi`, built in code): contract 1;
  - `xr_pointer.gd` (`XrPointer`): the right hand's ray, the panel hit and the scene hit (contract 2);
  - `pointing_collision.gd` (`XrPointingCollision`): contract 3;
  - `modes/cab_mode.gd` and `modes/walk_mode.gd`: contracts 4 and 5;
  - `teleport_arc.gd` (`TeleportArc`) and its arc and target visuals;
  - `XrRig` gains `CAB` and `WALK`, `set_mode` and `recentre()`.
- The scene's picking: a dispatcher `pick_ray(origin: Vector3, direction: Vector3) -> Dictionary` in `scene/main.gd`,
  injected into `coypu_xr`. It calls each layer's ray pick (`object_layer.pick`, `ContextPicker`, `context_tile.pick`,
  the junction picks and the structure meshes. Masts have no pointing collision today, and this task does not add one.) The hit is the nearest of the physics
  hit and the entity picks, so the desktop and VR resolve a hit to an entity the same way.
- Tests, new:
  - `client/tests/unit/test_wrist_panel.gd`, `test_teleport_arc.gd`, `test_cab_mode.gd`;
  - `client/tests/integration/test_vr_walkthrough.gd`.

**Part B: the table-top and measuring.**
- `client/addons/coypu_xr/`:
  - `modes/table_mode.gd` (`XrTableMode`) and `table_gesture.gd` (`TableGesture`, pure maths): contract 6;
  - `measure_tool.gd` (`XrMeasureTool`): contract 7;
  - the panel's Table and Measure entries;
  - `XrRig` gains `TABLE`.
- The world node: `main.world_node()` names the parent of every node `Origin` places (T-233), so the table-top
  can transform it.
- Tests, new:
  - `client/tests/unit/test_table_gesture.gd`, `test_measure_tool.gd`;
  - `client/tests/integration/test_vr_table.gd`.

## Contract

1. **The wrist panel.**
   - A `SubViewport` of 1 024 × 768 px on a 0.24 × 0.18 m quad, held above the left wrist (grip pose) and facing
     the head. It shows when the left palm faces the head (a dot product above 0.5), or when the left menu button
     toggles it.
   - The right hand's ray hits the panel's plane analytically. The hit becomes `InputEventMouseMotion` and
     `InputEventMouseButton` events pushed into the `SubViewport`, with the trigger as the left button.
   - **Controls:**
     - Play and Pause, speed down and up with the current rate (`PlaybackController`);
     - Station jump, with an on-panel number pad (contract 4 and 5 say what it does in each mode);
     - the viewpoint: Cab, Walk, and Table (Part B);
     - the tools: Measure (Part B) and Markup (T-239);
     - Recentre, and Leave VR;
     - a timing line with the last second's GPU and CPU p99, from `FrameTimingMonitor.live()`.
   - Texts go through `tr()` and numbers through `Fmt`.
2. **The pointer.**
   - `XrPointer.hit() -> Dictionary` returns `{position: PackedFloat64Array, normal: Vector3, entity_id, kind,
     distance}`, or an empty dictionary. The position is base-relative, through `Origin.render_to_base`.
   - The physics ray cast against the pointing collision gives the distance. `pick_ray` then resolves the entity
     the desktop would pick at that point.
   - The ray is drawn as a thin line to the hit, at most 200 m.
3. **Pointing collision.**
   - Static bodies, collision layer `pointing` only, built from data the client already holds:
     - the displayed terrain tiles, as a `HeightMapShape3D` or an analytic height-grid ray cast (the worker
       chooses and reports);
     - the track, corridor, structure and platform meshes within 300 m of the viewpoint, as trimesh shapes.
   - Each body is placed through `Origin`, under an identity node (`PointingSpace`) that is never scaled, and
     carries `entity_id` and `kind` as metadata.
   - Faces are prepared on a worker thread. The main thread spends at most 2 ms per frame on it.
   - (Amended 2026-12-18, as built in Part A: each mesh keeps the vertex and index arrays it uploaded as
     metadata (`MeshFaces`), because `Mesh.surface_get_arrays` is a GPU readback on Forward+, about 11 ms at
     the 99th percentile, and is never called per frame. What those arrays cost in memory is measured in
     Part B, criterion 9.)
   - Bodies beyond 400 m are freed.
4. **The cab ride** (`CAB`, enabled only while a run is bound; otherwise disabled with `xr.cab_no_run`).
   - Each frame the origin's transform is the lead car's body transform (float64, T-233 B), times the cab's eye
     offset (`CabCamera`'s rule), times the seat offset.
   - `recentre()`, also called on entering the cab, sets the seat offset so that the head is at the eye point and
     faces the direction of travel, in yaw only.
   - The train's motion is shown as it is, with the vignette of T-237.
   - In the cab, Station jump is `PlaybackController.seek_station`.
5. **The walkthrough** (`WALK`).
   - Teleport: the right thumbstick held forward (y above 0.7) shows the arc. The arc is a parabola from the aim
     pose at 8 m/s with g = 9.81 m/s², sampled every 0.05 s for at most 2 s, and each segment is cast against the
     pointing collision.
   - A hit is valid when its normal is within 30° of up and its kind is `terrain`, `corridor`, `structure`,
     `platform` or `context_ground`.
   - Release moves the origin so that the head's floor point lands on the target, with a 0.1 s fade. An invalid
     target shows a red arc and does nothing.
   - A teleport never changes the yaw.
   - Entering Walk from the cab puts the user on the ground 3.5 m to the right of the track at the train's
     station, facing along increasing stations. From the desktop, it puts the user below the desktop camera, on
     the ground.
   - In Walk, Station jump teleports to the same spot at that station.
6. **The table-top** (`TABLE`, Part B).
   - A table, a box with its top 1.2 × 0.8 m at 0.9 m above the floor, appears 0.6 m in front of the user, facing
     them. The model's focus is the world point shown at the table's centre. By default it is the head's ground
     point in the cab or walk, or the desktop view's centre.
   - On entering, `Origin.shift_to(focus)`. The world node's transform is
     `translate(table_top) · rotate_y(yaw) · scale(1 / denominator) · translate(−focus_render)`.
     - The scale's denominator defaults to 500, ranges from 100 to 20 000, and has panel presets 200, 500, 1 000,
       2 000 and 5 000.
     - While in Table, `XrRig` calls `Origin.follow` with the focus, not the head.
   - **`TableGesture`** (pure) maps grips to changes:
     - one hand's grip moves the focus by its horizontal motion times the denominator;
     - two hands' grips scale by the ratio of their horizontal distance, and yaw by the change in the angle of
       the horizontal vector between them, about their midpoint.
     - Pitch and roll are never changed. The model stays level.
   - **What is shown.** A placed node whose anchor lies farther from the focus than the footprint radius (the
     table's half-diagonal times the denominator, plus 256 m) is hidden. The granularity is the tile, which is
     accepted for the MVP.
   - Terrain and context stream for the head's position mapped into the world frame (the inverse of the world
     node's transform). So a head 0.6 m from the table at 1:500 asks for the LOD of 300 m.
   - The sun turns with the model's yaw. Its shadow distance follows the footprint.
   - The pointer casts in the world frame: its ray is mapped through the inverse of the world node's transform
     into the unscaled `PointingSpace`.
   - Leaving Table restores the world node's identity transform and shows every node again.
7. **Measuring** (Part B).
   - With Measure on, the trigger sets point A, then point B. A third press starts again, and the panel's Clear
     removes the measurement.
   - The points are float64 base-relative positions from `XrPointer.hit()`, drawn as markers placed through
     `Origin`.
   - The panel shows, through `Fmt` to the millimetre: the distance, its horizontal part, and the signed height
     difference H(B) − H(A), all computed in float64.
   - It works in Walk, Cab (the points stay in the world) and Table.

## Acceptance criteria

**Part A** (headless, with `MockXRInterface`, unless noted)
1. **The panel.**
   - Scripted rays at each control's centre trigger it: Play starts playback, the speed buttons change the rate,
     Leave VR leaves.
   - A ray outside the quad sends no event.
   - The panel shows when the palm faces the head, and hides otherwise.
2. **The cab.**
   - After `recentre()` with the head 0.3 m to the side and turned 40°, the head is at the eye point within 1 cm
     and faces the direction of travel within 1°.
   - During a 120 s run on the Kralupy fixture, with at least two origin shifts, the head stays within 1 cm of the
     eye point relative to the car body.
   - Without a run, Cab is disabled with its key.
3. **Teleport.**
   - On a synthetic flat terrain, the head's floor point lands within 1 cm of the target, and the yaw is
     unchanged within 1e-6 rad.
   - A 40° slope is invalid.
   - A bridge deck is valid.
   - An arc that meets a wall stops there.
   - The arc's samples equal the parabola's within 1e-6 m.
4. **Walkthrough** (integration).
   - A scripted 60 s walk with five teleports along the Kralupy line, including one about 15 km out, keeps every
     teleport target within 1 cm of its float64 truth.
   - The pointing collision's main-thread time is at most 2 ms per frame at the p99.
5. **Entities.** A ray at a mast resolves through `pick_ray` to the mast's entity id, the same as a desktop pick
   at that point.

**Part B**
6. **Gestures.**
   - Two hands moved apart by a factor of 2 halve the denominator.
   - Rotating the hands by 30° about their midpoint turns the yaw by 30° within 1e-9.
   - Hands at different heights never tilt the model: the world node's up axis stays vertical within 1e-6.
   - The denominator clamps to 100 and 20 000.
7. **The table.**
   - On entering, the focus lies at the table's centre within 1 mm in room space.
   - At 1:500, nodes beyond the footprint radius are hidden and those inside are shown.
   - The streaming viewpoint is the head mapped into the world frame within 1 mm.
   - Leaving restores every node and the identity transform.
8. **Measuring.**
   - In Walk, two hits on a synthetic plane about 15 km from the base point give the float64 distance within 1 mm, and
     its horizontal and vertical parts within 1 mm.
   - In Table at 1:500, the same within 50 mm.
   - An origin shift between A and B changes nothing.
9. **On the target PC, with the stereo mock** (recorded, not gated): the Kralupy route in Walk and Table, with
   the monitor's log in the report, and the memory the pointing collision's kept faces hold on Kralupy (F204).
   T-240 sets the gate.
10. **Mutants**, each killed by a named test:
    - a teleport that lands the XR origin, not the head, on the target;
    - a table gesture that applies pitch;
    - the streaming viewpoint taken in room space at 1:500;
    - measuring from `Vector3` (float32) positions instead of float64;
    - the cab seat offset recomputed every frame, so the head is pinned.

## Out of scope

- Markups (T-239).
- Editing in VR, and placing or moving objects (D16).
- Smooth locomotion beyond T-237's smooth turn.
- A per-pixel clip of the table's model; hiding is by tile.
- Measuring with snapping to vertices or edges.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- The client suite, isolated; `check_deps`; `check_strings.py`.
- The recorded runs of criteria 9 on the target PC, without a headset.

## Report back

- Deviations first; the terrain collision method chosen; the timings of criterion 4; the logs of criterion 9;
  the mutant table.
- **Verify first** (unconfirmed for Godot 4.7): pushing input into a `SubViewport` on a quad in XR; the
  physics engine's cost for trimesh shapes of corridor chunks; `HeightMapShape3D` with a cell size other than
  1 m.

## As built, Part A (2026-12-18)

The review accepted these readings of the contract:

- Streaming and level of detail follow `lod_viewpoint`, which in VR is the head.
- The desktop camera is given through `set_camera_source(view_camera)`.
- The pick dispatcher is `main.gd`'s `pick_ray`, over the static `pick_ray_in`, which a test runs without the
  scene.
- The pointing collision is on render layer 20. A ray cast in the frame a body is placed needs
  `PhysicsServer3D.body_set_state`.
- Recentre does nothing outside the cab. The panel's Table, Measure and Markup entries are disabled until their
  parts land.
- `FrameTimingMonitor.live()` walks every sample (F204).

## As built, Part B (2026-12-19)

The review accepted these readings of the contract:

- The table is 1.2 × 0.8 m at 0.9 m. The footprint is half the table's diagonal times the scale, plus 256 m.
- The room is laid at the view origin, so the scaled frame keeps float32 precision.
- A measure stays until Clear and is cleared on leaving VR. Distances are measured in float64.
- `stream_camera()` feeds the terrain, the context and the drawn tracks.
- Criterion 9 on the simulated stereo view (2064 × 2208 at 90 Hz) of Kralupy: the walk's 99th percentile 7.19 ms
  with no frame over 22.2 ms; the table's 7.08 ms. The pointing collision keeps 15.08 MiB in 219 sets (F204).
- The Czech manual's chapter 30 gains "Model na stole" and "Měření", for the user's review.
- The table-top's limits are F227.
