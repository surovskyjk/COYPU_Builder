# ADR 0022 — Catalogue items, assemblies, placement, anchoring and generators

Status: accepted (2026-12-11)

Amends ADR 0006 (placement), and builds on 0016 (definition files), 0013 (commands, generated entities,
regeneration), 0014 (embedded definitions), 0015 (the span-and-Δ rule) and 0020 (generated legs). Covers D19's
use of models, D21 (object assemblies), D27's placement needs, D28, D29, D46, and suggestion I3.

## Context

P3.M1's exit: "A mast assembly built in the editor is arrayed along a curve and follows the track when it
changes; a world-anchored fence does not move." ADR 0006 placed everything by an LRS anchor. D29 asks instead
that each catalogue type declares its anchoring: track-bound types follow their track, and landscape types keep
their world position. D28 names four placement modes:
- single with ghost snapping;
- arrays along a track by rule;
- scatter in an area;
- rule-driven layout.

I3 asks that generated objects keep their GUIDs when their inputs change.

## Decision

1. **`Placement = LrsAnchor | WorldAnchor`.** This amends ADR 0006.
   - `LrsAnchor(alignment, s, y, z, heading_offset)` is unchanged. Its world pose comes from `lrs.frames`,
     including the track plane and cant when the item asks for it (`follows: track_plane`), or level otherwise
     (`follows: level`).
   - `WorldAnchor(e, n, h, yaw)` is float64 in the project CRS, and never moves when a track changes.
   - An item declares `anchoring: lrs | world` and a default height reference: `top_of_rail`, `formation`,
     `ground`, or `absolute`.
2. **A catalogue item is a definition file, `item/1`** (ADR 0016), embedded by hash. It holds:
   - its geometry, which is either parametric primitives (box, cylinder, extrusion of a polyline profile, a
     sweep along a local path, all with expressions of the item's parameters) or a model reference (the
     SHA-256 of an imported model blob, plus a transform);
   - its attach points, named frames;
   - its anchoring and height reference;
   - its licence and attribution (D46);
   - its IFC declaration (class and predefined type), for P4.M2;
   - its quantity rules, for P4.M0.

   Models are imported once into an internal mesh blob, stored by hash. That blob is glTF-equivalent: float32
   positions, normals, indices and materials.
3. **An assembly is an `assembly/1` file.** It is a tree of items and assemblies joined at attach points, with
   parameters passed down. An assembly is itself placeable, and it flattens to item instances at place time. A
   cycle is refused.
4. **A placement is an `object` entity.** It holds:
   - the item or assembly hash;
   - its parameters;
   - its placement;
   - its GUID;
   - an optional `generator` and `slot`.
5. **Generators are entities.** Their outputs are regenerated objects:
   - `array`: along a track over a station range, with a spacing rule, a constant or a table by radius, plus
     offset, side and start;
   - `scatter`: in a polygon, with a density, a seed and a minimum distance;
   - `rule`: a named layout rule from a rule pack or item, such as catenary spans (P3.M2).

   Each output has a **slot key**: the generator id with an index for arrays and scatter, or with the rule's
   own key for rules. Regeneration matches outputs by slot, the way ADR 0009 matches re-imported features. A
   matched slot keeps its entity id, GUID and per-object overrides. Slots that disappear are deleted, and new
   slots get new GUIDs. A generator that runs again with the same inputs gives identical outputs.
6. **Following a track.** An edit of an alignment remaps every LRS-anchored object and generator range on it
   through the edit's span and `Δ` (ADR 0015), in the same command. World-anchored objects never change.
   - If an object's station leaves its alignment, it is flagged, as junctions are (ADR 0020 §5). It is not
     deleted.
   - Generators run again on their remapped ranges in the same command.
7. **Meshing uses instances.** The server meshes each distinct `(hash, parameters)` once. The client draws
   instances with per-object transforms: float32, relative to the base point, in Godot axes. A large array is
   one `MultiMesh` on the client.

## Alternatives considered

| Option | For | Against | Verdict |
|---|---|---|---|
| Everything LRS-anchored (ADR 0006 as written) | One placement type | A fence or a building moves with the track; D29 asks otherwise | Amended |
| Generators baked into plain objects | Simple storage | Outputs lose their rule; no regeneration on edit; GUIDs churn | Generators are entities with slots |
| Models kept in their source formats | No conversion | Every consumer needs every reader; STEP and IFC need heavy libraries at render time | Converted once into an internal mesh blob |
| Assemblies as nested scene files in the client | Godot-native | The client would own geometry; no IFC or quantities | Definition files, flattened by the backend |

## Consequences

- `coypu_model.anchor` gains `WorldAnchor`. `coypu_design.placement` holds items, assemblies, generators and
  regeneration (pure). The model readers live in an `io-model` package, which is a new I/O package in ADR
  0012's table.
- STEP needs an OpenCASCADE-based reader (open question O3). The MVP imports glTF and OBJ first, and IFC
  elements through the existing optional `ifcopenshell`. STEP follows once a reader is chosen.
- Clearance, gauge and clash checks (ADR 0021) can now read object bounds.
