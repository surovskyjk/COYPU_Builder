# T-192 — Importing 3D models: glTF, OBJ and IFC elements (backend)

**Milestone:** P3.M1 Library and placement. **Depends on:** T-191 (items with a `model` reference), T-163
(jobs, cancellation, the killable worker), T-181 (stored products).
**ADRs:** 0022 (§2, models converted once into an internal mesh blob), 0012 (a new I/O package), 0009 (import
framework), 0016.

## Context

D19 asks for glTF 2.0 / GLB as the internal format, plus OBJ, STEP and IFC elements, tessellated on import.
ADR 0022 stores every model once as an internal mesh blob by hash, and an `item/1` refers to it. STEP waits for
open question O3 (the reader choice). This task imports glTF/GLB, OBJ and IFC elements.

## Deliverables

- **A new package, `backend/packages/io-model/`** (`coypu_io_model`). It is an I/O package in ADR 0012's table,
  so `check_deps.py` is updated, and it depends on `kernel` and `design`. It contains:
  - `gltf.py`: a glTF 2.0 and GLB reader in numpy. It reads:
    - buffers that are embedded, GLB-binary or data URIs, and external files only from the model's own
      folder;
    - accessors with every component type, normalised or not, and sparse accessors;
    - node hierarchies with TRS and matrix transforms;
    - triangles, triangle strips and fans;
    - `baseColorFactor` and the material name.

    Textures are named but not decoded in the MVP.
  - `obj.py`: `v`, `vn`, `vt` (ignored) and `f` with polygons fanned into triangles, negative indices,
    `usemtl` names, and `Kd` from a `.mtl` beside the file.
  - `ifc_elements.py`: through the optional `ifcopenshell`, imported lazily. It reads one element or every
    element of the chosen IFC classes, as world triangles per element with the element's GUID and class.
    Without `ifcopenshell` installed it refuses with a key.
  - `mesh_blob.py`: the internal mesh blob, with a versioned header, float32 positions and normals (normals
    computed when missing), u32 indices, per-triangle material indices, a material table (name and RGBA),
    bounds, and the SHA-256 of the blob.
  - `axes.py`: the source's up axis (`y` or `z`) and unit, mapped to the project's right-handed z-up metres.
- **`server`:**
  - `model.import {path, up_axis?, unit?, licence, attribution, job_id}`: a job in the killable worker. It
    stores the blob by hash in the document, and returns the hash, triangle count, bounds and materials.
  - `model.make_item {model, name, kind, anchoring, height_ref, licence, attribution}`: writes an `item/1`
    text with a `model` geometry entry, as `catalogue.import` does.
  - `object.mesh` serves model blobs.
- **Tests:**
  - `backend/tests/test_model_gltf.py`;
  - `test_model_obj.py`;
  - `test_model_ifc.py`, which skips without the extra;
  - `test_model_import_job.py`.
- **Fixtures:** `tools/make_model_fixtures.py` writes small synthetic glTF, GLB and OBJ files under
  `backend/tests/fixtures/models/`. Every fixture is generated, none is downloaded. They cover a box, a
  hierarchy with a rotated child, a sparse accessor, a strip, a quad OBJ with negative indices, and a y-up
  model.
- **Docs:** `docs/data-contracts/models.md`, new, and the protocol pages.

## Contract

1. **Every reader returns the same type:** `ModelMesh(positions float64 (n, 3), normals, indices (m, 3),
   material_index (m,), materials, source_units)`. The blob writer converts it to float32.
2. **Axes and units.** glTF is y-up metres by its specification. OBJ defaults to y-up, and the import can
   override the up axis. A unit is given in metres per source unit. The result is z-up metres, with the
   item's origin at the model origin.
3. **Caps:**
   - 5 M triangles;
   - 512 MiB of buffers;
   - 64 nesting levels in a hierarchy;
   - external buffer paths that resolve outside the model's folder are refused (`model.path_outside`);
   - malformed JSON or a truncated GLB is refused with a key.

   The job is cancellable within 0.5 s, and parsing runs in T-163's killable worker.
4. **The licence is required** (D46). An empty licence is refused with `model.licence_required`. The item and
   every object made from it carry the licence and attribution.
5. **Storage.** A blob is stored once by hash. Importing the same file twice gives the same hash, and stores
   nothing new.

## Acceptance criteria

1. **glTF correctness.**
   - Each fixture's triangles equal an independent reference, computed in the test from the fixture's known
     construction, to 1e-6: the box, the hierarchy with a rotated and scaled child, the sparse accessor, the
     strip, and the data-URI buffer.
   - GLB and glTF of the same model give the same blob hash.
2. **OBJ correctness:** quads and n-gons fanned, negative indices, `usemtl` mapped to `Kd` colours, and a y-up
   model mapped to z-up.
3. **IFC elements**, where `ifcopenshell` is available. A small IFC written in the test with `ifcopenshell`'s
   API, holding a wall and a column, imports as two meshes with their GUIDs and classes, and with the bounds
   of the authored dimensions.
4. **Hostile input:** each cap, a path outside the folder, a truncated GLB, an accessor out of range, and an
   index past the vertex count are refused with keys, and nothing is stored.
5. **The job:** progress, a cancel within 0.5 s, and a worker crash reported as an error with the previous
   project intact.
6. **End to end.** `model.import`, then `model.make_item`, then `object.place` (T-191). `object.mesh` returns
   the blob, and save and reopen keep it bit-identical.
7. **Mutants:**
   - the node transform order swapped;
   - the sparse accessor ignored;
   - the fan order reversed, which flips the normals;
   - the up-axis mapping skipped;
   - the licence check removed.

   Each must be killed by a named test.

## Out of scope

- STEP (open question O3).
- Texture decoding.
- Animations and skins.
- Draco and meshopt compression: refused with a key that names the extension.
- The client's import dialog (T-193).
