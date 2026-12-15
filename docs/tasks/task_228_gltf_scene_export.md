# T-228 — The glTF scene export (backend)

**Milestone:** P4.M3 Interoperability and automation. **Depends on:** T-222 (the GlobalId functions); Phase 3's
mesh producers (terrain tiles, track and corridor meshes, junction meshes T-187, placement scene T-191, structure
scene T-195, rule meshes T-197); T-192 (the glTF reader, used by the tests).
**ADRs:** 0028 §6 (the glTF scene export), 0004 (axes and base point), 0026 §3 (tile-local data), 0025 §6
(material names), 0024 §4 (GlobalIds).
**Estimate:** medium, M, 6–8 h.

## Context

D20 lists a glTF scene export, and D50's offline renderer reads the same scene. It is an open 3D format that
other tools read: a visualisation package, a game engine, a web viewer. ADR 0028 §6 decides on one binary glTF
(GLB) of a variant's scene, written by our own small writer in `io-mesh`, with:
- the client's axes;
- tile-local meshes under float64 node translations, so precision survives far from the base point;
- one node per entity, with its identity in `extras`;
- shared meshes for repeated objects.

The scene is the one the app shows: the same meshes, from the same caches. The export adds no geometry of its
own.

## Deliverables

- **`backend/packages/io-mesh/src/coypu_io_mesh/gltf_scene.py`** (new):
  - `SceneNode`, `SceneMesh`, `SceneMaterial`, `SceneCamera`, `SceneLight`, `SceneExport`: the input, plain
    frozen dataclasses with numpy arrays;
  - `write_glb(scene, path_or_stream, *, cancel) -> GlbStats`.
- **`backend/packages/server/src/coypu_server/scene_export.py`** (new): collects the variant's scene from the
  session's caches into a `SceneExport`, with the GlobalIds computed by T-222's functions and passed in as data
  (the writer imports nothing from `io-ifc`).
- **`protocol`:** `gltf.export` in `coypu_protocol/messages_interop.py` (new, shared with T-229 and T-231).
- **Tests:** `backend/tests/test_gltf_writer.py`, `test_gltf_scene_export.py`.
- **Docs:** `docs/data-contracts/gltf-export.md`, new; the protocol pages.
- **`shared/materials.json`** (new): the material table, name → base colour, roughness and metallic, with values copied
  from the client's material definitions. The client reads it through T-234, and io-mesh reads it here (ADR 0025 §6).
- **Methods.** Add the feature's tuple to `FEATURE_METHODS` (T-208 D), its server modules (`scene_export.py`) to T-208 C's map, and every new error sentence to its package's `message_keys` table (ADR 0019; T-184 C's walk checks every module).

## Contract

1. **`gltf.export {path, variant?, extent?, layers?, terrain: bool, cameras?, sun: bool, overwrite}`** (job):
   - `extent`: a polygon or box in E, N, or by default the variant's designs' bounding box plus 200 m;
   - `layers`: the layer ids to include, by default every visible layer the app has;
   - `terrain`: the terrain tiles touching the extent, at the app's finest baked level of detail, cut to the
     extent by whole tiles;
   - `cameras`: an optional list of `{name, position, rotation, yfov_deg, near, far}` in the client's axes, float64
     relative to the base point (a quaternion for `rotation`). The export takes cameras as data: T-236 turns camera
     paths and stills (T-235) into this list, so this task does not depend on them;
   - `sun`: an optional `{direction, illuminance_lux, colour}` written as a directional light with
     `KHR_lights_punctual`. T-236 fills it from `kernel.sun` (ADR 0025 §2);
   - ADR 0010's write rules (absolute path, `.glb`, `overwrite`, a temporary file then a rename);
   - progress by phase (`collect`, `write`); a cancel within 0.5 s leaves no file;
   - answers the path, the size, and the counts of nodes, meshes, triangles and materials.
2. **Axes and units.** Metres; `x = E − E0`, `y = H − H0`, `z = −(N − N0)`, as the client's axes and glTF's y-up.
   The root node has no transform. `asset.extras` holds the CRS, the base point (E0, N0, H0 as float64 numbers),
   the project name, the variant, the revision at the history cursor (Phase 4 conventions: history position) and the exporter name and version.
3. **Precision.** Every vertex array is float32 relative to its node's origin: a terrain tile's origin, a track
   mesh tile's origin (512 m tiles, as on the wire), or an object's own placement. Node translations are written
   as JSON numbers from float64. No vertex coordinate exceeds 1 024 m in magnitude.
4. **Structure.**
   - The scene's root has one child per layer group (terrain, context, tracks, corridors, junctions, objects,
     structures, systems), then one node per entity, then its tiles or parts.
   - An entity node's `extras`: `id`, `global_id`, `kind`, `status`, `stage`, `wbs`, `lineage`, and the item or
     assembly name for an object.
   - Objects that share an item and its parameters share one mesh; each object is a node with its translation,
     rotation (a quaternion from the float64 frame) and scale, taken from the domain's float64 placements, not from
     the wire's float32 instance rows.
5. **Materials.** glTF metallic-roughness materials named by our material names, with base colour, metallic and
   roughness from `shared/materials.json` (ADR 0025 §6); textures are not written in this task. Status
   colours are not baked in: the status is in `extras`.
6. **The writer** writes valid glTF 2.0 GLB: 4-byte aligned chunks, accessors with `min` and `max` for positions,
   `uint32` indices where a mesh needs them and `uint16` otherwise, one buffer, buffer views per attribute. Output is
   deterministic: nodes and meshes in a fixed order (layer, then entity id, then tile), so two exports of the same
   state are byte-identical.

## Acceptance criteria

1. **Valid GLB.** The output of the Kralupy fixture with terrain, its design and a catenary array:
   - parses with T-192's reader;
   - passes a structural check in the test (chunk alignment, accessor bounds equal to the data, every index in range,
     every buffer view inside the buffer);
   - if the reference validator is installed (an optional environment variable names it; the test skips without it),
     it reports no errors.
2. **Same geometry as the app.** For five sampled entities (a track tile, a corridor tile, a turnout, a mast, a bridge
   deck), the vertices read back and moved by their node's float64 translation equal the wire meshes the app receives
   for the same revision within 1 mm, compared in float64.
3. **Precision far away.** A synthetic project with a track about 15 km from the base point: every vertex array's
   magnitude is at most 1 024 m, and positions rebuilt in float64 equal the domain's within 1 mm.
4. **Sharing.** A 50-mast array writes one mast mesh and 50 nodes; the GLB's size grows by less than 2 KiB per extra
   mast.
5. **Identity.** Every entity node's `global_id` equals the IFC export's GlobalId for the same entity (T-222's
   function), and `extras` hold the fields of contract 4.
6. **Determinism.** Two exports of the same state are byte-identical; an export after an undo and redo is identical to
   the one before.
7. **Budget.** The scenario-1-sized model with terrain over its extent: at most 60 s and at most 1 GB peak memory over
   the backend's idle level, measured and reported.
8. **Mutants:**
   - vertices written relative to the base point instead of the tile origin;
   - the `z` axis not negated;
   - accessor `min`/`max` omitted;
   - shared meshes duplicated per object;
   - an unaligned chunk.

   Each must be killed by a named test.

## Out of scope

- Textures and the presentation look's procedural materials (T-234 may add them to the export later).
- Animation of runs or camera paths in glTF.
- Draco or meshopt compression; USD and FBX.
- Import of a glTF scene (T-192 imports glTF objects).

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.

## Report back

Deviations from the contract first, each with its reason; files changed outside the deliverables;
each acceptance criterion with its evidence (a test name or a measured number); the mutant table.
