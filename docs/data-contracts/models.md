# Imported models: glTF, GLB, OBJ and IFC elements (T-192)

ADR 0022 §2. The readers are `backend/packages/io-model/src/coypu_io_model/`: `gltf.py`, `obj.py`,
`ifc_elements.py` (through the optional `ifc` extra), `axes.py`, `mesh.py` and `mesh_blob.py`, with `job.py` as
the target of the server's killable worker. The server side is
`backend/packages/server/src/coypu_server/model_import.py`. The wire methods are in
[the protocol reference](../protocol/ipc.md); the items a model becomes are in [placement](placement.md).

## The flow

1. `model.import {path, licence, attribution, up_axis?, unit?, ifc_guid?, ifc_classes?, job_id?}` checks the
   licence and the attribution, then reads the file in a child process (`coypu_io_gis.jobs.run_job`, T-163)
   and returns its mesh blob. The parent decodes the whole blob before it keeps it.
2. The blob is stored once, by its SHA-256, and named by a `model` definition row. The reply holds the hash,
   the counts, the bounds and the materials.
3. `model.make_item {model, name, kind, anchoring, height_ref, licence, attribution, modes?, follows?}` writes
   an `item/1` text whose geometry is `- model: {sha256: <hash>}`, and keeps it as `catalogue.import` does.
4. `object.place {ref: <item name or hash>}` places it like any item. `object.mesh` serves the blob.

## Readers

| Format | Read | Left out |
|---|---|---|
| glTF 2.0 (`.gltf`) | buffers embedded as a data URI or external files inside the model's folder; every accessor component type, normalised or not, and sparse accessors; byte strides; node TRS and `matrix`, composed as parent · T · R · S; triangles, strips and fans; `baseColorFactor`, the material name and the base colour texture's name | points and lines; textures are named, not decoded; a required extension, such as Draco or meshopt compression, is refused |
| GLB (`.glb`) | the same document from its JSON chunk, the first buffer from its BIN chunk | as glTF |
| OBJ (`.obj`) | `v`, `vn`, `f` (polygons fanned as (v0, vi, vi+1)), positive and negative indices, `usemtl`, and `Kd` and `d` (or `Tr`) from each `mtllib` beside the file | `vt` and texture indices, groups, objects, smoothing groups, lines, points |
| IFC (`.ifc`) | one element by `ifc_guid`, or every element of `ifc_classes` (each with its subclasses; `IfcElement` by default), as world triangles from ifcopenshell, one material per element named `<class>:<GUID>` | openings and other `IfcFeatureElement`s, and elements without body geometry |

Triangles are counter-clockwise from outside, as glTF's are. A glTF node whose world transform mirrors (a
negative determinant) has its triangles turned, and its normals are transformed by the inverse transpose. A
source without normals gets flat normals (the face normal on three vertices of its own). Vertices no triangle
uses are dropped.

## Axes and units

The result is z-up metres, with the item's origin at the model's origin.

| Format | Up axis | Unit |
|---|---|---|
| glTF, GLB | `y` (the specification's) | 1 m |
| OBJ | `y` by default | 1 m by default |
| IFC | `z` (ifcopenshell's output) | 1 m (ifcopenshell converts the project's unit) |

`up_axis` (`y` or `z`) and `unit` (metres per source unit, from 1e-6 to 1e6) override the format's own. A
y-up source is mapped by (x, y, z) → (x, −z, y), a proper rotation that keeps the winding. Then positions are
multiplied by `unit`.

## Caps and refusals

| Cap | Value |
|---|---|
| triangles | 5 000 000 |
| buffers of a glTF or GLB, together | 512 MiB |
| JSON of a glTF | 64 MiB |
| file: OBJ, IFC (a glTF or GLB file: buffers plus JSON) | 512 MiB (576 MiB) |
| node hierarchy | 64 levels |
| materials | 65 535 |

Every refusal carries a stable key. When a model is refused, nothing is stored and the history does not move.

| Key | When |
|---|---|
| `model.licence_required`, `model.attribution_required` | the field is empty or missing; checked before the worker starts |
| `model.credit_too_long` | a licence over 80 characters or an attribution over 400 (the item schema's caps) |
| `model.not_found` | the path is not absolute, or is not a file (`E_NOT_FOUND`) |
| `model.format` | the extension is not `.gltf`, `.glb`, `.obj` or `.ifc` |
| `model.up_axis`, `model.unit` | a bad override |
| `model.path_outside` | an external buffer or an `mtllib` outside the model's folder (`..`, an absolute path, a drive or a scheme) |
| `model.malformed` | JSON or structure that is not glTF 2.0, a cycle in the nodes, a bad OBJ line, a file ifcopenshell cannot read |
| `model.truncated` | a GLB or a buffer shorter than it says |
| `model.accessor_range` | an accessor, a sparse index or a buffer view past its buffer |
| `model.index_range` | a triangle index past the vertex count (glTF), or an OBJ index that names no vertex |
| `model.too_many_triangles`, `model.buffers_too_large`, `model.hierarchy_too_deep`, `model.too_many_materials` | a cap |
| `model.extension_unsupported` | a required glTF extension; `args.extension` names it |
| `model.not_finite` | a value that is not finite |
| `model.empty` | no triangles |
| `model.ifc_unavailable` | an IFC file without the `ifc` extra installed |
| `model.ifc_element` | no element of that GUID, or an unknown class |
| `model.read_failed` | the worker refused the file with an error that has no key |
| `model.worker_failed` | the worker died or returned no blob (`E_INTERNAL`) |
| `model.blob` | the worker's blob is not valid (`E_INTERNAL`) |

A cancel (`job.cancel`, or the connection closing) ends the child within 0.5 s and is `E_CANCELLED`.
Reading past `PARSE_DEADLINE_S` is `E_DEADLINE`. A refusal in the child crosses the pipe as one line of JSON
(`errors.refusal_text`). The parent accepts it only with a known key and scalar arguments
(`errors.refusal_of`).

## The mesh blob `CMB1`

Little-endian. Every section starts on a 4-byte boundary.

| Part | Layout |
|---|---|
| header, 48 bytes | `CMB1`, u32 version (1), u32 vertex count n, u32 triangle count m, u32 material count k, u32 material table bytes, 6 × f32 bounds (min x, y, z, max x, y, z) |
| material table | k entries: u32 name length, the UTF-8 name padded with zeros to 4 bytes, 4 × f32 RGBA |
| positions | n × 3 f32, z-up metres in the item's frame |
| normals | n × 3 f32, unit length |
| indices | m × 3 u32, counter-clockwise from outside |
| material index | m × u16, padded with zeros to 4 bytes |

The same mesh always gives the same bytes, so a glTF file and the GLB of the same model give the same hash.

## Storage in the project

- The blob is a `blob` row `model:<sha256>` with dtype `coypu.mesh/1`, written once (`INSERT OR IGNORE`).
- A `definition` row of kind `model` names the blob. Its version is `1`, its media type `application/json`,
  its name the file's stem in the names' alphabet, and its digest the SHA-256 of its text. The text is canonical
  JSON:

  ```json
  {"attribution":"…","blob":"model:<sha256>","bounds":[[x,y,z],[x,y,z]],"licence":"…",
   "materials":[{"name":"paint","rgba":[r,g,b,a]}],"schema":"coypu/model/1","sha256":"<sha256>",
   "triangles":12,"vertices":36}
  ```

- The import is one history entry, in the recorder's `DEFINITION` group. An import of a model the project
  already holds with the same credit writes nothing and makes no entry; the reply's `stored` is false.
- Save's sweep keeps a blob that a definition, or a change set of the history, names. After an undo, the blob
  stays in the working copy for the redo. A blob nothing names any more is swept at the next save.
- A model row is not a catalogue entry: `catalogue.list` and the placement library show only items and
  assemblies. The model's public reference is its blob's SHA-256, which `model.make_item` and an item's
  `model` geometry name.

## Licence and attribution

Both are required by `model.import` and `model.make_item`. The model row keeps them. The item written for the
model carries them in its `licence` and `attribution` fields. Every object made from the item names it, so the
credit is in the saved file with each object, and `catalogue.list` shows it.

## `object.mesh` with a model

The model's blob is appended to the item's primitives, in the item's frame:

- positions and normals are served exactly as the blob holds them when the primitive's transform is the
  identity;
- triangles are wound clockwise from outside, as every primitive's (T-191);
- materials are merged by name, and `colors` gives each model material's RGBA.

The server keeps decoded blobs in an LRU of 256 MiB. A model whose blob the working copy no longer holds is
`E_NOT_FOUND` with the key `model.missing`.
