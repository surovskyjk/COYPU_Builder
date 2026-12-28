# COYPU Builder client (Godot 4.7)

Typed-GDScript Godot project: UI, 2D/3D viewports, cameras, playback and tools. All geometry comes from the
backend as baked tables (ADR 0007); the client never computes alignments itself.

<!-- addons:begin -->
```
addons/coypu_core/  (depends on nothing): core/ domain_mirror/ ipc/ playback/
    autoloads (Backend, Session, Origin, EventBus), IPC, the domain mirror, the timeline state and the
    trainset kinematics.
addons/coypu_viewport/  (depends on coypu_core): cameras/ playback/ scene/ view/ view_modes/
    cameras, the 3D scene (terrain, track, vehicles, context, gizmos, world), the playback controller, view
    capture and the view-mode materials.
addons/coypu_shell/  (depends on coypu_core, coypu_viewport): assets/ settings/ ui/
    the UI (shell, ribbon, docks, presets, themes, dialogs, panels, widgets), the user preferences and the
    icons.
scene/
    main.tscn and main.gd: the composition root. project.godot sits beside them.
tools/
    capture/ (T-125 scripted screenshots); (Phase 2) placement_tool, snapping, ghost_preview, plan_view.
tests/
    gdUnit4: unit/, integration/, helpers/ (see below).
```
<!-- addons:end -->

Open with `tools\godot\Godot_v4.7.2-stable_win64.exe --path client --editor` after `tools\install_godot.ps1`.

## Autoloads (`addons/coypu_core/core/`)

Four singletons, in the order `project.godot` registers them:

- **`Origin`** — the Project Base Point and the domain (E, N, H) ⇄ Godot axis mapping (ADR 0004). It does
  *not* transform incoming geometry — the backend already maps everything it sends into Godot axes
  relative to the base point, so re-mapping here would double-apply the transform (ADR 0001). It exists
  so the client has one place that knows the convention: readouts, the inspector and (later) picking map
  a Godot position *back* to (E, N, H) through `Origin.from_godot`, pinned to the backend by
  `shared/golden/origin_mapping.json`.
- **`EventBus`** — typed cross-cutting signals only, no logic, no state. UI and tooling that need to react
  to backend/session changes without depending on `Backend`/`Session` directly listen here.
- **`Backend`** — owns the one `IpcProcessSupervisor` and one `IpcWebSocketClient` and is the only object
  that talks to them. `state()` walks `DISCONNECTED → SPAWNING/CONNECTING → HANDSHAKING → READY`, with
  `RECONNECTING` (backoff 1/2/4/8/10 s, then `FAILED` in spawn mode; unlimited in attach mode, since the
  developer may be restarting the backend under a debugger) on any lost connection. `request()` is a
  coroutine that always resolves — a dead connection or a timeout comes back as a synthetic `err`
  envelope (`E_DISCONNECTED` / `E_TIMEOUT`) rather than hanging forever.
- **`Session`** — the client's read-only mirror of backend document state: project identity and alignment
  summaries from `project.get`/`project.new`/`import.landxml` (T-103); alignment/run table caches, the
  vehicle catalogue, the entity registry and layer state from `alignment.frame_table`/`run.get`/
  `catalogue.vehicles`/`import.coypu` (T-115). Every `fetch_*` method is a coroutine that always
  resolves — `null`/`false` plus `EventBus.backend_error` on failure — and caches its result by id, so a
  repeat fetch with the same parameters never round-trips twice.

`addons/coypu_core/core/cli_args.gd` (`CliArgs`, not an autoload) parses the arguments after `--` on the command line:
`--attach`, `--backend-url`, `--project`, and (T-125) `--capture`, `--capture-out`. There is no token argument (T-126).

## Domain mirror (`addons/coypu_core/domain_mirror/`)

ADR 0007: the backend bakes dense tables once per command; the client interpolates them at 60 Hz without
ever calling back. These four objects are the client's only source of per-frame geometry and kinematics —
nothing else in the client computes an alignment, evaluates a clothoid or recomputes cant roll.

- **`AlignmentTable`** (`alignment_table.gd`) — mirrors one `alignment.frame_table` response: the
  non-uniformly spaced station grid `domain/sampling.py: bake_stations` produces (a uniform grid merged
  with every geometric key station, refined by chord error near curves), plus its position/rotation/roll/
  pitch/cant/curvature/gradient/elevation/segment_index columns. `sample(station)` binary-searches to the
  bracketing rows (`index_of`, with a forward-walk cache since callers overwhelmingly query increasing
  stations) and interpolates: linearly for scalars and position, `Quaternion.slerp` for rotation — never a
  linear/Euler blend — and takes the lower row's `segment_index` since it's a category, not a quantity.
  `position_at(station)` is the camera-follow hot path: it returns a bare `Vector3` and never allocates a
  `FrameSample`. Out-of-range queries clamp to the first/last row rather than extrapolating. Pinned to
  `shared/golden/frame_eval.json`.
- **`FrameSample`** (`frame_sample.gd`) — the plain value object `AlignmentTable.sample` returns: station,
  position, rotation and the scalar track properties at that station.
- **`RunTable`** (`run_table.gd`) — mirrors one `run.get` response: a kinematics run already resampled
  server-side onto a uniform time grid, so there is no time blob and no search — `t = i · dt` reconstructs
  the row index directly, then lerps with the next row. A dwell (flat station, zero speed) needs no special
  case; the lerp between two equal-ish rows is itself flat. Force columns
  (`f_traction`/`f_braking`/`f_resistance`) are absent from the table, not zero-filled, when the source run
  carried none — check `has_forces()` before calling `traction_at()`. Pinned to
  `shared/golden/run_table.json`.
- **`EntityRegistry`** (`entity_registry.gd`) — a flat `entity_id -> (kind, data)` store for whatever the
  backend attaches to the scene (trainsets, stops, gizmos, …); pure bookkeeping, no scene nodes.
- **`LayerState`** (`layer_state.gd`) — visibility/opacity per layer id plus a `layer_changed` signal; pure
  state with no rendering of its own. T-142 builds the layers panel on top of it; T-121 (track) and T-135
  (terrain) subscribe to apply visibility to their rendering.

Positions and rotations on the wire are already base-point-relative and in Godot axes (ADR 0004) — none of
the above ever routes them through `Origin`, which would double-apply the mapping.

## Track scene (`addons/coypu_viewport/scene/track/`)

T-121: the first geometry the client actually renders — two swept rails plus a ballast prism per chunk
(T-120's `alignment.track_mesh`) and one `MultiMesh` sleeper field per chunk, placed by the client itself
since per-instance placement is evaluation (ADR 0007).

- **`TrackCorridor`** (`track_corridor.gd`) — owns every chunk of one alignment. `build(alignment_id,
  table)` pages through `alignment.track_mesh` by `chunk_index` — **never** `chunk_index: null`: the full
  Kralupy corridor's all-chunks response is 24.62 MB against `IpcWebSocketClient.INBOUND_BUFFER_SIZE`
  (16 MiB), one frame the client cannot receive (F17). How many pages there are is the backend's to say
  (F18): `build` first calls `Session.fetch_track_mesh_chunks`, which sends `alignment.track_mesh` with
  `metadata_only: true` and gets back every chunk's info with no blobs (about 36 KB for Kralupy), then pages
  over the distinct `chunk_index` values it was returned. The client holds no chunk-count formula, so a
  backend that chunks differently can never leave it with a silently truncated corridor;
  `CHUNK_LENGTH_M` is only the length requested from the backend. Each page's three surfaces
  (`TrackChunk`) plus its `SleeperField` share one wrapper `Node3D` so `update_lod(camera_position)` can
  hide a whole chunk (beyond `CHUNK_LOD_FAR_M`) or just its sleeper field (beyond `SLEEPER_LOD_NEAR_M`) in
  one write — distance-based visibility, not decimation; T-120 emits a single detail level.
  `set_visible_layer` (self-wired to `EventBus.layers_changed` / `LayerState`'s `"track"` layer) toggles
  the whole corridor.
- **`TrackChunk`** (`track_chunk.gd`) — one `(chunk_index, surface)` mesh: a `Node3D` wrapping a child
  `MeshInstance3D` built from the matching `vertices_<i>_<surface>`/`normals_<i>_<surface>`/
  `uvs_<i>_<surface>`/`indices_<i>_<surface>` blobs via `surface_from_arrays`. **The tile origin goes on
  this node's own `position`; the vertices go into the mesh unchanged** — that is the whole of ADR 0004 on
  this side, and folding the origin into the vertices (or the wrapper it sits under) would reintroduce
  exactly the float32 shimmer tile-local rendering exists to prevent.
- **`SleeperField`** (`sleeper_field.gd`) — a `MultiMeshInstance3D`; `populate()` places one box instance
  per station across a chunk's span, transform taken straight from `AlignmentTable.sample()` so cant roll
  and gradient pitch come along automatically, offset down the frame's own up axis so the sleeper top
  meets the rail foot. Tile-local exactly like `TrackChunk`: instance positions have the field's own
  `tile_origin` subtracted before `set_instance_transform`, never left in.
- **`TrackMaterials`** (`track_materials.gd`) — three cached placeholder `StandardMaterial3D`s (rail,
  sleeper, ballast), distinguishable by albedo/roughness only. T-144's view modes replace these.

## Terrain scene (`addons/coypu_viewport/scene/terrain/`)

T-135 Part A: the terrain the backend serves as 129 x 129 heightfield display tiles (T-132) at five levels of
detail, streamed around the active camera. ADR 0007's addendum makes the client responsible for connecting
those heights into triangles; every ground *query* still goes to the backend's analysis surface.

- **`TerrainLod`** (`terrain_lod.gd`) — pure static `select_tiles(camera, lists)`: a quadtree from every
  level-4 tile down to level 0. A tile is replaced by its children while the camera is closer than
  `1.5 × edge_m` to its x-z bounding box (`split_factor` 1.5). Only listed children are kept, a parent with no
  listed child stays, and holes are never filled. The result is nearest first, ties by `(level, ix, iy)`.
- **`HeightfieldMesh`** (`heightfield_mesh.gd`) — pure static `build(heights, edge_m, skirt_m)` returning the
  `vertices`/`normals`/`uvs`/`indices` arrays. Vertex `(r, c)` is at `x = c·edge/128`, `z = −r·edge/128`,
  `y = heights[r·129 + c]`; quads with a NaN corner are omitted; normals come from central differences; UVs put
  the north-west corner at v = 0; each edge has a skirt `max(0.5, edge/64)` m deep so cracks between levels
  never show sky. Triangles are clockwise seen from above, which is Godot's front face. It runs on a worker thread.
- **`TerrainTile`** (`terrain_tile.gd`) — one tile node, placed at its `tile_origin` (ADR 0004, never folded
  into the vertices) with one `MeshInstance3D`. The `ArrayMesh` is made on the main thread; the material is one
  shared neutral grey-green `StandardMaterial3D` until T-135 Part B adds imagery.
- **`TerrainField`** (`terrain_field.gd`) — the scene. `_process` selects tiles, queues the missing ones and
  attaches at most 2 finished tiles per frame; it never sends a request. One paging coroutine lists the five
  levels (4 down to 0) and fetches the queue one `terrain.tile` at a time, nearest first. Builds run in
  `WorkerThreadPool` tasks (arrays only, never the scene tree). `E_BUSY` backs off 0.1 s, doubling to 2 s.
  `E_NOT_FOUND` re-lists, and the old tiles stay on screen until their replacements are attached. An LRU
  keeps 256 built tiles. A cached tile is shown only while it is selected, or while the selected tiles over its
  area are not all attached yet, so a coarse tile never covers finer ones that are already shown. An empty listing
  frees every tile. The `"terrain"` layer (`Session.layers()`, "Terrain") hides the whole field.
  Call `relist()` after a terrain import (T-136).
- **`Session.fetch_terrain_tiles(level)` / `fetch_terrain_tile(level, ix, iy, revision)`** — return the
  `IpcEnvelope` as the backend answered it, with no cache; `E_BUSY` and `E_NOT_FOUND` are the caller's to handle.
- **Draped imagery is BC1 (T-144 A, F48).** `TerrainMaterial.decode_job` compresses the albedo on the worker,
  after its mipmaps are made and once its blobs are validated, to `COMPRESS_S3TC`; it measures about 1.17 MiB less per
  draped 512 px tile than RGBA8 with mipmaps, about 8:1. When the build cannot compress it (a standard export template
  returns `ERR_UNAVAILABLE`), the drape stays uncompressed, the first refusal is latched so later tiles skip the call,
  and the field reports "Draped imagery is not compressed in this build." once on the status bar. The seams are
  `TerrainMaterial.force_uncompressed` and `compress_seam`.

## View modes and rendering (`addons/coypu_core/domain_mirror/view_state.gd`, `scene/main.gd`)

T-144 A: how the 3D view draws the scene, and its anti-aliasing. The view and its settings touch the 3D `SubViewport`
of `UiShell.world_root()` only, never the root window, so the UI stays crisp.

- **`ViewState`** (`addons/coypu_core/domain_mirror/view_state.gd`) is pure state, owned by `Session.view()`. Its `mode`
  (`realistic`, `wireframe`, `xray`, `diagnostics`), `quantity` and `scale` emit `changed`, which `Session` forwards as
  `EventBus.view_changed`. A mode no part has built yet is accepted, and the scene draws it as Realistic.
- **The Mode menu** (`view.mode`, the ribbon's View group) lists Realistic, Wireframe, X-ray and Diagnostics as radio items, then the Diagnostics quantity and scale; its label shows
  the current mode and " ▾", and the button keeps the width of its widest label, of all four modes. Choosing an item sets
  `Session.view()` and is saved in `settings.cfg`, section `[view]`. **V** cycles the offered modes (`shell_view_mode`,
  routed through `UiShell`, so it is off in a text field, under an open dialog or while the menu is open). A saved mode the
  menu does not offer yet is restored as Realistic.
- **X-ray and the terrain opacity (T-144 B, F55).** X-ray is see-through terrain around the view's focus. Every terrain
  shader (the drape, the boundary material, the neutral placeholder) and the sleepers' shader are alpha-hash only: they
  write `ALPHA` with `ALPHA_HASH_SCALE`, with `render_mode depth_draw_opaque` and no blend, so tiles and skirts overlap and
  the track draws through the dither. `TerrainMaterial.XRAY_CODE` holds the zone: a vertical cylinder centred on the focus,
  horizontal in world space, with radius `R = clamp(0.6 × camera-to-focus distance, 40 m, 1500 m)`. Inside `0.75 R` the alpha
  is 0.25; it rises smoothly to 1 at `R`. Under MSAA the see-through shaders use alpha-to-coverage (`render_mode ..., alpha_to_coverage`, no `ALPHA_HASH_SCALE`); with MSAA off they use alpha hash. The flavour is switched by `main.gd`'s `apply_render_to` (T-144 B review item 3), and in X-ray the terrain tiles cast no shadow. The focus is the rig's `focus_point()`: the orbit's look-at point, the wayside's
  damped look-at point, or the cab's eye (the camera's own position).
- **Global shader parameters.** `main.gd` registers `xray_on`, `xray_focus`, `xray_radius` and `terrain_opacity` once per
  process with `RenderingServer.global_shader_parameter_add` (at runtime, so the project file is not touched). It sets the
  three x-ray values every frame from `CameraManager.focus_point()`, the active camera and `Session.view()`, and
  `terrain_opacity` when the Terrain layer changes. No material is written per tile.
- **The terrain opacity slider** is under the Layers tree (`layers_panel.gd`, 0 to 100 in steps of 5, FOCUS_NONE). It writes
  `Session.layers().set_opacity("terrain", v / 100)`, is saved in `[view]` as `terrain_opacity` when the drag ends, and is
  restored at start. At 0 % the terrain field is hidden (`visible = false`), so it draws nothing.
- **The sleepers** fade with the ground in X-ray only, through `SleeperField.fade_material()`; the rails and the ballast keep
  their look.
- **Capture.** `xray.json` (synthetic Kralupy imports) has the cutting from above in Realistic and in X-ray, the cab in both,
  the terrain at 50 %, and a cab perf block in X-ray; `xray_perf_realistic.json` is the Realistic perf block, since a scenario
  holds one perf block. A shot or the perf block may set `terrain_opacity` (0 to 100; every block states it, default 100).
- **Wireframe.** `main.gd`'s `_enter_tree` switches `RenderingServer.set_debug_generate_wireframes(true)` on before
  the scene builds a mesh. That call matters only to the Compatibility renderer: under Forward+ it does nothing and costs
  nothing, so it stays as insurance for a Compatibility build. In Wireframe the 3D viewport's `debug_draw` is
  `DEBUG_DRAW_WIREFRAME`; in every other mode it is `DEBUG_DRAW_DISABLED`. The root window is never touched.
- **Diagnostics (T-144 C).** The Mode menu's Diagnostics colours the rails and the ballast by curvature, cant or gradient
  (`addons/coypu_viewport/scene/track/diagnostics.gd`, `TrackDiagnostics`), as a ramp over the line's own range (Ramp) or as bands against the
  limits of the drawn alignment's mode (Limits). The baked frame table's three columns go into one `FORMAT_RGBAF` texture,
  4096 texels to a row, the station in the alpha channel; the shader finds a station's row by a binary search over it,
  because the table is not uniform (key stations and chord-refined curves add rows). `TrackDiagnostics.value_at` and
  `row_at` are the CPU twins the tests check. The palette is one 256 × 3 texture made by `ramp_colour`, and the legend
  (`addons/coypu_shell/ui/view/diagnostics_legend.gd`) reads the same function. Sleepers are hidden in Diagnostics, and the terrain is drawn in
  greyscale through the global `diagnostics_on`. Settings, "Diagnostics limits", holds one block per mode in `[diagnostics]`
  (`<mode>_cant_mm`, `<mode>_min_radius_m`, `<mode>_gradient_permille`); 0 means no limit. The curvature palette is blue
  where κ < 0 and red where κ > 0. The legend names the sides by the coordinate docs (κ > 0 is a left turn).
  The capture scenario `diagnostics.json` shoots the six quantity and scale pairs on the synthetic Kralupy imports.
- **Wiring.** `main.gd`'s `wire_view(viewport, shell)` applies the view and the render settings to the 3D viewport at once,
  and again on each change, through a small `ViewWire` node that the viewport owns, so nothing stays connected to a freed
  viewport.
- **Anti-aliasing.** Settings, "Rendering": MSAA Off, 2×, 4× (the default) or 8× sets the 3D viewport's `msaa_3d`;
  "Temporal anti-aliasing" (off by default, and off in VR) sets `use_taa`. Both are saved in `[render]` and applied at
  once, through `main.gd`'s `apply_render_to`.
- **Capture.** A shot may set `view_mode` (before the shot), `msaa` (for that shot only, then restored) and `dialog: "view_mode_menu"` (the Mode menu opened in code, with no OS input). The manifest records `view_mode` (the mode the
  viewport draws), `msaa_samples` (0, 2, 4 or 8) and the texture, buffer and video memory of each shot.

## Vehicle scene (`addons/coypu_viewport/scene/vehicles/`)

T-122: the procedural consist the trainset chain (T-123) will pose. Phase 1 renders every car as boxes and
cylinders sized from its `CarSpecDTO`; `CarSpec.mesh` stays `null` until Phase 2's glTF loading.

- **`TrainsetNode`** (`trainset_node.gd`) — an ordered set of `Car`s built from one `TrainsetDTO`.
  `build(trainset)` only assembles the tree, front to back in wire order; it assigns no world transforms,
  so every car sits at the scene origin until T-123 poses it frame by frame (assembly and posing are kept
  separate on purpose). `gauge_mm` lives on the `TrainsetDTO`, not on a `CarSpecDTO` (see `CarMeshBuilder`
  below), so `build` folds it into a copy of each per-car dictionary before handing it to `Car.from_spec`.
- **`Car`** (`car.gd`, `car.tscn`) — `CarBody` + `BogieFront` + `BogieRear`, **siblings**, not nested: the
  body chords rigidly between the two bogies' pivot positions
  (`docs/data-contracts/trainset-chain.md` step 3), so nesting a bogie under the body would make its pose
  depend on the body's, inverting the actual relationship. `car.tscn` is the bare node skeleton (no meshes,
  no logic); `Car.from_spec` fills it in from a `CarSpecDTO` dictionary. `apply_pose(body_xform,
  front_xform, rear_xform)` is T-123's per-frame entry point — three plain `Transform3D` property writes,
  nothing allocated.
- **`Bogie`** (`bogie.gd`) — a frame plus two wheelsets, built onto the `BogieFront`/`BogieRear` nodes
  `car.tscn` already provides. Follows the track frame exactly once posed (position, orientation and roll
  are the frame's own values); nothing here ever sets its own transform after `build()`.
- **`CarMeshBuilder`** (`car_mesh_builder.gd`) — `CarSpecDTO` → `BoxMesh`/`CylinderMesh` primitives and
  their local offsets. **Vertical datum: the rail head** — `lrs.frames` puts a bogie's origin at the
  track-plane centre under `RotationPivot.LOW_RAIL`, and the body's origin at the midpoint of its two
  bogies, so every offset here (body floor height, bogie frame height, wheel centre height) is a local Y
  measured up from 0.0, never an absolute world height. Body/bogie/wheel get distinct materials so the
  articulation reads clearly; body colour comes from `CarSpecDTO.color`, bogie/wheel are fixed placeholder
  greys cached once. `gauge_mm` is not a `CarSpecDTO` field (only `VehicleSpecDTO`/`TrainsetDTO` carry it);
  a spec missing it falls back to `DEFAULT_GAUGE_MM` so every function here stays usable standalone.

## Playback (`addons/coypu_viewport/playback/`)

T-123: evaluates a trainset's pose at 60 Hz from baked tables alone (ADR 0007 — nothing here issues an
`_process`-path `Backend.request()`, and the backend's `domain/kinematics/trainset.py` is a golden generator,
never a runtime dependency). `docs/data-contracts/trainset-chain.md` is the algorithm's specification;
`shared/golden/trainset_chain.json` is the numeric reference both sides are pinned to.

- **`TimelineState`** (`timeline_state.gd`) — pure playback clock: time, rate (`0.25`–`16.0`×), loop,
  play/pause, one `changed` signal fired on every mutation. Knows nothing about alignments, trainsets or the
  scene tree, so it is unit-testable standalone. Since T-141 only `PlaybackController` drives it (the transport
  below); the timeline bar, the keys and the Profile tab are clients of that transport.
- **`TrainsetKinematics`** (`trainset_kinematics.gd`) — the chain itself: `pose(table, trainset,
  station_lead, direction, out_poses)` lays out every car's front/rear face and bogie pivots by station
  arithmetic (never chord distance), looks up each pivot's frame via `AlignmentTable.sample`, and chords the
  body rigidly between its two bogies rather than following the tangent at its own midpoint — a car visibly
  cuts across a curve the way a real vehicle does. `forward` is the pivot-to-pivot chord with **no** extra
  multiplication by `direction` (T-112's F11 defect: the sign is already carried by which pivot lays out as
  lead vs. trail); `roll` is the mean of the two pivots' own rolls; `up` is the normalised mean of their `up`
  vectors, Gram-Schmidt'd against `forward` **after** normalising, in that exact order, since floating-point
  results depend on it, not just the closed-form math. `out_poses` is reused across frames — pre-size it once
  at bind time — so the only per-call allocation left on this path is `AlignmentTable.sample`'s own
  `FrameSample`, outside this file's control. Returns whether any pivot needed clamping into
  `[station_start, station_end]` (F7: COYPU's kinematics grid can run past the alignment's own end).
- **`PlaybackController`** (`playback_controller.gd`) — a `Node` that binds one `TrainsetNode` to one
  `TimelineState`/`RunTable`. `_process` advances the timeline, reads the lead station off the run table's
  own time axis (never re-integrates speed — the backend already did that, stops included), poses the
  consist and writes the result straight into the `Car` nodes; no RPC and no `await` on this path. Reads the
  bound `TrainsetNode`'s DTO back out of `Session.trainset(trainset_node.trainset_id())`, since `TrainsetNode`
  itself keeps no reference to the dictionary it was assembled from. Re-emits `TimelineState.changed` as
  `EventBus.playback_time_changed(t)` (every tick) and `EventBus.playback_state_changed()` (only when
  play/pause actually flips).

## Cameras (`addons/coypu_viewport/cameras/`)

T-124: three deliberate ways to watch the railway, replacing T-103's temporary free-look `Camera3D` and
closing M2. Built entirely in code from `scene/main.gd` (no `.tscn` of their own, same convention as
`TrackCorridor`) so every rig's transform math is exercisable from a unit test without first adding it to
a live `SceneTree` -- `CameraRig`/`CameraManager` both build their node structure in `_init()` rather than
`_ready()` for exactly that reason.

- **`CameraManager`** (`camera_manager.gd`) -- owns the three rigs and is the *only* place that flips a
  `Camera3D.current` or calls `TrackCorridor.update_lod`, so LOD can never be driven by a stale or inactive
  viewpoint. Each rig's `update(delta)` is called explicitly from `CameraManager`'s own `_process`, not the
  rig's own automatic one, keeping the per-frame ordering (rig transform, then the one `update_lod` call
  reading it) exact and same-frame. Mode-switch input (`camera_mode_orbit`/`camera_mode_wayside`/
  `camera_mode_cab`, `project.godot`'s input map) is handled here; anything a mode switch didn't consume is
  forwarded to the active rig alone.
- **`CameraRig`** (`camera_rig.gd`) -- the shared base: builds the one `Camera3D` child every rig owns
  (near/far chosen once for a corridor at this scale) and the exponential-smoothing helper
  (`damp_vector`, frame-rate independent) every mode's own follow/look-at logic uses.
- **`OrbitCamera`** (`orbit_camera.gd`) -- the default. Pivots about a focus point; mouse-drag rotates,
  wheel zooms, middle-drag pans, all through `project.godot`'s input map
  (`camera_orbit_rotate`/`camera_orbit_pan`/`camera_zoom_in`/`camera_zoom_out`), not hard-coded scancodes.
  Pan/zoom speed scale with distance so the camera stays usable from 5 m to 5 km; pitch is the elevation
  above the focus plane (default +0.35 rad), clamped to 0.02..1.45 so the camera never drops below the focus
  and `look_at` never degenerates (no gimbal flip). Only the *chase* -- the focus
  point easing toward the bound consist's lead car -- is damped; the user's own rotate/zoom/pan is applied
  immediately, so the camera stays responsive rather than lagging behind the mouse.
- **`WaysideCamera`** (`wayside_camera.gd`) -- a fixed observer beside the track at one station, offset
  from `AlignmentTable.sample()`'s own `left`/`up` (never world axes) so it stays clear of the corridor
  through curves and gradients. Its look-at eases onto the lead car as the train passes rather than
  snapping; the observer position itself is never damped, since it is physically one fixed vantage point
  until a re-seat picks the next one. Re-seat direction is inferred from the sign of consecutive
  `PlaybackController.lead_station()` readings, since the controller's contract exposes only that one
  value -- the station is always read straight from it, never re-derived from a position.
- **`CabCamera`** (`cab_camera.gd`) -- inside the lead car at the driver's eye point, structured for a
  Phase 4 XR swap with zero change to the follow logic: `CabCamera` (the parent) is posed from the lead
  car's whole body transform every frame -- cant roll included, for free -- and `camera()` (the child)
  carries only a local eye offset (forward to the cab end, laterally toward the driver's side,
  `floor_height_m + 1.6 m` up) set once per bind. That split -- vehicle-following entirely on the parent,
  eye offset entirely on the child -- is the whole XR-readiness claim: Phase 4 retargets the parent to
  `XROrigin3D` and replaces the child with the headset's own pose, with no change to the line that copies
  the body transform. No OpenXR dependency, XR interface, or `xr_` setting is added now (ADR 0002).
  The eye offset is computed from the lead car's own spec (`Car.spec()`), not from the Session cache, so a
  cache drop cannot move the eye to rail level (T-161 G2).
  The lead car's own body is not drawn in the cab: every car's `CarBody` sits on `Car.BODY_LAYER` (visual
  layer 20, `1 << 19`), and the cab's `cull_mask` is `1048575 & ~Car.BODY_LAYER`, set on the `camera()` child
  in `_init`. The orbit and wayside cameras keep Godot's default mask (1048575) and draw every car. **The
  XR camera (Phase 4, ADR 0011) must re-apply that cull mask** when it replaces the child, or the driver
  sees its own car's box from inside.

## UI shell (`addons/coypu_shell/ui/`)

T-140: the product frame around the 3D view. `scene/main.tscn` instances `addons/coypu_shell/ui/shell/ui_shell.tscn`; the 3D world
(environment, light, corridor, trainset, cameras) is a child of the shell's `SubViewport`
(`UiShell.world_root()`), so the view has a real area to live in.

- **`UiShell`** (`addons/coypu_shell/ui/shell/ui_shell.gd`) owns the ribbon, three `DockPanel`s (layers left, inspector right,
  timeline at the bottom), the status bar, a floating layer and the view area. One function, `_relayout()`, sets
  every rectangle. No `.tscn` holds logic; presets and themes are resources.
- **Two styles, one set of panels.** `UiPreset.builtin(id)` gives `engineering` (default: light theme, ribbon,
  docked panels, 18 px icons) or `sandbox` (the view fills the window, panels float over it as rounded translucent
  cards, one compact top bar, the timeline as a pill, 20 px icons). `UiShell.apply_preset(id, opacity)` switches
  at runtime with `Node.reparent`: the very same `DockPanel` and `Ribbon` instances move between the dock slots
  and the floating layer, so scroll position, a selected row or a typed value survive and nothing is rebuilt. Each
  panel exists once; a later task puts content into `DockPanel.body()` without caring where the panel sits.
  Translucency is the card's own fill alpha only (text and icons stay opaque), 0.4 to 1.0, adjustable live.
- **`Ribbon`** (`addons/coypu_shell/ui/top_bar/ribbon.gd`) is built from one command list (`Ribbon.default_commands()`); a group
  appears only when a task has put a command in it. Every command has a tooltip and a shortcut taken from an input
  action in `project.godot`
  (`shell_export_envelope` Ctrl+E, `shell_open_settings` Ctrl+,, and the existing `camera_mode_*` keys 1/2/3). The
  camera buttons are a toggle group that follows `EventBus.camera_changed`, so a key press shows up there.
- **File group (T-145 B)** comes first in both presets: New (Ctrl+N), Open… (Ctrl+O), Save (Ctrl+S), Save As…
  (Ctrl+Shift+S), Open COYPU run… and Recent ▸ (up to eight files, most recent first). The shell routes the four
  shortcuts (`UiShell.file_command_for_key`): they do not fire while a text field has the focus or a dialog or the
  Recent menu is open. In the Sandbox pill each File command is an icon with its tooltip. In the Engineering ribbon the
  labels are the short names (New, Open…, Save, Save As…, Open run…, Recent), and the Engineering ribbon fits 1280 px with
  24 px to spare (the window's `min_size` is 1280 × 680, set by `main.gd`); each tooltip keeps the full name and the shortcut.
  - `ProjectFiles` (`addons/coypu_shell/ui/shell/project_files.gd`) runs the commands. A switch (New, Open, a recent file, Open COYPU run)
    asks first when the project is dirty (`UnsavedChangesDialog`, "Save changes to <name>?": Save, Don't Save,
    Cancel; Save on a never-saved project opens Save As, and a cancelled Save As cancels the whole action). The
    backend call comes next. On success `Session.stage_project_switch` takes the new project without any signal but
    the title's, and the scene reloads; the reloaded scene bootstraps from `project.get`. On failure nothing reloads,
    unless the backend holds another project (a late reply): then the client reloads to mirror it. A failed save, open
    or run shows its whole sentence in the status bar and in a message dialog. `project.new`, `project.save` and
    `project.open` wait `OPEN_TIMEOUT_SEC` (600 s); a timeout, a busy backend and a lost connection read as plain
    sentences. Open shows a modal "Opening <name>…" with no cancel, centred in the window and themed like a dialog.
  - Files: `*.coypub` for Open and Save As (Save As adds the extension when it is missing), `*.coypu` for Open COYPU
    run. The dialogs are native, and open in the project's folder (Save As) or in the folder of the top Recent entry
    (Open); otherwise in Documents. Recent entries are kept in `user://settings.cfg` under `[recent]` (`UserSettings`),
    and two entries with one file name show their parent folder in the menu.
  - Closing the window goes through `main.gd` alone (`confirm_close`). A dirty project asks first, and a Cancel keeps
    the window. While a save runs the close waits for it ("Closing when the save finishes"): a saved project quits, a
    failed save keeps the window. During a New, an Open or an Open run it quits without a prompt. During a prompt or a
    file picker it is refused. `main.gd`'s `set_quit_seam` is the test seam of the quit; the backend shuts down only on a
    confirmed close, and `Backend._exit_tree` is the safety net. A backend that comes back without the project closes
    it: the scene reloads and says what was lost (`ProjectFiles.backend_restarted`).
  - The window title reads "<name> — COYPU Builder", with "• " before the name when the project is dirty. The status
    bar's project field shows the name, with the path as its tooltip. The Data sources popover lists the project's
    warnings under "Project warnings"; a project opened with warnings says "Opened with 1 warning — see Data sources"
    (or "Opened with N warnings …") once, after the switch.
  - A scene reload keeps the backend and never reopens `--project`; the capture driver lives under the tree root so it
    survives a reload. The test seams of `ProjectFiles` replace the backend call, the picker, the prompt and the reload.
- **Layers panel and the selection (T-142)** (`addons/coypu_shell/ui/layers_panel/layers_panel.gd`, in the Layers dock). Three groups, Track,
  Terrain and Imagery, each with an eye: a group's eye toggles its `LayerState` layer and dims the rows under it. Track
  lists one row per alignment (the first is drawn; the others are dimmed). Terrain and Imagery list their sources in
  precedence order, each with its own eye, which calls `Session.update_source` with `shown`. The backend rebuilds the
  terrain, so the eyes of that kind wait, with "Updating terrain…" on the status bar, until `EventBus.terrain_listed`
  reports a new revision (120 s at most). Right-click a source for "Remove from project…", or select it and press Delete;
  the removal asks first (`addons/coypu_shell/ui/dialogs/remove_source_dialog.gd`). Ctrl+Shift+D opens the Data sources popover while its
  button shows. `Session.sources()` is the `source.list` mirror, and `Session.selection()` holds the one selected object
  (`addons/coypu_core/domain_mirror/selection_state.gd`), which the Inspector (T-143) reads. The panel is mouse-only: its controls take no
  keyboard focus.
- **Inspector (T-143)** (`addons/coypu_shell/ui/inspector_panel/inspector_panel.gd`, in the Inspector dock, the right one). It shows the selected
  object, or the project when nothing is selected: an alignment (name, mode, stations, length, the "vertical profile is
  idealised" flag) or a source (name, kind, state, attribution, licence and, for terrain, the surface-model flag). The
  name, attribution and licence are text fields: Enter or leaving the field sends the change through
  `Session.update_source` or `Session.update_alignment`, a valid one only; Esc restores the stored value. A field that a
  provider sets (`read_only` in `source.list`) is a label, with a note that names it. The check boxes send at once and
  flip back on a refusal. Details is a closed section below the rows: a source's `source.get` (origin, coordinates,
  settings, resolution, objects, tool version and id), an alignment's id and stations, the project's id and base point.
  A subject change commits a changed field first. The rebuild waits while a field of the same subject has the focus.
  "Remove from project…" asks through the shell's confirmation. Every control takes no keyboard focus, except the text
  fields.
- **Input.** The ribbon and panels stop the mouse; the 3D view receives wheel, drag and the camera keys everywhere
  it is not covered. Typing in a field never reaches the camera.
- **Status bar** shows the backend state, the project, the CRS and the alignment summary the T-103 overlay showed,
  and the latest message (the result of an export). `Main.status_overlay()` returns it.
- **Export corridor envelope...** (`addons/coypu_shell/ui/dialogs/envelope_export_dialog.gd`): buffer (1 to 5000 m, default 250), format
  (GeoJSON or Shapefile), an optional station range (one alignment), an optional EPSG code, and a save path through
  Godot's native `FileDialog`. It sends `alignment.envelope` from its own coroutine, asks before sending
  `overwrite: true`, and shows every backend error as one plain sentence (`EnvelopeExportDialog.plain_error`,
  including `E_BUSY` and `E_INTERNAL`). A path inside the repository is refused by the backend (ADR 0010) and shown
  as "save outside the project folder".
- **Import terrain or imagery...** (`addons/coypu_shell/ui/dialogs/import_dialog.gd`, Ctrl+I, the Import group; T-136 Part B). Five
  steps, shown in a strip at the top: 1 Source (Files… opens the native file dialog, filtered by the readers that
  `import.formats` lists; "Import as" chooses Detect from the files, which is the default, Terrain or Imagery; Online
  source opens the list of `import.formats` providers, one radio choice each with its description, licence and notices,
  and choosing one sets the kind and its default query, the clip is edited in Settings, and the download limit shows in
  Settings when the source has one; "Nothing chosen yet." sits under the buttons), 2 Inspect (the report of `import.inspect`: format, file count,
  kind, declared CRS, extent, counts, licence and every warning verbatim, in a scrolling area; a file that declares no
  CRS gets a notice), 3 Settings (every value of `ImportSettingsDTO`, pre-filled from the suggestion), 4 Import
  (`import.run` with a busy indicator and elapsed time), 5 Result (a headline with the name, the added, changed,
  unchanged and removed counts, the effective CRS and the transformation, licence and attribution). Back and Next are
  the buttons (on the Result step only Close shows); the primary one reads Next, Import or Close, and when it is disabled a hint line under the buttons and
  its tooltip say why. Escape closes. Enter in the name field, or in a CRS field once a code is chosen, presses the
  enabled primary button; Enter in a number field only confirms the number and never starts the import. In a CRS field,
  while no code is chosen and results are listed, Enter chooses the first result, and Down opens the list. The
  horizontal CRS is required; the vertical CRS is recorded only. Each
  step's fields are described in the dialog's doc comments.
  - The window fits the screen. After every step change it is resized to its contents and centred, never taller than
    90 % of the screen, so the buttons stay on screen at 1280 × 720.
  - The settings are sent as entered. A field the user did not touch keeps the backend's suggestion, `null`
    included. The dialog never rounds or clamps a number: every number is a `NumberField` (`addons/coypu_shell/ui/widgets/number_field.gd`) that
    keeps the exact float and shows the shortest text that reads back as it, so 18184.9717 shows as written and the
    float32 minimum as `-3.4028234663852890e+38`. Text that is not a number, or lies outside its bounds (a linear
    unit, a buffer and a resolution must be above 0, and a buffer at most 5000 m), disables Import with a reason that names the field. Up and Down
    step a number by its arrow step, rounded to the larger decimal count of the text and the step (0.3048 steps to 0.3148).
    A point class is kept as suggested while the boxes stay as they were filled; every box ticked sends `null`
    (every class), and any other choice sends the sorted list of the ticked codes. Each class shows its standard
    LAS name beside its code; codes 8 and 12 are reserved in LAS 1.4 and show only the number.
  - Next on step 1 with the same files keeps the inspection and the settings. Choosing other files, or another
    "Import as", inspects again.
  - `import.inspect` may take up to 300 s and `import.run` up to 1800 s before it times out. A timed-out import says
    it may still finish, and the terrain lists its sources again.
  - `E_BUSY` is retried after 0.5, 1, 2 and then 4 s, at most eight times, and then one sentence says the backend
    stayed busy. Every other error is one plain sentence (`ImportDialog.plain_error`), and `E_CRS_REQUIRED` returns to
    Settings with the CRS field focused. Without an open project, Next on step 1 is disabled with the reason.
  - The project's coordinate system is required too: without one, Next on step 1 is disabled ("The project has no
    coordinate system yet — import an alignment first"), and the backend's `E_CRS_REQUIRED` about the project goes to
    the Source step with that sentence, not to Settings. An online source is cut to a corridor around an alignment, so
    without an alignment Next is disabled for it.
  - "Re-import of" (Settings) lists the existing sources of the same kind and format from `source.list`, with their
    object counts; choosing one sends `reimport_of`, and while Name is untouched it takes that source's name. The
    selector is disabled with "No earlier source of this kind and format" when there is none. After an import in the
    same dialog the next Next inspects again, so the list shows the new source.
  - Attribution and Licence are recorded for a file import. They are prefilled from the re-import source, else from the
    file-name hints (`attribution_hint`, `licence_hint`), and the note under them says "Suggested from the file names;
    check it." only while a hint fills the field. An empty field is not sent, so the backend keeps the previous values.
    An online source takes its attribution and licence from the provider, so these rows are hidden for it.
  - Closing the window does not stop a running import. Its outcome then goes to the status bar, and a success emits
    `EventBus.sources_changed(kind)`, which `TerrainField` answers by listing the terrain again.
  - The CRS fields (`addons/coypu_shell/ui/widgets/crs_picker.gd`) search `crs.search` after a 250 ms pause and show only the latest
    answer. Free text is not a code: a code is chosen from the list. A CRS the file declares as WKT or PROJ text is
    kept as it is and shown as "As declared in the file".
- **User settings** (`addons/coypu_shell/settings/user_settings.gd`): the style and the opacity, in a `ConfigFile` at
  `user://settings.cfg` (on Windows `%APPDATA%\Godot\app_userdata\COYPU Builder\`). A missing or damaged file
  gives the defaults and no error. An instance with an empty path is memory-only; the capture run uses one, so it
  never reads or writes the user's file.
- **Fonts and icons.** Godot's built-in font (Open Sans) already covers Czech diacritics, so no font is bundled.
  The icons in `addons/coypu_shell/assets/icons/` are original line artwork drawn for this project (MIT, see the `LICENSE` beside
  them); no third-party asset is bundled.

**Timeline bar (T-141).** The Timeline tab (`addons/coypu_shell/ui/timeline_bar/`) holds two rows in both styles: the transport row (to start,
previous stop, play or pause, next stop, to end; a rate menu of 0.25× to 16×, which shows 1× with no run; a loop toggle; the
readout of "m:ss.s / m:ss.s", the station as "km 13.482", and the speed in km/h) and the scrub row (`timeline_scrub.gd`: the "m:ss"
axis, whose ticks follow a time ladder of 1 to 30 s, 1 to 30 min and whole hours; the run's speed trace drawn faintly behind it; a
tick and a shaded span for each stop the run reaches, from its `arrive_s` to its `depart_s`; and the playhead). The readout's values
sit 12 px apart: the time cell is sized from the run's duration, and km and speed are right-aligned.

The run picker (`TimelineBar.run_picker()`, T-146 D) heads the scrub row, as a track header heads its lane. It sits at the row's left,
as wide as the five transport buttons above it and never narrower than its least width (its arrow and six digits, from the theme), and
its left edge is the first transport button's. Its items are the runs' names, else the trainset's name, else "Run n"; each tooltip gives
the trainset's name, and a run that names no alignment or trainset is listed disabled, with the reason as its tooltip. A choice binds
the playback to that run at 0, keeping the rate and the loop; a failed choice puts the picker back on the run still bound, and the status
bar says why. A longer name clips with an ellipsis, and the open list shows each name in full. With two or more runs the picker is the
theme's OptionButton; with one it is flat, its name starts under the first transport icon, and it is disabled, so a single-run project
reads as the readout did before the picker; with no run the scrub row, and the picker with it, is hidden.

The stop tooltip names the stop, its station and its dwell, over the tick and over the span; the scrub's tooltip gives the time and
the station under the pointer. The scrub's colours (`TimelineScrub/colors/...`) and the Profile hover line (`ProfilePanel/colors/hover`)
are theme tokens in both presets. A press or a drag on the scrub row seeks, and pauses a run that plays until the release; a drag
ends at the next motion without the left button, or when the window loses focus, and a release at the end of the run does not
start it again. Without a run the bar shows one hint and disables its controls. The bar is one client of `PlaybackController`
(ADR 0011): `is_bound`, `time`, `duration`, `rate`, `is_playing`, `loops`, `play`, `pause`, `toggle`, `seek`, `seek_station`,
`step`, `set_rate` (snapped to `PlaybackController.RATES`), `faster`, `slower`, `set_loop`, `next_stop`, `previous_stop`,
`stop_times` and `trainset_name` are the transport; `rate_or_loop_changed` tells the bar when the rate or the loop changed, so it
does not read them on every tick. Without loop the run stops at its end (`play` or `toggle` there starts it again from 0). Its
static content (the trace, the markers and the axis) is built once per bind; while the run plays only the playhead moves, and a
readout value is formatted only when it changes. A hidden bar does not follow the clock, and catches up when it shows again. Its
icons take the preset's `icon_size_px`. `RunTable.time_at_station` (with `STATION_TOL_M`, 0.01 m, for the float32 column) and
`RunTable.stop_times` are the lookups it uses; a stop's `arrive_s` and `depart_s` from the backend are used as given.
The transport keys are routed by `UiShell`, under the same gate as the File shortcuts (`UiShell.shortcuts_allowed`: not with a text
field focused, a dialog or popover open, or a project switch in flight): Space toggles; Left and Right step 1 s; Shift+Left and
Shift+Right step 10 s; Ctrl+Left and Ctrl+Right go to the previous and next stop; Home and End go to the start and the end; `[` and
`]` slow down and speed up. `[` and `]` match the character typed, so an AltGr layout (Czech: AltGr+F and AltGr+G) reaches them
too. The bottom tab bar and the Profile tab's selectors take no keyboard focus, so a click on them leaves the keys with the
transport. The Profile tab follows the same transport: a hover over its plot shows a dashed hover line and reads the station under
the pointer ("km 14.912 (pointer)"), and a left click seeks there (`seek_station`), or sets the cursor when no run is bound. The
floating Timeline pill is `UiShell.TIMELINE_PILL_H` (124 px) tall, since two rows do not fit the 56 px pill; at 1280 px the
floating cards are 260 px wide (300 px from 1440 px up, `UiShell.floating_card_width`), so the pill keeps the room its transport
row needs between them.

**Profile tab (T-137 B).** The bottom slot is a `TabContainer` of Timeline and Profile (`UiShell.select_bottom_tab`,
`profile_panel()`); the tab bar replaces the timeline's title, and the Profile tab takes 260 px in both styles.
`addons/coypu_profile/profile_panel.gd` draws the rail, the ground line with its gaps, cut and fill, and the no-ground
spans, from `Session.fetch_ground_profile` (the backend's `alignment.ground_profile`, cached per alignment until the
project, the alignments or the terrain change). It follows the bound playback's lead station, with a readout in its
own column, a 1 km, 5 km or whole-line window, and 1×, 5×, 10× or Fit exaggeration (Fit fits the data, and the label
beside the selector gives the factor shown). The controls wrap to a second row in a narrow plot. Its drawing maths are
static, so the unit tests need no rendering.

## Capturing screenshots

`tools\capture.ps1` runs the real app (real backend, real window, desktop GPU) through a scenario file and
writes one PNG per shot plus `manifest.json` with frame-time statistics. It exists so a reviewer can look at
the screen without a person taking screenshots, and so "it is not black" and "it holds 60 fps" are numbers.
It never runs on CI: the headless dummy renderer produces no pixels.

```powershell
tools\capture.ps1                          # client/tools/capture/scenarios/kralupy_m2.json
tools\capture.ps1 -Scenario my_scenario    # a name, or a path to a scenario file
tools\capture.ps1 -Out <folder outside the repo> -TimeoutS 120
```

Output goes to `captures\<yyyyMMdd-HHmmss>-<scenario>\` at the repository root (git-ignored). The script
prints the folder, one line per shot (camera, time, lead station, mean and spread of the luma) and one for
`perf`. Exit code: 0 ok; 1 the capture failed (a shot not written, a black/blank/overexposed frame, an invalid
scenario; the errors are printed and are in `manifest.json`); 2 timed out and the process tree was killed;
3 a backend process started by the run was still alive afterwards (the script kills it). The app always
leaves through `Backend.shutdown()`, so exit 3 means a bug.

A scenario is JSON (`tools/capture/scenario.gd` is the parser, and lists every error it finds):

```json
{
  "project": "backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu",
  "resolution": [1600, 900],
  "ready_timeout_s": 120,
  "shots": [
    {"name": "wayside_pass", "camera": "wayside", "time_s": 154.8, "focus_station_m": 2070.0, "settle_frames": 90}
  ],
  "perf": {"camera": "cab", "time_s": 570.0, "rate": 4.0, "duration_s": 10.0}
}
```

- `project` is repo-relative. A shot needs a unique `name` (`[a-z0-9_]+`) and a `camera` (`orbit`, `wayside`
  or `cab`). `time_s` seeks and pauses the timeline (it needs a run, and must not exceed the run's duration);
  `focus_station_m` calls `CameraManager.focus_station`; `settle_frames` (default 30) frames are rendered
  before the capture so damping, LOD and chunk paging finish.
  T-141 adds two keys that need the visible shell (`"ui": "visible"`). `between_stops: N` pauses halfway between stop N
  and stop N + 1 (it cannot be combined with `time_s`). `pointer` puts the pointer on exactly one of `scrub_s` (a time on
  the scrub row), `stop_index` (the marker of a stop, so its tooltip shows) and `profile_fraction` (a share of the Profile
  plot's width, above 0, so the hover line and the pointer readout show); a shot waits for the tooltip to appear.
  `scenarios/timeline.json` is the Kralupy run at 1280 × 680, the smallest window the interface fits, with the Timeline tab in both
  styles between two stops, a stop tooltip, a scrub tooltip and the Profile tab's hover. `scenarios/timeline_1600.json` is the
  same two between-stops shots at 1600 × 900, the default size.
- Orbit shots may also give `orbit_zoom_notches` (positive zooms out) and `orbit_drag_px` (`[dx, dy]`, a left
  drag that tilts the view). They are sent as mouse input, and the orbit rig keeps its distance and pitch
  between shots, so both are *relative to the previous orbit shot*.
- `perf` plays from `time_s` at `rate` for `duration_s` with vsync off and records every frame time
  (`p50`/`p95`/`p99`/`max` and counts over 16.7 ms and 33.3 ms). The run must be long enough for it.
- By default the UI is hidden while capturing (and restored afterwards), so each PNG and its statistics show
  only the 3D render. T-140 adds, per shot, `"ui": "visible"` (default `"hidden"`), `"preset"` (`engineering` or
  `sandbox`), `"panel_opacity"` (0.4 to 1.0) and `"dialog"` (`envelope_export`, `settings`, `import`, `data_sources`,
  `recent_menu`, `unsaved_changes`, `replaced_on_save`, `replaced_on_focus` or `opening`, with an optional `dialog_offset_px` `[dx, dy]` to move it) and
  `"overlay_text"` (a themed box of text at the centre of the 3D view, to prove glyphs). `recent_menu` opens the Recent
  menu one frame after the preset change, so it sits under its button; `unsaved_changes` poses the File group's prompt
  and `opening` the modal "Opening <name>…";
  - `"round_trip": {"reopen_before": "<shot name>"}` (T-145 B) saves the project to a temporary `.coypub` under
    `user://capture_round_trip` after the imports, and reopens it (New, then Open) just before the named shot, which
    must exist. The driver clears the status line after the save, which is not project state, then removes the file and its
    folder when the run ends. The shots before and after the reopen show the same project and so must match;
  - `"import_dialog"` (T-136 Part C2) poses the import dialog, and needs `"ui": "visible"` and `"dialog": "import"`. It is
    an object: `"step"` is `online` (the provider list, no files), `report` (the inspect report), `settings` (Settings)
    or `result` (after the import); `"files"` is a non-empty array of paths for the other steps, and may name
    `${COYPU_CAPTURE_SAMPLES}/sample_terrain_nocrs.tif` and its siblings (`tools/capture.ps1` writes the synthetic samples
    of `tools/write_import_samples.py` into a temporary folder for that run and removes it afterwards); `"settings"`
    (on the settings and result steps only) holds `"horizontal_crs"`, a code such as `"EPSG:5514"`, and `"clip": "none"`;
    `"crs_query"` (settings only) types a search into the CRS field and opens its list; `"provider"` (online only) chooses
    an online source of `import.formats`. The driver records an error for
    an empty online list, and for an inspection that failed on a `report` shot. none of them is saved to the user's settings. For a visible shot the frame statistics are taken over
  the 3D view area with every chrome rectangle (cards, bars, open dialogs, the overlay text) painted in the background
  colour, so only the render decides whether a shot is empty; the manifest records `view_rect` and, for Sandbox shots,
  `card_luma` (the scene seen through the Layers card). The `perf` block takes `ui`, `preset` and `panel_opacity` too, and
  `"baseline": true` records the same run once with the UI hidden first (`perf_baseline` in the manifest, one line
  in `capture.ps1`'s output), so the cost of the shell is a difference inside one run. `scenarios/ui_shell.json`
  captures the Engineering shell, the Sandbox style at its default and at 0.4 opacity, and the export dialog. Each manifest shot carries `scene_fraction` (the share of pixels that differ from the
  environment's background colour by more than 0.02), `luma_mean` and `luma_std`. A shot fails the run when
  `scene_fraction` is below 0.0005 (an empty scene), `luma_mean` is outside 0.05..0.95, or `luma_std` is at
  most 0.005 (a flat fill). The limits are derived from the default scenario's sparsest shot; see
  `Scenario` in `tools/capture/scenario.gd`.
- Orbit shots also record `orbit_pitch`, `orbit_distance_m` and `camera_above_focus` (the view direction
  points downward) in the manifest, so a review can see where the camera really was.
- `OrbitCamera`'s `pitch` is the camera's elevation above the horizontal plane through the focus (default
  0.35 rad, clamped to 0.02..1.45), and dragging up raises it, so the default view is already from above. The
  `kralupy_m2` drags only choose the angle (0.85 rad overview, 0.50 rad from the curve close-up on); the
  manifest's `camera_above_focus` and `orbit_pitch` confirm it.

The driver (`tools/capture/capture_driver.gd`) is added by `scene/main.gd` only when `--capture <scenario>` is
on the command line (`--capture-out <dir>` names the output folder); it uses the cameras, timeline and corridor
through their public API and adds no behaviour of its own. `manifest.json` carries no IPC token: the backend
creates its own and the client never passes it to the driver.

## Launch modes

- **Spawn mode** (neither `--attach` nor `--backend-url`): `Backend` locates `uv`, spawns
  `coypu-builder-backend serve --port 0` itself, reads the port and the session token the backend generated
  from its one startup line on stdout (the token is kept in memory only and never goes on a command line),
  and owns its lifecycle: killing it on shutdown and respawning it if it crashes. This is what a bare
  `godot --path client` does.
- **Attach mode** (`--attach`, optionally with `--backend-url ws://127.0.0.1:<port>`, as `tools\run_dev.ps1`
  does; `--backend-url` alone also attaches): `Backend` never spawns or kills a process; it reads the
  backend's discovery record (the one on that port, else the newest live one; see
  `docs/protocol/attach.md`) for the token and connects, only to a loopback address. A lost connection still
  retries, re-reading the record each time, since the developer may be restarting the backend under a
  debugger.

## Tests

`addons/gdUnit4` is vendored at **v6.2.1** (from
[godot-gdunit-labs/gdUnit4](https://github.com/godot-gdunit-labs/gdUnit4), the project MikeSchulze/gdUnit4
now redirects to). gdUnit4's own compatibility table has a gap: the last release declaring 4.4 support
(v5.1.1) fails to compile against 4.7.2 (`FileAccess.get_as_text()` argument mismatch), and nothing after
it declares 4.4 again — v6.0+ moved its floor to 4.5. v6.2.1 is the newest release, compiles cleanly with
zero errors against 4.7.2, and its own suite passes; that empirical check is what picked it, not the
published table.

```
client/tests/
  unit/          no backend, no network — must run in under 5 seconds total
  integration/   spawns the real backend through helpers/backend_fixture.gd
  helpers/       shared test utilities (BackendFixture, GoldenLoader, UvLocator) — not test suites
```

Run the suites through `tools/run_client_tests.py` (T-160), as CI does. It gives every run its own short
root, so runs can go side by side, even with the full backend suite beside them, and no run touches the
user's own folders:

- `user://` (the project's settings and test files) goes under the root (`APPDATA` on Windows,
  `XDG_DATA_HOME` elsewhere);
- the discovery folder and the failure logs of the client and of the backend it spawns go under
  `COYPU_BUILDER_HOME` (unset for the interactive app, which keeps its folders);
- `LOCALAPPDATA` is left alone, so `uv` is still found; the backend's port wait is 60 s;
- gdUnit4's reports go to `reports` under the root, so runs do not share `client/reports`.

The root is removed after the run unless `--keep` is given; `--root DIR` puts it inside DIR (for example on
a drive with room). The runner prints gdUnit4's Overall Summary and the wall time, and exits with gdUnit4's
exit code, or with 2 when gdUnit4 ran no tests (no Overall Summary, or 0 test cases), so an empty run never passes.
The Godot binary is `$GODOT`, else `tools/godot/Godot_v4.7.2-stable_win64_console.exe`, else
`godot` on PATH.

A direct gdUnit4 call (below) does not do any of this: its `user://` is the real one and, unless
`COYPU_BUILDER_HOME` is set in the shell, the backend's folders are the real ones. Use the runner when runs
overlap or when a run must not touch your folders.

Startup waits: the integration suites wait for the backend up to the port wait plus 5 s, so 50 s by default and
65 s under the runner (`COYPU_BUILDER_PORT_WAIT_SEC` sets the port wait, 1 to 3600 s). A start slower than that
fails with the supervisor's own message, which names the wait.

Some tests still time themselves against the wall clock and can fail on a loaded machine. If one fails, run it
again on a quiet one before reading it as a regression:

- `backend/tests/test_buildings_mesh.py`: bounds of 0.2 to 2 s on the mesh timings;
- `client/tests/integration/test_supervisor_pipes.gd`: a 10 s bound on the port wait;
- `client/tests/integration/test_terrain_field.gd`: timer gaps against the expected step plus 250 ms.

```powershell
# fast local iteration: unit tests only, no backend spawned
uv run --no-sync --project backend python tools/run_client_tests.py -a tests/unit

# full suite (unit + integration), same as CI
uv run --no-sync --project backend python tools/run_client_tests.py -a tests

# the same suite, its root on another drive, kept afterwards for inspection
uv run --no-sync --project backend python tools/run_client_tests.py --root <folder> --keep -a tests
```

gdUnit4's CLI tool always requires `--ignoreHeadlessMode` when run with `--headless`, even though none
of our suites do anything UI-dependent — otherwise it refuses to start; the runner adds it. Run the
gdUnit4 command line directly only when a runner is not wanted, and then with `--ignoreHeadlessMode`:

```powershell
tools\godot\Godot_v4.7.2-stable_win64_console.exe --headless --path client -s addons/gdUnit4/bin/GdUnitCmdTool.gd -a tests/unit --ignoreHeadlessMode
```

Run the editor-import step first (`--headless --path client --editor --quit`) after any change that adds
or renames a `class_name` type — it rebuilds `client/.godot/global_script_class_cache.cfg`, without which
the headless script runner can't resolve cross-file types.
