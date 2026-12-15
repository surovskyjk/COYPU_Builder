# T-226 — IFC 4.x context import with GlobalIds (backend and client)

**Milestone:** P4.M2 IFC 4.3. **Depends on:** Phase 3 on master (the import framework, the context mesh
protocol, `coypu_io_model.ifc_elements` of T-192). It extends `tools/make_ifc_fixtures.py` of T-223 B, or creates
it if T-223 B has not landed.
**ADRs:** 0024 §4 (imported GlobalIds), §9 (never re-exported), §11; 0009 (import framework, identity, re-import),
0010 decision 4, 0012, 0019.
**Estimate:** medium, M, 7–9 h.

## Context

D18 asks to bring other parties' IFC models (a bridge, a station, existing buildings) into the project as
context, with their GlobalIds, so a review can name their products. ADR 0024 §11 decides:
- they come through the import framework, one context object per product, keyed by its GlobalId;
- meshes come from ifcopenshell's geometry;
- a model is placed by the file's `IfcMapConversion` when it has one, otherwise by an insertion point and a
  rotation that the user gives;
- a re-import matches products by GlobalId.

T-192 already turns IFC elements into world triangles (`read_ifc_elements`, z up, openings left out).

Two facts shape the packages:
- `io-gis` (tier 6) holds the registry, so the reader adapter lives there;
- `io-ifc` and `io-model` are tier 4 siblings, so neither imports the other.

`ContextFeature` is 2D, so 3D products need a payload of their own.

## Deliverables

- **`model`** (pure):
  - `SourceKind.MODELS = "models"` in `coypu_model/sources.py`;
  - `ImportSettings` gains `insertion_point: tuple[float, float, float] | None = None` and
    `insertion_rotation_deg: float = 0.0`;
  - `coypu_model/context_models.py`: `ContextProduct` and `product_hash`.
- **`io-ifc`:** `context_import.py` with `read_georeference(path)` and `list_products(path)` (contract 2).
- **`io-gis`:** `coypu_io_gis/models/ifc_reader.py`, the built-in reader registered with format `ifc`. Its
  `pyproject.toml` gains `coypu-io-ifc` and `coypu-io-model`.
- **`io-mesh`:** a `MESH_BUILDERS` entry for `models`: products to tile-local float32 meshes, grouped by tile
  of their anchor, one material per class family.
- **Client:**
  - `coypu_viewport/scene/context/context_materials.gd`: the materials of the `models` kind;
  - the layer list's label for the kind;
  - the context inspector shows a product's GlobalId, class and name;
  - capture scenario `client/tools/capture/scenarios/context_ifc.json`.
- **Fixtures:** `backend/tests/fixtures/ifc/`:
  - `context_ifc4_georef.ifc`: an IFC4 model with a map conversion rotated 10°, walls, a slab, a column and an
    opening;
  - `context_ifc4_local.ifc`: the same model without georeferencing;
  - `context_ifc43_bridge.ifc`: IFC4X3_ADD2;
  - `context_ifc2x3.ifc`.

  All are synthetic, written by the fixture tool.
- **Tests:** `backend/tests/test_ifc_context_import.py`, `test_ifc_context_reimport.py`, and
  `client/tests/unit/test_context_models.gd`.
- **Docs:** `docs/data-contracts/import-framework.md` (the `models` kind, the IFC reader and its settings);
  `ifc-mapping.md` (import section); the protocol pages.

## Contract

1. **`ContextProduct`** (frozen) has these fields:
   - `key`: the GlobalId;
   - `ifc_class`, `name`, `container` (the names of its spatial containers, outermost first);
   - `vertices`: float64 (n, 3), E, N, H in the project CRS;
   - `triangles`: int32 (m, 3);
   - `anchor`: E, N of its bounding box's centre.

   `product_hash(product)` hashes the class, the name and the vertices rounded to 1 mm. It is what the re-import
   report compares.
2. **`io-ifc`:**
   - `read_georeference(path) -> Georeference | None` reads the model context's `IfcMapConversion`: eastings,
     northings, orthogonal height, the x-axis abscissa and ordinate, and the scale. It also reads the CRS name of
     its `IfcProjectedCRS`.
   - `list_products(path) -> tuple[ProductInfo, ...]` gives each product's GlobalId, class, name and
     containers. Its classes are T-192's `DEFAULT_CLASSES` minus feature elements.
   - Both need ifcopenshell, and without it answer `ifc.unavailable`.
3. **The reader** (`format_id = "ifc"`, kinds `{MODELS}`, suffix `.ifc`).
   - **`inspect`** reports:
     - the schema;
     - the counts `{products, <class>: n}` for the ten largest classes;
     - `declared_crs` from the projected CRS name when it is an EPSG code;
     - the extent of the georeferenced product placements;
     - warnings: `ifc.no_map_conversion`, and `ifc.ifc2x3_best_effort` for an IFC 2X3 file.
   - **`read`** takes the meshes from `read_ifc_elements` in model coordinates and places them:
     - by the map conversion, with its rotation and scale;
     - otherwise by `insertion_point` and `insertion_rotation_deg`, about the vertical axis through the model
       origin.

     A file with neither is refused with `ifc.insertion_required`. It is never placed at the origin silently.
   - A horizontal CRS other than the project's goes through the framework's `CrsTransform`. Heights are not
     transformed, as for every source.
   - **Caps:**
     - a product over 2 M triangles is skipped and counted, with the warning `ifc.product_too_large`;
     - a source over 20 M triangles stops with `ifc.source_too_large`.
4. **Identity.**
   - Each product is one context object keyed by its GlobalId.
   - Its id is `entity_id_of(GlobalId)` (T-222) when that id is free. Otherwise, for example on a second,
     separate import of the same file, it is `uuid5(source id, GlobalId)`.
   - The GlobalId a BCF topic or the inspector shows is always the key.
   - A re-import (`reimport_of`) reconciles on keys through the framework's `reconcile`, so a matched product
     keeps its id. The change report counts added, changed (by `product_hash`) and removed products.
5. **Never re-exported.** `IfcExportView` leaves out every context source, so no product of an IFC context
   source reaches an export.
6. **Display.**
   - **Tiles:** products are grouped by the tile of their anchor, as other context objects.
   - **Materials:** the material is chosen by class family (walls, slabs and roofs, columns and beams, railings
     and members, geographic elements, others), in light neutral tones, as other context.
   - **Picking:** picking a product selects its context object. The inspector shows the GlobalId, the class, the
     name and the containers.

## Acceptance criteria

1. **Inspect.** Each fixture reports its schema, class counts equal to the file's, and its CRS (or `null` with a
   warning). The extent is within 1 m of the product placements.
2. **Placement.**
   - In the georeferenced fixture, the column's base corner lands at the world point the fixture tool computes
     independently, within 1e-6 m, with the 10° rotation.
   - The local fixture with an insertion point and 90° gives its documented point within 1e-6 m.
   - The local fixture without an insertion point is refused with `ifc.insertion_required`.
3. **Identity.**
   - Every element product of the IFC4 fixture is one context object, key = GlobalId and id = the expanded
     GlobalId.
   - The opening is not imported.
   - A second, separate import gets other ids and the same keys.
4. **Re-import.** A variant of the fixture with one wall moved 0.5 m, one removed and one added reports one
   changed, one removed and one added product. Unchanged products keep their ids, and undo restores the earlier
   source.
5. **Schemas.** The IFC 4.3 bridge fixture imports every product. The IFC 2X3 fixture imports with its warning
   and the file's product count.
6. **Not exported.** An `ifc.export` of a project holding the bridge fixture as context contains none of its
   GlobalIds.
7. **Client.** The capture scenario shows the bridge model beside the Kralupy track. Picking a product shows its
   GlobalId, class and name. The unit test checks the class-family material table.
8. **Budget.** A generated model of 20 000 box products:
   - inspect takes at most 5 s;
   - the import, as a job, at most 60 s;
   - cancel stops it within 1 s;
   - memory stays at most 2 GB.
9. **Without ifcopenshell**, `import.formats` lists `ifc` as unavailable, and `import.inspect` answers
   `ifc.unavailable`.
10. **Mutants:**
    - the map conversion's rotation applied in the opposite sense;
    - its scale ignored;
    - openings imported;
    - re-import matching by name instead of GlobalId;
    - a file without georeferencing placed at the origin.

    Each must be killed by a named test.

## Out of scope

- `.ifczip` and `.ifcxml` files.
- Property sets of context products beyond class, name and containers (the inspector shows no psets).
- Clash detection between context products and the design.
- Editing context products.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis --extra ifc`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- The client suite in an isolated run: `uv run python ../tools/run_client_tests.py -a tests`, and
  `check_strings.py` for new user-visible text.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.

## Report back

Deviations from the contract first, each with its reason; files changed outside the deliverables;
each acceptance criterion with its evidence (a test name or a measured number); the mutant table.
