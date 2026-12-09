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
  - A ray against the tile's surfaces uses their `object_ranges`. Trees use their instance transforms: each is bounded by
    a cylinder, and a ray that meets it is tested against the drawn proxies of its model (T-155 C fix 3). A ray that starts
    inside the cylinder but outside every proxy goes on to the proxies, so a camera under a crown picks the trunk beside it;
    a start inside any proxy, trunk included, hits none of that tree (T-155 C fix 4).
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
    fixture: about 3 000 building footprints, woods covering at least 30 % of the corridor buffer (about 50 % as
    generated), and 40 water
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
   track, and water, with p95 ≤ 16.7 ms on the user's GPU. The numbers go in the report. Amended in fix round 4
   (2026-12-08): water is shown in the orbit and the wayside shots, and the orbit shot names its view (yaw, pitch and
   distance) and the wayside shot its focus station, so the water is in frame. The cab shot keeps the buildings and
   trees ahead; its placeholder body hides the ground, so it is exempt from the water requirement.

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

## Additions to Part B from the T-152 review (architect, 2026-12-07)

- **The tile listing carries the content extent.**
  - A wood, a row, a lake or a river is baked whole in the tile that holds its anchor, so a tile's content can
    reach far past the tile's 512 m.
  - `ContextTileInfo` gains the extent of the tile's members: the union of their bounds, in the listing's
    local coordinates, computed once per index with the digest.
  - The client's tile selection measures the camera's distance to that extent, not to the tile square. A
    long forest whose anchor tile is out of range is still drawn while its near end is in range.
  - **The test.** A wood anchored 3 km away whose edge is 200 m from the camera is selected.
- **Tree instances** use the T-152 transform. The `y` column is the height, and the `x` and `z` columns are
  the crown radius, so the unit tree models are 1 m tall with a crown radius of 1 m. The client never sizes a
  tree.
- **The import dialog** gets fields for vegetation's `near_band_m` (0 to 1 000 m) and `tree_spacing_m` (3 to
  30 m).
  - It shows them only for the `vegetation` kind, with the backend's defaults.
  - A refusal names the field.
- **Picking** a tree selects its object: its woodland, its tree or its row, as `object_index` gives it.

## Part A fix round 1, re-review (Sonnet, 2026-12-07): PASS WITH FINDINGS, and the decisions for fix round 2

The windowed GPU capture confirms decisions 1–9:
- x-ray fades the buildings with the terrain;
- diagnostics dims them to about 40 %;
- a clicked building is tinted and its neighbours are not;
- the card shows absolute elevations;
- hiding one source refetches only the tiles whose digest changed.

The capture ran 11 238 frames at p99 2.85 ms. 37 of 48 mutations were killed. Round 2 fixes one
performance regression and pins what the survivors showed.

1. **Tile origins are computed once per index.**
   - `handle_context_tiles` called `tile_origin` (a numpy `points_to_godot`) for every tile on every call. A
     warm listing of 1 000 tiles took 26 ms, against 1.7 ms on master. That is why the 50 ms timing test
     failed under load.
   - Compute each tile's origin in `build_index`, where the stamp already holds the base point, and store it
     on the tile entry beside the digest. The handler only reads it.
   - Keep the 50 ms bound.
   - Add a deterministic test: a warm `context.tiles` calls neither `tile_origin` nor `points_to_godot`.
     Count them with a monkeypatch.
2. **The shader is tested by behaviour, not by its text.**
   - Follow `test_xray.gd`: drive the global uniforms (`xray`, the focus and `diagnostics_on`) and check the
     context material's resulting alpha.
   - If a headless render cannot read it back, pin the three lines the mutants changed:
     `float alpha = xray_zone(world);`, `if (diagnostics_on) {` and `ALPHA = alpha;`.
3. **Tests for the survivors:**
   - C1, C4 and N1: take the reviewer's three unit tests from
     the reviewer's scratch test `test_scratch_perkind.gd` into the field tests. They cover the cap
     per kind, eviction per kind, and an attached tile whose listed digest changes.
   - S3: the tint survives when the selected object's tile is replaced by a new digest.
   - S5: a non-zero object index is tinted, and object 0 is not.
   - P2: a release reaches the picker through `_input`. Push a real `InputEventMouseButton` through the
     viewport, and do not call `release` directly.
   - B5: a new terrain revision gives a new digest.
   - B6: with a base point set, the listing's `origin` equals `context.mesh`'s origin.
4. **MSAA.**
   - `TerrainMaterial.use_coverage` also rebuilds the context shader in its alpha-to-coverage flavour, as it
     does for the sleepers (ADR 0011).
   - `test_xray.gd` covers the context shader too.
5. **The protocol text.** The `context.tiles` summary names `digest`, `origin` and `edge_m` in one sentence.
   Regenerate `ipc.md` with the tool.
6. **One constant.** The shader code formats `DIAGNOSTICS_ALPHA` in; there is no literal `0.4`.
7. **The eye's pending state.**
   - While a context eye waits for its reply, it shows the dimmed, disabled icon that the terrain eye uses
     when it is blocked.
   - It returns to its state when the reply comes.
   - **The test:** the icon is disabled while the reply is pending.
8. **The refusal message.**
   - It clears when the Buildings kind is hidden, or when every source of that kind is hidden.
   - It names what helps: "Some buildings could not be shown: 1 tile is too dense or took too long to build.
     Import a smaller area or fewer sources."
   - The count and the plural stay as they are.
9. **Accepted as they are:** the row truncation, because the tooltip carries the full name and count.

## Part B launch notes (architect, 2026-12-07)

These notes add to the Part B contract and to "Additions to Part B from the T-152 review". They follow from the
T-152 and T-153 fix rounds.

1. **Vegetation follows the alignments.**
   - `context.tiles` lists a vegetation digest that also changes when an alignment is added or replaced.
     Buildings and water digests do not change then.
   - The field already refetches by digest.
   - **The test:** a listing where only the vegetation digests changed refetches only the vegetation tiles.
2. **The import dialog's vegetation fields.**
   - `near_band_m` goes from 0 to 1 000 m, and its default is the backend's. The hint reads: "0 turns the
     near band off. A value below 6 m is widened to the 6 m track clearance."
   - `tree_spacing_m` goes from 3 to 30 m.
   - Both show only for the `vegetation` kind. A refusal names the field.
3. **The Inspector card in words.** Read the summary keys from `protocol/messages.py`'s `context.mesh` text.
   - **A wood or tree:** its canopy height and rule, as buildings do, and its tree count.
   - **A point or row refused at the cap** (`trees` 0; a point also has `height_rule` ""): "Not drawn: this
     tile's tree budget is full."
   - **A lake.** It shows its level and rule, plus `inputs.terrain` where present:
     - `shore`: "Level 201.3 m: from its shore on the bare ground", or "… on the surface model";
     - `anchor`: "… from the terrain at its anchor point";
     - `none`: "… at the project's base height: no terrain lies under it".
     - `inputs` may be missing or `{}`; the card handles both.
   - **A watercourse:** its width and its rule in words, from the source's width attribute or the default for
     its subclass, and its length.
4. **The thinned notice.**
   - When an attached vegetation tile reports `thinned`, one status message says: "Some woods are drawn
     with fewer trees: a tile's tree budget is full."
   - It clears when Vegetation is hidden, or when no attached tile is thinned, as the buildings' refusal
     message does.
5. **The content extent is a backend change in this part.**
   - `build_index` computes the extent of each (tile, kind) once, beside the digest, in the listing's local
     coordinates.
   - `ContextTileInfo` carries it.
   - Regenerate `ipc.md` with the tool.
   - Backend tests:
     - the extent covers a wood that reaches past its tile;
     - a warm listing computes no extent.
6. **T-153 fix round 2 runs in parallel.** It changes when `inputs.terrain` says `surface`, and draws rivers
   flat in a project with no terrain. Part B's card depends only on the keys above.

## Part B review (Sonnet, 2026-12-07): PASS WITH FINDINGS, and the decisions for fix round 1

The review found no blocker.
- The three cameras, the view modes, hiding, the import dialog and the thinned notice behave as specified in
  the windowed GPU capture.
- A MultiMesh readback in the real renderer matched every sampled transform and its custom data.
- The heavy tile (72 335 instances) runs at p95 7.2 ms and p99 7.6 ms.

Four should-fix findings remain:
- the tree card prints a placeholder;
- selected trees and water show nothing in the 3D view;
- a tree cannot be picked from above;
- 28 of the reviewer's 52 mutants survive.

Fix round 1 carries:

1. **The tree card** (`inspector_panel.gd: height_text`). A tree's summary has no `inputs` (ipc.md).
   - With no `inputs`, the attribute rule reads "…: from the source's height attribute", and the surface rule
     reads "…: measured from the surface model". No parenthesis, no "( = —)", and no "0 of 0 samples".
   - Guard a JSON null for `inputs`, as `level_text` does.
   - The unit test uses the backend's real tree shape, with no `inputs` key. It kills X28, X41 and X42.
2. **The selection is visible for trees and water.** Take the reviewer's design:
   - **The owner index** goes into the unused `.g` of each instance's custom data: `Color(variation, owner, 0, 0)`.
     Float32 holds every index up to 2^24 exactly.
   - **`TREE_CODE`** gains `instance uniform int selected_object = -1;`. When
     `int(INSTANCE_CUSTOM.g + 0.5) == selected_object`, it mixes `ALBEDO` toward the existing selection yellow.
   - **`set_selected_object`** sets the uniform on every node of `_instance_nodes` as well as on the surfaces. A
     selection writes no instance data.
   - **The water shader** gains the same uniform and tests `UV2.x`, which already holds the object index.
   - **Tests:**
     - selecting a tree, a row and a lake sets the uniform on the right nodes;
     - deselecting resets it to −1;
     - a unit test reads back the custom data's `.g`, where the dummy renderer allows. Otherwise the tile's own
       copy, as `instance_transform` does.
3. **A tree picked from above.**
   - Before the wall loop, `_cylinder_hit` tests the top cap:
     `t = (origin.y + height − from.y) / direction.y`, accepted when `t ≥ 0` and the horizontal distance from the
     axis is at most the radius.
   - **Tests:**
     - a ray straight down through a crown picks it;
     - a ray from above beside the crown does not;
     - a hit behind the ray is refused (X05);
     - a hit below the ground is refused (X06).
4. **The surviving mutants get killing tests:**
   - **Extent:**
     - X01 and X02: the camera outside the box on the z side, both signs;
     - X03: the listing's `extent` is read;
     - B03: in the backend, two woods in one tile give the union of their extents.
   - **Pick:**
     - X04: two instance owners, the second picked;
     - X32: the last owner index is accepted, one past it is refused.
   - **Thinned plumbing:**
     - X20: an unthinned vegetation tile leaves the status empty;
     - X23 and X24: a reply with `thinned` true reaches the tile and the notice, without a hand-set flag.
   - **Water:**
     - X12: the water's alpha is 1, or its blend is opaque;
     - X13: the normal depends on `TIME`;
     - X34: the shader may not declare `hint_screen_texture` or `hint_depth_texture`, nor use `SCREEN_TEXTURE` or
       `DEPTH_TEXTURE`.
   - **The MSAA flavour,** X47 and X48: both shaders get the flavour call under MSAA. Assert what
     `ContextMaterials` produces.
   - **The dialog,** X17 and X19: the near band's lower bound and the spacing's upper bound.
   - **The notice's wording,** X39: assert the new sentence of item 9.
   - **X37 and X07,** the MultiMesh content: no unit test can read the MultiMesh headless. The windowed readback
     joins the capture driver in T-155 C (recorded there). Reword the docstring of `instance_transform`, which
     claims more than it checks.
   - **The shader constants** X09, X10, X11 and X40 are left to the capture.
5. **The extent contract.** The `context.tiles` method text and the Struct comment say it plainly:
   - "four numbers: min x, min z, max x, max z";
   - "in metres, in Godot axes relative to the base point (z = −(N − N0))";
   - "the frame of `origin`".

   Regenerate `ipc.md` with the tool.
6. **Install and pick cost** (nit, taken):
   - fill `multimesh.buffer` from a `PackedFloat32Array` built in the worker job, not by per-instance calls on
     the main thread;
   - prefilter `pick` with each instance set's AABB, as the surfaces do.

   Report the install time of the reviewer's 58 848-instance tile and one pick's time, before and after.
7. **The water comment** (`water_material.gd:7`): the water keeps Godot's default back-face culling. Say so.
8. **The canopy slab's flat top** is left as it is. Within-slab variation is roadmap item F84.
9. **The thinned notice:** "Some trees are not drawn: a tile's tree budget is full. A wider tree spacing at
   import draws more of them." It is true for refused woods, points and rows, and it names the remedy.
10. **The import dialog:**
    - the Near band and Tree spacing rows go below the Kind row;
    - at 1 600 × 900, Name and Licence stay visible without scrolling;
    - capture or unit-test the spacing-only refusal message.
11. **The `.gd.uid` files** of `test_tree_models.gd` and `test_water_material.gd`.
    - Run one isolated `--headless --path client --import`, under F73/F78, and add the two new sidecars with
      `git add -N`.
    - Check that no other `.uid` changes.
12. **Declare** the two out-of-scope items: the "A A" typo fix and `test_a_hidden_kind_is_selected_but_not_requested`.
    Both are accepted.
13. **The full client suite in the worktree.** The reviewer's scratch copy failed
    `test_envelope_export_live.gd:109-111`, probably because the copy has no `.git`. Run the full suite (`-a tests`)
    in the worktree, and report that test.

## Notes for Part C, from the Part B review (architect, 2026-12-07)

1. **F80, the capture's process kill.**
   - `tools\capture.ps1` force-kills every backend process started during its run. That kills the backends of
     other agents' test suites that run at the same time.
   - The T-155 B reviewer used a path-scoped copy that killed only the backend its own run started, and it
     worked.
   - Part C makes the repository's script do the same: kill only the processes the capture itself started,
     identified by their parent chain or by the scratch path on their command line, never by name alone.
2. **The MultiMesh readback joins the capture driver** permanently.
   - Sample about 50 instances per set, and compare their transforms and custom data with the blob. The
     tolerances are the ones the review measured: 0 on transforms, 0 on custom data.
   - It is the only check of mutants X07 and X37: headless, the dummy renderer reads back identity.
3. **F6:** buffer each centreline, then union (recorded earlier).
4. **The roadmap gains F84,** the canopy slab's within-slab variation, which the T-155 B review found flat.

## Part B fix round 1, re-review (Sonnet, 2026-12-07): PASS WITH FINDINGS, and the decisions for fix round 2

The windowed capture (RTX 4060, 1600×900) confirms most of round 1:
- **The MultiMesh layout:** a rotated, non-uniformly scaled basis reads back with 0 deviation in the real renderer,
  and so do sampled instances of every set.
- **The selection tint:** each kind turns yellow with a matching Inspector card (row, wood, canopy, scrub, lake,
  river, stream), and a click on empty ground clears both.
- **The top-cap pick:** a steep pick at the crown selects the tree.
- **Install time:** the 58 800-instance tile installs in 8 ms instead of 37 ms.
- **The tree card and the extent contract** are met.
- **Mutants:** 26 of 35 killed.

Round 2 covers what is left.

1. **The dialog at 1600×900 (F1, decision 10 not met).** With vegetation, Name is below the fold and Licence is
   cut by the footer. The two vegetation rows add about 120 px.
   - **Near band and Tree spacing share one row,** as two labelled fields side by side, each with its range hint
     under it.
   - **If Name and Licence still do not both fit,** Name moves directly below Kind, for every kind. The relative
     order of the other rows stays.
   - **The test is a layout test, headless:**
     - the dialog runs in a 1600×900 window, with the vegetation kind chosen;
     - the Name and Licence inputs, and their hints, lie fully inside the visible rect of the form's scroll
       container;
     - the same holds for water, buildings and terrain.
   - Report the pixel margins you measured.
2. **The thinned notice's remedy (F2).** A wider spacing draws fewer trees, not more. The notice reads: "Some trees
   are not drawn: a tile's tree budget is full. A wider tree spacing at import uses fewer trees, so all of them
   fit."
3. **A camera inside a crown (F3).** `_cylinder_hit` returns the exit root when the ray starts inside the cylinder,
   so a camera within a crown's radius selects that tree for almost any click.
   - **A ray that starts inside a tree's pick volume does not hit that tree,** neither its wall nor its cap.
   - Test: a camera inside one tree's crown, aimed at a second tree 100 m away, picks the second tree.
4. **Tests for the survivors (F4).** Each test must fail on its mutant.
   - **N02:** pack a rotated, non-uniformly scaled basis, and compare the buffer with the expected row-major
     values one by one.
   - **C05 and C06:** a tree whose ground is at y = −16 m, picked through its cap and through its wall.
   - **C02:** a camera outside the radius and below the crown top, whose ray meets the cap's plane only behind
     the camera. It must not hit.
   - **C04:** a steep ray that enters through the cap, where the wall's root is farther. The hit distance is the
     cap's.
   - **T01, T02, W02 and W03 (the tree and water tint):** they cannot fail headless. They move to Part C's
     capture driver, which checks the selected object's pixel colour (see the Part C notes).
5. **The pick cost on a heavy tile (F5).** A click on the 58 800-instance tile still takes 78–89 ms, about five
   frames. The tile's AABB is crossed by almost every ray, so the per-instance loop still runs.
   - **The worker job clusters each instance set** by a 32 m grid of cells in x and z. Each cluster gets its own
     AABB, crown radius and height included.
   - **`pick` tests the set's AABB, then the clusters' AABBs, then only the instances of the clusters it
     crosses,** nearest cluster first. Stop once a cluster's entry distance is beyond the best hit.
   - **Target:** a click on the heavy tile within 5 ms. Report the reviewer's heavy tile before and after,
     measured headless with the same tile.
   - Test: on a two-cluster set, a ray that crosses only one cluster tests none of the other cluster's
     instances. Count the instances tested.
6. **The first install's 84 ms frame (F6)** is accepted. It is first-use resource creation, measured under load.
7. **The refusal text's colour (F7).** The footer's refusal uses the theme's error colour, the same as the inspect
   error. Check both presets.
8. **The scrub card (F8).** A scrub card counts "Shrubs", not "Trees". Every other vegetation subclass keeps
   "Trees".
9. **Suites.** The full client suite runs in the worktree, isolated:
   - LOCALAPPDATA and APPDATA in short scratch folders;
   - UV_CACHE_DIR from `uv cache dir`;
   - uv first on PATH.

   It must report executed equal to declared, and 0 orphans. Run the backend tests you touch, with
   `gen_protocol_docs --check`. No capture this round; the re-review runs one.

### Fix round 2: outcome and one amended requirement (architect, 2026-12-07)

- **Item 1 is amended.** The settings form is taller than the window at 1600×900 for every kind: Licence ends
  about 204 px below the visible rect, or 315 px with the vegetation rows, whatever the order of the rows. So:
  - Name sits directly below Kind for every kind;
  - Name, with its hint, is visible without scrolling for every kind;
  - Attribution and Licence are reached by scrolling, and the scroll bar shows whenever the form is taller than
    its rect.

  The real risk was importing under a name the user never saw, and this order removes it.
- **The pick clusters.** On a 58 848-tree stand-in tile, a pick takes about 2.4 ms instead of 94 ms (about 920
  instances tested). Building the clusters adds about 125 ms to the worker job, off the main thread.
- **The early stop uses `>=`.** A cluster entered at the best distance cannot hold a nearer hit, since a pick
  accepts only a strictly nearer one.

## Part B fix round 2, re-review (Sonnet, 2026-12-07): PASS WITH FINDINGS, and the decisions for fix round 3

**Every behaviour change works in the real renderer at 1600×900.**
- **Name** sits directly below Kind and is visible for every kind.
  - Water, buildings and terrain fit whole, Licence included.
  - Only vegetation overflows. It shows the scroll bar.
- **Picks** on the reviewer's 58 800-instance tile take 0.2–0.9 ms instead of 65–75 ms. Across 500 rays they agree
  with brute force, with no mismatch.
- **A camera inside a crown** picks the shrubs beyond it.
- **The words.** The notice and "Shrubs" read as decided, and the refusal is in the error colour in both presets.
- **The layout read-back** is still 0 deviation. Frame times are as before.
- **The flake** in `test_backend_roundtrip.gd` did not recur. The likely cause is a concurrent capture's process
  sweep, now path-scoped (F80).

**The headless layout test is an approximation.** The headless margins differ from the real window's. It is kept
as a guard, and the capture is the proof.

**Round 3 adds tests only, with no change in behaviour.** Each test must fail on its mutant.
1. **C06, the cylinder's ground height lost in `_cylinders_of`.** Two pick-level tests through `build_job`,
   `set_instance_sets` and `pick`, for a tree of radius 2 and height 8 standing at y = −16:
   - a horizontal ray at y = −12, from x = −10 along +x, hits at t = 8;
   - a ray straight down from (0, 10, 0) takes the cap at t = 18.
2. **K06, the cluster sort removed.** On a ray along +x at z = −5, y = 1, from x = −10, the trees are listed in the
   order x = 70, 130, 5. The pick is the tree at x = 5, at t = 14.
3. **I04, the inside test doubled.** A crown of radius 1 m and height 2 m stands at (10, 0, −10), and a camera at
   (11.5, 1, −10) looks along −x. The camera is outside the crown, so it hits at t = 0.5.
4. **K10, the box without "− radius".** For a tree of radius 1 at (10, 0, −10), a ray along +x at z = −10.5, y = 1
   hits at t = 10 − √0.75.
5. **D04b, Name placed above Kind.** Assert `name_row().get_index() == kind_row.get_index() + 1`.
6. **Accepted as they are:**
   - K02 (clusters as strips): it only costs speed;
   - K12 (the counter is read only by tests);
   - K04 (`>`): it is equivalent;
   - I02 (a camera under the tree's foot);
   - the vegetation pair's captions above its fields;
   - the T-140 leftover file in a scratch layout.
7. **Suites.**
   - Run the four mutations of items 1–4 and the one of item 5, each restored with a matching SHA-256.
   - Run `test_context_tile.gd` and `test_import_dialog.gd`.
   - Run the full client suite, isolated, with executed equal to declared and 0 orphans.

### Fix round 3: outcome (architect, 2026-12-07)

The five tests (six functions) kill C06, K06, I04, K10 and D04b. Each mutant was restored with a matching SHA-256,
and the diff changes test files only. The full client suite passes: 1 282 of 1 282, 0 orphans. The architect
accepted the round on reading the diff. **Part B is done.** It merges into main after T-151 B's commit, regenerating
`docs/protocol/ipc.md`.

## Part C launch notes (architect, 2026-12-07)

Part C builds on Parts A and B as merged into main. The contract above stands, with the amendments below. The
earlier "Notes for Part C, from the Part B review" are binding too.

### 1. Distance culling

- **How Godot measures a range.** The Godot 4.7 documentation (the visibility-ranges tutorial) measures the
  distance from the camera to the centre of the node's AABB. A `MultiMeshInstance3D` is one node, so its
  instances are never culled one by one.
- **Fade mode.** Fade mode Self forces transparent rendering while an object fades, which costs frame time.
  - Every context node uses `VISIBILITY_RANGE_FADE_DISABLED`.
  - Its `visibility_range_end_margin` is 10 % of its range, as hysteresis. That is this task's "fade margin".
  - If the capture shows popping that the reviewer judges jarring, Self can be tried later as a measured
    change. It is not part of this round.
- **The ranges** are the table's. They are constants in one place, and the unit test reads them from the
  nodes, not from the constants.
- **Trees by cell.**
  - A tile's instance sets are split into cells of 256 m on the tile's grid. A cell holds the instances whose
    position lies in it, and each cell is its own `MultiMeshInstance3D`. The node's AABB centre is then within
    about 181 m of every tree it draws.
  - The split is made in the worker job that already builds the 32 m pick clusters, from the blob's own
    positions. Bucketing positions is view work, not geometry. No transform changes, and the node stays at
    the tile's origin.
  - Picking, the owner index in the custom data, the selection uniform and the thinned notice work across
    cells.
  - `set_selected_object` reaches every cell node.
  - **Test:** a wood whose trees span 3 km in one tile becomes at least 12 cell nodes, and each node's AABB is
    at most 256 m on a side, plus the crown radius.
- **Long surfaces.** A canopy, water, wall or roof surface whose AABB half-diagonal, measured horizontally, is
  more than a third of its range gets no end range. It is drawn while its tile is attached, and streaming
  bounds it.
  - Count such surfaces in the field's statistics.
  - This is F82's case, a whole wood baked in one tile. Real data will say whether it matters.
  - **Test:** a 5 km lake has range 0, and a 400 m lake has the water range.

### 2. Attribution

- **The entries.**
  - `Session` gains `set_context_data_sources(entries)`.
  - `data_sources()` returns the terrain entries and the context entries together, merged by `source_id` and
    sorted by it. A terrain entry wins over a context entry for the same id.
  - `EventBus.data_sources_changed` is emitted once per real change, as now.
  - `TerrainField` keeps calling `set_data_sources` unchanged.
- **The sources in view.**
  - `ContextField` derives the attached sources from the `source_id` of the features in its attached tiles
    (`context.tile`).
  - It maps them to the session's source list for `attribution` and `licence`.
  - It recomputes them when a tile attaches or is freed, and when the sources change.
  - A source with no attached tile is not listed.
- **OpenStreetMap.**
  - A context source is OpenStreetMap when its `format_id` is `osm-xml`. That covers both a `.osm` file and
    the Overpass provider of T-154 C.
  - Its entry gains `link`, which is always the client constant `https://www.openstreetmap.org/copyright`.
  - **Privacy and safety rule:** a link never comes from source data, a licence string or the backend. The
    popover shows it as a `LinkButton` whose press opens the constant through `OS.shell_open`. The call goes
    through a seam, so no test opens a browser.
  - The status bar's attribution text adds "© OpenStreetMap contributors" whenever an OSM source has an
    attached tile.
- **Tests:**
  - attaching an OSM tile adds the entry, the link and the status text;
  - freeing the tile, or removing the source, removes them;
  - a terrain entry and a context entry for different ids are both listed, and the terrain entry wins on a
    shared id;
  - a non-OSM source has no link, even when its licence or attribution contains a URL.

### 3. The capture scenario `context_kralupy`

- **`tools/write_import_samples.py`** writes the scenario's synthetic sources around the public Kralupy
  fixture. The data is seeded and deterministic, and no real data is used.
  - About 3 000 building footprints, as GeoJSON.
  - Woods covering at least 30 % of the corridor buffer (about 50 % as generated), as GeoJSON. Some reach into the 150 m band, so trees
    show near the track.
  - 40 water areas and lines, written as OpenStreetMap XML (`.osm`), so the capture also shows the OSM
    attribution.
  - The corridor buffer is built line by line, then unioned (see item 4).
  - Record the generator's seed and the counts in the scenario file's comment field, if it has one, or in the
    script's docstring.
- **The scenario** imports them through `${COYPU_CAPTURE_SAMPLES}`, as the existing scenarios do.
  - The shots: orbit, wayside and cab, each long enough for frame-time statistics.
  - The scenario needs no `${COYPU_DATA}`.
- **The capture driver** gains two permanent checks, each writing a PASS or FAIL line and its numbers into
  the manifest:
  1. **The MultiMesh readback** (Notes for Part C, item 2). Sample about 50 instances per set (per cell
     node now), and compare the transforms and custom data with the blob. The tolerance is 0. It covers
     mutants X07 and X37.
  2. **The selection tint** (T01, T02, W02 and W03 of the Part B fix-round-2 notes).
     - Select a tree of a wood, a row tree, a lake and a river in turn.
     - Read the viewport pixel at each object's projected position, selected and not selected.
     - Require the selected pixel to move toward the selection yellow by a stated margin.
     - Report the margins measured.
- **F80, `tools/capture.ps1`.**
  - The script kills only the processes it started itself: the Godot process tree it launched, found by its
    parent chain, or by the scratch path on the command line. Never by image name alone.
  - Exit code 3 keeps its meaning for a backend the capture started that is still alive.
  - The reviewer checks it by running a capture beside a running client suite. The suite's backend must
    survive.
- **Workers never run the capture.** The reviewer runs it on the user's GPU and reports p95 and p99 per
  camera. The worker makes sure the scenario parses: `test_capture_scenario.gd` covers the new file.

### 4. F6 from T-152: the band's buffer

- In the vegetation builder, the near band no longer buffers the union of the centrelines. It buffers each
  centreline on its own, then unions the buffers.
- **Test:** a 20 km self-overlapping loop. Its band equals the old band to a relative symmetric-difference
  area of 1e-6.
- **Report:** the band's time on that loop, before and after. T-152 measured 3.5 to 6.9 s before.
- The golden files must not change. A change is a finding.

### 5. Out of scope for this round

- Within-slab canopy variation (F84).
- Per-tile spanning (F82).
- The real-data counts of F79 and F82. The reviewer may take them with `${COYPU_DATA}` if it is set, and
  nothing in CI needs them.

### 6. Report back, in addition to the list above

- **The mutation list adds:**
  - each range constant;
  - the cell size;
  - the long-surface rule;
  - the terrain-over-context merge;
  - the OSM rule (`format_id`);
  - the link constant;
  - the status text;
  - the removal on freeing a tile;
  - the per-line buffer.
- **Install times:** the cell split's cost on the reviewer's 58 848-instance tile, before and after.

## Part C review (Sonnet, 2026-12-08): FAIL, and the decisions for fix round 1

What is sound:
- **Culling:** the 256 m cells, the ranges, the hysteresis and the long-surface rule.
- **Attribution logic:** the fixed OSM link reachable only through the constant, the credit withdrawn when a
  tile or source goes.
- **F80** (the capture kills only its own process tree, proven beside a running suite) and **F6**.
- **Performance:** p95 at most 5.2 ms in every camera, about a third of the 16.7 ms limit.
- **The MultiMesh read-back** is exact in every run, and it fails on a reordered buffer.
- **Suites:** the full client suite 1 317 of 1 317; backend 2 647 with both extras.

The FAIL is criterion 3:
- the shipped `context_kralupy` capture exits 1 on its own scenario;
- it shows no water;
- its selection-tint check cannot pass reliably.

The popover also has three UI defects.

1. **The capture scenario shows what criterion 3 asks for (B1).**
   - `_wait_for_terrain` waits only when the scenario imports terrain or imagery. A context-only scenario
     never waits on a field that cannot settle.
   - `context_kralupy` imports the synthetic terrain as `terrain_synthetic.json` does. Buildings, woods and
     water then sit on the ground.
   - **Every shot shows water** (orbit, wayside and cab), together with buildings and trees near the track.
   - **The synthetic lake lies where the synthetic terrain stays below its surface.** Move or reshape it in
     `tools/write_import_samples.py` so its interior shows as water, not as rings. Do not change the
     synthetic terrain, which other scenarios use. Do not change the water geometry rule of T-153.
   - **The run passes:** it exits 0 with no error line. The reviewer judges the images.
2. **The tint check is deterministic (B2).**
   - **The order:** the context checks run before the frame timing. They start only after the camera's
     global transform has been unchanged for 10 consecutive frames. A 10 s timeout is an error.
   - **The poses:** each target has its own camera pose in the scenario, aimed at a known synthetic object
     within its visibility range. A target is found by that pose, not by whatever the shot happens to frame.
   - **The candidates:**
     - collect every grid pixel whose pick hits the target, nearest first;
     - skip a pixel whose colour equals the clear colour;
     - try up to 8 candidates.
     - A target passes when one candidate's margin is at least 0.05. It fails when none does or none is found.
   - **Every target is required:** `wood_tree`, `row_tree`, `lake` and `river`, plus a building if no other
     check already covers the building tint.
   - **Report** the margins of three consecutive runs of the shipped scenario. Each target must pass in all
     three.
3. **`wood_tree` is a tree instance (S1).**
   - The target accepts only a pick that hits a tree instance, never the canopy slab.
   - **Report** the windowed mutant that sets the tree shader's tint to 0.0 (`context_materials.gd`, the tree
     tint). It must now fail the check.
4. **The OSM link is readable in both presets (S2).**
   - Give `LinkButton` explicit font colours in both themes, `engineering_theme.tres` and
     `sandbox_theme.tres`: normal, hover, pressed, focus and hover-pressed. Do not put per-control overrides
     in `ui_shell.gd`.
   - **Test:** for each preset, the link's resolved font colour has a contrast ratio of at least 4.5:1
     against the popover panel's background colour.
   - **Report** a popover capture in each preset.
5. **The popover agrees with the status bar (S3).** An entry that has the OSM link and no attribution text of
   its own shows `ContextField.OSM_ATTRIBUTION` as its text, not "No attribution recorded for this file".
6. **The popover texts cover every kind, in a fixed order (S4).**
   - **The new texts:**
     - `POPOVER_INTRO`: "Where the terrain, imagery, buildings, vegetation and water on screen come from."
     - `POPOVER_EMPTY`: "Nothing imported is shown, so there are no sources to list."
     - `SOURCES_TOOLTIP`: "Click to see where the terrain, imagery, buildings, vegetation and water come
       from."
   - **The order:** the popover lists terrain, imagery, buildings, vegetation, then water, and by name
     (case-insensitive) within a kind. `Session.data_sources` keeps its accepted order; only the popover sorts.
7. **Picking matches what is drawn (N1).**
   - The picker skips a cell, tile or node that the renderer culls. The rule: the distance from the camera to
     the node's AABB centre lies outside its visibility range, with the hysteresis margin as the renderer
     applies it.
   - **Test:** a tree cell beyond 1 200 m and a building beyond 2 500 m are not picked; the same objects within
     range are.
8. **Tests for the surviving mutants (S5).**
   - **F08:** pin the literal status text "© OpenStreetMap contributors", not the constant.
   - **F04 / F04i:** a source renamed while its tiles are attached updates the credit, through
     `EventBus.source_list_changed`, at unit and integration level.
   - **C04:** a wood that spans more than one cell along z splits along z, and the cell keys use x and z.
   - **C02:** the cell size is exactly 256 m. Pin the cell count of a known extent.
   - **M08:** the long-surface rule at exactly a third (`>`, not `>=`).
   - **U04:** the popover shows the link only for the constant, never for another link value.
   - **V05:** test the clearance the band uses, read from the band itself, not from `_buffered()` called
     separately.
   - **V02:** accepted. The spec asks only for equality, and the speed-up is recorded below.
   - **Report** the mutation table with SHA-256 restores.

**Recorded by the architect:**
- **F6:** the deviation is accepted. Buffering per chord meets the 1e-6 equality the spec sets. Buffering per
  centreline does not, at 150 m: rel 8.8e-6. On a quiet machine, the per-chord band takes 0.78 s on the 20 km
  loop, against 3.52 s before. This note amends launch note 4: the band buffers each chord of each
  centreline, then unions the buffers.
- **The worker's deviations 1 to 6** are accepted as judged.
- **The flaky timing test** is F85.
- **The isolated frames over 16.7 ms** (1 to 4 per shot, at most 62 ms) are accepted as hitches. The p95 limit
  holds by a factor of three.

## Part C fix round 1 (worker report, 2026-12-08), and the decisions for fix round 2

**Fixed in round 1:**
- the context-only wait;
- the link colours in both themes;
- the popover texts and their order;
- picking only what is drawn;
- most of the surviving mutants;
- a driver bug: a passing target was recorded as failed, because `merge` kept `passed: false`.

**Suites:** the full client suite passes 1 331 of 1 331, and the backend 2 650.

**Criterion 3 still fails.** In every windowed run, the selection-tint check fails on its own scenario:
- `wood_tree` and `building` pass;
- a tree row's margin is exactly 0.0 on all 8 candidates;
- no lake and no river is found.

1. **The tree-row tint is a real defect. Find its root cause and fix it.** A selected tree row is not tinted.
   - **Test this first:** the GPU may hold MultiMesh custom data as 16-bit floats in this renderer. A 16-bit
     float holds every integer only up to 2 048, so an owner index above that can no longer be matched within
     0.5 by `abs(owner - float(selected_object)) < 0.5`. The CPU read-back stays exact either way, which is why
     it passes.
   - **Report** the owner indices of the failing tree-row candidates.
   - **If this is the cause:**
     - encode the owner in two custom-data channels that each stay exactly representable, for example
       `g = floor(owner / 1024)` and `b = owner % 1024`;
     - match both channels in the tree shader;
     - update `expected_row` and the read-back.
     - **Unit test:** owners 0, 2 047, 2 049, 4 097 and 65 535 round-trip through a simulated 16-bit rounding and
       select only their own instances.
   - **If it is not the cause,** find the real one and report the evidence.
   - **Windowed:** the `row_tree` margin is at least 0.05.
2. **Tint-check poses are free camera poses.**
   - **Defined from the baked frame table:** a station, a signed lateral offset in metres, a height above the
     track, and the target's lateral offset. Interpolating the frame table is view work, as the client does
     everywhere.
   - **A check camera of its own:** the driver places a dedicated `Camera3D` directly, with no damping and no
     train following. It makes it current only for the check, and returns to the shot's camera afterwards.
   - **Before picking,** it waits until the context field has no pending tile request for that camera and the
     transform has been still for 10 frames.
   - This replaces "seek the station, then wait for a still orbit camera", which is where the run-to-run
     difference came from.
   - **The lake pose** aims at a flat lake 56–80 m from the track. T-153's flatness rule stays as it is.
   - **The generator change** (lakes at 20–80 m from the centreline) is accepted. **Report** which water each of
     the three shots shows. Every shot must show water.
3. **Determinism.**
   - Three consecutive windowed runs of the shipped `context_kralupy` must pass, with exit 0.
   - For each target, report the candidate count, the margins tried and the margin chosen.
   - The candidate counts must be the same in all three runs, or you must explain the difference.
4. **`tools/capture.ps1` never re-syncs the environment.** Use `uv run --no-sync` for the sample writer. A plain
   `uv run` drops the `gis` extra from the developer's environment, so the `UV_NO_SYNC` workaround must no
   longer be needed.
5. **Still owed from round 1:**
   - the windowed tree-tint mutant, which must now fail the check (item 3 of round 1);
   - the popover captures in both presets, with contrast ratios against the panel colour read from each theme
     (item 4);
   - the mutation table with SHA-256 restores (item 8);
   - `gen_protocol_docs --check` and `make_golden`;
   - the full backend suite after the generator change.
6. **Accepted as reported:**
   - the driver's `merge(..., true)` fix;
   - the recorded `margins`;
   - the two stale expectations fixed in `test_ui_preset.gd`;
   - the station change, which item 2 now supersedes.

## Part C fix round 2 (worker report, 2026-12-08), and the decisions for fix round 3

The diagnosis of the row-tree tint failure (fix round 2) points to the pick model, not the tint path.

- **The cause, by the code.** `ContextTile.pick` treats a tree as a vertical cylinder of the crown radius and the full height.
  `TreeModels` draws something else:
  - a broadleaf crown is an ellipsoid with centre y 0.62 and radii (1, 0.38, 1) in the unit model, so it spans y 0.24 to 1.0;
  - below the crown there is only a trunk of radius 0.08, up to y 0.45;
  - a conifer is a cone from y 0.2 to the apex;
  - a shrub is an ellipsoid with centre y 0.5 and radii (1, 0.5, 1).

  About 40 % of a broadleaf cylinder's side silhouette is therefore not tree. A check camera aimed at the foot of a tree row
  takes its candidates nearest the picture centre, which are the empty lower corners of the cylinders, so the drawn pixel is
  ground and the margin is exactly 0. The x-ray zone is ruled out: `xray_on` is true only in the X-ray view mode. The 16-bit
  owner hypothesis was refuted in round 2.
- **The decision: the pick tests the drawn shape.** What the user sees is what a click selects.
  - The cylinder and the cluster boxes stay as the coarse bound.
  - An instance whose cylinder the ray crosses is then tested against its model's own proxies, in the unit model space:
    the ray goes through the affine inverse of the instance transform, and the hit point is mapped back.
  - Broadleaf: the crown ellipsoid and the trunk cylinder. Conifer: the cone (its side and its base cap) and the trunk.
    Shrub: the ellipsoid.
  - `t` stays the tile-local distance along the original ray.
  - The proxy dimensions are constants in `TreeModels`, used by both `_build` and the pick, with no duplicated numbers.
- **Confirm before the fix.** A temporary diagnostic logs, for each tried row-tree candidate, the hit point in unit model
  space (y, radial distance) and whether it lies inside the drawn model. It is removed after the fix.
- **Pass/fail must be stable across the three runs.** Candidate counts may vary with the animated parts of the scene; record them.
- **Still owed:** the windowed tree-tint mutant; the popover link contrast ratios computed from the theme colours in both
  presets; the mutation table with SHA-256 restores; one full client run; and a look at the water in the three shot PNGs.
- **Correction (from the worker, accepted).** F3 stays as the spec fixed it: a ray that starts inside a tree does not hit
  that tree. My round-3 message said "returns its exit point"; that repeated the old bug.
- **Confirmed by the diagnostic.** All nine tried row-tree hits lay outside the drawn broadleaf model, on the cylinder's top cap
  at y = 1.0 (radial 0.68–0.98) or on its wall above the crown. With the proxies, the pick on the 58 848-tree stand-in tile
  costs 0.72 ms p50 and 1.26 ms p95, against 0.58 and 1.08 ms for the cylinder alone.
- **Result.** Three windowed runs in a row pass all five targets (row tree 0.48–0.62). The tree-tint mutant fails the wood and
  the row. The client suite runs 1 346 of 1 346.
- **A second cause, found by the worker.** Trees and water write ALPHA, so under MSAA (the alpha-to-coverage flavour) they
  draw in the transparent pass. With `depth_draw_opaque` they wrote no depth there, and water drawn after a tree covered it.
  Both now use `depth_draw_always`, and `TerrainMaterial.flavour` adds `alpha_to_coverage` to that render mode too.
- **Accepted.** The proxies follow the analytic shapes, which reach up to about 7.6 % of the crown radius past the faceted mesh.
- **For the re-review.**
  - The effect of the depth mode in the X-ray and Diagnostics modes, with MSAA on and off.
  - The F04 mutant (the `source_list_changed` connect) survives: it needs a test that emits the signal.
  - None of the three shots shows water. Decide whether the lake and river check frames are evidence enough.

## Part C re-review after fix rounds 1 to 3 (Sonnet, 2026-12-08): PASS WITH FINDINGS, and the decisions for fix round 4

The re-review after fix rounds 1 to 3 passed with findings.
- Three of three windowed runs exit 0, with all five tint targets passing, and the tree-tint mutant fails both trees.
- `depth_draw_always` is right for trees and water: without it, the river is painted over the crowns that stand in it.
- X-ray keeps the train and the track visible through faded crowns.
- Every round-0 finding is closed except water in the shots and the F04 test.

**Decisions**

1. **Context surfaces write depth too.**
   - The defect: under MSAA (the default, 4×), the A2C flavour draws every shader that writes ALPHA in the transparent pass. The building and canopy surface shader still writes no depth there, so a farther roof is painted over a nearer wall.
   - The reviewer's scratch variant with `depth_draw_always` made MSAA 4 match MSAA 0.
   - Decision: the surface shader uses `depth_draw_always`, as the trees and water now do.
   - `test_xray.gd`, which pinned `depth_draw_opaque` for the context shader, follows the new rule. `task_144_view_modes.md` gains a dated note: the "depth drawn as opaque" rule does not hold under A2C for a shader that writes ALPHA, and the context shaders write depth.
   - The terrain, drape and sleeper shaders are not changed in this task. Whether they show the same defect is roadmap finding F87.
2. **Water in the shots.** Criterion 3 is amended: water shows in the orbit and the wayside shots. The cab shot keeps buildings and trees ahead; its placeholder body hides the ground.
   - The orbit shot may name its orbit view: yaw, pitch and distance, validated like the tint poses.
   - The wayside shot picks its time and focus station so that water is in frame. The watercourses cross the track at about 14 701–14 773 m, and the lakes lie 57–75 m right of the track at about 16 000 m.
   - The lake and river check frames are saved as PNGs beside the shots.
3. **The pick from inside a tree's cylinder.**
   - A ray that starts inside the bounding cylinder but outside every drawn proxy goes on to the proxies, so a camera under a crown can pick the trunk beside it.
   - `TreeModels.proxy_hit` returns no hit only when the ray starts inside any proxy of the model, trunk included (F3).
   - Tests:
     - the reviewer's case: a tree of radius 4 m and height 10 m, the camera at (2.0, 1.7, −10.0) aimed along −x, the trunk hit at t ≈ 1.68;
     - a start inside the crown aimed at the trunk gives no hit;
     - a start inside the trunk gives no hit.
4. **F04.** A unit test and the integration test emit `EventBus.source_list_changed` and check that the credit follows a renamed source.
5. **The conifer trunk** gets a test: a ray at y 0.1 through the trunk wall (mutant TM6).
6. **The capture checks the dialog it names.**
   - After its frames, a `data_sources` block requires `data_sources_popover().visible`.
   - If the popover is not visible, the block opens it once more and records a warning.
   - If it is still not visible, the block records an error.
7. **The synthetic woods.** The spec reads "at least 30 %", and the test gains an upper bound of 70 %. The generator is not changed, so the passing captures stay as they are.
8. **Accepted.** The Sandbox popover's 0.97 panel alpha is the preset's popup style.

## Part C re-review after fix round 4 (Sonnet, 2026-12-09): PASS WITH FINDINGS, and the decisions for fix round 5

The re-review of fix round 4 passed with findings.
- The depth fix, the pick rule, the capture views and the popover guard work.
- The lake margin fell from 0.57 to 0.14 because the old pixel showed lake water painted over buildings. Round 4 fixed that, so the same pixel is now a lake edge behind walls. The render is correct.

1. **F87 is fixed here, once, in `TerrainMaterial.flavour`.**
   - The alpha-to-coverage flavour turns `depth_draw_opaque;` into `depth_draw_always, alpha_to_coverage;`. Under MSAA every see-through shader (terrain, drape, sleepers, context surfaces, trees, water) then writes depth on its covered samples, as the hash flavour does at MSAA 0.
   - This is needed now: the shipped wayside shot shows water hiding the sleepers at MSAA 4.
   - The reviewer's scratch fix brought the sleepers back, with about 1 % of pixels changing elsewhere.
   - The doc comment of `flavour()` and the T-144 note say so.
   - A test pins the flavour of every shader.
   - The shots show the track and the water together at MSAA 4.
2. **The lake check is aimed at the lake.**
   - The lake pose is re-aimed. The reviewer's variant A (height 60, lateral −20, target lateral −66) gives 0.739 on 36 candidates.
   - The sample generator places no building whose footprint meets a lake or a watercourse, with a test.
   - The check frame shows a selected lake.
3. **Small items.**
   - The popover is checked again just before the image is grabbed.
   - Two tests pin the trunk term of the inside rule (a start at (0.02, 0.1, 0) going up gives no hit, for a broadleaf and for a conifer).
   - `orbit_view`:
     - tests for the distance upper bound and the pitch lower bound;
     - a public constant instead of `_PITCH_LIMIT`;
     - an error when it is given on a shot that is not an orbit shot.
   - A test pins the tree shader's depth mode.
   - The woods' cover is stated the same way in the spec, the generator and the test: at least 30 %, about 60 % as generated.
4. **Accepted.** F04's wiring is covered by the integration test only.
5. **New finding F88 (pre-existing, outside T-155 C).** The Data sources popover is sized before its wrapped labels know their heights, so it opens with about 2.5 of 6 entries visible.

## Part C re-review after fix round 5 (Sonnet, 2026-12-09): PASS WITH FINDINGS, and the decisions for fix round 6

The re-review of fix round 5 passed with four nits and no blocker or should-fix.
- F87's central fix holds at MSAA 0, 2, 4 and 8. The terrain, drape and X-ray stay within 0.8 % of pixels.
- The lake check selects a real lake (margin 0.73).
- Every round-4 finding is closed, and 18 GDScript mutants are killed.
- The woods share of 0.494 (rings clipped to the corridor, over the corridor area) is the right measure, and "about 50 %" is honest.

This tiny round closes the generator nits.

1. **Buildings stay off the drawn water.**
   - `off_water` tests each footprint against each lake, and against each watercourse buffered by half its drawn width plus 1 m.
   - The widths come from the backend's own table (`coypu_builder.domain.water.DEFAULT_WIDTHS_M`, keyed by the waterway's subclass), with a mitred join (`MITRE_LIMIT`), as the backend draws the ribbon. The generator already runs in the backend's venv, and `domain` is pure.
   - Today 130 buildings stand on drawn rivers.
2. **The test has its own oracle.**
   - The off-water test builds the lakes and the buffered watercourses from the written items and the width table itself, never through `water_shapes`.
   - It asserts that the footprints are pairwise distinct. The same-seed mutant gives 318 duplicates.
   - Mutants to kill: watercourses skipped, and the top-up stream seeded `SAMPLE_SEED`.
3. **The docstring is true.** `woods()` says that the written rings are not clipped and that only the coverage measure clips them. The scene is unchanged.
4. **The stale doc text is fixed by the architect on main:** task_124's `_PITCH_LIMIT`, ADR 0011's "never blends or sorts", and the F55 note that MSAA 4 now hides the buried rail as MSAA 0 does.
