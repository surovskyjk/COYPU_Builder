# T-330 — Drainage: ditches, drains, collectors, manholes and outfalls as one network (backend, client)

**Milestone:** Phase 4, assets and systems. **Depends on:** T-282 (cables), T-195 (structures), T-320 (sections).
**ADR:** 0033 (read it first), 0013, 0016, 0022, 0031. **Estimate:** L, two workers: A backend, B client.

## Context

The first slice of the drainage module. **What the user gets:** they draw a collector with its manholes, a trackbed
drain and an outlet ditch beside the track, take the ditches the sections already have into the same network, see it
all in 3D and in a table with levels, depths and gradients, and are told where water has no way out.

## Preconditions

`coypu_design/cables/` holds the path, the trench cut and the meshes this task shares. `cable_commands.follow_spans`
and `design_commands.follow_solved` hold the follow. `corridor.build` gives sections whose ditch links have the code
`ditch` and the keys `daylight.<L|R>.<cut|fill>.<j>`.

## Deliverables

- `coypu_design/drainage/`: `schema.py`, `part.py`, `network.py`, `levels.py`, `section_ditch.py`, `mesh.py`, `checks.py`,
  `catalogue/*.yaml`; what cables and drainage share moves to `coypu_design/trenches.py` (or a package of that name).
- `coypu_document/drainage_rows.py`; `coypu_protocol/messages_drainage.py`; `coypu_server/drainage_commands.py`,
  `drainage_views.py`, `drainage_scene.py`; their entries in the maps of README, "Adding methods".
- `client/addons/coypu_drainage/`; its row in `docs/architecture/client-addons.md`.
- `docs/data-contracts/drainage.md`; a manual chapter `drainage.md` (en, cs) with the next free number; tests; a capture
  scenario `drainage_1280`.

## Contract

1. **Parts**: `coypu/drainage_part/1`, embedded in the `definition` table under the kind `drainage_part`. Fields: `schema`,
   `name`, `title`, `description`, `form`, `modes`, `material`, `parameters` (plain SI numbers), `sources`.

   | `form` | Parameters in metres (optional ones in brackets) |
   |---|---|
   | `ditch` | `bottom_width_m`, `depth_m`, `slope_left`, `slope_right` (run over rise), [`lining_m`] |
   | `channel` | `inner_width_m`, `inner_depth_m`, `wall_m`, `base_m`, [`cover_m`] |
   | `pipe`, `drain` | `inner_diameter_m`, `wall_m`, `trench_width_m`, `bed_m`, `surround_m`; `drain` also [`filter_top_m`] below the surface |
   | `manhole`, `inlet` | `inner_diameter_m` or `inner_width_m` and `inner_length_m`, `wall_m`, `base_m`, `sump_m`, `cover_m` |
   | `soakaway` | `length_m`, `width_m`, `depth_m`, `porosity` (0 to 1) |
   | `outfall` | `headwall_width_m`, `headwall_height_m`, `headwall_thickness_m`, all three or none |

   Built-in, with round values made up for the files and a header that says so: two ditches, a lined ditch, a channel,
   a drain, three pipes, a manhole, an inspection chamber, an inlet, a soakaway, an outfall with and one without a wall.
2. **Rows.** Both kinds are design rows of a variant, with status, stage, WBS and lineage; `data` is canonical JSON.

       drainage_node  guid, name, kind: manhole|inlet|soakaway|outfall|joint, part: sha256|"", parameters: {name: value},
                      alignment_id, s, y            # a place on a design, y left positive
                      e, n                          # or, with alignment_id "", a place in the plan
                      invert: {from: absolute|track|ditch, value}, top: {from: surface|absolute|track, value},
                      receives: str                 # an outfall: what it runs into, free text
       drainage_link  guid, name, kind: section_ditch|ditch|channel|drain|pipe|culvert, part: sha256|"", parameters,
                      from_id, to_id, course: straight|along, points: ((e, n), ...),   # points only for ditch and channel
                      drop_from_m, drop_to_m,       # ≥ 0: how far the link's end lies above its node's invert
                      side: L|R|"",                 # section_ditch
                      structure_id                  # culvert

3. **Geometry.**
   - `along` needs both nodes on one design: at each station the offset is linear between the two nodes' offsets.
     `straight` is one line in plan. The default is `along` for ditches, channels and drains, `straight` for pipes.
   - The bottom of a link with its own geometry is linear in plan length between its two ends.
   - A `section_ditch` runs on the lowest line of the ditch links of its side, between the stations of its nodes, as the
     current corridor has them. Without a current corridor its levels are unknown and the reason is given.
   - A `culvert` link takes its two ends and inverts from the structure's layout.
   - A node's invert rule is as in ADR 0033 §2; `ditch` needs a design and reads the side its offset lies on. `top` `surface` is
     the corridor's finished ground there, else the bare ground.
4. **Commands**, each one undo step: `drainage.add_path {nodes, links}` (new or existing nodes and the links between them),
   `drainage.set_node`, `drainage.set_link`, `drainage.insert_node {link_id, at_m, node}` (splits a link at its level),
   `drainage.from_sections {alignment_id, side?, s_from?, s_to?}`, `drainage.delete {ids, join?}` (a node that links use is refused,
   unless `join` merges its two links or the links are deleted with it). A part is embedded with the command that names it.
   - `from_sections` finds each run of ditch and adds `section_ditch` links with a `joint` at every high and low point and at its
     ends. A stretch the network already holds is left out, so it can be run again.
5. **Reads.** `drainage.list {}` gives nodes (place, invert, top, depth), links (length, inverts at both ends, gradient in ‰,
   depth at the shallowest and the deepest point), parts, `systems` (ids, the outlet), issues and `not_checked`.
   `drainage.scene {}` gives meshes per kind and 512 m tile as `cable.scene` does. `drainage.preview {nodes, links}` gives the ghost and
   the same rows, with the sequence rule of ADR 0013 §6. `corridor.section` gains `drainage`: the parts a section cuts.
6. **Follow.** An edit of a design moves the stations of nodes in the same command. A node whose station leaves its design is flagged,
   not deleted. A variant's copy names the copies.
7. **Issues without a limit:** `drainage.no_outlet` (a system without an outfall or soakaway), `drainage.loop`, `drainage.runs_back` (the
   lower end is the upstream one), `drainage.low_point` (a `joint` lower than all its neighbours), `drainage.above_ground` (a pipe's crown or a
   manhole's top), `drainage.lost_track`, `drainage.no_corridor`, `drainage.cut_by_structure` (a ditch or trench through the cleared range of a bridge or a
   tunnel, or along a retaining wall on its side). They run in the full check run too, as the family `drainage`.
8. **Client.** A group *Drainage* on the Model tab: **Draw…**, **From the sections**, **Table**. Drawing snaps to a track, to nodes and to
   the ends of ditches; a click on a link inserts a node. Clicking a manhole, a pipe or a ditch in 3D selects it, also in X-ray. The
   Inspector edits a node or a link with a live ghost. The table lists links with both inverts, length, gradient and part, and nodes, with
   Copy as a table; a row selects the element. A layer *Drainage* shows what lies in the ground, as *Cables* does; arrows show the direction.

## Invariants

- ADR 0001: every level, depth, gradient and mesh comes from the backend. ADR 0012: `design` stays pure.
- Nothing derived is stored. No rail-only word in `network.py` and `levels.py`.
- Cables give the same results to the bit after the common code has moved.
- Meshes are float32 and tile-local; ids are parsed by `uuid.UUID`; new ids come from `kernel.ids`.

## Acceptance criteria

1. A pipe between two nodes on a clothoid with a grade: its length and levels against the closed form, `straight` and `along`, within 1 mm.
2. A `section_ditch` on a design with a table of `ditch_depth` has the levels of the corridor's sections within 1e-9 m; without a corridor it
   says so and nothing is guessed.
3. Each issue of contract 7 has a test that fires and one that does not. A V-shaped ditch in a cut gives `drainage.low_point` until an inlet or an
   outfall stands there.
4. `from_sections` twice on one design adds nothing the second time. Undo and redo of every command leave the document byte-identical.
5. An edit that lengthens the design upstream moves nodes and links with it; a copy of the variant is a closed network of its own.
6. `cable.list`, `cable.scene`, the cable quantities and the IFC bytes of the cable tests are unchanged.
7. A drag of one node with 200 links in the project answers a preview within 16 ms (median, `timing_budget`).
8. The capture shows a cut with both ditches, a drain, a collector with four manholes and an outfall, normal and X-ray, en and cs.

## Out of scope

Setting gradients and a ditch's own fall (T-331), sheets (T-332), quantities and IFC (T-333), areas (T-334), limits and clashes (T-335), any flow.

## Verification

From `backend/`: the drainage, cable, corridor, section, follow, variant and hygiene tests; the seven pinned sets of README, step 6; ruff;
`check_deps.py`, `check_strings.py`, `extract_strings.py --check`, `check_catalogue.py`, the three `gen_*_doc(s).py --check`. The client tests of the addon and
of `coypu_cables`; the captures `drainage_1280` and `cables_1280`.

## Report back

What was moved out of the cables and the proof that they are unchanged; the timing of criterion 7; what T-331 must know about levels.

## As built

What a review of the merged change found, and how it is now.

1. **A recipe rebuilds the drainage.** `drainage.from_sections` and `drainage.insert_node` read a corridor, which no step of a recipe makes. Each
   writes what it read into its own history step (`ditches`, `placed`; `commands.JOURNAL_KEY`) and takes it from there when the step runs again, so the
   rebuilt rows are the same to the byte, also after a corridor built with other parameters and without ground. Seeded ids do not depend on it
   (`id_scope.DERIVED_PARAMS`). A step written before this change has no `ditches`: its recipe still stops with `drainage.build_corridor`.
2. **Lengths have a limit.** A free node needs `e` and `n`, and a link with a line of its own is at most 10 km long. A longer one in a file is laid out in
   at most 10 000 steps and 500 arrows.
3. **`drainage.list` without drainage** reads no corridor, structure or ground. The drawing tool asks for the ends of the ditches with `ditch_ends`.
4. **`drainage.insert_node` takes the point of the click** (`e`, `n`) and places the node nearest to it; `at_m` still works. The client computes no
   place. A press reads the link under it, also when no motion came before it. A press on a link commits at once, as contract 8 says.
5. **A joined pipe that loses a corner says so**: `drainage.delete` answers `straightened`, and the status bar names the link.
6. **A node put on a link** takes the kind of level both its neighbours have, else a level over the track.
7. **The table** groups its rows by kind and part, so every column is whole in the 278 px that the dock leaves it in a window 1280 wide while a run is on the
   timeline. The unit m stands over each list, and the lists show all their rows, so only the panel scrolls. The copied table has kind, part and units.
8. **`drainage.above_ground`** leaves out the last 5 m only before a ditch that starts at the node, not one that ends there.

9. **The map card folds and the right click opens no ring** while the Draw… tool runs, as with the other tools (`RadialMenuWiring.is_tool_in_progress`; also
   the cable route, Add label, and a drawing's Make a design from a line and Move by points).
10. **The numbers of the card and the Inspector** follow the language (`NumberField.in_language`, set by `CableForm.number`, so the cables' too). A comma and a
    point can both be typed.
11. **Inside the train nothing buried is drawn**, on the desktop and in VR, also for the cables (`BuriedWiring`, `set_inside_train`): it has no depth
    test, so it lay over the desk and the walls. The layer keeps its state, and the view in front of the train keeps the pipes.
12. **Go to on an issue** of the drainage selects and frames its node or link, on a track or off it; one of a cable selects the cable or its route. The
    issue's second line begins with the element's name.
13. **The app and the check report name the drainage's checks alike**, in both languages (`test_check_names.py`).
14. **The table scrolls once** to the row chosen last when the choice changes several times in one frame.

The IFC export did name the drainage it leaves out, as `ifc.unmapped`; a test holds it to that.
