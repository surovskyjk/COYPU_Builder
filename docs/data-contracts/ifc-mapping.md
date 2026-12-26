# IFC mapping (the export foundation, T-222)

The IFC export maps the session's entities to IFC 4.3 (schema `IFC4X3_ADD2`) per ADR 0024. This page is the contract of
the mapping: the GlobalId paths, the mapping table, the property sets, the overrides and the validation layers. The
code is `backend/packages/io-ifc/src/coypu_io_ifc/`: `mapping.py` (the table), `spatial.py` (the skeleton), `psets.py`
(the sets), `export.py` (the job), `validate.py` (the checks), `guid.py` (the GlobalIds).

## GlobalIds

An entity's GlobalId is its UUID compressed to the 22-character IFC form (`guid.global_id`). A part that is not an
entity takes the UUID version 5 of its path in the project's namespace, then the same compression
(`guid.global_id_for_path(project_id, path)`). A path is built from entity ids, fixed words and indices only, so the
same project and the same design give the same GlobalIds on every export.

| Object | Path |
|---|---|
| project | `project` |
| site | `site` |
| railway facility | `facility/railway` |
| road facility | `facility/road` |
| track or carriageway part of a design | `part/track/<design id>` (GlobalId of the entity, not a path) |
| aggregation of a child under its parent | `rel/aggregates/<child GlobalId>` |
| a property set of an object | `pset/<object GlobalId>/<set name>` |
| the relation of a set to its object | `rel/defines/<set GlobalId>` |
| a classification association | `rel/classification/<object GlobalId>` |
| a material association | `rel/material/<object GlobalId>` |
| an alignment of a track or carriageway design | `global_id(design id)` (GlobalId of the entity) |
| a layout of an alignment | `layout/<horizontal\|vertical\|cant>/<design id>` |
| a segment of a layout | `segment/<horizontal\|vertical\|cant>/<design id>/<index>` |
| a stationing referent | `referent/<design id>/<index>` |
| the nesting of layouts, and of segments in a layout | `rel/nests/<parent GlobalId>` |
| the nesting of referents under the alignment | `rel/nests/<alignment GlobalId>/referents` |
| the reference of an alignment to its track part | `rel/referenced/<alignment GlobalId>` |
| the stationing set of a referent | `pset/<referent GlobalId>/Pset_Stationing` |
| a placed object (T-224 B) | `global_id(object guid)` (the GlobalId of its `guid`, not its id) |
| a part of an assembly instance | `part/<object id>/<part key>` |
| a track's lineside part (its roadside part on a road design) | `part/lineside/<design id>` |
| a platform's part | `part/platform/<generator id>` |
| a bridge | `global_id(structure id)` |
| a part of a bridge | `part/bridge/<structure id>/<deck\|pier\|abutment\|foundation>` |
| an element of a bridge part | `bridge/<structure id>/<part>/<index>` |
| a tunnel's part, a culvert, a retaining wall | `global_id(structure id)` |
| a cable, a cable route | `global_id(row id)` |
| a piece of a tunnel's lining | `tunnel/<structure id>/lining/<index>` |
| the parts an assembly aggregates | `rel/aggregates/<assembly GlobalId>/parts` |
| a quantity set of a product | `qto/<product GlobalId>/<set name>` |

## Spatial structure

One `IfcProject` holds the units (SI: metre, square metre, cubic metre, kilogram, radian, second), the model contexts
(`Model`, with its `Body` and `Axis` subcontexts) and one `IfcProjectedCRS` named by the project's CRS code, with its
vertical datum (`Bpv` for EPSG:5514; a project holds no height system of its own yet). The `IfcMapConversion` takes the project base point as
its origin, so the model coordinates of the file are those of `axes.to_model`. The `IfcSite` aggregates one
`IfcRailway` (heavy rail and tram designs) and one `IfcRoad` (road service and trolleybus designs), each created only
when a design of its kind exists. A design's part aggregates under its facility.

## The mapping table

A design entity (kind `alignment_design`) takes its class from its role: a track is an `IfcRailwayPart` with
`TRACK`; a carriageway is an `IfcRoadPart` with `CARRIAGEWAY`. The other rows name the class of a kind and role for
entities that later tasks export. `MAPPING` in `mapping.py` is the table the validator and the tests read.

| Kind | Role | IFC class | PredefinedType | Container |
|---|---|---|---|---|
| alignment_design | track | IfcRailwayPart | TRACK | railway |
| alignment_design | carriageway | IfcRoadPart | CARRIAGEWAY | road |
| rail | rail | IfcRail | RAIL | track |
| rail | stockrail | IfcRail | STOCKRAIL | junction |
| rail | blade | IfcRail | BLADE | junction |
| rail | checkrail | IfcRail | CHECKRAIL | junction |
| sleeper | sleeper | IfcTrackElement | SLEEPER | track |
| bearer | bearer | IfcTrackElement | SLEEPER | junction |
| section_area | ballast | IfcCourse | BALLASTBED | track |
| section_area | pavement | IfcCourse | PAVEMENT | track |
| section_area | protection | IfcCourse | PROTECTION | track |
| earthworks | fill | IfcEarthworksFill | EMBANKMENT | track |
| earthworks | cut | IfcEarthworksCut | CUT | track |
| earthworks | topsoil | IfcEarthworksCut | TOPSOILREMOVAL | track |
| junction | junction | IfcElementAssembly | TURNOUTPANEL | junction |
| assembly | instance | IfcElementAssembly | (none) | track |
| structure | bridge | IfcBridge | (none) | site |
| bridge | deck | IfcBridgePart | DECK | bridge |
| bridge | pier | IfcBridgePart | PIER | bridge |
| bridge | abutment | IfcBridgePart | ABUTMENT | bridge |
| bridge | foundation | IfcBridgePart | FOUNDATION | bridge |
| tunnel | lining | IfcBuiltElement | (none) | facility |
| culvert | culvert | IfcPipeSegment | CULVERT | track |
| retaining_wall | wall | IfcWall | RETAININGWALL | track |
| contact_wire | wire | IfcCableSegment | CONTACTWIRESEGMENT | lineside |
| terrain | terrain | IfcGeographicElement | TERRAIN | site |
| object | assembly | IfcElementAssembly | (none) | lineside |
| structure | tunnel | IfcRailwayPart | USERDEFINED (`TUNNEL`) | railway |
| structure | culvert | IfcPipeSegment | CULVERT | track |
| structure | wall | IfcWall | RETAININGWALL | track |
| bridge_element | deck | IfcSlab | (none) | bridge |
| bridge_element | pier | IfcColumn | PIERSTEM | bridge |
| bridge_element | abutment | IfcWall | (none) | bridge |
| bridge_element | foundation | IfcFooting | (none) | bridge |
| lineside | lineside | IfcRailwayPart | LINESIDE | railway |
| lineside | roadside | IfcRoadPart | ROADSIDE | road |
| platform | platform | IfcRailwayPart | USERDEFINED (`PLATFORM`) | railway |
| cable | cable | IfcCableSegment | CABLESEGMENT | site |
| cable_route | trough | IfcCableCarrierSegment | CABLETRUNKINGSEGMENT | site |
| cable_route | pipe | IfcCableCarrierSegment | CONDUITSEGMENT | site |
| cable_route | route | IfcCableCarrierSegment | USERDEFINED (`CABLEROUTE`) | site |
| cable_route | trench | IfcEarthworksCut | TRENCH | site |

A cable route (T-282) is one carrier of its troughs, pipes and poles, `CABLEROUTE` when it has more than one of them;
its open trenches are one closed cut that voids the existing ground (T-291), at `trench/<route>`, or with the route's
own GlobalId when the route has no carrier. The cut holds the `cable.trench.*` quantities, the excavation as
`UndisturbedVolume`. A cable is swept along its line at the 3D
view's radius.

Two rows differ from ADR 0024 §3, as the 4.3 schema requires. `IfcBuiltElement` has no PredefinedType, so the tunnel
lining names none and its object type carries the text. A contact wire is `CONTACTWIRESEGMENT`, the schema's name,
where the ADR wrote `CONTACTWIRE`. The stage row of ADR 0024 §3 (`IfcTask`) is not in the table: an `IfcTask` is a
process, not a product, and the work schedule is T-225.

Only the alignment rows are written by this foundation (T-222). The other rows are read for their class and for the
validation of an override; an entity of their kind is counted as deferred until its task exports it. An entity whose
kind has no row and that no override names is counted as unmapped with its count.

## Precedence

The class of an entity is the first of: its override (an `ifc_map` row), its item's declared class (the `ifc` block of
a starter item), and its table row. None of the three gives an unmapped entity. The export reports the source of each
entity in `ifc.mapping` (`override`, `item` or `table`).

## Enumerations and free text

A predefined type the class's enumeration holds is written as it is. Any other text is written as `USERDEFINED` with
the text as the object type. A class with no enumeration takes the text as its object type only. An override must name
a class of the table and, when it names a type, a type of that class's enumeration (`ifc.not_product`,
`ifc.unknown_type`, `ifc.type_without_class`).

## Property sets

Each product carries these sets. A value is written with its type: a boolean as `IfcBoolean`, a number as `IfcReal`, a
text up to 255 characters as `IfcLabel` and a longer one as `IfcText`. A non-finite number is refused.

| Set | Contents |
|---|---|
| `COYPU_Design` | Status, Stage, Variant, Provenance, Generator, Slot, ReferenceTrack (text), Revision (number: the cursor revision), Text (an object's text, such as a post's station on its board, T-264) |
| `COYPU_Identity` | EntityId, Lineage |
| `COYPU_User` | the user's own properties (`props.user`) |
| `COYPU_<name>` | one set per other kind of properties the entity holds, `props.<name>` |
| `Pset_ManufacturerTypeInformation` | Manufacturer, ModelLabel (the product type's name) |
| `Pset_<Class>Common` | the Status of the class's common set, when the 4.3 templates give the class one |
| classification | an `IfcClassificationReference` from `props.classification` (code and system) |
| material | an `IfcMaterial` from `props.material` (name) |

The common `Status` set takes the design status as an IFC value: `existing` is `EXISTING`, `new` is `NEW`,
`to_be_removed` is `DEMOLISH` and `modified` is `OTHER`. The railway and road part classes have no common set with a
`Status` in the 4.3 templates, so their status is written in `COYPU_Design` only.

A vertical curve segment of an alignment (T-223) carries its own `COYPU_Design` set with one property, `VerticalCurveKind`
(`circular` or `parabolic`), which the reader needs to restore the design; the set is written on the segment, not on a product.

## Export

`ifc.export` is a job. It reads a snapshot of the variant at its start, writes the file beside its target and renames
it on success, and writes nothing to the document. Two exports of an unchanged project with the same `time` option are
byte-identical, and an edit followed by its undo gives the same bytes. Its path is absolute, outside the repository and
ends in `.ifc`; an existing file is replaced only with `overwrite`. A cancelled export leaves no file.

## Import as context (T-226)

Another party's IFC model enters a project as a context source of kind `models`, never as design. The import is
described with the other sources in `import-framework.md` ("IFC models"); this section gives its IFC side. The code
is `context_import.py` here (the georeference, the products and the placement) and `coypu_io_gis/models/ifc_reader.py`
(the reader).

- **Schemas.** IFC 4 and IFC 4.3 are read fully. IFC 2X3 is read on a best-effort basis, with the warning
  `ifc.ifc2x3_best_effort`: its map conversion does not exist, so it is placed by an insertion point.
- **Georeference.** `read_georeference(path)` reads the `IfcMapConversion` of the model's 3D `Model` context:
  `Eastings`, `Northings`, `OrthogonalHeight`, `XAxisAbscissa`, `XAxisOrdinate` and `Scale` (IFC 4.3 also
  `ScaleY` and `ScaleZ`), and the name of its `IfcProjectedCRS` with the ratio of its map unit to the metre. Only
  a name of the form `EPSG:<code>` becomes the source's declared CRS.
- **Products.** `list_products(path)` gives each element product's GlobalId, class, name and containers, and the
  origin of its placement. The products are T-192's classes (`IfcElement`) minus `IfcFeatureElement`. A container
  is a spatial element that holds the product (`IfcRelContainedInSpatialStructure`) or one that aggregates it,
  then each spatial element above it, outermost first.
- **Identity.** A product's key is its GlobalId, and its id is the UUID the GlobalId expands to
  (`guid.entity_id_of`) while the project holds no such id; otherwise it is `uuid5(source id, GlobalId)`.
- **Geometry.** The body comes from `read_ifc_elements` (T-192) in model coordinates, with each opening cut from its
  element. A product with no body geometry is left out, as T-192 leaves it out.
- **Not exported.** The export's view leaves every context source out, so a model imported as context never
  reaches `ifc.export`, and none of its GlobalIds is written again.

## Validation

`ifc.validate` is a read. Layer 1 is ifcopenshell's schema validation, each statement one `ifc.schema` finding. The
schema's uniqueness rule for GlobalIds (`IfcRoot.UR1`) is left out of layer 1, because layer 2 reports the same defect
as `ifc.duplicate_global_id`. Layer 2 holds the structural rules of `STRUCTURAL_RULES`:

- `ifc.not_contained`: a product is neither contained in a spatial structure nor aggregated;
- `ifc.contained_twice`: a product is both contained and aggregated, or more than once;
- `ifc.duplicate_global_id`: two objects share a GlobalId;
- `ifc.property_type`: a value of an export set has the wrong type;
- `ifc.reserved_prefix`: a custom property set uses the `Pset_` or `Qto_` prefix.

A nested object (a layout, a segment, a referent) is counted by its `IfcRelNests`, as a contained one is by its spatial
structure. The alignment rules of T-223 are layer 2 as well:

- `ifc.alignment_gap`: a horizontal or vertical segment's end is more than 1e-6 m from the next segment's start;
- `ifc.alignment_kink`: the direction (horizontal, 1e-9 rad) or the gradient (vertical, 1e-9) turns between two
  consecutive segments;
- `ifc.alignment_final_segment`: a layout does not end with a zero-length segment;
- `ifc.alignment_unreferenced`: an alignment is not aggregated by the project, or not referenced by a part;
- `ifc.alignment_geometry`: a horizontal segment does not start where its curve segment in the 2D composite does
  (1e-6 m and 1e-9 rad).

The horizontal end point of a segment is evaluated from its parameters alone, by the kernel element of the same type.
A horizontal type the kernel does not build (a sine curve) is skipped by these rules and reported by layer 3.

Layer 3 (T-223 Part B) reads every alignment with the alignment reader (below). A refusal of the reader is one finding
with the reader's key (`ifc.unsupported_segment`, `ifc.cant_pivot`, ...). `validate(path, token, expected)` takes, as
`expected`, a map from GlobalId to the kernel alignment the file must hold: every segment's type, kind and parameters
must then match to 1e-9 (both sides written as the export would write them, relative to the file's map-conversion
origin), else one `ifc.alignment_roundtrip {alignment, layout, index}` per segment; an expected alignment the file lacks
is one finding with the layout `alignment` and the index 0. `ifc.validate` passes no `expected`, and `ifc.export` does
not run the validation.

Validation is offline: it reads the schema ifcopenshell ships and no file from the network.

## Work schedule (T-225)

When the project has construction stages, the export writes the work schedule (ADR 0024 §8). Without stages it writes none.

- One `IfcWorkPlan` (`work/plan`), declared by the project. Its `StartTime` is the earliest planned start, or the header's date when no stage has one; its `FinishTime` is the latest planned end, when one is set. Its `CreationDate` is the header time.
- One `IfcWorkSchedule` (`work/schedule`, PLANNED), aggregated by the plan. It controls one summary `IfcTask` (`work/summary`, named after the variant) through `IfcRelAssignsToControl`. The summary nests one `IfcTask` per stage, in stage order, through `IfcRelNests` (`rel/nests/<summary>`).
- A stage task has the GlobalId of its stage id (`guid.global_id`), so a reordered stage keeps it. Its `Identification` is its order. Its `PredefinedType` is `DEMOLITION` when every element assigned to it is to be removed, and `CONSTRUCTION` otherwise, an empty stage included.
- A stage with a planned date has an `IfcTaskTime` with `DurationType` `ELAPSEDTIME`: `ScheduleStart` `<start>T00:00:00` and `ScheduleFinish` `<end>T23:59:59`, each when set, and with both set `ScheduleDuration` `P<n>D`, with n the days counted inclusively.
- Consecutive stage tasks are linked by an `IfcRelSequence` of type `FINISH_START` with no lag, at `rel/sequence/<predecessor GlobalId>`.
- Assignments (ADR 0024 §8). An element belongs to a stage when its `COYPU_Identity` names an entity of the exported variant whose stage that is, so every element product carries its entity's `COYPU_Identity`. Spatial parts and alignments are not assigned. An element's status decides its relation:
  - an element built or kept by the stage (status `new`, `existing` or `modified`) is an output of its stage task: one `IfcRelAssignsToProduct` per element (`rel/output/<element GlobalId>`), whose `RelatingProduct` is the element and whose `RelatedObjects` is (its stage task,). An element has one stage, so it has exactly one such relation;
  - an element the stage removes (status `to_be_removed`) is an input of its stage task: one `IfcRelAssignsToProcess` per task (`rel/process/<task GlobalId>`), whose `RelatingProcess` is the task and whose `RelatedObjects` are its removed elements, in GlobalId order. A removed element is in no output relation.

The validation (layer 2) reports three keys: `ifc.schedule_order` (the nesting order and the sequence chain disagree), `ifc.task_dates` (a task finishes before it starts) and `ifc.task_foreign_element` (an input or an output names a product that is not in the file's spatial structure).

## Terrain (T-225)

The option `terrain` (off by default) exports the terrain inside the corridor of the variant's track designs, widened by `terrain_buffer_m` (50 by default, above 0 and at most 5000). The corridor is the envelope `coypu_io_gis.envelope` computes. The server clips the project's terrain stack to it:

- each surface is triangulated at its own resolution (a TIN keeps its triangles, a grid is cut at its cell corners), and a surface is clipped to the part no higher-precedence surface covers;
- the clipped triangles are cut on the terrain tile grid at level 0 (512 m a side);
- every vertex takes its height from the stack at its point.

Each tile is one `IfcGeographicElement` (`TERRAIN`) at path `terrain/<i>/<j>`, and all of them are contained in the site by one `IfcRelContainedInSpatialStructure` (`rel/contains/terrain`). Its body is an `IfcTriangulatedFaceSet` in tile-local float64 coordinates: the placement sits at the least corner of the tile's vertices, in model coordinates. A project with no terrain writes none, with the warning `ifc.no_terrain`. Imagery, buildings and base maps are never written.

## Alignments (T-223 Part A)

Every track or carriageway design, authored or derived, and every junction's generated leg, is exported with one
`IfcAlignment` (ADR 0024 §7). The alignment is aggregated by the project and referenced by the design's part
(`IfcRelReferencedInSpatialStructure`). Its business logic is in nested layouts: `IfcAlignmentHorizontal`,
`IfcAlignmentVertical` and, when the design has cant, `IfcAlignmentCant` (its `RailHeadDistance` is the superelevation
base, in metres). Each layout nests its `IfcAlignmentSegment`s in order, and the last one of every layout is a
zero-length segment. The stationing referents nest under the alignment. The geometry is an `Axis` representation: a
`Curve2D` (the `IfcCompositeCurve` of the horizontal curve segments), and a `Curve3D` (an `IfcGradientCurve` on it, and an
`IfcSegmentedReferenceCurve` on that for the cant when there is cant).

All positions are model coordinates (`E - E0`, `N - N0`), heights are `H - H0`, directions are radians from east,
counter-clockwise (ADR 0024 §2). Stations are absolute metres; `StartDistAlong` is measured from the alignment's start
and so is not shifted by a chainage break.

### The ifcopenshell mapping followed

The geometry follows ifcopenshell 0.8.5's public alignment API, `ifcopenshell/api/alignment/`. The module
`coypu_io_ifc/alignment_export.py` reproduces the mapping functions of that package, with its formulas, and not the
package's `create` and `create_layout_segment`: those create a stationing referent at every segment start and random
GlobalIds, and the contract allows one referent at the start and one per chainage break, with GlobalIds from the T-222
paths. The functions followed, each named in the code next to its formula:

| Layout | ifcopenshell function (`_map_alignment_*_segment.py`) |
|---|---|
| horizontal | `_map_line`, `_map_circular_arc`, `_map_clothoid`, `_get_curve_factor`, `_map_cubic`, `_map_bloss_curve` |
| vertical | `_map_constant_gradient`, `_map_parabolic_arc`, `_polynomial_length` |
| cant | `_get_axis`, `_map_constant_cant`, `_map_linear_transition`, `_map_bloss_curve` |

Two deliberate differences, both in the code and in Findings: the cubic parabola's coefficient uses the kernel's projected
length (below), and a clothoid or Bloss curve with equal end radii, which the formulas divide by, is written as an
`IfcCircle`.

### Horizontal segments

| Kernel element | `PredefinedType` | `StartRadiusOfCurvature`, `EndRadiusOfCurvature` | Parent curve (of the `IfcCurveSegment`) |
|---|---|---|---|
| line | `LINE` | 0, 0 | `IfcLine` at the origin; placed at the start with RefDirection (cos h, sin h) |
| circular arc | `CIRCULARARC` | R, R (signed: positive to the left) | `IfcCircle` at the origin, radius \|R\|; `SegmentLength` = L * sign(R) |
| clothoid | `CLOTHOID` | 1/k0, 1/k1 (0 when \|k\| < 1e-12) | `IfcClothoid`, ClothoidConstant = (L / sqrt\|f\|) * sign(f), with f = L/Re - L/Rs; `SegmentStart` is the offset of `_map_clothoid` |
| cubic parabola | `CUBIC` | entry: 0, R; exit: R, 0 (R signed) | `IfcPolynomialCurve` (0,1 ; 0,0,0,A3) with A3 = ±1/(6 R X), X the projected length of the arc L (`projected_length_from_arc`); entry `SegmentStart` 0, exit -L |
| Bloss curve | `BLOSSCURVE` | 1/k0, 1/k1 | `IfcThirdOrderPolynomialSpiral`: ConstantTerm A0 = L/a0, QuadraticTerm A2 = L·\|a2\|^(-1/3)·sign(a2), CubicTerm A3 = L·\|a3\|^(-1/4)·sign(a3), with a0 = L/Rs, a2 = 3f, a3 = -2f; `SegmentStart` 0 |

`StartPoint` is the segment's start (model coordinates), `StartDirection` its heading, `SegmentLength` its length. The last
segment of the layout is `LINE` of length 0 at the alignment's end.

The evaluator takes `SegmentLength` as the arc length of a curve segment, not as the parent's abscissa (checked with a
hand-built `IfcPolynomialCurve`: a segment of length 10 ends at arc length 10, not at x = 10).

### Vertical segments

| Kernel element | `PredefinedType` | Parameters | Geometry |
|---|---|---|---|
| straight grade | `CONSTANTGRADIENT` | `StartGradient` = `EndGradient` = g; `HorizontalLength` = the horizontal length; `StartHeight` at its start | `IfcLine` at the angle atan(g); `SegmentLength` = L / cos(atan g), the arc length |
| parabolic curve | `PARABOLICARC` | `StartGradient` g1, `EndGradient` g2; `HorizontalLength` = 2h; `StartHeight` at the start of the curve (BVC) | `IfcPolynomialCurve` (0,1 ; A,g1,c) with c = (g2 - g1) / (2L), placed at the angle atan(g1); `SegmentLength` = the arc length of the parabola over L (`_polynomial_length`), not L |
| circular curve | `PARABOLICARC` | as the parabolic curve | the same parabola: the kernel evaluates a circular vertical curve as a parabola with L = R·\|g2 - g1\| |

The kind of a vertical curve is recorded in the `COYPU_Design` property set of its segment, property `VerticalCurveKind`,
with the value `circular` or `parabolic` (the kernel's `VerticalCurve.kind`), so that the reader can restore the design.
A circular curve has no `RadiusOfCurvature` in the export: the attribute is kept for `CIRCULARARC` and the kernel's
radius is the parabola's `R`, which the reader takes from its own `VerticalCurveKind` and the grades. The last grade is
carried to the horizontal's end, which the kernel extrapolates, and a zero-length constant gradient closes the layout
there.

### Cant segments

A cant interval is written in metres, with `StartCantLeft`/`StartCantRight` and, for a ramp, `EndCantLeft`/`EndCantRight`.
The kernel stores the magnitude only; the side is the sign of the curvature of greatest magnitude inside the interval
(a ramp takes the side of the curve it runs into). A left curve (positive curvature) has its outer rail on the right.

| Kernel shape | `PredefinedType` | Rails | Parent curve |
|---|---|---|---|
| constant | `CONSTANTCANT` | low-rail pivot: outer rail = c, inner = 0; centreline pivot: outer +c/2, inner -c/2 | `IfcLine` at (distance, mean cant) with axis `_get_axis` (`_map_constant_cant`) |
| linear ramp | `LINEARTRANSITION` | the same rule at the start and at the end of the interval | `IfcClothoid`, ClothoidConstant = L^1.5 · \|f\|^(-1/2) · sign(f), f = end mean - start mean (`_map_linear_transition`) |
| Bloss ramp | `BLOSSCURVE` | the same rule at the start and at the end of the interval | `IfcThirdOrderPolynomialSpiral` with A0, A2, A3 as for the horizontal Bloss, from a0 = start mean, a2 = 3f, a3 = -2f (`_map_bloss_curve`) |

The axis of a cant segment is the direction of the rail heads: `(0, y, sqrt(1 - y²))` with `y = (right - left) /
RailHeadDistance`, since `RailHeadDistance` is measured along the slope (T-309). It leans to the left in a left-hand
curve and to the right in a right-hand one.

The mean of the two rails is the reference of a cant segment. A degenerate interval (a cant step at one station) is written
with its length as it is.

### Stationing

`IfcReferent` of type `STATION`, placed by `IfcLinearPlacement` on the alignment's gradient curve at its distance along.
There is a referent at the start (`Station` = the design's start station, `DistanceAlong` = 0) and one per chainage break,
in station order (`Station` = the station ahead of the break, `IncomingStation` = the station back, `DistanceAlong` = the
break's station minus the start station). A referent carries `Pset_Stationing` with `Station`, `HasIncreasingStation`
(true) and, for a break, `IncomingStation`.

The Kralupy design imported from LandXML has no chainage break (the import clears them), so its export has only the start
referent. A break exists after an edit that keeps chainage; the break referent is tested in
`tests/test_ifc_alignment_export.py::test_referents_hold_the_start_and_the_break_stations`.

### Decisions (T-223 Part A)

- Kernel circular vertical curves are written as `PARABOLICARC` (the parabola the kernel evaluates), with their kind in
  `COYPU_Design.VerticalCurveKind`. No `CIRCULARARC` vertical segment is written.
- The cubic parabola's coefficient uses the projected length X (the kernel's definition, `y = x³ / (6 R X)`), not the arc
  length L that ifcopenshell's `_map_cubic` uses.
- A derived track's `ReferenceTrack` is the GlobalId of its reference design.
- With no base point the origin is (0, 0, 0). A design that cannot be built (the kernel refuses it) is written without an
  alignment and its part is still written.
- A parallel track and a junction's generated leg are each an `IfcAlignment` with its own start referent; the generated leg
  has `ObjectType` `Generated junction leg`, the parallel `Derived track`.

### Findings (ifcopenshell evaluation, for the architect)

Every exported element's parameters equal the kernel's to 1e-9. The geometry is checked by the vertex tests of
`tests/test_ifc_alignment_export.py`, each vertex against the kernel curve (a tessellated curve stops short of its segment's
end by up to a sample step, so an end point is not compared):

1. The 2D composite (horizontal) and the 3D gradient curve (vertical, including the constant grade after a parabola) lie
   within 1e-6 m of the kernel everywhere. A parabolic vertical curve needs the arc length as `SegmentLength`: with the
   horizontal length the gradient is up to 1.1e-3 m off (the mutant `test_a_vertical_parabola_is_as_long_as_its_arc...`).
2. ifcopenshell's `_map_cubic` uses the arc length L in the cubic's coefficient where the kernel's cubic parabola uses the
   projected length X. On a 60 m cubic (R 300 m) this gives a residual of 3.9 mm; with X it is below 1e-6 m. The residual
   is ifcopenshell's convention, not the kernel's (the kernel's `y = x³ / (6 R X)` is the railway form), so the export
   follows the kernel.
3. The cant `IfcSegmentedReferenceCurve` is evaluated by ifcopenshell, and its points are the kernel's track-plane centre
   (`coypu_kernel.lrs.frames(...).origin`) for both pivots. Under the low-rail pivot the centre rises above the profile by
   (b/2) sin(roll) cos(pitch), which is the mean rail cant times cos(pitch); the export's reference rises by the mean rail
   cant, so the residual is vertical and at most |cant/2| (1 - cos(pitch)) (about 1e-6 m on the test fixture, where the
   grade is 0.8 %). The test `test_the_cant_curve_is_the_kernels_track_plane_centre` bounds it by this formula plus 1e-6 m
   for both pivots and checks the sign of the rise. The reference is side-blind (it depends on the mean rail only), so
   the cant sides are checked on the rails by `test_the_low_rail_cant_is_on_the_outer_rail_of_the_kernels_curve_side`.

## Alignment import (T-223 Part B)

`coypu_io_ifc/alignment_import.py` reads the `IfcAlignment`s of an IFC 4.3 file into kernel alignments
(`read_alignments(path, token)`, contract 5), and `import.ifc_alignments {path, crs?, reimport, job_id?}` makes them
alignments of the project in one history entry. The alignment is built from the business logic (the layouts and their
segments), never from the geometry, which the reader does not open.

### Coordinates

A map conversion of the model context maps model units to map metres: `E = Eastings + s (a x - b y)`,
`N = Northings + s (b x + a y)`, `H = OrthogonalHeight + s_z z`, with (a, b) the normalised `XAxisAbscissa` and
`XAxisOrdinate`, `s` its `Scale` times the map unit over the project unit, and `s_z` its `ScaleZ` (IFC 4.3), else `s`.
Every start point goes through it, every direction is turned by `atan2(b, a)`, every length and radius is scaled by
`s`, a height by `s_z`, a gradient by `s_z / s` and a rail's cant by `s_z`. A `ScaleY` other than `Scale` is refused
(`ifc.map_scale`): an alignment's lengths and directions cannot be read through it. IFC4X3_ADD2's `IfcMapConversion`
has no `ScaleY`, so this guards a later schema only.

A file without a map conversion is read as project coordinates (an identity mapping), and each alignment carries the
warning `ifc.no_map_conversion`.

### Types

| Layout | Read | Kernel |
|---|---|---|
| horizontal | `LINE`, `CIRCULARARC`, `CLOTHOID`, `CUBIC`, `BLOSSCURVE` | the element of the same type, built by `alignment_export.horizontal_element` from the segment's start, direction, signed radii and length; a segment of length 0 (the closing one) is skipped |
| vertical | `CONSTANTGRADIENT`, `PARABOLICARC`, `CIRCULARARC` | PVIs: the start, the middle of each curve, a joint between two straight grades, and the end; a curve's kind is `circular` for `CIRCULARARC` or when `COYPU_Design.VerticalCurveKind` says so, else `parabolic`; its radius is `RadiusOfCurvature` for `CIRCULARARC`, else L / \|g2 - g1\| |
| cant | `CONSTANTCANT`, `LINEARTRANSITION`, `BLOSSCURVE` | a `CantProfile` with the station and magnitude \|right - left\| (mm) at every segment boundary; the pivot from the rails (one rail at 0: low rail; two rails opposite: centreline; otherwise `ifc.cant_pivot`); the base from `RailHeadDistance`; ramp shapes only when a Bloss ramp is present |

Any other type (a sine or cosine curve, a helmert curve, a viennese bend, ...), or a segment the kernel refuses to build,
refuses the whole file with `ifc.unsupported_segment {alignment, layout, index, type}`: nothing is approximated. An
alignment with no vertical layout keeps the map conversion's height (`ifc.no_vertical_layout`); one with no horizontal
segment of any length is refused (`ifc.no_horizontal_layout`). An alignment that an `IfcRoad` or `IfcRoadPart`
references is a service road; any other is heavy rail.

### Stationing

The `STATION` referents nested in the alignment, with `Pset_Stationing`, are sorted by their distance along. The first
gives the start station, its `Station` less its distance along. A later referent with an `IncomingStation` is a chainage
break (`back` = `IncomingStation`, `ahead` = `Station`, at the start station plus its distance along). A referent
without one is a station marker and changes nothing, so the referents ifcopenshell's API writes at every segment start
are harmless. With no referent the start station is 0 and the alignment carries `ifc.no_stationing`. The breaks are
returned with the alignment and in the import's result; `design.derive` works unchanged and does not take them.

### The import command

The file is read on a worker thread (`handlers._offload`) under the request's job token: ifcopenshell releases the GIL
while it opens a file, so the event loop keeps answering (measured for T-223 B: a 15 MB file opened in about 2 s while
the loop's longest gap was about 18 ms, the Windows timer step). The command then runs on the event loop:

- **CRS.** `crs`, when given, is the CRS of the file's coordinates and overrides the file's declaration. Otherwise the
  file's EPSG code, else its CRS name, is compared with the project's `EPSG:<code>`; a difference refuses the import with
  `ifc.crs_mismatch {file, project}` and changes nothing. A project without a CRS takes the file's; with neither, the
  import fails with `E_CRS_REQUIRED` (`ifc.import_no_crs`). A project without a base point takes one from the first
  alignment's start, as `import.landxml` does.
- **Ids.** An alignment's id is the UUID its GlobalId expands to (`entity_id_of`). When another entity of the project
  holds that id, the id is `uuid5(project id, "ifc-alignment/<GlobalId>")` and the alignment carries `ifc.id_in_use`.
  The GlobalId is kept in the alignment's record (`ifc_global_id`, saved with the project).
- **Re-import.** An alignment whose stored `ifc_global_id` equals a GlobalId of the file was imported before. Without
  `reimport` the import is refused (`ifc.already_imported`); with it, the alignment is replaced in place, in the same
  command, and `changes` lists for it the segments that differ by layout and index (added, removed or changed, with the
  type and parameters before and after, written as the export would write them), the largest 3D position difference
  sampled every 1 m over the stations both have, and the designs derived from it. A GlobalId not imported before is
  added; an alignment the file no longer holds is left as it is. Designs are never changed.
- **History.** One entry, "Import IFC alignments", keyed by the alignments and the project row (the CRS and the base
  point). Undo restores the alignments as they were before the import.

## Track elements (T-224 A)

Each track design's elements are written under its `IfcRailwayPart`, one set per piece of the track. A piece is a
chunk of a gap-free stretch of one section region: a stretch is cut where a junction's extent or a structure's
cleared range begins, and a chunk is at most 250 m. The piece key is `<region>.<span>.<chunk>` (index of the region
along the track, of the stretch in it, of the chunk in the stretch). A remainder under 25 m is not a piece of its own:
the last two chunks of the stretch are cut into equal halves, so no piece is longer than 250 m or shorter than 25 m
(a stretch shorter than 25 m is one piece).

| Element | Class and type | GlobalId path |
|---|---|---|
| Rail, left and right | `IfcRail`, `RAIL` | `rail/<design>/<piece key>/<left\|right>` |
| Sleepers (instances, when `sleepers=instances`) | `IfcTrackElement`, `SLEEPER`, mapped boxes | `sleepers/<design>/<piece key>` |
| Ballast and other courses | `IfcCourse`, `BALLASTBED` / `PAVEMENT` / `PROTECTION`, else `USERDEFINED` with the area code | `course/<design>/<area code>/<piece key>` |
| Cut and fill bodies | `IfcEarthworksCut` (`CUT`), `IfcEarthworksFill` (`EMBANKMENT`) | `earthworks/<design>/<cut\|fill>/<piece key>` |
| Topsoil removal | `IfcEarthworksCut` (`TOPSOILREMOVAL`) | `earthworks/<design>/topsoil/<piece key>` |
| Existing ground (one per export, only when a cut or topsoil body exists) | `IfcGeographicElement`, `TERRAIN`, bodiless | `ground/existing` |

A rail, course and earthworks body is a triangulated face set in the piece's local frame: the placement is the
piece's start on the alignment (model metres, the project base point subtracted), and the vertices are the backend's
world mesh less that start. The sleepers are mapped items of one representation map per distinct size (to 1 mm),
each placed at its sleeper's frame. The sleeper stations are the track's own grid, `station_start + k * 0.6 m`
(a product, not an accumulated sum), with a station inside a closed junction extent left out
(`shared/golden/sleepers.json`); a chunk `[lo, hi)` takes `lo <= s < hi`, and the chunk that reaches the track's end
also takes `s = hi`.

Junctions are one `IfcRailwayPart` of predefined type `TURNOUTTRACK` (`part/junction/<id>`), holding one
`IfcElementAssembly` (GlobalId from the junction's id) of the junction's class. The assembly aggregates one `IfcRail`
per rail line, typed by its role (`stock` to `STOCKRAIL`, `switch_blade` to `BLADE`, `check` to `CHECKRAIL`,
`closure` and `through` to `RAIL`, `crossing_nose` and `wing` to `USERDEFINED` with the role as object type), and one
`IfcTrackElement` `SLEEPER` of the bearers (paths `junction/<id>/rail/<index>` and `junction/<id>/bearers`).

Every element product carries the property set `COYPU_Identity` with the property `EntityId`: the id of the entity
it was made from (ADR 0024 section 8). A track's rails, courses and earthworks carry their design's id; a junction's
part, assembly, rails and bearers carry the junction's id. T-225 reads this to assign each element to its stage task.

The products are contained in their design's part by `IfcRelContainedInSpatialStructure`.

### Decisions (T-224 A)

- The piece rule splits the last two chunks of a stretch in halves when the remainder is under 25 m. The literal
  contract (the remainder joins the chunk before it) would give pieces up to 275 m, against the acceptance criterion of
  at most 250 m.
- A stretch shorter than 25 m between two junction extents, or between a junction and a region's end, is a piece on
  its own. The acceptance criterion's exception covers a track shorter than 25 m only; the Kralupy design has no such
  stretch.
- The sleeper pitch and size are the client's constants (`coypu_design.track`), and the client reads the same golden.
- The client's sleeper placement follows the track's own grid, not the start of each chunk. The total on Kralupy is
  30 309 sleepers, one per station; the earlier per-chunk grid gave 30 333 by counting the stations on the chunk
  boundaries twice.
- The existing ground is the host of the cuts: every `IfcEarthworksCut` (`CUT` and `TOPSOILREMOVAL`) is removed from
  it by its own `IfcRelVoidsElement` (`rel/voids/<cut GlobalId>`), since IFC 4.3 requires a host for a cut. It is
  the ground the cuts are removed from. Its GlobalId is its path's, and it is not an entity of the view, so the
  `COYPU_Identity` rule exempts it by that GlobalId. T-225's optional terrain tiles, when exported, are its drawn
  surface; this change does not write them.
- The topsoil strip lies between the ground line and that line lowered by a depth, over the strip's width. The
  depth is the engine's topsoil area divided by the width (`topsoil_area / width`), so the strip's area is the
  engine's topsoil area for every section. It is lofted and closed like the cut.
- The solids take a section's cut and fill lobes from the engine's earthwork datum (`earthwork_datum`, built with
  the engine's own envelope), not from the finished surface. A lobe's area before resampling therefore equals the
  engine's `cut_area` or `fill_area` (the test on Kralupy allows `max(1e-6 m2, 1e-8 * area)`: one section of
  station 16681 differs by 2.0e-6 m2, because the engine keeps one of two datum breaks 1.4e-10 m apart).
  A structure's clear range has no lobes; a wall is a vertical face at its daylight.
- A lobe keeps its own points. They are reduced by area, within 1e-8 of the lobe's area (`LOBE_AREA_RELATIVE`), in
  vectorised passes (T-247). Each pass drops the vertices whose triangle with their two neighbours is a local
  minimum (by area, then by the parity of their place, then by their place), cheapest first, for as long as the
  area the lobe has lost stays within its budget. Two neighbours never go in one pass, so each dropped triangle is
  exactly the area the lobe loses; a vertex whose triangle is over the budget (a corner) never goes, and the
  lobe's area holds. The topsoil line is reduced the same way, its ends fixed. A line's result does not depend on
  the lines reduced with it. Rings are never resampled to a common count.
- A strip between two rings zips their chains by position: each ring is split at its leftmost and rightmost points
  (least and greatest offset, ties by height) into a lower and an upper chain, each parameterised in [0, 1] by
  normalised offset (within a vertical face, by normalised arc length). The strip walks both chains by parameter,
  always advancing the side whose next parameter is smaller, so every vertex of both rings is a corner of the strip
  and the body has no T-junctions. The topsoil line is zipped the same way over its ground points (open, fixed
  ends), so the strip's area is its depth times its width exactly.
- Sections are lofted as built, every section.
- The split lobes that have no partner on the next section are capped at their own section (unchanged).

## Objects, structures and quantity sets (T-224 B)

The code is `elements_objects.py`, `elements_structures.py` and `quantity_sets.py`; the server's side is
`coypu_server/ifc_elements.py`, which poses the objects, lays out the structures and gives the quantities.

### Objects and assemblies

A placed object is one product with the GlobalId of its `guid` (ADR 0024 §4), so an array slot that keeps its GUID
keeps its GlobalId. Its class is the first of its override, its item's declared class and the table. A wire span
whose item names `IfcCableSegment` and no type is a contact wire (`CONTACTWIRESEGMENT`);
the messenger wire's item names `IfcCableCarrierSegment` and `CATENARYWIRE`. An item that names no
class is unmapped. An object that places an assembly is an `IfcElementAssembly` with the type of its assembly
(`ASSEMBLY_TYPES`: `catenary_mast_assembly` is `MAST`; any other is `USERDEFINED` with the assembly's name, since
the assembly language has no `ifc` member). It aggregates one product per flattened part, of the part's item's
class (`IfcBuildingElementProxy` when the item names none), with the path `part/<object id>/<part key>`; the key
is the part's path of names (`mast`, `a.mast`), or its index when it has none or repeats one.

| Object | Container |
|---|---|
| a section of a platform rule (`example_platform`) | the platform's part, `IfcRailwayPart` `USERDEFINED` with object type `PLATFORM` |
| a track-anchored item of class `IfcRail`, `IfcTrackElement` or `IfcCourse` | its track's `TRACK` part |
| any other track-anchored object | its track's lineside part, `IfcRailwayPart` `LINESIDE` (`IfcRoadPart` `ROADSIDE` on a road design) |
| a world-anchored object, or one whose track is not in the file | the site |

A track-anchored object (`LrsAnchor`) has an `IfcLinearPlacement` on its track's 3D curve (the alignment's
`Curve3D` item: the `IfcSegmentedReferenceCurve` when the track has cant, else the `IfcGradientCurve`). Its
`IfcAxis2PlacementLinear` has an `IfcPointByDistanceExpression` at `DistanceAlong` = station − the alignment's
start, with `OffsetLateral`, `OffsetVertical` and `OffsetLongitudinal` the object's origin in the kernel's track
frame there (left, up, tangent; `coypu_kernel.lrs.frames`, the track's pivot). Its `Axis` and `RefDirection` are
the object's z and x axes in the frame of the placement's `PlacementRelTo`, the model's world frame here, as it
has none. So they carry the object's yaw and its roll (ADR 0022) as world directions: a `track_plane` object has
the frame's roll and a `level` one has none. The `CartesianPosition` is the object's world pose in model
coordinates. A world-anchored object has an `IfcLocalPlacement` relative to the site's, which is at the model
origin. An assembly's part is placed relative to its assembly by its transform in the assembly's frame. An object
with no pose (its definition or its track is missing) is counted as deferred.

The standard's page for `IfcAxis2PlacementLinear`
(https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/lexical/IfcAxis2PlacementLinear.htm) is ambiguous
here: its definition calls the axes relative to the curve, while its default `Axis` is defined in world terms (a
vertical plane, a positive z). The export follows ifcopenshell 0.8's evaluation, which reads given directions in
the parent frame and takes the curve's tangent frame only for omitted ones; the acceptance cross-check
(`test_ifc_acceptance.py`) and `test_ifc_linear_placement.py` prove it (T-251). A reader's caveat: ifcopenshell
0.8.5 takes an omitted `Axis` as world z when a `RefDirection` is given. The export always writes both.

Every part of the same item with the same parameters shares one `IfcRepresentationMap`, keyed by the placement
cache's mesh key, and is drawn by an `IfcMappedItem`. The item meshes are float64 in the item's frame (an
imported model's mesh is its float32 blob), wound counter-clockwise from outside. A platform section is drawn as
the app draws it, swept along its track (`rule_meshes.object_mesh`), in its object's frame.

`COYPU_Design` gives a generated object's generator (its id) and its slot. A generator writes no product of its own
and is not counted; the objects it made are written.

### Structures

| Structure | Products |
|---|---|
| bridge | `IfcBridge` (`global_id(structure id)`) aggregated by the site; one `IfcBridgePart` per part that holds an element, `DECK` (usage `LONGITUDINAL`), `PIER`, `ABUTMENT`, `FOUNDATION`, which contain one `IfcSlab` (the deck), one `IfcColumn` `PIERSTEM` per pier, one `IfcWall` per abutment and one `IfcFooting` per foundation |
| tunnel | an `IfcRailwayPart` (an `IfcRoadPart` on a road design), `USERDEFINED` with object type `TUNNEL`, aggregated by its track's facility, containing one `IfcBuiltElement` per lining piece with object type `TUNNEL_LINING` |
| culvert | `IfcPipeSegment` `CULVERT`, in its track's part |
| retaining wall | `IfcWall` `RETAININGWALL`, in its track's part |

A pier runs from the deck's soffit down to the ground under it, and its foundation from that ground down to the
pier's foot (`coypu_design.structures.mesh.bridge_parts`); together they are the box `structure_mesh` draws. A pier
with no ground under it has neither. A tunnel's lining is cut into the pieces of the track rule (`chunk_span`: at
most 250 m, none under 25 m) over its crown's range. Each element is placed at the mean of its vertices and its body
is a face set relative to it, in float64. `COYPU_Design.ReferenceTrack` of a bridge, a tunnel, a culvert and a wall
is the GlobalId of its track's design. A structure that is not laid out (its family or its track is missing, it has
left its track, or it is an imported model) is counted as deferred.

### Quantity sets

The export reads T-211's records of the exported variant (`IfcExportView.quantities()`): the project's held result
for the current history position, else the engine's run in the export job on facts taken at the job's start. The
engine measures the active variant only, so the export of another variant writes no quantity sets and warns
`ifc.no_quantities`.

| Record | Product |
|---|---|
| of an entity with one product (an object, a junction, a bridge, a tunnel, a culvert, a wall) | that product (a junction's assembly, a tunnel's part) |
| a ranged `earthworks.cut`, `earthworks.fill`, `earthworks.topsoil` or `layer.<code>.volume` of a track | split at the track's corridor pieces with `split`; each part on the piece's body of its class (`earthworks/<design>/<kind>/<key>`, `course/<design>/<code>/<key>`), or on the track's part when the piece has no such body (a junction's or a structure's span) |
| any other record of a track | the track's `TRACK` part |

A record goes into the base quantity set its code names in `QTO_MAP` when that set applies to its product's class
and type in ifcopenshell's 4.3 templates, and no other code of the product holds that quantity; otherwise it goes to
`COYPU_Quantities` under its code. The records of one code on one product are summed. A length, area, volume, mass
and count are an `IfcQuantityLength`, `Area`, `Volume`, `Weight` and `Count` (a count that is not whole an
`IfcQuantityNumber`), in SI.

| Code | Set | Quantity |
|---|---|---|
| `earthworks.cut`, `earthworks.topsoil` | `Qto_EarthworksCutBaseQuantities` | `UndisturbedVolume` |
| `earthworks.fill`, `earthworks.fill.<code>` | `Qto_EarthworksFillBaseQuantities` | `CompactedVolume` |
| `layer.*.volume` | `Qto_CourseBaseQuantities` | `Volume` |
| `track.length`, `structure.tunnel.length` | `Qto_FacilityPartBaseQuantities` | `Length` |
| `structure.culvert.length` | `Qto_PipeSegmentBaseQuantities` | `Length` |
| `structure.wall.length` | `Qto_WallBaseQuantities` | `Length` |
| `structure.wall.face_area` | `Qto_WallBaseQuantities` | `GrossSideArea` |

**Gross and net (T-322).** A quantity's value follows the project's measuring rules (`quantities.md`). A ballast bed's two
volumes are both written, whatever the rule: its course has `Volume`, the rule's value, and `GrossVolume`, the bed with the space of its
sleepers, in `Qto_CourseBaseQuantities`, and the bed without them as `layer.<code>.volume.net` in `COYPU_Quantities`, since
the course's set has no net volume. Where no course holds a bed (the ground a structure clears), the track has its volume by the rule
and the `.net` one. The fill's set has one volume, `CompactedVolume`, the rule's. The zones of a fill sum into it on
the embankment, and each stands in `COYPU_Quantities` under its code.
An element quantity holds no text, so the property set `COYPU_Measuring` of the same product says the rule in words: `CompactedVolume` for the fill
and `BallastVolume` for the bed.

### BCF components

A BCF topic names a component by the GlobalId the export writes for it (`review_bcf.component_global_id`): an
object's is its `guid`'s, any other entity's its id's. On import a GlobalId resolves to the entity whose id or
whose object `guid` it is, then to the entity that owns the path it was made from (`ifc_elements.export_paths`):
a track's part, lineside part, rails, sleepers, courses and earthworks to its design; a junction's part, rails and
bearers to the junction; an assembly's parts to its object; a platform's part to its generator; a bridge's parts
and elements and a tunnel's lining to the structure. The piece keys and indices are bounded supersets of what an
export writes, so the table does not need the junctions solved. Any other GlobalId stays unresolved.

### Decisions (T-224 B)

- The tunnel and platform part rows are `USERDEFINED` with `TUNNEL` and `PLATFORM` as object types: neither is in
  `IfcRailwayPartTypeEnum`, so the literal rows would fail the table's test. `IfcBuiltElement` passes layer 1, so
  the lining is not a proxy.
- The rows the contract names by product (a bridge's slab, column, wall and footing; the lineside and platform
  parts; an assembly instance; a tunnel, culvert and wall structure) are added to `MAPPING` with the kind of the
  entity that writes them, so the table stays the one source of the classes.
- `catenary_mast_assembly` is typed `MAST` in `ASSEMBLY_TYPES`: the assembly language has no `ifc` member.
- A count is an integer in IFC 4.3 (`IfcCountMeasure`); a count record that is not whole would lose its value, so
  it is an `IfcQuantityNumber`.

## Acceptance fixture (T-227)

`backend/tests/ifc_fixture.py` builds the project the IFC acceptance runs on, with seed 227. It holds the Kralupy
design and a parallel track with section regions, two turnouts with their legs, a catenary rule on each track with its
contact wires, a platform, a level crossing, a bridge with three piers, a tunnel, a culvert, a retaining wall, a
catenary array of 47 masts, 300 placed objects (a third of them anchored in the world), four stages (one holding only
`to_be_removed`), every status, common property sets on 20 objects, three class overrides, quantities and the
synthetic terrain. Its export has these products besides the alignment segments, which layer 3 checks one by one.
`EXPECTED` in `test_ifc_acceptance.py` is the same table, with each count derived from the definition.

| Class | Predefined type | Count | From |
|---|---|---|---|
| `IfcSite`, `IfcRailway`, `IfcRoad` | | 1 each | the project |
| `IfcRoadPart` | `CARRIAGEWAY`, `ROADSIDE` | 1 each | the service road |
| `IfcRailwayPart` | `TRACK` | 4 | the design, the parallel track, the two turnout legs |
| `IfcRailwayPart` | `LINESIDE` | 2 | the two tracks that hold placed objects |
| `IfcRailwayPart` | `TURNOUTTRACK` | 2 | the junctions |
| `IfcRailwayPart` | `USERDEFINED` | 2 | the tunnel and the platform |
| `IfcAlignment`, `IfcAlignmentHorizontal`, `IfcAlignmentVertical` | | 5 each | the four tracks and the road |
| `IfcReferent` | `STATION` | 5 | one per alignment |
| `IfcBridge` | | 1 | the bridge |
| `IfcBridgePart` | `DECK`, `PIER`, `ABUTMENT`, `FOUNDATION` | 1 each | the bridge |
| `IfcColumn` | `PIERSTEM` | 3 | four spans of at most 30 m over 120 m |
| `IfcFooting` | | 3 | a foundation per pier |
| `IfcWall` | | 2 | the abutments |
| `IfcBuiltElement` | | 3 | the tunnel's two portals and its lining |
| `IfcPipeSegment` | `CULVERT` | 1 | the culvert |
| `IfcWall` | `RETAININGWALL` | 1 | the wall |
| `IfcSlab` | | 102 | the bridge deck, the crossing deck, the platform section, 99 edge blocks |
| `IfcKerb` | `USERDEFINED` | 1 | the edge block overridden |
| `IfcElementAssembly` | `MAST` | 36 | 17 spans of at most 60 m on each rule's 1 000 m |
| `IfcFooting` | `PAD_FOOTING` | 36 | one per mast assembly |
| `IfcMember` | `MEMBER` | 36 | the cantilevers |
| `IfcDiscreteAccessory` | `INSULATOR` | 72 | two per mast assembly |
| `IfcCableSegment` | `CONTACTWIRESEGMENT` | 34 | one per span |
| `IfcCableCarrierSegment` | `CATENARYWIRE` | 34 | the messenger wire with its droppers, one per span |
| `IfcColumn` | `COLUMN` | 182 | 36 rule masts, 47 array masts, 99 placed masts |
| `IfcColumn` | `STANDCOLUMN` | 1 | the mast overridden |
| `IfcElementAssembly` | `TURNOUTPANEL` | 2 | the junctions |
| `IfcTrackElement` | `SLEEPER` | 2 | the junctions' bearers |
| `IfcBuildingElementProxy` | | 2 | the crossing's barrier arms |
| `IfcBuildingElementProxy` | `ELEMENT` | 1 | the bollard overridden |
| `IfcFurnishingElement` | | 99 | the other world-anchored bollards |
| `IfcRail` | `RAIL`, `STOCKRAIL`, `BLADE`, `CHECKRAIL`, `USERDEFINED` | by the pieces | the tracks' rails, the junctions' rails by role |
| `IfcCourse` | `BALLASTBED` | by the pieces | the ballast of the tracks' corridors |
| `IfcEarthworksCut` | `CUT`, `TOPSOILREMOVAL` | by the pieces | the corridors' cut and topsoil |
| `IfcEarthworksFill` | `EMBANKMENT` | by the pieces | the corridors' fill |
| `IfcGeographicElement` | `TERRAIN` | 1, more with the terrain | the existing ground the earthworks void, and a tile each |

The rows "by the pieces" depend on the corridor the definition builds; the test counts them in the snapshot the export
read (on this machine 204 track rails, 96 ballast beds, 96 cuts, 96 topsoil removals, 4 fills and 58 terrain tiles).
The export's own validation (`ifc.validate` of the file `ifc.export` wrote, size and modification time unchanged)
compares the file's alignments with the ones written, as layer 3 (F197); any other file is validated without them.
`coypu-builder-backend ifc validate <file> [--json]` runs the three layers from the command line and exits 0 when the
file has no finding, 3 when it has one, and 2 on a usage or file error.
