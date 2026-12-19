# ADR 0024 — The IFC 4.3 mapping: entities, spatial structure, linear placement, property and quantity sets, the work schedule, GlobalIds and validation

Status: accepted (2026-12-15). It amends ADR 0005 (the IFC mapping
layer), ADR 0014 §4 (`ifc_map` holds overrides only) and ADR 0014 §7 (the IFC mapping is one table in io-ifc).
It follows the Phase 2 definition's D18, D42, D44, D51, D52 and D53, and
builds on ADRs 0004 (base point), 0006 and 0022 (anchors), 0015 (designs, chainage breaks), 0018 (sections and
codes), 0020 (junctions), 0027 (quantities) and 0028 (BCF uses the same GlobalIds).

## Context

D44 asks for a full semantic export: one `IfcAlignment` per track, the railway and road spatial structure, every
element with its IFC class, linear placement, property and quantity sets, validated offline with IfcOpenShell.
D53 adds the common non-graphical data and the stages as a real IFC work schedule with tasks linked to their
elements. D18 asks for the import of IFC 4.x models as context, with their GlobalIds, and of IFC 4.3 alignments.
P4.M2's exit: the scenario files pass an offline IfcOpenShell validation, and GlobalIds are stable across
exports.

What exists:
- every catalogue item declares `ifc {class, predefined_type}` (T-191), and the starter set uses it;
- `ifc_map (entity_id, ifc_class, predefined_type, global_id, exported_at)` exists in schema 2, unused;
- ifcopenshell 0.8 is an optional dependency, used by T-192 to read IFC elements into meshes;
- `io-ifc` exists as an empty package with an `ifc` extra;
- entity ids are UUIDs, stored as 36-character dashed text (the server's ids, `str(uuid4())`) or as 32 hex
  characters (`kernel.ids.new_id`). Every consumer parses an id with `uuid.UUID(text)`. ADR 0005 maps them to
  GlobalIds with `ifcopenshell.guid.compress(uuid.UUID(id).hex)`.

## Options compared

**How GlobalIds are made.**

| Criterion | Random at each export | Random once, stored in `ifc_map` | Derived from ids and paths |
|---|---|---|---|
| Stable across exports | no | yes, while the table is kept | yes, by construction |
| Objects that are not entities (spatial containers, property sets, relationships, alignment segments) | random each time | every one needs a row | a UUID v5 of a documented path |
| An export changes the document | no | yes: a write outside a command (ADR 0013) | no |
| Two exports of an unchanged project are byte-identical (with a fixed header time) | no | yes | yes |

**How element geometry is written.**

| Criterion | Tessellated faces in element-local coordinates | Parametric swept solids along the alignment (sectioned solids) | Both |
|---|---|---|---|
| Matches what the app shows | exactly: the same meshes, in float64 | approximately: the viewer re-evaluates | — |
| Reader support today | universal | limited and uneven | — |
| Cant, transitions, daylight | already in our meshes | must be re-expressed | — |
| Cost | low | high | highest |
| Verdict | **MVP** | later, as an option | — |

## Decision

### 1. Schema, library and units

- The export writes **IFC 4.3** (`IFC4X3_ADD2`) through ifcopenshell, imported lazily in `io-ifc` behind its
  `ifc` extra. Entities are created directly with explicit attributes and GlobalIds. The convenience API is used
  only where it does not create GlobalIds of its own, or its GlobalIds are replaced.
- Units: metre, square metre, cubic metre, kilogram, radian, second. Times are ISO date-times.
- The file header names the application and its version. Its time is the export time, or a fixed time when the
  export is given one, so a test can compare bytes.

### 2. Georeferencing (ADR 0004)

- One `IfcGeometricRepresentationContext` "Model" (3D) with an `IfcMapConversion` from the project base point:
  `Eastings = E0`, `Northings = N0`, `OrthogonalHeight = H0`, no rotation, scale 1.
- Its `IfcProjectedCRS` names the project CRS by its EPSG code and the height system by name.
- Model coordinates are metres relative to the base point, **z up**: `(E − E0, N − N0, H − H0)`. This is not the
  Godot axis order; the mapping lives in `io-ifc` and is pinned by a golden.
- BCF viewpoints (ADR 0028) use these same coordinates.

### 3. Spatial structure and mapping table

- `IfcProject` → one `IfcSite` → one facility per mode that the exported variant uses:
  - heavy rail and tram: an `IfcRailway`;
  - service road and trolleybus: an `IfcRoad`;
  - each bridge structure: an `IfcBridge`, aggregated under the site. Which track it carries is recorded in its
    `COYPU_Design` set, not by a spatial reference from the railway or road, which 4.3's rules may refuse;
    T-222's first validated file settles it.
- Facility parts:
  - each track (alignment design, including derived tracks and generated legs): an `IfcRailwayPart` of type
    `TRACK`, or an `IfcRoadPart` of type `CARRIAGEWAY` for a road design;
  - each junction: a `TURNOUTTRACK` railway part, tram street crossings included. Phase 3's junction families
    are track families; road intersections are not modelled in the MVP, so no `INTERSECTION` part is written;
  - lineside equipment, stations and platforms: a `LINESIDE` railway part per track, and a part per platform.
- **Alignments**: one `IfcAlignment` per track design, aggregated by the project and referenced in the
  spatial structure of the facility whose track it is (the 4.3 alignment concept templates).
- **The mapping table** is data in `io-ifc` (`mapping.py`), one row per entity kind and role, each with its class,
  predefined type and container. The first cut:

  | Builder | IFC class (predefined type) | Contained in |
  |---|---|---|
  | rail of a track, by rail role | `IfcRail` (`RAIL`; `STOCKRAIL`, `BLADE`, `CHECKRAIL` in junctions) | the track part |
  | sleepers of a track or bearers of a junction | `IfcTrackElement` (`SLEEPER`), one element per track link, one mapped item per sleeper | the track part |
  | a section area by code (ballast, sub-ballast, slab, pavement layers) | `IfcCourse` (`BALLASTBED`, `PAVEMENT`, `PROTECTION`, or `USERDEFINED` with the code) | the track part |
  | corridor fill and cut per section region | `IfcEarthworksFill` (`EMBANKMENT`) and `IfcEarthworksCut` (`CUT`); topsoil strip as `IfcEarthworksCut` (`TOPSOILREMOVAL`) | the track part |
  | the ground the cuts remove (IFC 4.3 requires a cut to void a host) | one bodiless `IfcGeographicElement` (`TERRAIN`), "Existing ground", voided by every cut (T-224) | the site |
  | a junction | `IfcElementAssembly` (`TURNOUTPANEL`) of its rails and bearers | the junction part |
  | a placed item | its item's declared class and predefined type | the part of its track, or the site for a world anchor |
  | an assembly instance | `IfcElementAssembly` (the assembly may declare a predefined type, for example `MAST`), its parts nested | as above |
  | bridge: deck, piers, abutments, foundations | `IfcBridgePart` (`DECK`, `PIER`, `ABUTMENT`, `FOUNDATION`) holding `IfcSlab`, `IfcColumn` (`PIERSTEM`), `IfcWall`, `IfcFooting` | the bridge |
  | tunnel | a facility part of the railway or road with its lining as `IfcBuiltElement` (`USERDEFINED`, "TUNNEL_LINING") | the facility |
  | culvert | `IfcPipeSegment` (`CULVERT`) | the track part |
  | retaining wall | `IfcWall` (`RETAININGWALL`) | the track part |
  | a contact wire or a trolleybus wire span | `IfcCableSegment` (`CONTACTWIRE`) | the lineside part |
  | a platform | the platform item's class (the starter set uses `IfcSlab`) inside its platform part | the station's part |
  | a stage | an `IfcTask` (§8) | — |

  A class or predefined type in this table that the 4.3 schema refuses is a defect of the table, found by the
  validation (§10), and fixed there. Tunnels have no facility class of their own in 4.3, which is why they are a
  facility part.

  **Amended 2026-12-15 (T-222).** The table holds products only. A stage is a process, so it has no row;
  T-225 writes the work schedule (§8). The 4.3 schema forced two rows: `IfcBuiltElement` has no predefined
  type, so the tunnel lining names none and carries "TUNNEL_LINING" as its object type, and the contact
  wire is `IfcCableSegment` (`CONTACTWIRESEGMENT`).
- **Overrides.** A user may set the class and predefined type of one entity: the command `entity.set_ifc` writes
  `ifc_map (entity_id, ifc_class, predefined_type)`. An override is checked against the schema when it is set.

### 4. GlobalIds

- **An entity's GlobalId** is `ifcopenshell.guid.compress(uuid.UUID(entity id).hex)`. An object's GlobalId comes
  from its `guid` (ADR 0022 §4), not from its id, so an array slot that keeps its GUID keeps its GlobalId.
  Generated objects keep their ids through regeneration by slot (ADR 0022 §5).
- **An IFC object that is not an entity** (the project, the site, facilities and parts, alignment layouts and
  segments, the elements split out of one entity such as its rails, its courses or its earthworks, property and
  quantity sets, relationships, the work schedule) gets `compress(uuid5(project namespace, path))`. The path is
  a documented string built from stable keys: for example `rail/<design id>/<link index>/left`,
  `pset/<entity id>/COYPU_Design`, `rel/contains/<container path>`.
- `ifc_map` holds the user's overrides only. Its `global_id` is written as the computed GlobalId (the column
  stays NOT NULL), and `exported_at` is no longer written: the GlobalId is a function, and an export does not
  change the document. This amends ADR 0014 §4.
- An entity imported from an IFC file keeps the GlobalId it came with: its id is that GlobalId expanded to hex,
  so `compress(id)` gives the original back.

### 5. Placement

- **Track-bound elements** (an `LrsAnchor`, ADR 0022) use `IfcLinearPlacement` relative to their track's
  `IfcAlignment` axis curve, with `IfcAxis2PlacementLinear` and an `IfcPointByDistanceExpression` (distance
  along, lateral, vertical and longitudinal offsets). Each also carries its `CartesianPosition`, so a reader
  that cannot evaluate the curve still places it.
- **World-anchored elements** use an `IfcLocalPlacement` relative to the site.
- **Swept elements** (rails, courses, earthworks) use a local placement at their own origin, with their
  geometry in that frame.

### 6. Geometry

- Element bodies are **tessellated**: `IfcTriangulatedFaceSet` in element-local float64 coordinates, from the
  same backend meshes the app draws, never from the client's float32 copies.
- Long swept elements are cut at the track's links and, beyond that, every 250 m, as the track mesh is chunked.
- Sleepers and bearers are one `IfcRepresentationMap` per distinct sleeper, placed by `IfcMappedItem`. Their
  stations come from one backend function that the client's sleeper display also follows, pinned by a golden.
- Alignments are native 4.3 curves (§7).
- Parametric swept solids along the alignment are a later option, not the MVP.
- Courses and earthworks are lofted between consecutive swept sections. An earthwork ring keeps its own
  points, reduced within a relative area of 1e-8 with its corners kept, and a strip between two rings zips
  them by position along their chains, so the rings need no equal counts (T-224 A: resampling to a fixed count
  twisted the strips).

### 7. Alignments

- **Business logic**: `IfcAlignmentHorizontal`, `IfcAlignmentVertical` and `IfcAlignmentCant` nested in the
  alignment, each nesting its `IfcAlignmentSegment`s in order, with a final zero-length segment as the
  specification asks.
  - Horizontal types: `LINE`, `CIRCULARARC`, `CLOTHOID`, `CUBIC` (the cubic parabola), `BLOSSCURVE`.
  - Vertical types: `CONSTANTGRADIENT` and `PARABOLICARC` are written. The kernel evaluates its circular
    vertical curve as the parabola with L = R·|g2 − g1|, so that curve is written as `PARABOLICARC`,
    exact, with `COYPU_Design.VerticalCurveKind` = `circular`. A `CIRCULARARC` read from a file (T-223 B)
    becomes a kernel circular curve. (Amended 2026-12-15, F158.)
  - Cant types: `CONSTANTCANT`, `LINEARTRANSITION`, `BLOSSCURVE`, with the rail head distance.
- **Geometry**: the parent curves follow the 4.3 mapping as ifcopenshell's `api.alignment` implements it,
  except that the cubic parabola's coefficient uses the projected length X, the kernel's y = x³/(6RX),
  where ifcopenshell uses the arc length (F162). The horizontal `IfcCompositeCurve` of `IfcCurveSegment`s, the `IfcGradientCurve` for the
  vertical, and an `IfcSegmentedReferenceCurve` for the cant. The alignment's body is the 3D curve.
- **Stationing (D42)**: an `IfcReferent` of type `STATION` at the start and at each chainage break, with
  `Pset_Stationing` (the station, and at a break the incoming station). Stations inside the domain stay
  absolute metres.
- A derived parallel track exports its own evaluated geometry, as its own alignment. Its reference is recorded
  in `COYPU_Design`.

### 8. Property sets, classification, material and the work schedule

- **Common data (D53)**:
  - the classification code: an `IfcClassificationReference` of the project's classification system, linked
    by `IfcRelAssociatesClassification`;
  - the material: an `IfcMaterial` by name, linked by `IfcRelAssociatesMaterial`;
  - the manufacturer and product type: `Pset_ManufacturerTypeInformation`;
  - free user properties: a set named `COYPU_User`.
- **Status (D51)**: the `Status` property of the class's own common set when the class has one (`NEW`,
  `EXISTING`, `DEMOLISH`; `modified` maps to `OTHER`), and always the exact value in `COYPU_Design.Status`.
- **`COYPU_Design`**: status, stage name, variant name, provenance (authored, derived, generated), the
  generator and slot of a generated object, the reference track of a derived track, the document revision.
- **`COYPU_Identity`**: the entity id and its lineage, so a re-import can match.
- **Quantity sets**: the quantity records of ADR 0027 for that entity, in the class's standard base quantity
  set where a name matches the template, and in `COYPU_Quantities` otherwise. They are the same numbers as the
  quantity report.
- Custom sets never use the reserved `Pset_` and `Qto_` prefixes.
- **The work schedule (D52, D53)**: one `IfcWorkPlan` and one `IfcWorkSchedule` (`PLANNED`), controlling one
  summary `IfcTask`, which nests one `IfcTask` per stage in stage order. Each task has an `IfcTaskTime` with the
  stage's planned start and finish when they are set. An element the stage builds or keeps (status `new`, `existing` or `modified`) is an output of the stage's task: one
  `IfcRelAssignsToProduct` per element, with the element as `RelatingProduct` and the task as its one related object. The
  elements a stage removes (`to_be_removed`) are the task's inputs: one `IfcRelAssignsToProcess` per task (T-225).
  Consecutive stages
  are linked by `IfcRelSequence` (finish to start).

### 9. What is exported

- One variant per export: the preferred one by default, or the one named.
- The context (terrain, imported buildings and models, base maps) is not exported by default. An option
  exports the terrain inside the corridor envelope, widened by an optional buffer, as an
  `IfcGeographicElement` (`TERRAIN`). Context imported
  from another IFC file is never re-exported: it is another party's model.
- The export is a job (ADR 0013 §8), stamped with the revision, writing to an absolute path under ADR 0010's
  rules.

### 10. Validation

- **Offline, three layers**, run on every exported file in the tests and on request in the app:
  1. ifcopenshell's validation of the schema: types, cardinalities, and the schema's rules, except
     `IfcRoot.UR1` (unique GlobalIds), which layer 2 reports once (T-222);
  2. our structural rules, in `io-ifc`: every product is contained or aggregated exactly once; every GlobalId is
     unique; every linear placement names a curve of an alignment in the file; every alignment's segments are
     continuous in position and direction (1e-6 m, 1e-9 rad); every property value has its declared type;
  3. a round trip of the alignments through our own IFC alignment reader (§11): every element's type and
     parameters come back to 1e-9.
- A validation report lists findings with message keys (ADR 0019), so the app and MCP show them.
- **GlobalId stability** is a test: two exports of an unchanged project with a fixed header time are
  byte-identical, and an edit of one object changes no GlobalId of any other object.

### 11. Import

- **IFC 4.3 alignments** (D18, D34) are read by `io-ifc` into the kernel's `Alignment` (horizontal, vertical,
  cant, stationing and breaks) by their own method, `import.ifc_alignments`, modelled on `import.landxml` (an
  alignment is not a context source kind). A design is derived from it (ADR 0015), and a re-import gives a
  change report (D43). A segment type outside our elements (for example a sine or a cosine
  transition, N6) refuses the file with a keyed message naming the segment, never an approximation. The file
  is read on a worker thread: ifcopenshell releases the GIL while it opens a file, and the event loop's longest
  gap was about 18 ms while a 15 MB file opened in 2 s (T-223 B). A context model's tessellation holds the GIL
  for long stretches, so a context read over 1 MiB goes to a child process (below).
- **IFC 4.x context models** (IFC4 and IFC 4.3; IFC2X3 on a best-effort basis) are read as a context source
  through the import framework: one context object per product with its GlobalId as its key, its mesh through
  ifcopenshell's geometry, placed by the file's `IfcMapConversion` when it has one, or by an insertion point and
  rotation the user gives. A re-import matches products by GlobalId (ADR 0009). A file over 1 MiB is read in a
  child process (ADR 0003's addendum, T-226).

### 12. Budgets

- Exporting scenario 1 (its preferred variant): at most 60 s as a job; validating it: at most 120 s.
- Memory: at most 2 GB while exporting.
- T-224 Part A landed at about 82 s for the Kralupy fixture's elements; T-247 brings the export within these
  budgets.

## Alternatives rejected

- **IFC as the in-memory model.** ADR 0005 rejected it: slow for interactive edits, and it cannot hold our GIS
  layers, runs and catalogue state.
- **IFC 4 (not 4.3) with proxies for rail elements.** D44 asks for the railway and road classes and alignments,
  which only 4.3 has.
- **Random GlobalIds kept in `ifc_map`.** An export would write to the document outside a command, and every
  relationship and property set would need a row.
- **Parametric swept solids in the MVP.** Reader support is uneven, and our meshes already hold cant,
  transitions and daylight exactly.
- **The online validation service.** It is not offline, and it would send the user's model out.

## Consequences

- `io-ifc` grows the exporter, the mapping table, the validator and the readers. It depends on `kernel`,
  `model` and `design` (for quantities), and on ifcopenshell lazily.
- A design kind added later must add its rows to the mapping table, or the export reports it as unmapped
  (`ifc.unmapped`), never silently left out.
- ADR 0005's mapping layer is now concrete: the mapping table plus the item declarations plus `ifc_map`'s
  overrides.
- ADR 0014 §4 is amended: `ifc_map` holds overrides only.
- ADR 0014 §7 is amended: the IFC mapping is one table in io-ifc, not a declaration in each milestone.
