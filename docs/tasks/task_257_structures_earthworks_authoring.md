# T-257 — Structures and earthworks designed in the app: editing placed structures, noise walls, tunnel portals, cut-and-cover and underpasses, and richer daylight rules (backend, client)

**Milestone:** Phase 4, P4-9. **Depends on:** master after P4-8.
**ADRs:** 0018 (sections and earthworks; amend §daylight with contract 3), 0019, 0021 (checks), 0022 (placed
objects). Structures have no ADR of their own: add ADR 0029 "Structures" (the four kinds today, this task's
additions, the clearance rule and the IFC mapping), written from `docs/tasks/task_195_structures.md`,
`docs/data-contracts/structures.md` and this spec.
**Estimate:** large, L, 9–12 h.

## Context

An audit (2026-12-21) found that structures and earthworks exist in the backend but the app can barely design
them:

1. **Structures** (`coypu_design/structures/`: kinds bridge, tunnel, culvert, wall; families
   `bridge_beam_spans_max30`, `bridge_frame_single_span`, `tunnel_single_track`, `tunnel_double_track`,
   `culvert_box_2x2`, `culvert_pipe_1_2`, `retaining_wall_l`) are placed with **Construct → Structure…**, with
   the family's defaults only (`structure_tool.gd` `place()` sends no parameters). So a right-side wall
   (`side: -1`) cannot be placed. After placing, the Inspector lists and deletes; `structure.set` exists in the
   protocol and the client never calls it. Structure families cannot be imported (`catalogue.import` takes items,
   assemblies and layout rules).
2. **No noise walls, no tunnel portal geometry** (a portal is a length of lining), **no cut-and-cover and no
   underpass.**
3. **Earthworks** (`section/1` `daylight:`): one cut rule and one fill rule shared by both sides; no benches in
   cut; no ditch at a fill's toe; the built-ins' slopes are literals, so the parameter form cannot edit them; the
   backend's per-region parameter overrides (`SectionRegion.parameter_overrides`) are never sent by the client.

## Deliverables

- `backend/packages/design/src/coypu_design/structures/` (schema, layout, mesh, families: new `noise_wall_3m`,
  `tunnel_portal` handling in both tunnel families, `cut_and_cover_box`, `underpass_box_single_track`),
  `coypu_design/sections/` (schema, evaluate, the built-in catalogue's slopes as parameters).
- `backend/packages/io-ifc/` (the new elements: IfcWall for noise walls with `PredefinedType` as the IFC 4.3
  schema allows, portals and boxes as IfcTunnel/IfcBridge-family parts or `IfcBuildingElementProxy` where 4.3 has
  no class; verify against IfcOpenShell's schema).
- `backend/packages/server/` (structure family import; `structure.set` already exists).
- `client/addons/coypu_structures/` (or wherever the Structure tool lives): parameters in the Structure tool
  before placing; an editable Structure Inspector; family import; `client/addons/coypu_cross_section/` regions
  panel sending parameter overrides.
- Drafting: the new kinds' plan and section layers in both neutral styles (`structure.noise_wall`,
  `structure.portal`, `structure.box`), coordinate with T-258 (hatches by content).
- Tests, goldens through `tools/make_golden.py` only, manual chapters (EN, CS), ADR 0018 amendment, ADR 0029, this
  spec copied to `docs/tasks/task_257_structures_earthworks_authoring.md`.

## Contract

1. **Placing with parameters.** The Structure tool shows the chosen family's parameters (from its schema: name,
   unit, range, default) in its panel before the clicks; `structure.place` carries them. A wall's side is a
   choice (left, right) set from the click's side of the track when the user does not choose.
2. **Editing placed structures.** Selecting a structure (Inspector list, and the 3D pick of T-260 when it lands)
   shows its family, range (start and end station, editable, snapped as placing is) and parameters; changes go by
   `structure.set`, with the live ghost (`structure.preview`) while editing and one undo step per commit. The
   structure's checks rerun.
3. **Daylight rules per side, benches, toe ditches.** `daylight:` accepts `left:` and `right:` blocks, each with
   the keys of today's block (a side without one uses the shared rule). `cut` gains `bench_every_m`,
   `bench_width`, `bench_slope` (benches cut into the slope every given height); `fill` gains an optional
   `toe_ditch` (width, depth, slope_in, slope_out). All built-ins express slopes, bench and ditch values through
   `parameters:` (`cut_slope`, `fill_slope`, …) so the parameter form edits them; their geometry is unchanged
   (goldens bit-identical, prove it).
4. **Region overrides from the app.** The regions panel edits a region's parameter overrides (a field per
   parameter, "inherit" by default); the client sends `parameter_overrides`.
5. **Noise wall** (kind `wall`, family `noise_wall_3m`): panels of a height and thickness on posts at a spacing,
   at an offset from the track axis on a chosen side, standing on the formation or the slope crest; no earthworks
   clearance (it is not a retaining wall); plan and section layers; IFC as a wall.
6. **Tunnel portals.** Tunnel families gain portal geometry at both ends: a headwall (width, height, thickness)
   and wing walls at a splay angle, from the parameters; the lining starts at the headwall. The cover check stays.
7. **Cut-and-cover** (kind `tunnel`, family `cut_and_cover_box`): a rectangular box (inner width, height, wall,
   roof and floor thickness) around the track, the earthworks cleared over its length (the corridor's cut ends at
   the box's walls) and backfilled to the terrain above the roof (a fill volume reported).
8. **Underpass** (kind `culvert`, family `underpass_box_single_track` and a road variant): a box across the track
   at a skew, with the clear width and height of its parameters, its own deck slab under the track, wing walls
   at both faces. It joins the culverts' checks.
9. **Family import.** `catalogue.import` accepts `structure_family/1` files (schema-checked, synthetic values;
   the built-ins stay as they are) and the Structure tool lists them under "Imported".

## Acceptance criteria

1. A right-side retaining wall placed from the UI exists with `side: -1` and replaces the right slope only (volume
   test).
2. Editing a bridge's end station and its `max_span_m` in the Inspector changes the spans and piers (layout test)
   and is undone in one step.
3. A section with a 1:1.5 left and 1:2 right cut slope, a bench every 6 m of height (2 m wide) and a fill toe
   ditch gives the expected daylight points (analytic test on flat and on a sloping ground) and volumes.
4. The built-ins' goldens are bit-identical after the slope parameters are introduced.
5. Region overrides set in the regions panel reach `section.evaluate` (gdUnit with the mock backend, and a server
   test).
6. Noise wall, tunnel portals, cut-and-cover and underpass mesh, draw on plan and section sheets, export to IFC
   with the classes the contract names (IfcOpenShell round-trip test), and pass their checks; the cut-and-cover's
   backfill volume matches the analytic value within 1 %.
7. An imported structure family appears in the tool and places.
8. A capture showing a portal, a noise wall and an underpass on the synthetic scenario (on screen 0).

## Verification

Targeted backend runs of design structures and sections, io-ifc, server structures and sections, the golden
tests, the cross-cutting tests (common.md); the client structure and cross-section tests; a capture with
`COYPU_CAPTURE_SCREEN=0`.

## As built

- **Daylight (contract 3).** `section/1`'s `daylight` takes `left:` and `right:` blocks, each with its own `cut` and
  `fill`; `from`, `max_reach_m`, `sample_spacing_m` and `topsoil_depth` stay shared (a narrowing of "each with the
  keys of today's block": a side block holds the two rules only). A cut gains `bench_every_m`, `bench_width` and
  `bench_slope` (default 0, a level bench); its benches are coded `berm`, as a fill's berms are, and its ditch
  `ditch`. A fill gains `toe_ditch` (`width`, `depth`, `slope_in`, `slope_out`): its points follow the toe, coded
  `ditch`, its outer face runs up to the ground (level past the last sample), and its area joins the section's cut
  and fill and its width the topsoil strip. The five built-ins give their slopes, ditch, berms and topsoil as
  parameters (`cut_slope`, `fill_slope`, `ditch_width`, `ditch_depth`, `ditch_slope_in`, `ditch_slope_out`,
  `berm_every`, `berm_width`, `topsoil_depth`, as each file has them). There are no section goldens, so the
  bit-identity is proven against copies of the five earlier files (`backend/tests/fixtures/sections_t179/`): the
  same corridor, areas and points to the bit, in cut and in fill.
- **The built-ins' hashes change.** Their text changed, so their SHA-256 did: the recipes that name them
  (scenario 1, scenario 2, `recipes/kralupy_smoke`), the MCP authoring guide and `test_mcp_generated_tools.py`
  name the new hashes. A project keeps its own copy of every section it assigned, so a saved project still opens
  and builds as before.
- **Forms.** A family's optional `form` chooses how its kind is built: `bored` or `cut_and_cover` tunnels,
  `culvert` or `underpass` culverts, `retaining` or `noise` walls (`structure.form` refuses another). The four
  new example families are `noise_wall_3m`, `cut_and_cover_box`, `underpass_box_single_track` and
  `underpass_box_road`; the two bored tunnels gain headwalls and wing walls. ADR 0029 records the choice of a form
  over new kinds.
- **The cut-and-cover backfill** is the box's outer width times the area between its roof and the ground over the
  cleared range (1 m trapezoids, ground below the roof counting 0), in the layout (`backfill_m3`) and as the
  quantity `structure.tunnel.backfill`. The price list's exact rule for it (`cost/pricelist.py`) is outside the
  deliverables.
- **"Joins the culvert checks"** is read as: an underpass crosses as a culvert does, with its layout warnings
  (`structure.no_corridor`) and placement rules; neither is gauge-checked. A cut-and-cover box is gauge-checked by
  its inside rectangle.
- **Import.** The schema string is `coypu/structure/1` (the spec's `structure_family/1` names the same files); the
  import is recognised by that line, checked as a catalogue family is, and listed with `source: project`. A name
  shared with a built-in is not refused: the hash tells them apart.
- **Client.** The Structure tool's card (`StructureParameterForm`, a side card beside the Layers panel) shows the
  family's `specs`; the previews and the placement carry the values that differ from the family's. A wall's side
  starts at "From the click" and takes the side of the first click (`StructureTool.side_of`, base-relative, tested
  with the render origin shifted by kilometres). The Inspector's Edit opens `StructureEditForm` above the list;
  every change previews, Apply sends one `structure.set` (range snapped to the metre, all overrides). The family
  menu groups the project's families under "Imported" and ends with "Import family…". The regions panel's
  "Parameter overrides" opens a field per parameter of the region's section (names from `section.list`), empty
  meaning inherit. `StructureEditor.attach_section` is the seam a test uses, and the 3D pick of T-260 can call
  `edit_structure`.
- **Drawings and IFC.** The plan draws noise walls, portals and boxes; a cross-section cuts a noise wall, a box,
  a portal's headwall (seen in its approach) and an underpass (cut along its centre line, the skew not applied).
  The layers `structure.noise_wall`, `structure.portal` and `structure.box` are in both neutral styles, so their
  SHA-256 (pinned in `test_drafting_point_table.py`) and `shared/golden/sheet_composition.json` (regenerated by
  `make_golden.py`: the three layers and the digest) change. IFC 4.3:
  noise walls, headwalls and wing walls are `IfcWall` `USERDEFINED` (`NOISEBARRIER`, `HEADWALL`, `WINGWALL`), a
  box's roof and floor `IfcSlab` `ROOF` and `BASESLAB`, its walls `SOLIDWALL`, and an underpass an `IfcBridge`.
- **Capture.** `client/tools/capture/scenarios/structures_authoring.json` (block `structures_authoring`, read by
  `scenario.gd` and run by `capture_driver.gd`) places a portal tunnel, a right-side noise wall (by the click's
  side) and an underpass on scenario 1's existing design, pictures each, the Inspector's edit form with its ghost,
  and the tool's card, then undoes them. The card and the edit are chapter 19's `19-parameters.png` and
  `19-edit.png`. An Inspector row now puts its Edit and Delete buttons under the row's text.
