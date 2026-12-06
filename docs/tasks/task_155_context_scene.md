# T-155 — The client context scene: buildings, vegetation and water in the 3D view

**Milestone:** P1.M5 (context models). **Depends on:** T-142 (Layers), T-143 (Inspector), T-150 Part C
(context sources in the Layers panel), T-151 Part A (`context.mesh`, buildings), T-152, T-153.

**Parts:**
- **A:** the context field, the buildings, picking and the Inspector.
- **B:** vegetation (canopy and instanced trees) and water.
- **C:** distance culling, attribution, and the 60 fps check on the Kralupy corridor.

## Context

The backend bakes each context kind per 512 m tile into surfaces and instance sets (`context.mesh`, T-151).
T-155 streams those tiles around the camera, as the terrain field streams its own. It draws them:
- one layer per class, toggled in the Layers panel;
- trees instanced;
- with distance culling;
- with every contributing source's attribution on screen.

The client computes no geometry: it draws what the backend baked (CLAUDE.md, ADR 0007 addendum).

## Preconditions

- **`client/scene/terrain/terrain_field.gd`** is the model for streaming, with a clear division of labour:
  - `_process` selects and attaches, and sends no request;
  - paging coroutines fetch, with backoff on `E_BUSY` and `E_TIMEOUT`;
  - `WorkerThreadPool` builds the arrays;
  - the main thread makes the `ArrayMesh` and the nodes;
  - an LRU cap applies.
- **Attribution:** `Session.set_data_sources` and the status bar's Data sources popover (T-135 B).
- **Layers:** `Session.layers()`, the Layers panel and `layer_state`. T-150 C lists the context sources with
  their show toggle disabled, and T-155 enables it.
- **The Inspector** (T-143) shows a selected object's properties with progressive disclosure.
- **`client/scene/context/`** exists and is empty.

## Deliverables

| Path | Part | Action |
|---|---|---|
| `client/scene/context/context_field.gd` | A | new: lists `context.tiles`, streams `context.mesh` per tile and kind around the camera, LRU, revision handling |
| `client/scene/context/context_tile.gd` | A | new: builds one tile's `ArrayMesh`es (one per surface) and `MultiMeshInstance3D`s (one per instance set) |
| `client/scene/context/context_materials.gd` | A, B | new: the material keys (`building_wall`, `building_roof`, `canopy`, `canopy_edge`, `water`, `watercourse`) and the tree models (`tree_broadleaf`, `tree_conifer`, `shrub`) |
| `client/scene/context/tree_models.gd` | B | new: three low-poly models built in code (a trunk and a crown, at most 120 triangles each), unit height |
| `client/scene/context/water_material.gd` | B | new: a simple water shader: colour, Fresnel tint, a scrolling normal from a noise texture built in code, no screen-space reads |
| `client/scene/main.gd`, `client/ui/shell/ui_shell.gd` | A | the field in the world, its layers, and picking to the Inspector |
| `client/ui/layers_panel/layers_panel.gd` | A | the context layers' show toggles enabled |
| `client/ui/inspector_panel/inspector_panel.gd` | A | a context object's card |
| `client/tools/capture/scenarios/context_kralupy.json` | C | new: a capture scenario with synthetic context sources around the Kralupy fixture |
| `client/tests/...` | A–C | unit and integration tests |

## Contract

### Streaming (Part A)

- **The listing.** `ContextField` lists `context.tiles` and keeps one entry per (tile, kind) with features.
- **Selection.** Each frame, it selects the entries within `CONTEXT_RANGE_M` of the active camera
  (default 2 500 m), nearest first.
  - Before the fetch, the layer's visibility is checked: a hidden kind is never fetched.
  - It requests at most 2 tiles at a time.
  - It attaches at most `ATTACH_PER_FRAME = 2` finished tiles per frame.
- **Memory:** at most `MAX_CONTEXT_TILES = 96` attached tiles, freed least-recently-used first.
- **Revisions.**
  - A context or terrain source change in the backend makes a tile answer `E_NOT_FOUND` or a new revision,
    and the field re-lists.
  - Old tiles stay on screen until their replacements attach, as in the terrain field.
- **Arrays off the main thread.** Decoding the blobs into Godot arrays runs in `WorkerThreadPool`. The
  `ArrayMesh`, `MultiMesh` and nodes are made on the main thread.

### Drawing

- **Surfaces.** Each surface becomes one `MeshInstance3D` with its material key's material, positioned at the
  tile's origin.
  - **Buildings:** walls in a light warm grey, roofs a shade darker.
  - **The default look:** shadows cast, and no textures in Phase 1.
- **Instances.** Each instance set becomes one `MultiMeshInstance3D`. Its transforms come straight from the
  blob, and its model from `tree_models.gd`. Shadows are cast only within 400 m (Part C).
- **View modes** (T-144):
  - **Wireframe and x-ray** apply to context surfaces as they do to the track and the terrain.
  - **Diagnostics** dims the context objects to 40 % opacity, so the track's colours stay readable.

### Layers (Part A)

- **The layers.** `Buildings`, `Vegetation` and `Water` are layers in `Session.layers()`, one per kind.
  - Each source under them has its own show toggle.
  - Hiding a kind hides its nodes at once and stops its fetches.
  - Hiding a source hides its objects: the field keeps per-source node groups, or re-requests without it.
    Pick the simpler and say which.
- **The tooltip** "Not shown in the 3D view yet" goes.

### Picking and the Inspector (Part A)

- **Picking.** A click on a building, canopy, tree or water surface selects its object.
  - A ray against the tile's surfaces uses their `object_ranges`. Trees use their instance transforms,
    tested as bounding cylinders.
  - The Inspector shows a card: its kind, subclass, source name, GUID, and the summary fields of
    `context.mesh`.
  - **For a building:** "Height 12.0 m: from the number of floors (4 × 3 m)". The text names each rule
    plainly: from the source's height attribute / measured from the surface model / from the number of
    floors / a default of 9 m.
  - **For vegetation:** its canopy height and rule, and its tree count.
  - **For water:** its level and rule, or its width and rule.
- **Never reserved.** Picking never takes a key or a mouse button the cameras use.

### Part B: vegetation and water

- **The canopy** draws `canopy_top` and `canopy_edge` with a dark green, slightly varied material.
- **The trees** draw the three models with a seeded colour variation per instance (`MultiMesh` custom data).
- **The water surfaces** use the water material:
  - opaque enough to hide the DTM under it;
  - no refraction or screen reads;
  - `cull_disabled` off.
- **Watercourses** use the same material, a little darker.
- **Hiding vegetation** also hides its trees.

### Part C: culling, attribution and performance

- **Distance culling,** through `GeometryInstance3D.visibility_range_end`, with a fade margin:

| What | Range |
|---|---|
| tree instances | 1 200 m |
| canopy | 3 000 m |
| buildings | 2 500 m |
| water | 3 000 m |

  The canopy's `visibility_range_begin` is not tied to the trees: trees are a band near the track, the canopy
  is the rest, so both show at once (T-152).
- **Attribution.** Every context source whose tile is attached joins the Data sources popover, through
  `Session.set_data_sources`, with its licence and attribution.
  - An OSM source's entry has the link `https://www.openstreetmap.org/copyright`.
  - The status bar's attribution text includes "© OpenStreetMap contributors" whenever an OSM tile is on
    screen.
- **Performance.** On the user's desktop GPU, 60 fps (p95 frame time ≤ 16.7 ms) on the
  `context_kralupy` capture scenario. The scenario:
  - **Synthetic context sources** written by `tools/write_import_samples.py` around the public Kralupy
    fixture: about 3 000 building footprints, woods covering 30 % of the corridor buffer, and 40 water
    areas and lines. It is extended for this, and synthetic only.
  - **Cameras:** orbit, wayside and cab.
  - **Measured:** the frame-time statistics of `tools/capture.ps1`.

## Invariants

- **Geometry.** The client computes none: it draws baked tiles.
- **The event loop.** No RPC from `_process`.
- **Typed GDScript,** one concern per script, no logic in `.tscn`.
- **The T-141 focus guard and the transport keys are unchanged.** Picking uses the mouse only.
- **Privacy.** The capture scenario's context data is synthetic. Nothing from `${COYPU_DATA}` is required
  for CI or the default captures.

## Acceptance criteria

**Part A**
1. **Streaming.** Against a test backend with a synthetic buildings source:
   - the field attaches the tiles within range;
   - it frees beyond `MAX_CONTEXT_TILES`;
   - it re-lists on a source change, with no blank frame;
   - a hidden kind sends no `context.mesh`.
2. **Meshes.** A tile's walls and roofs build `ArrayMesh`es with the blob's vertex and index counts, at the
   tile's origin.
3. **Picking.** A click on a building, by real mouse input through the viewport, selects it. The Inspector
   card names its height rule in words. A click on empty ground clears the selection.
4. **Layers.** Hiding Buildings hides the nodes; hiding one source hides only its objects; both survive a
   project save and open (`layer_state`).
5. **Suite.** The client suite runs isolated, with executed equal to declared and 0 orphans.

**Part B**
1. **Trees.** A vegetation tile builds one `MultiMesh` per model with the blob's instance count and
   transforms. The canopy surfaces build.
2. **Water.** The water and watercourse surfaces build with the water material.
3. **Picking.** Picking a tree selects its woodland or row object.

**Part C**
1. **Ranges.** The visibility ranges are set as in the table (a unit test reads them).
2. **Attribution.** An attached OSM tile adds its attribution and link to the Data sources popover, and
   removing the source removes it.
3. **The capture.** The reviewer's `context_kralupy` capture shows buildings, woods with trees near the
   track, and water, in all three cameras, with p95 ≤ 16.7 ms on the user's GPU. The numbers go in the report.

## Out of scope

- **Textures, roof shapes, seasons, wind animation and impostors:** beyond Phase 1.
- **Editing context objects.**
- **The re-import report dialog:** T-156.

## Verification

The full client suite, isolated (`LOCALAPPDATA` in scratch, `UV_CACHE_DIR` from `uv cache dir`, `uv`'s folder
on `PATH`). For Part C, also `tools\capture.ps1 -Scenario context_kralupy`, run by the reviewer or the
architect, never by a worker.

## Report back

- Deviations first, each with its reason.
- The files changed.
- Each acceptance criterion with its test name.
- The test counts.
- **A mutation list,** each restored with a matching SHA-256 and with the test that fails:
  - the range check;
  - the LRU;
  - the hidden-kind fetch;
  - the picking ranges;
  - the height-rule wording;
  - the visibility ranges;
  - the attribution entry.

## Part A review (Sonnet, 2026-12-06): PASS WITH FINDINGS, and the fix-round decisions

The review found no blocker. Streaming, refusals, the LRU order, picking, the height wording and the eyes
work, and the GPU capture shows correct winding, materials, placement and shadows (p95 2.31 ms). Of 27
mutations, 19 were killed. The decisions below are binding for the fix round.

1. **View modes.** Context surfaces use a small `ShaderMaterial` from `context_materials.gd`, not a
   `StandardMaterial3D`. It reads the global uniforms the terrain reads (`xray_on`, `xray_focus`,
   `xray_radius`, `diagnostics_on`):
   - x-ray fades the surfaces around the focus as the terrain fades;
   - diagnostics draws them at 40 % opacity;
   - the lit colours stay as they are now.

   Add a test in the style of `test_xray.gd`.
2. **Acceptance criterion 4 is amended.** Hiding one source survives a save and open, because the backend
   stores the source's `shown` (T-157). Round-trip it in a test. The kind eyes are session-only, as the
   terrain and imagery layer eyes are (T-142). Persisting every layer eye is a later, separate change.
3. **The tile cap is per kind.** At most `MAX_CONTEXT_TILES = 96` attached tiles **per kind**: a 2.5 km
   disc over the 512 m grid holds about 75 to 90 tiles. `_select` cuts each kind's selection to its 96
   nearest, so the cap always holds. Test it with `max_tiles = 1` and two tiles in range.
4. **The surviving mutations get killing tests:** M08 (a stale-revision job is dropped), M09 (an `E_BUSY`
   then a result attaches the tile), M10 (at most 2 attaches in one frame), M11 (at most 2 requests in
   flight), M15 (a hidden kind is not picked), M19 (the eye sends `shown == false`), M20 (the refusal status
   once per revision), M24 (a cached tile out of range is not visible).
5. **Refetch only changed tiles.** This needs a backend change; the client must not guess what changed.
   - `ContextTileInfo` gains three fields:
     - `digest: str`, which changes whenever the tile's mesh would: its feature ids, their sources'
       generations, the terrain revision or the base point. It is computed once per index, not per listing.
     - `origin: tuple[float, float, float]`, the same value `context.mesh` sends;
     - `edge_m: float`.
   - The client keeps each attached tile's digest and refetches only when it differs. It uses `origin` and
     `edge_m` for the range test and drops its 512 m constant.
   - Regenerate the protocol docs and add a backend test: hiding one source changes only the digests of its
     tiles.
   - The source eye gets a pending guard like `_toggle_source`: no second request until the reply.
6. **Absolute elevations.** The rows become "Foot elevation" and "Roof elevation", in metres above the
   height datum: the summary's base-point-relative value plus the base height, through `Origin`.
7. **Selection feedback.** The picked object is tinted in the 3D view. Each surface vertex carries its
   object index (`UV2.x` or `CUSTOM0`), and the context shader tints the fragments whose index equals an
   instance uniform `selected_object` (−1 for none). Only the picked tile's instance is set, and a
   deselection clears it. No extra mesh, no z-fighting.
8. **Decoding.** `envelope.gd` decodes vector blobs with `raw.to_vector3_array()`, not a GDScript loop.
   Test it on a blob with a known value.
9. **Smaller fixes.**
   - Commit the Godot-generated `.gd.uid` files of the new test scripts.
   - Picking moves out of `context_field.gd` into `context_picker.gd`, so each script has one concern.
   - `_pressed` cannot go stale when a panel consumes the release.
   - The card heading names the subclass and the Kind row stays. A truncated Source row gets the full name as
     its tooltip.
   - The refusal message gives the number of refused tiles, and it clears on a listing with none.
   - Correct the "12 footprints" comment.

Accepted as they are: the `<u4` decoder (exact below 2^31, and larger values are dropped safely), and
picking that ignores terrain occlusion, until Part C. The capture driver actions the reviewer added in
scratch (`click_building`, `hide_layer`, `wait_context`, `click_empty`) join Part C's capture scenario.
