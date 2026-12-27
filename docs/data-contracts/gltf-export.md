# glTF scene export (T-228)

`gltf.export` writes the variant's scene as one binary glTF 2.0 file (`.glb`) for other tools to read. This page is the
contract of the file: its axes, its precision, its node tree, its materials and the rules of the writer. The code is
`backend/packages/io-mesh/src/coypu_io_mesh/gltf_scene.py` (the writer, no new dependency), `backend/packages/server/src/coypu_server/scene_export.py`
(the collection of the scene from the project) and `backend/packages/server/src/coypu_server/gltf_views.py` (the job).
The request and answer types are `coypu_protocol/messages_interop.py`; ADR 0028 §6 and ADR 0026 §3 set the frame and
the bound.

## Request

`gltf.export` takes these parameters, all in the project's CRS and in metres:

| Field | Meaning |
|---|---|
| `path` | Absolute path, outside the repository, ending in `.glb` (ADR 0010). An existing file is replaced only with `overwrite`. |
| `variant` | The variant to export; absent is the preferred one. |
| `extent` | `box` (min E, min N, max E, max N), `polygon` (E, N pairs; needs the `gis` extra) or `along` (`alignment_id`, `station_from` and `station_to` in metres or null for the alignment's ends, `margin_m` from 0 to 5000): the bounding box of that stretch, widened by the margin. Exactly one of them. Absent: the variant's alignments' bounding box plus 200 m. |
| `layers` | Layer ids to write: `terrain`, `context`, `tracks`, `corridors`, `junctions`, `objects`, `structures`, `systems`. Absent: every layer except `terrain`, which is opt-in. An unknown id is refused with `gltf.unsupported_layer`. |
| `terrain` | Write the terrain tiles that touch the extent, at the finest baked level, cut to the extent by whole tiles. |
| `cameras` | Optional `{name, position, rotation, yfov_deg, near, far}` in the client's axes, float64 relative to the base point; `rotation` is a quaternion `x, y, z, w`. |
| `sun` | Optional `{direction, illuminance_lux, colour}`, written as a directional light (`KHR_lights_punctual`). `direction` points from the scene toward the sun. |
| `overwrite` | Replace an existing file. |

The answer gives the path, the size in bytes, the node, mesh, primitive, triangle, material, camera and light counts,
the layers written and the counts of what was skipped and why. It is a job: a cancel within 0.5 s leaves no file.

## Axes and units

Metres. `x = E − E0`, `y = H − H0`, `z = −(N − N0)`, as the client's axes (ADR 0004), relative to the project base point.
The root node has no transform. The layer groups are its children, then one node per entity, then its tiles or parts.

`asset.extras` holds the CRS (`crs`, for example `EPSG:5514`), the base point (`base_point`: `easting`, `northing`,
`height` as float64 numbers), the project name, the variant, the revision at the history cursor and the exporter
(`exporter`: `name` and `version`).

## Precision

Every vertex array is float32, relative to its node's origin: a terrain tile's origin, a track chunk's origin (the
512 m tiles of the wire, as the wire reports them), or an object's own placement. Node translations are JSON numbers
written from float64. No vertex coordinate exceeds 1 024 m in magnitude; a vertex that would is refused rather than
written.

A mesh that is not tile-local (a base-frame mesh) keeps its vertices relative to the base point in float64 and writes
them as float32 relative to a node translation taken from the same float64 value.

## Node tree

- Layer groups, by name: `terrain`, `context`, `tracks`, `corridors`, `junctions`, `objects`, `structures`, `systems`.
- An entity node: its `name` (the design name for an alignment, the object's name for an object), its `extras`, and
  its tiles or parts as children. A track entity has one child per track chunk, named `track <id> chunk <n>`, whose
  translation is the chunk's tile origin.
- A terrain tile is a node named `terrain <level>/<ix>/<iy>`, placed at the tile origin the wire reports.
- A corridor surface chunk is a node named `corridor <design id> <surface code> chunk <n>` (extras `kind`
  `corridor_chunk`, `surface`, `chunk`), placed at its tile origin. A structure is `structure <kind> <id>` (extras
  `structure_kind`). A swept system is `system <generator id> chunk <n>`. A context tile is `context <kind> <tx>/<ty>`
  with one child per surface.
- An object whose item is one mesh is one node with its mesh. An assembly of several item parts is a node with one
  child per part, each part with its own translation, rotation and scale.

## Extras

Every entity node carries:

| Key | Value |
|---|---|
| `id` | The entity's UUID. |
| `global_id` | The IFC GlobalId of the entity (`coypu_io_ifc.guid.global_id`), equal to the IFC export's GlobalId for the same entity. |
| `kind` | The entity kind (`alignment_design`, `object`, `track_chunk`, and so on). |
| `status` | The entity's status, or the empty string. Status colours are not baked in; the status is only here. |
| `stage` | The name of the entity's stage, or the empty string. |
| `wbs` | The explicit WBS code of the entity's own row, or the empty string. An inherited code is not written. |
| `lineage` | The entity's lineage, as the project records it. |

An object node also has `item` (the library item's name, for example `catenary_mast_assembly`) and `ref` (the item's
content hash). A track chunk has `chunk`, its index on the alignment.

## Layers from the wire

The corridors, context, structures and systems layers are built from the same wire replies the client draws, so each
has the wire's own geometry and its own winding:

- `corridors`: each surface of each built corridor, paged one chunk per request (a whole surface can exceed the
  reply's frame limit). An empty chunk is skipped (`corridor_chunk_empty`).
- `context`: the context tiles' surfaces, each with the material of its key. A key with no material is counted as
  `context_material_unknown` and not drawn, as the client does. The vegetation instance sets are not drawn: the client
  builds their tree models itself, so each set is counted as `instances_need_client_models`.
- `structures`: each structure's mesh (`structure.mesh`), a structure not shown or outside the extent is counted.
- `systems`: a platform rule's swept mesh (`generator.mesh`). A generator of member objects (a catenary array) has no
  swept mesh and is not a refusal: its masts are drawn by the `objects` layer, as the client draws them. Any other
  generator without a swept mesh is counted as `system_refused:<key>`.

A layer whose producer refuses a request is not written for that entity, and the refusal is counted in `skipped` as
`{layer}_refused:{key}`, with the wire's key. Nothing is dropped quietly.

`issues` (T-291) says the same in sentences for a person: each is `{key, message, args, count, objects}`, with the first
100 entities it holds for as `{kind, id, name}`. An entity counts once, however many of its chunks are left out. What no
glTF file holds is an issue too when the variant has it: cables and their routes, place labels, trees and shrubs. Empty
chunks and unknown context materials are in `skipped` only.

## Materials

Each material is a glTF metallic-roughness material named by its name in `shared/materials.json` (ADR 0025 §6), with its
base colour, metallic and roughness from that table. The table's colours are sRGB, as the client draws them, and a glTF
factor is linear, so each colour is converted (T-291); so are the colours an imported model brings. A lamp's
`emissiveFactor` is its linear colour, and its `emissive_strength` goes to `KHR_materials_emissive_strength`. The table is the single source: the client's own values in
`client/addons/coypu_viewport/scene/track/track_materials.gd`, `client/addons/coypu_viewport/scene/terrain/terrain_material.gd`
and `client/addons/coypu_library/object_meshes.gd` are checked against it by `backend/tests/test_gltf_scene_export.py`.
A corridor surface uses `CorridorMaterial_<code>_Current`, the client's colour for its point code (`_COLOURS` in
`corridor_surfaces.gd`), and `CorridorMaterial_Default_Current` for a code the client has no colour for. A context
surface uses the material named by its key (`building_wall`, `building_roof`, `canopy`, `canopy_edge`, `water`,
`watercourse`), the client's colour from `context_materials.gd` and `water_material.gd`. The water entries carry the
base colour only: the shader's look is T-234's. A swept system uses `ObjectMaterial_<name>` for its named material
slots, falling back to the default; an object's own material replaces it as on any object (T-291). `backend/tests/test_gltf_scene_export.py` checks the
corridor and context entries against those constants and fails when a material of the file is not in the table.

The project's own materials (T-278, [materials](materials.md)) replace the entries of the names they stand in for, and
those of the objects that have their own, with the definition's factors, in linear RGB, and its images:

- An image is written once, its bytes unchanged, into the binary chunk. All textures share one repeating sampler.
- A `surface` mapping uses the offset and the station in metres that the track, the junctions and the corridor carry, so
  the image's size goes into `KHR_texture_transform` as a scale of `1 / size_m`. A reader without that extension draws
  each image over 1 m.
- An `item` mapping, and a `surface` one on an item, gets coordinates in metres here: each triangle is projected along the
  axis of the item it faces most.
- A `world` mapping has no coordinates in the file. A material with images under it is left out, and what it covers keeps
  the colour it was made with.
- A roughness image is written only for a material whose metallic value is 0, because glTF reads the metal from the same
  image.

## The file

- A GLB: a header, a JSON chunk and one binary chunk, each a multiple of four bytes. The binary chunk is one buffer with
  one buffer view per attribute, each aligned to four bytes.
- Accessors carry `min` and `max` for positions.
- Indices are `uint16` where a mesh's vertex count allows and `uint32` where it needs them.
- Triangles are counter-clockwise seen from outside, as glTF's front faces are. The item and wire meshes come clockwise
  from outside, and the export turns them.
- The output is deterministic: nodes and meshes come in a fixed order (layer, then entity id, then tile), so two exports
  of the same state are byte-identical. An export after an undo and redo of a change is identical to the export before it.
- A mesh used by many objects is written once and referenced by each node (`mesh` index), so the file does not grow by
  a mesh per object.

## Stats

The answer's `triangles` counts each triangle the file stores once: a shared mesh counts once. A reader that expands the
scene (for example `coypu_io_model.gltf.read_bytes`) counts each instance, so its count is larger when meshes are shared.

## Refusals

Each refusal carries a key from `coypu_server/message_keys.py` (`gltf.*`) or `coypu_io_mesh/message_keys.py` (`gltf.*`
for the writer). The keys a caller meets are `gltf.path_suffix`, `gltf.overwrite_refused`, `gltf.cannot_write`,
`gltf.unknown_variant`, `gltf.bad_extent`, `gltf.polygon_needs_gis`, `gltf.no_extent`, `gltf.unsupported_layer`,
`gltf.bad_sun` and `gltf.no_materials`. A refusal of a single entity is not an error of the export: it appears in
`skipped` as described under the layers above.

## Not in this version

The presentation look's procedural materials; animation of runs and camera paths; Draco or meshopt
compression; USD and FBX; import of a glTF scene (T-192 imports glTF objects); the vegetation instance sets (see the
layers above).
