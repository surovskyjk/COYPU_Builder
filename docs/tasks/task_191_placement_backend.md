# T-191 — Catalogue items, assemblies, placement, anchoring and generators (backend)

**Milestone:** P3.M1 Library and placement. **Depends on:** T-171 (params), T-173 (designs), T-178 (the
regeneration pattern), T-163 Part B (message keys), T-185 (chunked meshes).
**ADRs:** 0022 (placement and anchoring), 0006 (amended), 0016, 0014, 0013, 0015.

## Context

ADR 0022 decides the model. This task is the backend half of P3.M1:
- items and assemblies as definition files;
- objects with an `LrsAnchor` or a `WorldAnchor`;
- array and scatter generators with slot keys;
- following a track through edits;
- snapping and the ghost preview, done in the backend so the client computes nothing;
- instance meshes.

Model import (glTF, OBJ, IFC elements) is T-192, and the client is T-193. Rule-driven layout arrives with
P3.M2's systems.

## Deliverables

- **`model`:** `coypu_model/anchor.py` gains `WorldAnchor(e, n, h, yaw)`. `Placement = LrsAnchor |
  WorldAnchor`.
- **`backend/packages/design/src/coypu_design/placement/`**, pure:
  - `item.py`: `item/1`, `load_item`;
  - `assembly.py`: `assembly/1`, `load_assembly`, `flatten`;
  - `primitives.py`: box, cylinder, extrusion and sweep, turned into float64 triangles with normals;
  - `generators.py`: array and scatter, `run`, slots, `match`;
  - `follow.py`: remapping through an edit span;
  - `snap.py`: the snapping rules;
  - `catalogue/`: the starter items and the catenary mast assembly (contract 7).
- **`document`:** `object` and `generator` entities, and item and assembly texts in `definition` by hash. A
  migration only if the schema changes.
- **`protocol` and `server`:**
  - the methods under contract 5;
  - follow and regeneration inside every design command;
  - instance meshing, cached by `(hash, parameters)`.
- **Tests:**
  - `backend/tests/test_items_assemblies.py`;
  - `test_generators.py`;
  - `test_placement_follow.py`;
  - `test_object_commands.py`;
  - `test_object_snap.py`.
- **Docs:**
  - `docs/data-contracts/placement.md`, new;
  - the protocol pages.

## Contract

1. **`item/1`.** It holds:
   - `name`, `kind` (`equipment`, `furniture`, `structure_part`, `vegetation` or `vehicle`) and `modes`;
   - `parameters`: values with units, which may be expressions;
   - `geometry`: a list of primitives, each with a local transform (translation in m, rotation in degrees
     about z, then y, then x) and a material name:
     - `box {size}`;
     - `cylinder {radius, height, segments}`;
     - `extrusion {profile: [(u, v)], length}`;
     - `sweep {profile, path: [(x, y, z)]}`;

     or `model {sha256, transform}`, filled by T-192;
   - `attach_points`: name mapped to a local frame;
   - `anchoring` (`lrs` or `world`), `height_ref` and `follows`;
   - `licence` and `attribution`;
   - `ifc {class, predefined_type}`;
   - `quantities`: a map of names to expressions, for P4.M0.

   The T-171 caps apply. A primitive with a non-positive size or more than 256 segments is refused.
2. **`assembly/1`.** It holds:
   - `name` and `parameters`;
   - `parts`: a list of `{item or assembly, parameters, attach: {to: "<part>.<point>", point: "<own point>"}}`.

   The first part is the root. `flatten` returns `Instance(item_hash, parameters, local_transform)` in the
   assembly's frame. Cycles, unknown points and missing parts are refused with keys.
3. **Generators.**
   - **`array`:** `{alignment, s_from, s_to, side, offset_y, z, spacing}`.
     - `spacing` is a constant, or a table `[{radius_min_m, spacing_m}]` chosen by `|R|` at the current
       station, with straight track taken as infinite radius.
     - Stations march from `s_from` by `spacing(R(s))`. The last one is placed only if it lies at or before
       `s_to`.
     - Slot keys are `array:<index>`.
   - **`scatter`:** `{polygon (E, N), density_per_ha, min_distance_m, seed}`.
     - Points come from Poisson-disc sampling with a seeded generator, so the same seed gives the same points.
     - Slot keys are `scatter:<index in the seeded order>`.
   - **`match(previous_objects, slots)`** returns the objects to keep, update, create and delete. A kept or
     updated object keeps its entity id, GUID and overrides.
4. **Follow.**
   - In the same command as a design edit:
     - every LRS-anchored object on the edited design, and every array generator over it, is remapped through
       the edit span and `Δ` (ADR 0015);
     - the generators run again and are matched.
   - An object whose station falls outside its alignment is flagged with a key and kept.
   - World-anchored objects are never touched.
   - The whole edit is one history entry, and undo restores it byte for byte.
5. **Methods.** Every mutating method is undoable and one history entry.

   | Method | Kind | Notes |
   |---|---|---|
   | `catalogue.list {mode?, kind?}` | read | Built-in plus project items and assemblies: name, kind, hash, licence, anchoring, parameters with defaults. |
   | `catalogue.import {text}` | mutate | Takes an item or an assembly. A refusal carries its key. |
   | `object.preview {ref, parameters, pointer: {e, n, h}, snap, seq}` | read | Coalesced. Returns the snapped placement, the instance transforms and their mesh keys, and the snap kind used. |
   | `object.place {ref, parameters, placement}` | mutate | |
   | `object.move {ids, placement or delta}` | mutate | |
   | `object.set {id, parameters}` | mutate | |
   | `object.delete {ids}` | mutate | Deleting a generated object records an override that suppresses its slot. |
   | `generator.create {kind, ref, parameters, spec}` | mutate | |
   | `generator.set` / `generator.delete` | mutate | Deleting a generator deletes its outputs. |
   | `object.list` / `object.get` | read | |
   | `object.mesh {key}` | read | float32 positions and normals, u32 indices, material ids, in the item's local frame. |
   | `object.instances {tile?}` | read | Per object: the mesh keys and a float32 transform relative to the base point, in Godot axes. Grouped by mesh key, for MultiMesh. |

   - **`snap`** has these fields:
     - `track`: snap to the nearest design within 20 m, giving `(s, y)` rounded to `station_step` and
       `offset_step`;
     - `height_ref`: `top_of_rail`, `formation`, `ground` (from the terrain sampler) or `absolute`;
     - `attach`: snap to the nearest attach point of an existing object within 0.5 m.
   - An LRS item snapped to a track gets an `LrsAnchor`. A world item gets a `WorldAnchor`.
6. **Budgets:**
   - **Preview:** `object.preview` takes at most 10 ms (median).
   - **Place:** `object.place` plus instances takes at most 100 ms over IPC.
   - **Follow:** a PI edit on Kralupy's design that carries an array of 400 masts over its length rebuilds
     and re-places them within 300 ms. Only the slots on the edit span plus the downstream shift are rewritten.
   - **Scatter:** 5000 trees in 1 km² take at most 1 s.
7. **The starter catalogue.** Every file is original, procedural and licensed `CC0-1.0`, with attribution
   "COYPU Builder project".
   - **Heavy rail:**
     - `catenary_mast_h`, with attach points `base`, `top` and `bracket`;
     - `foundation_block`;
     - `cantilever_simple`;
     - `insulator_simple`;
     - `signal_post`;
     - `platform_edge_block`;
     - the assembly `catenary_mast_assembly`, made of a foundation, a mast, a cantilever and two insulators.
   - **Any mode:**
     - `fence_panel`, world-anchored;
     - `bollard`;
     - `bench`;
     - `tree_simple`, world-anchored, for scatter.
   - **Trolleybus:** `trolleybus_pole`.
   - **Tram:** `tram_pole_bracket`.

## Acceptance criteria

1. **P3.M1's exit, backend.**
   - A `catenary_mast_assembly` array goes along Kralupy's curve, with a spacing table (60 m for R ≥ 1000,
     40 m below it). Masts on the curve are 40 m apart (1e-9 m).
   - After a PI edit through T-172, every mast lies on the new track at its re-marched station (1e-9). Every
     slot that still exists keeps its GUID. One undo restores everything byte for byte.
   - A world-anchored `fence_panel` row is bit-identical before and after the edit.
2. **Items and assemblies:**
   - the closed-form volume and bounds of each primitive;
   - `flatten` puts each attach point exactly on its parent's point (1e-12);
   - cycles, unknown points and hostile files (2 MiB, an alias bomb, 1000 parts) are refused with keys.
3. **Generators:**
   - the march with the spacing table;
   - the last station's rule;
   - the same seed gives the same scatter;
   - `min_distance` is respected;
   - regenerating with unchanged inputs gives no writes.
4. **Snapping.**
   - The station and offset steps.
   - Each `height_ref` against an independent reference: top of rail from `lrs.frames`, formation from the
     section when present (else `not available`), ground from the terrain sampler.
   - Attach-point snapping.
   - The track snap's `(s, y)` matches `project_stations` (1e-9).
5. **Commands and undo:** every method's undo restores the document byte for byte, and redo repeats it. A
   deleted generated object stays deleted after regeneration.
6. **Persistence.** Save and reopen through T-181. Objects, generators and their meshes are bit-identical, and
   they need no installed catalogue.
7. **Budgets**, as in contract 6, measured and reported.
8. **Mutants:**
   - follow skipped;
   - a world-anchored object remapped;
   - slots matched by position instead of key;
   - the spacing table read with signed radius;
   - the attach-point transform order swapped.

   Each must be killed by a named test.

## Out of scope

- Model import (T-192).
- The client (T-193).
- Rule-driven layout (P3.M2).
- Clash checks (ADR 0021's later checks).
- Quantities and IFC (P4).
