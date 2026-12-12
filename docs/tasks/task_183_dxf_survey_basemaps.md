# T-183 — DXF survey and base maps (D18)

**Milestone:** P2.M2. **Depends on:** T-163 Part A (cancellation tokens, content-keyed parse cache), T-164. It lands
after T-166 B2 and T-181, which change the import path and the stored reading; their merges with this task are
mechanical. The client part needs T-162 and T-168. **ADRs:** 0001, 0004, 0012 (amended below), 0019.

## Context

D18 asks for DXF survey and base maps; DWG is supported by conversion only. A designer's typical inputs are:
- a **base map**: the cadastral map, a utility plan, or a topographic drawing, made of lines, arcs, polylines,
  blocks and texts on many layers;
- a **survey**: 3D points, often blocks with attributes such as the point number, height and code, plus 3D
  polylines along breaklines.

Builder should show a base map in the 3D view and the plan view, draped on the terrain or at its own heights. It
should also build a terrain from a survey.

**Architecture decision (amends ADR 0012's package table).** ADR 0012 planned an `io-dxf` package, with the
import framework moving below `io-*` when DXF arrives. For the MVP, the DXF *reader* lives in `io-gis`, beside
the other vector readers, using the framework where it is:
- A survey or base map is context data, like the other vector sources.
- The framework move would touch every reader while T-166 B2, T-163 B and T-181 are changing them.

`io-dxf` is created with DXF *writing* (P4.M1 drawings, D20), and the framework move happens then. ADR 0012's
row is amended to say so.

## Deliverables

**Part A, the reader and the base-map source (backend):**
- `coypu_io_gis/vector/dxf.py` (new): the reader, using `ezdxf` (MIT licence) imported lazily. Add `ezdxf` to
  io-gis's `gis` extra in its `pyproject.toml`, and update the lock file.
- `coypu_io_gis/sources/registry.py`: the `dxf` format with two source kinds, `basemap` and `terrain`.
- The base-map source's mesh-free payload, and its draping, in the place where context sources are prepared
  for the client today. The draping samples the terrain surface through the existing ground queries.
- `coypu_protocol` and `coypu_server`: `basemap.get` (Contract 4). Regenerate `docs/protocol`.
- `tools/make_dxf_fixtures.py` (new): it writes the synthetic DXF fixtures with `ezdxf` into
  `backend/tests/fixtures/dxf/`. Each fixture is under 200 KB. The fixtures are committed.
- Tests: `backend/tests/test_dxf_reader.py` and `test_dxf_basemap.py` (new).

**Part B, survey as terrain (backend):**
- `coypu_io_gis/terrain/dxf_survey.py` (new): points and breakline vertices into the existing TIN builder.
- Tests: `backend/tests/test_dxf_terrain.py` (new).

**Part C, the client:**
- `coypu_viewport`: a base-map layer, with lines, point markers and labels (Contract 5).
- `coypu_shell`:
  - the import dialog's DXF options;
  - the Layers panel's DXF-layer children.
- Tests:
  - `client/tests/unit/test_basemap_layer.gd`;
  - `client/tests/integration/test_dxf_import_flow.gd`.
- `client/tools/capture/scenarios/dxf_basemap.json` (new).
- `docs/manual/{en,cs}/`: the import chapter's DXF section.
- `docs/data-contracts/`: the DXF reading rules (Contract 1–3).

## Contract

1. **Reading.**
   - ASCII and binary DXF, R12 to R2018, through `ezdxf.recover`. Repairs are counted in a source warning.
   - Text decoding follows `$DWGCODEPAGE` (for example ANSI_1250), and `ezdxf` does this.
   - A file that starts with a DWG signature (`AC10`, `AC1015` and so on) is refused with: "This is a DWG
     drawing. Save it as DXF in your CAD application, then import the DXF." No CAD product is named.
   - **Entities read:**
     - LINE, LWPOLYLINE and POLYLINE (2D and 3D), with bulges;
     - ARC, CIRCLE, ELLIPSE and SPLINE, flattened to a chord tolerance of 0.05 m (an option);
     - POINT;
     - TEXT, MTEXT and ATTRIB, read as text: anchor, string, height and rotation;
     - INSERT and MINSERT, expanded with their full transform. Nesting is capped at 16 levels, and a
       self-referencing block is refused with its name;
     - HATCH, as its boundary paths only;
     - DIMENSION, through its block.
   - Any other entity (3DFACE, MESH, 3DSOLID, IMAGE and so on) is skipped. A warning counts the skipped
     entities by type.
   - **Units:**
     - `$INSUNITS` gives the scale: millimetres, centimetres, metres, inches or feet;
     - unitless files are read as metres, with a warning;
     - an option overrides the scale.
   - **Coordinates:**
     - `x, y` are the token pair, resolved by `coypu_io_landxml.dialects.resolve_coordinates` with
       `native_order="EN"` and the `coordinate_order` option (CLAUDE.md's coordinate tokens). So a Křovák DXF
       with positive values gives `E = −x`, `N = −y`;
     - `z` is the height, scaled by the units;
     - the project CRS is the DXF's CRS, and the import dialog says so.
   - **Colour:** each entity's colour is resolved (by layer, by block, ACI or true colour) to sRGB.
   - **Limits:**
     - the file is at most 512 MB;
     - the result is at most 5,000,000 vertices, 2,000,000 points and 200,000 texts;
     - over a limit, the import is refused, naming the limit, unless the clip below brings it under.
   - **Clipping:** the `clip` option defaults to the corridor buffer the other context sources use, and
     `none` turns it off. Entities wholly outside are dropped, and lines are cut at the boundary.
   - **Cancellation and caching:**
     - the token is checked every 10,000 entities and through T-163's deadline;
     - the parse cache keys on the file's content.
   - **Re-import:** the key is the entity handle, and the record index when a handle is missing, so the
     change report and GUIDs survive a re-export from CAD.
2. **The base-map source.**
   - Records grouped by DXF layer: polylines (each an `(n, 3)` array, n ≥ 2), points (with an optional label
     from an attribute named by the `label_attribute` option) and texts.
   - **Heights,** from the `height` option:
     - `file` uses Z;
     - `drape` samples the terrain under each vertex. It densifies segments longer than 5 m first, so a line
       follows the ground;
     - `flat` uses one value.
     - The default is `drape` when the project has terrain and every Z in the file is 0. Otherwise it is
       `file`.
   - **The source settings** hold `hidden_layers`. `source.update` changes it, so the change is a command and
     can be undone.
3. **Survey as terrain (Part B).**
   - The points are POINT entities and the insertion points of INSERTs. A block's height comes from its Z, or
     from the attribute named by the `height_attribute` option when given.
   - The breaklines are 3D polylines, densified at 1 m. Their vertices join the points.
   - The `layers` option limits both to some layers.
   - The surface comes from the TIN builder the LAS reader uses, with its edge limit. Breaklines are not
     enforced as constraints: they only add vertices, and a source warning says so.
   - A file with fewer than 3 points is refused.
4. **`basemap.get {source_id}`.** It returns tiles in the layout of the context tiles:
   - positions are float32, tile-local, relative to the Project Base Point;
   - line segments are index pairs, with a colour per vertex as RGBA8;
   - each tile also holds its points and its texts (anchor, string, height in metres, rotation, colour);
   - a layer index on every primitive, so the client hides a layer without a new request.
5. **The client's base-map layer.**
   - **Lines:** an `ArrayMesh` with `PRIMITIVE_LINES` per tile and vertex colours. Lines draw with a small
     depth offset, so a draped line never flickers into the ground.
   - **Points:** a `MultiMesh` marker.
   - **Texts:** `Label3D`, billboarded and culled by distance. Only the 2,000 nearest within 300 m are shown.
   - **Layers panel:** the source row has one child per DXF layer, each with its eye toggle and its DXF colour.
     Toggling one calls `source.update` with `hidden_layers`.
   - The plan view (T-175) shows the base map through the same scene. This task adds nothing to it.

## Invariants

- ADR 0001: the client computes no geometry. Draping, flattening, block expansion and clipping are the
  backend's.
- ADR 0004: float64 in the domain and float32 tile-local on the wire.
- The repository holds only synthetic DXF fixtures made by `tools/make_dxf_fixtures.py`, never a real drawing or
  survey. No CAD vendor or product is named in code, docs or messages.

## Acceptance criteria

1. **Geometry:** each fixture is checked against values computed independently of the reader:
   - a bulge polyline and an arc within the chord tolerance;
   - a rotated, scaled and mirrored nested INSERT exact to 1e-9 m;
   - an MINSERT array exact;
   - millimetre units scaled;
   - positive and negative Křovák fixtures giving the same E and N;
   - `coordinate_order="NE"` swapping the axes.
2. **Robustness:**
   - a damaged file imports through recovery with a warning;
   - a self-referencing block, a 17-level nesting and a DWG file are each refused by name;
   - a cp1250 text with Ž and ř reads correctly;
   - a file over a limit is refused naming the limit;
   - a cancel during a large read returns within 1 s.
3. **Base map:**
   - draping puts every vertex on the synthetic terrain within 1 mm;
   - `hidden_layers` survives save and reopen, and undoes;
   - a re-import of a fixture with one line moved reports exactly one changed object and keeps the other GUIDs.
4. **Terrain:**
   - a synthetic survey of 10,000 points sampled from an analytic surface gives a TIN within 5 mm of the
     surface at its vertices;
   - the breakline warning is present;
   - profile ground queries use the new surface.
5. **Performance:**
   - a synthetic base map of 1,000,000 vertices on 50 layers imports in under 20 s;
   - `basemap.get` answers in under 1 s;
   - the client keeps the frame time it has without the base map, within 2 ms, on the Kralupy view.
6. **Captures** (`dxf_basemap`, Engineering and Sandbox):
   - a synthetic street grid draped on the synthetic terrain around the Kralupy alignment;
   - the Layers panel with DXF layers, one hidden;
   - labels near the camera.

   Look at each; report flicker, missing labels or wrong colours.
7. **Mutants**, each killed by a named test:
   - the Křovák sign is skipped;
   - the unit scale is ignored;
   - the block transform is applied in the wrong order;
   - the nesting cap is removed (the test has a timeout);
   - `hidden_layers` is not persisted;
   - re-import keys by index when handles exist;
   - drape does not densify.
8. No previously passing test is removed, skipped or weakened.

## Out of scope

- **DWG reading:** D18 says by conversion only.
- **DXF export of drawings:** P4.M1, which also creates `io-dxf`.
- **Linetypes, lineweights and hatch fills:** lines draw solid at one pixel.
- **3D faces, meshes and solids:** IFC and glTF context cover 3D models (P3.M1, P4.M2).
- **Breakline-constrained triangulation:** Phase 5 backlog.
- **Snapping a design to base-map geometry:** P3.M1 placement and snapping.

## Verification

- The full backend suite and the whole client suite.
- Ruff and ruff format, `check_deps`, `check_strings.py` and `gen_protocol_docs --check`.
- `uv lock --check`.
- The CR-byte check and the local-path scan.
- The capture scenario in both presets, with each picture looked at.

## Report back

- The deviations first, with every file edited outside Deliverables.
- The test counts: the backend totals, and the client's executed against declared.
- The timings of Acceptance 5.
- The mutant table.
- The capture paths.
- The `ezdxf` version and its licence line, as locked.
