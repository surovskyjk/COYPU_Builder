# T-223 — IFC 4.3 alignments: export, import, re-import and the round trip (backend)

**Milestone:** P4.M2 IFC 4.3. **Depends on:** Part A: T-222. Part B: Part A.
**ADRs:** 0024 §4, §7, §10 (layer 3), §11; 0015 (designs, chainage breaks, derivation), 0004, 0013.
**Estimate:** Part A: high, L, 8–10 h. Part B: high, M, 7–9 h.

## Context

D44 asks for one `IfcAlignment` per track; D18 and D34 ask to read IFC 4.3 alignments like LandXML ones, so a
design can start from them. ADR 0024 §7 fixes the business logic, the geometry and the stationing; §11 fixes the
import. The kernel's elements are line, arc, clothoid (any start and end curvature), cubic parabola and Bloss
curve; vertical curves are parabolic or circular; cant ramps are linear or Bloss, with a low-rail or centreline
pivot. Stations are absolute metres, with chainage breaks (`ChainageBreak(station, back, ahead)`).

## Parts

- **A — Export.** Alignments in the T-222 skeleton, every element type, cant, stationing, their validation rules.
- **B — Import and round trip.** The reader, `import.ifc_alignments`, re-import with a change report, layer 3 of
  the validation, the round trip.

## Deliverables

- **A — `coypu_io_ifc/alignment_export.py`:** business logic, geometry, referents; `IfcExportView` gains each
  design's `Evaluation`, chainage breaks, reference track and generated-leg flag. The structural rules of
  contract 4 in `validate.py`. Tests: `backend/tests/test_ifc_alignment_export.py`.
- **B — `coypu_io_ifc/alignment_import.py`:** `read_alignments`. **`server`:** `import.ifc_alignments` in
  `coypu_server/ifc_commands.py`; messages in `messages_ifc.py`. **Fixtures:** `tools/make_ifc_fixtures.py`
  writes `backend/tests/fixtures/ifc/alignment_all_types.ifc`, `alignment_break.ifc`, `alignment_sine.ifc` and
  `alignment_rotated.ifc`, synthetic and committed. Tests: `backend/tests/test_ifc_alignment_import.py`,
  `test_ifc_alignment_roundtrip.py`.
- **Docs (both):** the alignment sections of `docs/data-contracts/ifc-mapping.md`; the protocol pages.
- **Methods.** Add the feature's tuple to `FEATURE_METHODS` (T-208 D), its server modules (`ifc_commands.py` and `ifc_views.py`) to T-208 C's map, and every new error sentence to its package's `message_keys` table (ADR 0019; T-184 C's walk checks every module).

## Contract

1. **A — Structure.** Per track design (authored, derived, or a generated junction leg):
   - an `IfcAlignment` with `global_id(design id)`, aggregated by the project and referenced in its `TRACK` (or
     `CARRIAGEWAY`) part by `IfcRelReferencedInSpatialStructure`;
   - nesting, in order, `IfcAlignmentHorizontal`, `IfcAlignmentVertical` and, when the design has cant,
     `IfcAlignmentCant` with `RailHeadDistance` = the superelevation base in metres;
   - each layout nests its `IfcAlignmentSegment`s in order, ending with a zero-length segment;
   - GlobalId paths: `layout/<horizontal|vertical|cant>/<design id>`,
     `segment/<horizontal|vertical|cant>/<design id>/<index>`, `referent/<design id>/<index>`.
2. **A — Business logic.** Model coordinates (T-222), directions in radians from east, counter-clockwise:
   - horizontal: line → `LINE`; arc → `CIRCULARARC`; clothoid → `CLOTHOID` with both radii (0 for infinite); cubic
     parabola → `CUBIC`; Bloss curve → `BLOSSCURVE`. A radius is positive for a curve to the left;
   - vertical: grades → `CONSTANTGRADIENT`; parabolic and circular curves → `PARABOLICARC`, exact, since the
     kernel evaluates a circular curve as its parabola (L = R·|g2 − g1|). The kind is kept in
     `COYPU_Design.VerticalCurveKind` (amended 2026-12-15, F158).
     `StartDistAlong` is the distance along the horizontal from its start, never the station, so a chainage
     break does not shift it. Heights are `H − H0`;
   - cant: constant intervals → `CONSTANTCANT`, linear ramps → `LINEARTRANSITION`, Bloss ramps → `BLOSSCURVE`,
     in metres. With the low-rail pivot the outer rail of the curve carries the whole cant and the inner 0; with
     the centreline pivot each carries half, one up and one down.

   The exact parameter rules per type, including the cubic parabola's length and its exit direction, are a table
   in `ifc-mapping.md`.
3. **A — Geometry and stationing.**
   - Geometry: an `IfcCompositeCurve` of `IfcCurveSegment`s over the parent curves the specification gives for
     each type, an `IfcGradientCurve` on it, and an `IfcSegmentedReferenceCurve` on that when there is cant. The
     alignment's `Axis` representations are the horizontal curve (2D) and the 3D curve.
   - Stationing: an `IfcReferent` of type `STATION` at the start and at each chainage break, nested in the
     alignment and placed linearly on its curve, with `Pset_Stationing` (`Station` = the station ahead in absolute
     metres, `IncomingStation` = the station back at a break, `HasIncreasingStation`).
   - A derived track writes its own evaluated geometry; `COYPU_Design.ReferenceTrack` holds its reference's
     GlobalId.
4. **A — Validation, layer 2.** New rules with keys:
   - `ifc.alignment_gap` and `ifc.alignment_kink`: consecutive horizontal segments meet within 1e-6 m and
     1e-9 rad; vertical ones within 1e-6 m in height and 1e-9 in gradient;
   - `ifc.alignment_final_segment`: a layout lacks its zero-length end;
   - `ifc.alignment_unreferenced`: an alignment not aggregated by the project, or referenced by no facility;
   - `ifc.alignment_geometry`: a business-logic segment's start differs from its curve segment's start by more
     than 1e-6 m or 1e-9 rad.
5. **B — The reader.** `read_alignments(path, token) -> tuple[ImportedAlignment, ...]`, with
   `ImportedAlignment(global_id, name, alignment, breaks, warnings)`. `alignment` is a kernel `Alignment` built
   from the business logic, not from the geometry.
   - Supported: the types of contract 2, in any IFC 4.3 schema version ifcopenshell opens.
   - Any other type (for example a sine or cosine transition), or a clothoid the kernel cannot represent,
     refuses the whole file with `ifc.unsupported_segment {alignment, layout, index, type}`. It is never
     approximated.
   - Coordinates go through the file's `IfcMapConversion`, with its rotation and scale.
     - A projected CRS that differs from the project's is refused with `ifc.crs_mismatch {file, project}`.
     - A file without a map conversion is read as project coordinates, with the warning `ifc.no_map_conversion`.
   - The station start and the breaks come from the `STATION` referents. Without any, the start is 0, with the
     warning `ifc.no_stationing`.
6. **B — `import.ifc_alignments {path, crs?, reimport, job_id?}`**, a command and one history entry, like
   `import.landxml`. Its result is `{alignments, changes, started_revision}`.
   - Each alignment becomes an alignment entity with id `entity_id_of(GlobalId)`. If another kind of entity
     already holds that id, it gets `uuid5(project id, "ifc-alignment/<GlobalId>")` instead, the warning
     `ifc.id_in_use`, and the GlobalId is kept in its source record.
   - `design.derive {alignment_id}` works on it unchanged.
   - With `reimport`, an alignment whose id exists from an earlier IFC import is replaced in the same command.
     `changes` lists, per alignment:
     - the added, removed and changed segments by layout and index, with type and parameters before and after;
     - the largest position difference, sampled every 1 m;
     - the designs derived from it.

     Designs are not changed.
7. **B — Validation, layer 3.** `validate(path, token, expected=None)` reads every alignment of the file with the
   reader. A refusal becomes a finding with the reader's key. When `expected` maps GlobalIds to kernel
   alignments (the export's tests and `ifc.export`'s own check), every segment's type and parameters must
   match to 1e-9: `ifc.alignment_roundtrip {alignment, layout, index}`.

## Acceptance criteria

1. **A — Every type.** A synthetic design using every horizontal, vertical and cant type, both curve directions
   and both pivots exports with no finding at layers 1 and 2. Each segment's parameters equal the kernel's to
   1e-9. Where ifcopenshell evaluates the curve, its points every 1 m lie within 1e-6 m of the kernel's frames.
2. **A — Kralupy.** The Kralupy design, its derived track and a junction's generated leg export three
   alignments. Referents: one at the start, one per break; `Station` and `IncomingStation` equal the design's
   to 1e-9. A design with a break keeps every `StartDistAlong` within 1e-9 of the distance along.
3. **A — Validation rules.** A file with a moved segment start, a missing final segment, an unreferenced
   alignment and a shifted curve segment gives exactly those four findings.
4. **B — Reading.** `alignment_all_types.ifc`, written by ifcopenshell, not by our exporter, reads to the
   kernel elements of its build script to 1e-9, and `alignment_rotated.ifc` (map conversion rotated 30°,
   scale 1) to 1e-6 m in position. `alignment_sine.ifc` is refused with `ifc.unsupported_segment`, naming
   the segment.
5. **B — Round trip.** Kralupy design → export → `import.ifc_alignments` into a new project → `design.derive`:
   - stations equal to 1e-6;
   - positions every 1 m within 1e-6 m;
   - cant equal to 1e-9 mm;
   - the derivation's report equal to the one from the LandXML fixture, within its documented tolerances.

   Layer 3 with `expected` finds nothing.
6. **B — Re-import.** Re-importing an edited file (one arc radius changed) replaces the alignment in one undoable
   command, reports that segment as changed, its largest position difference, and the derived design, and
   leaves the design unchanged. An id that collides with a design takes the derived id, and no design is
   touched.
7. **Budgets.** Exporting the alignments of the Kralupy fixture: at most 2 s. Reading them: at most 2 s.
8. **Mutants:**
   - A: a right-hand curve's radius exported positive;
   - A: `StartDistAlong` taken from the station;
   - A: the final zero-length segment left out;
   - A: low-rail cant put on the inner rail;
   - B: an unsupported segment read as a line;
   - B: the map conversion's rotation ignored;
   - B: a re-import adding an alignment instead of replacing it.

   Each must be killed by a named test.

## Out of scope

- Accepting a re-import's changes into a design element by element (ADR 0015's generic re-import, for LandXML
  too: a later task). Here the user derives again or ignores the report.
- Referents other than stations (kilometre posts, gradient posts).
- The client's import entry (T-227).
- Alignments of IFC 4 or IFC 2X3 files: they have none.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis --extra ifc`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.

## Report back

Deviations from the contract first, each with its reason; files changed outside the deliverables;
each acceptance criterion with its evidence (a test name or a measured number); the mutant table.

## As built, Part B (2026-12-18)

The review accepted these readings of the contract:

- New keys `ifc.input_not_absolute` and `ifc.import_no_crs`. `ifc.no_map_conversion` has a new sentence.
- `validate(..., expected=)` gives layer 3 the alignments a file must hold.
- An import's result carries `breaks`, `replaced`, `warnings` and the kinds of change. A re-import matches by
  the GlobalId, stored as `StoredAlignment.ifc_global_id`.
- The file is read on a worker thread: `ifcopenshell.open` releases the GIL (measured), so the event loop keeps
  answering (ADR 0024 §12).
- Re-deriving a design from an imported profile may add a VPI at the horizontal end (Kralupy: 13 against 12). The
  round trip allows it.
- ifcopenshell 0.8.5 raises `ZeroDivisionError` for a cant ramp on the centreline; the fixture avoids it (F198).
- A built design loses its VPIs' kinds, so the export writes every vertical curve as circular (F193; T-248).
