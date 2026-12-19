# T-224 — IFC elements: tracks, junctions, objects, assemblies, structures, systems and quantity sets (backend and client)

**Milestone:** P4.M2 IFC 4.3. **Depends on:** Part A: T-222, T-223 A. Part B: Part A, T-211 B (quantity
records and `split`).
**ADRs:** 0024 §3, §5, §6, §8 (quantity sets); 0018 (sections, areas, volumes), 0020 (junctions), 0022
(placement, items, generators), 0027 §1 (records), 0004.
**Estimate:** Part A: high, L, 8–10 h. Part B: high, L, 8–10 h.

## Context

T-222 built the skeleton and T-223 A the alignments. This task fills the parts with elements, with the classes
of ADR 0024's mapping table. Bodies are tessellated in float64, in element-local coordinates, from the backend's
own meshes (§6), never from the client's float32 copies. `io-ifc` is tier 4, like `io-mesh`, so it cannot import
the mesh builders. The server's `IfcExportView` hands it `WorldMesh(vertices: float64 (n, 3) E, N, H; triangles:
int32 (m, 3))`. Sleepers are drawn by the client today (`sleeper_field.gd`), on a grid that restarts at every
track chunk. §6 asks for one backend function that both sides follow.

## Parts

- **A — Tracks and junctions:** track pieces (rails, sleepers, courses, earthworks); the sleeper function, its
  golden and the client following it; junction parts with their rails and bearers.
- **B — The rest and the quantity sets:** objects and assemblies with linear placement; generated systems;
  bridges, tunnels, culverts and walls; quantity sets from T-211's records.

## Deliverables

- **A:**
  - `coypu_io_ifc/elements_track.py` and `elements_junction.py`;
  - `backend/packages/design/src/coypu_design/track/sleepers.py` (pure), exported as
    `coypu_design.track.sleeper_stations`;
  - in `io-mesh`, the float64 world stage of the rail, ballast and corridor builders as functions the wire path
    also calls, and `corridor_solids.py`: the area and earthworks lofts of contract 3;
  - the server's view gains pieces, meshes, sleeper frames and junction components;
  - client: `client/addons/coypu_viewport/scene/track/sleeper_field.gd` takes its stations from the static
    `SleeperField.stations(...)`, following the golden;
  - golden `shared/golden/sleepers.json` through `tools/make_golden.py`;
  - tests: `backend/tests/test_track_sleepers.py`, `test_ifc_elements_track.py`, `test_ifc_elements_junction.py`,
    and `client/tests/unit/test_sleeper_stations.gd`.
- **B:**
  - `coypu_io_ifc/elements_objects.py`, `elements_structures.py`, `quantity_sets.py` (with `QTO_MAP`);
  - the view gains objects, poses, item meshes, structures and `quantities()`;
  - tests: `backend/tests/test_ifc_elements_objects.py`, `test_ifc_elements_structures.py`,
    `test_ifc_quantity_sets.py`;
  - `coypu_server/review_bcf.py`: a BCF component's GlobalId and its resolution (contract 8), with its tests in
    `backend/tests/test_bcf_issues.py` and `test_bcf_import_merge.py` (added 2026-12-19, F180).
- **Docs (both):** the element sections, path templates and `QTO_MAP` in `docs/data-contracts/ifc-mapping.md`.

## Contract

1. **A — Pieces.** A track's swept elements are cut into pieces keyed `<region>.<span>.<chunk>`:
   - the section region's index along the track (0 when it has none);
   - the gap-free span inside it: spans end at a junction's range, and for courses and earthworks also at a
     structure span;
   - the 250 m chunk from the span's start. A remainder under 25 m joins the chunk before it.

   Each piece's local placement is at its start point on the alignment, and its vertices are float64 relative
   to that point.
2. **A — Rails and sleepers.**
   - **Rails:** an `IfcRail` (`RAIL`) per piece and side, path `rail/<design id>/<piece>/<left|right>`.
   - **Sleepers:** an `IfcTrackElement` (`SLEEPER`) per piece, path `sleepers/<design id>/<piece>`. Its body is one
     `IfcMappedItem` per sleeper of one shared `IfcRepresentationMap`. Each sleeper is placed in the backend's
     frame at its station, with cant roll and gradient pitch. `options.sleepers = "none"` writes none.
   - **`sleeper_stations(alignment, spacing_m=0.6, excluded=()) -> np.ndarray`:**
     - the stations `station_start + k·spacing_m` up to `station_end`, computed as a product, never accumulated;
     - minus those inside a closed `excluded` range.

     A chunk `[a, b)` shows the stations with `a ≤ s < b`, and the last chunk also `s = b`.
   - **The golden:** the stations of four cases (a plain track, a start off the grid, two excluded ranges, a
     chunk boundary on a sleeper) and the sleeper's size and offsets. The backend and the client both test
     against it.
3. **A — Courses and earthworks** (`corridor_solids.py`), lofted between consecutive swept sections and closed
   at both ends of a piece:
   - **Courses:** an `IfcCourse` per section area code and piece (T-211 A's `areas`), path
     `course/<design id>/<code>/<piece>`. Its predefined type comes from a prefix table in `mapping.py`
     (`ballast` → `BALLASTBED`, `pavement` → `PAVEMENT`, `protection` → `PROTECTION`, otherwise `USERDEFINED` with
     the code). An area's points are fixed by their codes, so consecutive sections pair vertex for vertex.
   - **Earthworks:** `IfcEarthworksFill` (`EMBANKMENT`), `IfcEarthworksCut` (`CUT`) and `IfcEarthworksCut`
     (`TOPSOILREMOVAL`) per piece, path `earthworks/<design id>/<cut|fill|topsoil>/<piece>`.
     - Cut and fill polygons pair across a section interval by the overlap of their lateral ranges.
     - Each boundary keeps its own points, reduced within a relative area of 1e-8 with its corners kept. A
       strip between two rings zips their chains by position along them, so the rings need no equal counts.
       (Amended 2026-12-16: resampling to 32 points from the lowest point twisted the strips wherever that point
       moved between sections, and Kralupy's cut came out 3 % off its record.)
     - A polygon without a partner is capped at its own section.
     - IFC 4.3 requires a cut to void a host. Every `IfcEarthworksCut` (`CUT` and `TOPSOILREMOVAL`) voids one
       bodiless `IfcGeographicElement` (`TERRAIN`), Name "Existing ground", path `ground/existing`, contained
       in the site and written only when a cut exists. T-225's terrain tiles, when exported, are its drawn
       surface. (Amended 2026-12-16.)
4. **A — Junctions.**
   - A `TURNOUTTRACK` railway part (`part/junction/<id>`), holding an `IfcElementAssembly` (`TURNOUTPANEL`) with
     `global_id(junction id)`.
   - The assembly aggregates:
     - one `IfcRail` per rail line, typed by role: stock → `STOCKRAIL`, switch blade → `BLADE`, check → `CHECKRAIL`,
       through and closure → `RAIL`, crossing nose and wing → `USERDEFINED` with the role;
     - one `IfcTrackElement` (`SLEEPER`) of its bearers, mapped items of one map per distinct length and width
       (to 1 mm).
   - Paths: `junction/<id>/rail/<index>`, `junction/<id>/bearers`.
5. **B — Objects and assemblies.**
   - **Class:** an object takes the GlobalId of its `guid` and its effective class (T-222). (Amended 2026-12-19:
     ADR 0024 §4 derives an object's GlobalId from its `guid`, not its id, so an array slot that keeps its GUID
     keeps its GlobalId. The contract said its id; F180.)
   - **Container:**
     - a platform item goes in its platform part, an `IfcRailwayPart` (`USERDEFINED`, `PLATFORM`);
     - an item of a track-element class goes in the track's `TRACK` part;
     - any other track-anchored object goes in the track's `LINESIDE` part;
     - a world-anchored object goes in the site.
   - **Placement of a track-anchored object** (`LrsAnchor`): an `IfcLinearPlacement` on its track's alignment
     curve.
     - `IfcPointByDistanceExpression` takes the distance along (not the station) and the lateral and vertical
       offsets from the 3D curve.
     - `IfcAxis2PlacementLinear` takes the yaw and roll relative to the track frame (ADR 0022).
     - `CartesianPosition` holds the world pose.
   - **Placement of a world-anchored object:** an `IfcLocalPlacement` relative to the site.
   - **Geometry:** objects with the same item and parameter hash share one `IfcRepresentationMap`.
   - **Assemblies:** an assembly instance is an `IfcElementAssembly` with its declared predefined type (for
     example `MAST`). It aggregates its flattened parts, each with path `part/<instance id>/<part key>`.
   - **Generated objects** keep their ids by slot, so their GlobalIds too. `COYPU_Design` names the generator and
     the slot.
   - **Wire spans** are `IfcCableSegment` (`CONTACTWIRE`) in the `LINESIDE` part.
6. **B — Structures.**
   - **Bridge:** an `IfcBridge` with `global_id(structure id)`, aggregated by the site.
     - Its `IfcBridgePart`s are `DECK`, `PIER`, `ABUTMENT` and `FOUNDATION`. They hold, in order, an `IfcSlab`, an
       `IfcColumn` (`PIERSTEM`) per pier, an `IfcWall` per abutment and an `IfcFooting` per foundation.
     - Paths: `bridge/<id>/<part>/<index>`.
     - `COYPU_Design.ReferenceTrack` names the track's alignment.
   - **Tunnel:** an `IfcRailwayPart` or `IfcRoadPart` (`USERDEFINED`, `TUNNEL`) with `global_id(structure id)`. Its
     lining is one element per 250 m piece, `IfcBuiltElement` (`USERDEFINED`, `TUNNEL_LINING`), or
     `IfcBuildingElementProxy` with that object type if layer 1 refuses the first.
   - **Culvert:** an `IfcPipeSegment` (`CULVERT`).
   - **Retaining wall:** an `IfcWall` (`RETAININGWALL`).
   - Culverts and walls go in the track part.
   - **Defects in the table:** a row that layer 1 refuses is changed in `MAPPING`, recorded in `ifc-mapping.md`,
     and named in the report.
7. **B — Quantity sets** (`quantity_sets.py`) read `IfcExportView.quantities()`: T-211's `QuantityResult` for the
   variant at the job's revision. It comes from the cache, or is computed in the job.
   - **Where each record goes:**
     - a record of an entity with one product goes on that product;
     - a ranged `earthworks.*` or `layer.<code>.volume` record is split at the piece boundaries with T-211 B's
       `split` and goes on the pieces of its class;
     - other track records go on the `TRACK` part;
     - junction records go on the junction's assembly;
     - structure records go on the bridge, the tunnel part, or the element.
   - **Which set:** `QTO_MAP` maps a code to `(set, quantity)` in the class's base quantity set. A test checks each
     entry against ifcopenshell's 4.3 templates. Codes without an entry go to `COYPU_Quantities` under their code.
   - **Values:** quantities are `IfcQuantityLength`, `Area`, `Volume`, `Weight` or `Count`, by dimension, in SI.
8. **B — BCF components** (added 2026-12-19, F180). A BCF topic names a component by the GlobalId the IFC
   export writes for it.
   - `review_bcf.component_global_id` gives an object the GlobalId of its `guid`, as the export does.
   - Its resolver maps every GlobalId the export writes back to the entity that owns it: Part A's element paths
     (rails, sleepers, courses, earthworks, junction rails and bearers) to their track or junction, and Part B's
     objects, assemblies and structures to their own ids.
   - A GlobalId the project does not hold stays unresolved, as today.

## Acceptance criteria

1. **A — Sleepers.** The four golden cases pass in the backend and the client. The Kralupy track's sleepers in
   IFC are at the golden rule's stations, and within 1e-6 m of the frames the client samples at those stations.
   Every station is `station_start + k·spacing` to 1e-9.
2. **A — Track elements.** The Kralupy design with its derived track and one section region exports:
   - two rails per piece;
   - every piece at most 250 m and at least 25 m long, except a track shorter than 25 m;
   - each rail body's vertices within 1e-6 m of the backend's world mesh.

   Each course volume, by the divergence theorem, equals T-211's `layer.<code>.volume` for its range:
   - to 1e-9 relative on a straight, constant-section stretch;
   - within 1 % on Kralupy.
3. **A — Earthworks.** On a synthetic cut-to-fill stretch, cut and fill bodies are closed (every edge shared by two
   triangles). Their volumes are within 2 % of T-211's records, and exact on a prismatic stretch.
4. **A — Junctions.** A turnout and a crossing export with one assembly each and every rail line by role. The
   bearer count equals `junction.bearer.count`, and validation finds nothing.
5. **B — Placement.**
   - For 200 seeded track-anchored objects on Kralupy, `CartesianPosition` equals the world pose to 1e-6 m.
   - The distance expression evaluated by the kernel on the exported alignment gives the same point to 1e-6 m.
   - A world-anchored object is placed to 1e-6 m.
   - Twenty identical masts share one representation map.
6. **B — Structures and systems.**
   - A bridge with three piers, a tunnel, a culvert, a wall, a catenary array and a platform export with their
     classes, and validation layers 1 and 2 find nothing.
   - Regenerating the catenary array keeps every mast's GlobalId.
7. **B — Quantities.** For every entity and code, the sum of the exported values equals the record's value to
   1e-9 relative. Every `QTO_MAP` entry exists in the templates. A code without an entry appears in
   `COYPU_Quantities`.
8. **B — BCF components.** For each element kind in the Kralupy export, a BCF topic naming one of its GlobalIds
   resolves on import to the entity that owns it. A placed object's GlobalId in an exported topic equals its
   GlobalId in the IFC file, and it survives regenerating the array that holds it.
9. **Budget.** Elements of the Kralupy fixture (both tracks, two junctions, 300 objects, a bridge): at most 60 s
   as a job and 2 GB, ADR 0024 §12's budget; Part A's share at most 45 s and 1.6 GB. (Amended 2026-12-16: 30 s
   and 1.5 GB were set before the element count was known, about 250 000 entities and 160 MB for Kralupy.)
   Part A landed at about 82 s, every other criterion met; T-247 brings it within its share (amended 2026-12-16).
10. **Mutants:**
   - A: sleeper stations accumulated (`s += spacing`);
   - A: an excluded range treated as open;
   - A: a remainder under 25 m kept as its own piece;
   - B: the distance expression given the station;
   - B: a split record put whole on the first piece;
   - B: a mast's GlobalId taken from its slot index alone;
   - B: a BCF component's GlobalId taken from an object's id instead of its `guid`.

   Each must be killed by a named test.

## Out of scope

- Parametric swept solids (ADR 0024 §6, a later option).
- IFC type objects (`IfcRailType` and so on) and product libraries.
- Terrain (T-225) and the work schedule (T-225).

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

## As built, Part B (2026-12-19)

The review accepted these readings of the contract, recorded in `docs/data-contracts/ifc-mapping.md`:

- `coypu-io-ifc` depends on `coypu-design` for the quantities, as ADR 0024's consequences allow.
- A tunnel and a platform are `IfcRailwayPart` with the `USERDEFINED` type. A tunnel's lining is an
  `IfcBuiltElement` of type `TUNNEL_LINING`.
- Assemblies take their classes from an `ASSEMBLY_TYPES` table (F224).
- A count that is not whole is written as `IfcQuantityNumber`.
- Quantity sets are written for the active variant only. Another variant's export has none and reports
  `ifc.no_quantities` (F223).
- A glTF node's `extras.global_id` comes from the object's `guid`, as the IFC export's GlobalId does.
- On the Kralupy fixture under the lock, the full model job's median is 30.8 s of 60 s, in about 1.25 GiB of 2 GB.
- `entity.set_ifc` still stores a GlobalId made from the row id (F216, T-250 contract 4).
