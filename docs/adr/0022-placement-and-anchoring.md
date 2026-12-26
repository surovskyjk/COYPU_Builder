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
     (`follows: level`). An item that says `on_track: true` is meant to stand on its track, and the checks do
     not hold it against that track (T-292).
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
   - **A part may turn about its attach point (amended 2026-12-13, T-194).** `attach.rotation` is optional, in
     degrees within [-360, 360], and turns the part about the z axis of the parent's point. No rotation is
     applied when it is 0 or absent, so files written before it flatten to the same bits.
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
   slots get new GUIDs. A generator that runs again with the same inputs gives identical outputs. A change
   beside its track that runs no rule by itself (another track, a platform, a structure) marks it out of date,
   by a digest of what it read, and one command runs all such rules again (T-317).
6. **Following a track.** An edit of an alignment remaps every LRS-anchored object and generator range on it
   through the edit's span and `Δ` (ADR 0015), in the same command. World-anchored objects never change.
   - If an object's station leaves its alignment, it is flagged, as junctions are (ADR 0020 §5). It is not
     deleted.
   - Generators run again on their remapped ranges in the same command.
   - **The order, and junction legs (amended 2026-12-13, T-191, T-195, T-197).** Placed objects and
     generators follow before the signals generators and the structures, in the order of ADR 0013 §7. The
     junction commands run the same follow. A regenerated leg, or a continuation carried with it, changes as
     one span over its whole length. So an object or a structure on a leg that a new family shortens moves in
     proportion and stays on the leg. A leg dropped with its junction flags what was on it.
7. **Meshing uses instances.** The server meshes each distinct `(hash, parameters)` once. The client draws
   instances with per-object transforms: float32, relative to the base point, in Godot axes. A large array is
   one `MultiMesh` on the client.

8. **Catalogue packs (amended 2026-12-22, T-261).** A pack is a folder or a ZIP holding any of `sections/`,
   `items/`, `assemblies/`, `layouts/` and `rules/`. `catalogue.import_pack` reads and schema-checks every
   file before it changes anything, refuses the whole pack at its first invalid file (naming the file and
   the reason), and copies the pack into the project's catalogue as one undoable command, so a project
   with an imported pack opens anywhere without the pack. A pack definition with the name and kind of a
   project definition but another text is a conflict, resolved per id: keep the project's, replace it (the
   project's objects and generators are re-pointed, their GUIDs kept), or rename the pack's (its dependants
   in the pack follow the new name). Its rule packs may become active. `catalogue.inspect_pack` gives the
   summary first: the counts by kind and the conflicts.
9. **Layout rules read their objects' own values (T-261).** A rule passes a placed definition only the
   parameters it declares, so one rule serves items and assemblies of different shapes: a platform its
   height and edge offset (its own parameters, defaulting to the active pack, so platforms of different
   heights stand in one project), a two-track portal the tracks' offset, the contact and system heights and
   the stagger, a post its station. A support may move off the objects on its track and reports each move,
   offsets may change per station range, signals read their type's approach limit, and posts carry their
   board text as the object's `text`, which the client shows.
10. **Richer item geometry (amended 2026-12-22, T-273).** `coypu/item/1` keeps its major; every addition is
   optional, so no existing definition changes its text or its hash.
   - **Primitives:** `frustum`, `sphere`, `tube`, `plate` and `text`, closed solids like the first four, so
     quantities, checks and exports take them without a change of their own. A plate's face and the letters
     look towards -x, the side a train running with rising stations sees.
   - **Letters are data.** The outlines of Noto Sans Bold are flattened by `tools/make_glyphs.py` into a
     module of `coypu_design.placement`. `design` reads no font and does no I/O (ADR 0012), and a text has the
     same triangles on every machine. A character without an outline is refused, not replaced.
   - **Text parameters:** a parameter is a number or a text. Only a `text` primitive reads a text, so an
     expression never sees one. A text is part of the mesh key; the keys of numbers only are unchanged.
   - **Materials are a closed, documented list** (`placement.md`), held in step by a test across the client,
     the look, the render and the shared export table.
11. **Aspects are data of an item (amended 2026-12-23, T-281).** An item may name parts of its geometry and list
   aspects, each the materials of those parts, chosen by one of its text parameters. No code knows a signal, a lamp
   or an order of colours: the server resolves an aspect to materials, and an aspect has its own mesh key. The client
   shows signals behind and ahead of a playing train as `stop` and `clear` by those keys alone, as a view that never
   writes to the project. The library's groups of signs and signals follow the item's IFC class.
12. **Equipment, its limits, and rules that read objects (amended 2026-12-23, T-286).**
   - `coypu/item/1` gains two optional members: `limits`, the least and greatest value of a parameter, which
     refuse a value outside them, and `library`, the group and the thumbnail view of an item. An item that names
     no group keeps the one its IFC class gives it.
   - A layout rule may read the objects another rule placed: `platform_furniture` stands its objects on a
     platform section, so it runs after the platforms, and in the same command as each change of its platform.
     A chain is one step deep; no rule reads what the furniture placed.
   - That rule alone may place a `world` definition on a track: an object keeps the anchor its rule gave it,
     and a move along the track is accepted for it.
13. **Signs by rule (amended 2026-12-23, T-287).** The layout kind `signs` places speed, warning, gradient and
   station name boards. The rule file names the items and which text parameter takes which text, so any set of
   boards works with one rule kind. Its speeds follow from the design, the active pack and the design's line
   speed, not from a computed run, so an edit of any of them runs the rule again in the same command.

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
