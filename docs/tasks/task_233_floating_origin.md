# T-233 — The floating origin: tile-local wire data, the render origin and re-placing nodes (protocol and client)

**Milestone:** P4.M4 Presentation and VR (its first task). **Depends on:** Phase 3 on master (T-166 B2's
base-point refetch, T-191's `object.instances`, T-195's structure meshes, T-197's swept meshes, T-187's junction
meshes). Part B needs Part A.
**ADRs:** 0026 §3 (the floating origin; it amends 0004 and replaces 0011's decision 4), 0004, 0007, 0001.
**Estimate:** Part A high, L, 8–10 h; Part B high, L, 8–10 h.

## Context

ADR 0026 §3 fixes precision at the camera, not in the data. Today every node the client draws sits in Godot
axes relative to the project base point. Eighteen kilometres out, float32 steps by about 2 mm. The view
transform is also computed in float32, so vertices jitter as the camera moves. In a headset at 1:1 both show.

The decision:
- `Origin` gains a float64 **render origin** `O`. Every drawn position is `p − O`, computed in float64 and only
  then narrowed to a `Vector3`.
- Nodes in the world are **placed through `Origin`** from a float64 anchor, and `Origin` keeps a registry of
  them. When `O` moves, every registered node is re-placed in the same frame.
- **Per-frame evaluators** (the trainset, the cameras, handles, overlays) interpolate in float64 and subtract
  `O` themselves.
- `O` **follows the viewpoint**: once the viewpoint is more than 1 024 m from `O`, `O` jumps to it, rounded to
  whole metres.
- **Wire data is tile-local.** Every float32 position the client places must be relative to a float64 origin
  that comes with it.

What the code does today:
- Terrain tiles, context tiles, track chunks, corridor chunks, junction meshes, structure meshes and swept
  meshes (`generator.mesh`'s `SweptMeshChunkDTO.tile_origin`) already carry float64 origins.
- **`object.instances` does not.** Its transform rows hold translations relative to the base point
  (`placement_views.instances`).
- `Origin.from_godot` returns a `Vector3` of (E, N, H), which loses about 6 cm to float32 at Křovák magnitudes (about 1 000 km, where the float32 step is 6.25 cm).
  `Origin.plan_of` is the float64 exception.

This task is the precondition of the XR tasks (T-237 onwards), and of T-234 and T-235, which add nodes to the
world. Run it early: every feature that places nodes after it follows the rule from the start.

## Deliverables

**Part A: the wire rule, tile-grouped instances, the render origin and the static streamed layers.**
- `backend/packages/protocol/src/coypu_protocol/messages.py`: `InstanceGroupDTO` gains `tile` and `origin`
  (contract 1). The method docs of `object.instances` say what the rows are relative to.
- `backend/packages/server/src/coypu_server/placement_views.py`: `instances` groups by `(mesh_key, tile)`, with
  rows relative to the group's origin.
- `backend/tests/test_wire_tile_local.py`, new: the audit of contract 2. Its table classes `object.preview`,
  `generator.preview`, `junction.preview`, `design.preview` and the PI rows of `design.get` as `table`.
- `client/addons/coypu_core/core/origin.gd`: the render origin, placing, the registry and shifting
  (contract 3). The existing functions keep their meaning.
- `client/addons/coypu_viewport/scene/terrain/*`, `scene/context/*`, `scene/track/*`, `scene/basemap/*`, and the
  corridor surface and earthworks nodes: placed through `Origin`.
- `client/addons/coypu_library/object_layer.gd`: uses the backend's tile and `origin` per group, and drops its own
  regrouping (`floori(row[3] / TILE_M)`). `transforms_of`, `centre_of`, `rows_of`, `pick` and the markers add the
  group origin. This is the minimum the wire change needs. Part B moves the layer onto `Origin.place`.
- `client/scene/main.gd`: `world_node()`, one Node3D under the SubViewport. It holds every layer, editor and overlay
  that `Origin` places; the layers are added to it, not to the SubViewport (contract 3.4).
- `client/tests/unit/test_origin.gd`, extended; `client/tests/unit/test_origin_registry.gd`, new.
- `docs/data-contracts/`: the page that documents `object.instances`; the page on coordinates gains the
  tile-local rule.

**Part B: everything else that draws, per-frame evaluation, picking, following, and the proofs.**
- Placed through `Origin`:
  - the object layer, swept meshes, structure meshes and the junction layer;
  - ghosts and previews: place, array, rule ghost, PI and VPI drags;
  - gizmos and handles, object pins and 3D labels. The screen-space overlays (IssueOverlay, PlanAnnotations,
    JunctionPlanMarks) project `Origin.local_of(…)` through `unproject_position`. LimitBands draws the profile strip by
    station and has no world position.
- Per-frame evaluators in float64:
  - `TrainsetKinematics` and `TrainsetNode`;
  - the camera rigs (orbit, wayside, cab, plan);
  - anything else that builds a world position each frame from a table.
- `client/addons/coypu_core/domain_mirror/alignment_table.gd`: `position64_at` (contract 4); `position_at` keeps its
  signature.
- Picking: `ContextPicker` and every place that turns a hit into (E, N, H) or into a request position, via
  `Origin.render_to_base` and `Origin.from_render`.
- `client/addons/coypu_viewport/cameras/camera_manager.gd`: calls `Origin.follow` once per frame (contract 5), and
  gains `follow_enabled: bool` (contract 5). `auto_shift` is switched on.
- Tests, new:
  - `client/tests/integration/test_origin_follow.gd`: the generic follow test;
  - `client/tests/integration/test_origin_jitter.gd`: the precision test, about 15 km out;
  - `client/tests/unit/test_trainset_far.gd`.
- ADR 0026 is not edited. A node kind that cannot follow the rule is reported, not exempted silently.

## Contract

1. **`object.instances` (Part A).**
   - `InstanceGroupDTO` gains:
     - `tile: tuple[int, int]`: the 512 m context tile (`context.tile_of`) of the group's objects;
     - `origin: tuple[float, float, float]`: Godot axes relative to the base point, the same origin
       `context.tile` gives for that tile.
   - Groups are keyed by `(mesh_key, tile)`, sorted by `mesh_key`, then by `tile`.
   - The `transforms` rows stay float32 `[R | t]`, with `t` relative to the group's `origin`.
   - The `tile` request parameter keeps its meaning.
   - Both fields have defaults so old fixtures decode. The server always fills them.
2. **The wire audit (Part A).** `test_wire_tile_local.py` holds a table `DISPLAY_PAYLOADS`. It names every
   method whose result carries float32 world positions in a blob, and how each is anchored:
   - `tile_origin` (per chunk), `origin` (per group or tile), or `table` (frame and run tables, the documented
     exception of ADR 0026 §3);
   - `none` (no world position) or `f64` (float64, base-relative). The preview, ghost and handle methods are class
     `table`, bounded by ADR 0026 §3's static error: `object.preview`, `generator.preview`, `junction.preview`,
     `design.preview` and the PI rows of `design.get`. Every Phase 4 method that returns blobs adds its row; T-235's
     `camera_path.bake` is `f64`.
   - a method in the method table that returns blobs and is missing from the table fails the test, so a new
     display method must be classified.

   On the Kralupy fixture, extended in the test with one object, one junction, one structure and one swept
   generator at the far end, about 15 km from the base point: every value of every position blob of every
   `tile_origin` or `origin` method is at most 1 024 m in magnitude.
3. **`Origin` (client, `coypu_core`).** All new values are float64 scalars or `PackedFloat64Array`s in Godot axes
   relative to the base point, unless the name says otherwise.
   1. `render_origin() -> PackedFloat64Array`: `O`, `[0, 0, 0]` until the first shift.
   2. `local(x: float, y: float, z: float) -> Vector3` and `local_of(p: PackedFloat64Array) -> Vector3`: `p − O`,
      subtracted in float64 and then narrowed.
   3. `render_to_base(v: Vector3) -> PackedFloat64Array` is `v + O` in float64. `from_render(v: Vector3) ->
      PackedFloat64Array` is (E, N, H), in float64. Picking and readouts use these.
      `from_godot` and `to_godot` keep their meaning and their goldens.
   4. **Placing:**
      - `place(node: Node3D, anchor: PackedFloat64Array) -> void` sets `node.position = local_of(anchor)` and
        registers the node. Its basis and scale are left alone. Calling it again updates the anchor.
      - `unplace(node: Node3D) -> void` removes the node from the registry. A node that leaves the tree is
        removed by itself; the registry holds no strong reference.
      - A placed node sits under the world node, `main.world_node()`. The parent chain up to the world node has an
        identity transform; only the world node may be transformed (T-238's table-top is the one case). `place`
        asserts it in debug builds.
   5. **Shifting:**
      - `follow(viewpoint: Vector3) -> bool`: `viewpoint` is in render space. When `auto_shift` is true and
        `viewpoint.length() > SHIFT_DISTANCE_M`, it calls `shift_to` with `render_to_base(viewpoint)` and
        returns true.
      - `shift_to(x: float, y: float, z: float) -> void` rounds each component to whole metres, sets `O`,
        re-places every registered node, then emits `origin_shifted(delta: Vector3)`. The delta is new `O`
        minus old `O`, whole metres, so exact in float32.
      - Listeners that keep render-space state, such as an orbit pivot, a drag start or a measuring point,
        subtract `delta` in their handler.
   6. `const SHIFT_DISTANCE_M := 1024.0`; `var auto_shift := false` (Part A), set true by Part B.
   7. A moved or cleared base point (`base_point_changed`) resets `O` to zero, after the refetch the scene already
      does.
4. **Float64 evaluation (Part B).**
   - `AlignmentTable.position_at(station: float) -> Vector3` keeps its signature. `AlignmentTable.position64_at(station:
     float) -> PackedFloat64Array` interpolates the row positions in float64: the float32 values widened, the weights in
     float64. `TrainsetKinematics` and the rigs use `position64_at`.
   - `TrainsetKinematics` poses each car from `position64_at` and `Origin.local_of`. The cab rig inherits that.
   - The orbit, wayside and plan rigs keep their pivot in base-relative float64 and derive the camera's render
     position each frame.
5. **Who calls `follow`.**
   - On the desktop, `CameraManager` calls it once per frame, after the active rig has updated, with the active
     camera's render position.
   - Its `process_priority` makes it the last `_process` of the frame, so a shift lands before drawing.
   - `CameraManager.follow_enabled: bool` (default true) turns the desktop call off. It is the only API this task adds
     to `CameraManager`.
   - In VR, T-237's rig calls `Origin.follow(xr_origin.position + xr_origin.basis * camera().position)` instead, and
     `follow_enabled` is false.
   - Rigs and listeners follow through `origin_shifted`.

## Invariants

- ADR 0001: the client computes no geometry. Subtracting `O` and interpolating a baked table are placement,
  as before.
- ADR 0004: float64 in the domain, float32 tile-local on the wire. Frame and run tables stay float32 relative to
  the base point; their static error is documented in ADR 0026 §3.
- The base point stays fixed for a project: the first import sets it, and only that import's undo clears it (T-166 B2).
  There is no command to move it, and nothing re-bakes automatically.

## Acceptance criteria

1. **Wire (Part A).**
   - The audit of contract 2 passes and lists every display method.
   - `object.instances` on the extended fixture returns groups split by tile, with rows whose translations are
     at most 1 024 m.
   - A golden test of one far object compares the client-side world position, `origin + t` in float64, with
     the object's backend position within 1e-4 m (a float32 `t` at up to 1 024 m has a half-ULP of 6.1e-5 m).
2. **Registry (Part A).**
   - `shift_to(1500.4, 0, −1500.6)` moves `O` to (1500, 0, −1501) and emits `origin_shifted` once.
   - It re-places 2 000 registered nodes in at most 2 ms, measured through `client/tests/helpers/timing_budget.gd`
     (median within budget, 90 % within 1.5×, `COYPU_TIMING_SCALE`), headless.
   - A freed node is gone from the registry.
   - Placing a node whose parent chain to the world node is not the identity fails the debug assertion.
3. **Static layers (Part A).** With the Kralupy terrain, context and track loaded, after `shift_to` to a point
   10 km along the line, every terrain, context, track and corridor node keeps its world position plus
   `delta`. Checked as `node.global_position + delta` against the position before, within 1 mm.
4. **The follow test (Part B).**
   - `test_origin_follow.gd` loads the Kralupy scene with objects, a structure, a junction, a swept generator, a
     trainset mid-run, the issue overlay and a ghost.
   - It sweeps the camera 6 km along the line with `auto_shift` on and records every `VisualInstance3D` under the
     world node, relative to the camera, before and after each shift.
   - Every node keeps its camera-relative position within 1 mm, and at least five shifts happen.
   - A node placed by setting `position` directly, without `Origin`, fails it. The test proves this with a
     deliberately rogue node.
5. **The jitter test (Part B).** At about 15 km from the base point, along the line, with `O` following:
   - every vertex of the track and object meshes within 1 km of `O` is within 0.25 mm of its float64 position;
   - a vertex's view-space position, computed with the engine's `Transform3D` maths (float32 in the standard
     build, the stand-in for the GPU's), moves by less than 0.25 mm between consecutive frames of a smooth
     camera move at 30 m/s, after the camera's own motion is removed.

   The same measurement with `auto_shift` off fails both bounds, which shows the test is sensitive. (The
   frame bound was 0.1 mm: one float32 ulp at the shift distance of 1024 m is 0.122 mm. Amended 2026-12-15, F159.)
6. **Picking (Part B).**
   - A pick on a mast about 15 km out returns its (E, N, H) within 1 mm through `from_render`.
   - A placement request built from a hit sends float64 positions that equal the hit's base-relative position
     within 1 mm, before and after a shift.
7. **Trainset (Part B).** A trainset about 15 km out matches T-112's golden `shared/golden/trainset_chain.json` poses
   within 2 mm in render space, the float32 station table's resolution there (ADR 0026 §3). Its world pose
   after a shift equals the float64 kinematics' within 0.1 mm. (Amended 2026-12-15, F159.)
8. **No regressions.** The capture scenarios look the same, since `O` is zero near the base point. The client
   suite and the backend suite pass.
9. **Mutants**, each killed by a named test:
   - `follow` measures from the base point instead of from `O`;
   - `shift_to` without rounding;
   - re-placing skipped for one node kind (objects);
   - `render_to_base` without adding `O`;
   - `object.instances` rows left relative to the base point;
   - `TrainsetKinematics` narrowing to `Vector3` before subtracting `O`;
   - the orbit pivot not following `origin_shifted`.

## Out of scope

- The XR rig and VR (T-237 onwards); this task gives them `follow` and the registry.
- Frame and run tables in float64 on the wire. They are the documented exception.
- Automatic base-point rebasing (rejected in ADR 0026).
- Physics bodies other than the pointing collision of T-238 A.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- The full backend suite and the client suite, isolated.
- Ruff and ruff format, `check_deps`, `gen_protocol_docs --check`.
- The CR-byte check and the local-path scan.
- The capture scenarios in both presets, each picture looked at.

## Report back

- Deviations first, with every file edited outside Deliverables.
- The audit table of contract 2 as committed.
- The timings of criterion 2 and the jitter numbers of criterion 5, with `auto_shift` on and off.
- The mutant table.

## Part A outcome (2026-12-15)

Landed with batch P4-1 (51ae4aa):
- `InstanceGroupDTO` gains `tile` and `origin`. Every `origin` and `tile_origin` method stays within 1 024 m of
  its origin on Kralupy at about 15 km; the largest is 552.81 m (`structure.mesh`).
- `Origin` holds the render origin, the registry, `place`, `follow` and `shift_to`. The debug check of a node's
  parent chain runs when the node enters the tree. Terrain, context, track, corridor and sleeper nodes are placed
  from float64 anchors.
- The LOD and the basemap labels read the camera through `Origin.render_to_base` (F149). `auto_shift` stays off.
- Left for Part B: the picking precision and the registry of the object layer's group nodes (F150).
