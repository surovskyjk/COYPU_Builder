# T-187 — Junctions in the document: commands, regeneration, the derived network and meshes

**Milestone:** P3.M0 Junctions. **Depends on:** T-186 (the junction solver), T-173 (designs in the document),
T-178 (derived tracks and their regeneration), T-163 Part B (jobs, message keys), T-185 (chunked track meshes).
**ADRs:** 0020 (junction families), 0013 (commands, generated entities), 0014 (schema 2, definitions),
0015 (designs), 0006 (topology).

## Context

T-186 solves a junction in the pure domain. This task stores junctions, makes their edits undoable commands,
regenerates them with their tracks, derives the network and its validation, and meshes their rails and bearers.
It is written so that T-188's client is only a view and a tool. It also holds P3.M0's exit criterion on the
backend side: each junction type places on a track, creates its legs and node, passes `topology.validate`, and
survives an edit of the main track.

## Deliverables

- **`document`:**
  - junction entities, kind `junction`;
  - the family texts in the `definition` table by hash, as T-176's templates and T-179's sections are stored;
  - generated legs as `alignment_design` rows with `data.generated {junction, role}`.

  A migration is needed only if the schema changes; follow ADR 0014's step pattern if one is.
- **`protocol`:** the messages under contract 2.
- **`server`:** the handlers, regeneration inside the editing command, the derived network, and the junction
  meshes. Read the built-in catalogue through `importlib.resources`.
- **`io-mesh`:** the junction mesh, and the track mesh's exclusion of junction extents.
- **Tests:**
  - `backend/tests/test_junction_commands.py`;
  - `test_junction_regeneration.py`;
  - `test_network_derived.py`;
  - `test_junction_mesh.py`.
- **Docs:**
  - `docs/data-contracts/junctions.md`, adding the storage section to T-186's page;
  - the protocol pages, through `tools/gen_protocol_docs.py`.

## Contract

1. **Storage.** A junction row's `data` holds:
   - `family_hash`;
   - `placement`: T-186's `JunctionPlacement`, as plain fields;
   - `status`: `ok` or `flagged`;
   - `reason`: a message key and its arguments, or `null`;
   - `legs`: role mapped to design id;
   - `node_ids`;
   - `extent`.

   The family text is stored once in `definition`, by hash. A project opens and solves its junctions with no
   catalogue installed.
2. **Methods.** Each mutating method is one undoable command and one history entry, and undo restores the
   document byte for byte.

   | Method | Kind | Notes |
   |---|---|---|
   | `junction.families {mode?}` | read | The built-in catalogue plus the project's own families: name, kind, mode, hash and a summary (R, 1:n, a, b). |
   | `junction.family_import {text}` | mutate | Adds a user family after `load_family`. A refusal carries its key. |
   | `junction.preview {family, placement, seq}` | read | Coalesced like `design.preview`: the newest `seq` per connection wins and older ones answer `superseded`. Returns `feasible`, the refusal key and arguments, warnings, and each leg's centre line as a float32 polyline in Godot axes relative to the base point, at most 1 point per metre. Also returns the components' outline (rails as polylines, bearers as quads) and the extent. |
   | `junction.place {family, placement}` | mutate | Solves the junction, stores it with its legs, and returns the ids. A refusal leaves nothing behind. |
   | `junction.set {id, station?, hand?, direction?, family?}` | mutate | Solves again. A refusal changes nothing and answers with its key. |
   | `junction.delete {id}` | mutate | Deletes the junction and its generated legs. A design that continues from a leg is kept, detached, with a warning. |
   | `junction.list` / `junction.get {id}` | read | |
   | `network.get {mode}` | read | The derived network: nodes with kind, position and routes; links with alignment and station range. |
   | `topology.validate {mode}` | read | Warnings, as message keys and arguments, each with its node or link id. |
   | `junction.mesh {id}` | read | Chunked like `alignment.track_mesh`: float32, tile-local, Godot axes. Holds rails as extruded rail-head profiles, bearers as boxes, and a material id per role. |

   The read scope allows the read methods.
3. **Regeneration.** A command that changes a design is regenerated in the same command, which keeps it one
   history entry and one undo. This covers PI and VPI edits, cant, start changes, `design.set` and T-178's
   regeneration of a derived track.
   - The command finds every junction whose `main` or `second` is that design, directly or through a
     regenerated derived track.
   - It remaps each junction's placement through the edit's span and `Δ` (T-186 `remap`), and solves it
     again.
   - **If the solve succeeds:** the legs keep their ids and are rewritten, and `status` becomes `ok`.
   - **If it fails:** the junction keeps its last good legs, `status` becomes `flagged`, and `reason` records
     the key.
   - Generated legs are themselves designs, so anything that depends on them regenerates in turn. This
     includes sections on a leg and a design that continues from it. The order is topological, and a cycle is
     refused.
4. **Locks.** An edit of a locked PI of a generated leg is refused with `design.locked_by_junction`, naming
   the junction. A design that continues from a leg is a separate design that starts at the leg's end. A
   `design.create` from a leg's end is allowed and records `continues: {leg, end}`.
5. **The derived network** for a mode is built from the mode's designs, its derived tracks, its generated legs
   and its junctions, through T-186's `apply_junctions`.
   - Design ends that meet within 1 mm and 1e-6 rad get a `connection` node.
   - Free ends get `buffer_stop` nodes.
   - It is cached by document revision.
   - `topology.validate` runs `coypu_model.topology.graph.validate` on it, plus the check that each link's
     station range lies inside its alignment.
6. **Meshes.**
   - `junction.mesh` maps T-186's components through the main track's `lrs.frames`, so cant and the pivot
     apply.
   - The track mesh of a design leaves out its sleepers and rails inside every junction extent, and
     `alignment.track_mesh` takes the junction extents into account. T-185's chunk cache key includes them,
     so placing a junction re-bakes only the chunks its extent touches.
   - The legs' own track meshes come from the existing design path, minus the extent.
7. **Kinematics and export** need no new code: a leg is a design, so `kinematics.compute` and LandXML export
   accept it. Add one test that exports a diverging leg to LandXML and reads it back.

## Acceptance criteria

1. **P3.M0's exit, backend.** For every built-in heavy-rail and tram family kind:
   - `junction.place` on the Kralupy derived design. Crossovers and scissors use its T-178 parallel track at
     4.0 m. Diamonds and slips use a synthetic crossing design made in the test.
   - The test then asserts the legs and the node, `topology.validate == []`, and that undo restores the
     document byte for byte while redo repeats it.
2. **Survives an edit.**
   - Move a PI of the main track upstream of a turnout by 5 m. The junction stays `ok`, its leg starts on the
     new main track (1e-9 m), and its station moved by the edit's `Δ`.
   - Make an edit that puts a transition into the extent. The junction becomes `flagged` with
     `junction.main_not_uniform`, its legs are unchanged, and one undo restores `ok`.
   - Both happen in one history entry with the design edit.
3. **Locks:**
   - an edit of a leg's locked PI is refused with the key;
   - a design that continues from a leg end survives a regeneration that moves the leg end, and is re-anchored
     to it, or flagged if it cannot be;
   - a deleted junction detaches it, with a warning.
4. **Ghost budget.**
   - The median of 100 `junction.preview` calls in process is ≤ 10 ms for a turnout and ≤ 25 ms for a scissors.
   - Coalescing answers `superseded` for older sequence numbers.
   - `junction.place`, including the mesh of the touched chunks, takes ≤ 300 ms over IPC on Kralupy.
5. **Meshes.**
   - The rails of a turnout on a canted curve lie in the track plane that `lrs.frames` gives (1e-6 m).
   - The main track's sleepers are absent inside the extent and present outside it.
   - Placing a junction re-bakes only the chunks it touches; assert it through T-185's counters.
6. **Network:**
   - a station loop of four designs, two turnouts and a crossover gives the expected node degrees and routes;
   - a free end gives a buffer stop;
   - a gap of 2 mm between two ends gives a warning, not a connection.
7. **Persistence.** Save, close and reopen through T-181's open. The junctions solve again with the stored
   families only, and their legs and components are bit-identical.
8. **Hostile and edge input:**
   - an unknown family hash;
   - a station outside the track;
   - a second track missing;
   - an imported family with an alias bomb;
   - placing on a generated leg, which is allowed for a turnout on a turnout's diverging leg beyond its extent
     and refused inside it.

   Each is refused with its key.
9. **Mutants:**
   - regeneration skipped for `second`;
   - the flag replaced by a delete;
   - the lock check removed;
   - the network cache keyed by something other than the revision;
   - the extent exclusion off.

   Each must be killed by a named test.

## Out of scope

- The client (T-188).
- Kinematics through slip routes.
- Automatically connecting legs to existing tracks beyond the extent: the user continues a leg with
  `design.create`.
- Junction quantities (P4.M0).
- IFC (P4.M2).
