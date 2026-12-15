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
| `COYPU_Design` | Status, Stage, Variant, Provenance, Generator, Slot, ReferenceTrack (text), Revision (number: the cursor revision) |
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

## Export

`ifc.export` is a job. It reads a snapshot of the variant at its start, writes the file beside its target and renames
it on success, and writes nothing to the document. Two exports of an unchanged project with the same `time` option are
byte-identical, and an edit followed by its undo gives the same bytes. Its path is absolute, outside the repository and
ends in `.ifc`; an existing file is replaced only with `overwrite`. A cancelled export leaves no file.

## Validation

`ifc.validate` is a read. Layer 1 is ifcopenshell's schema validation, each statement one `ifc.schema` finding. The
schema's uniqueness rule for GlobalIds (`IfcRoot.UR1`) is left out of layer 1, because layer 2 reports the same defect
as `ifc.duplicate_global_id`. Layer 2 holds the structural rules of `STRUCTURAL_RULES`:

- `ifc.not_contained`: a product is neither contained in a spatial structure nor aggregated;
- `ifc.contained_twice`: a product is both contained and aggregated, or more than once;
- `ifc.duplicate_global_id`: two objects share a GlobalId;
- `ifc.property_type`: a value of an export set has the wrong type;
- `ifc.reserved_prefix`: a custom property set uses the `Pset_` or `Qto_` prefix.

Layer 3, the alignment round trip, is T-223. Validation is offline: it reads the schema ifcopenshell ships and no file
from the network.
