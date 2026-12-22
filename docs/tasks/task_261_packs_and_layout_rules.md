# T-261 — Packs imported from the window, and layout rules for real assets: platforms of several heights, catenary portals, signals by type, kilometre posts, double track either side (backend, client)

**Milestone:** Phase 4, P4-9. **Depends on:** master after P4-8; T-257 if it has landed (sections).
**ADRs:** 0022 (placement and layout rules: amend with contracts 2 to 5), 0018 (sections: contract 6), 0019, 0021.
**Estimate:** large, L, 8–10 h.

## Context

Building a real asset pack in the app's own formats (a user's pack of sections, items, assemblies, layout rules
and a rule pack; 2026-12-22) worked, and found these gaps:

1. **F330.** Items and layout rules cannot be imported from the window: **Import model…** takes glTF only, the
   assembly editor saves assemblies only, and sections reach the app only through the per-user sections folder.
   A build recipe is the only way to bring a pack in.
2. **F334.** The platform rule reads one height and one edge offset per mode from the active rule pack, so two
   platform heights cannot be placed by rule in one project; it places a single extrusion, so a canopy is placed
   by hand.
3. **F335.** The catenary rule places one support per track (no portal across two tracks), passes no parameters to
   the mast assembly (its contact wire height must equal the assembly's default by hand), and has one mast offset
   per run (a mast collides with a platform within the run).
4. **F336.** Main and shunting signals share one approach-distance limit. **F337.** No rule places kilometre or
   hectometre posts.
5. **F338.** The client has no white or yellow sign materials.
6. **F332, F333.** A double-track section binds the other track always on the left, and its spacing parameter must
   be kept equal to the real spacing by hand; a design bound only as another design's other track has no regions,
   so the earthworks and drainage checks report "corridor not built" without naming the design.

## Deliverables

- `coypu_server` catalogue import (a pack import command), the layout rules in the placement package (platform,
  catenary, signals, posts), the rule pack's keys, `coypu_design/sections` (other-track side and spacing), the
  checks for bound designs; client: **Import pack…** (File menu and the catalogue), materials for signs.
- Tests with synthetic packs only; manual chapters (EN, CS); ADR 0022 and 0018 amendments; this spec copied to
  `docs/tasks/task_261_packs_and_layout_rules.md`.

## Contract

1. **Import pack.** `catalogue.import_pack(path)` takes a folder or a zip holding any of `sections/`, `items/`,
   `assemblies/`, `layouts/`, `rules/` (each file schema-checked; the whole pack refused on the first invalid
   file, naming it and the reason; nothing half-imported), copies the pack into the project's catalogue (sections
   included, so the project opens elsewhere), and can make its rule pack active. The client offers **Import pack…**
   with a summary (counts by kind, conflicts by id: keep, replace, or rename).
2. **Platforms.** A platform rule instance takes its height and edge offset from its own parameters (defaulting to
   the active rule pack), so platforms of different heights coexist; a rule may place an assembly (slab and canopy)
   instead of one extrusion.
3. **Catenary.** A catenary rule may place a portal across two tracks (two masts, a beam, droppers: an assembly
   with parameters for the tracks' offsets), passes parameters to the assembly (contact wire height, system
   height, stagger), and takes mast offsets per station range (e.g. beyond a platform's edge), with an "avoid
   objects" option that moves a mast to the next allowed position and reports each move.
4. **Signals and posts.** Signal rules take approach limits per signal type. A post rule places kilometre and
   hectometre posts at round stations (every 1000 m and 100 m by default) on a chosen side, with the station text
   on the board.
5. **Materials.** The client gains white, yellow, red and black sign materials; items may name them.
6. **Double track.** A double-track section names the other track's side (`left` or `right`) and takes the spacing
   from the bound track's real offset at each station (the parameter becomes a check: a difference beyond 5 mm is
   a warning with the station range). A design bound only as another's other track is reported by the earthworks
   and drainage checks under the design that owns the regions, named.

## Acceptance criteria

1. A synthetic pack folder and its zip import, with counts; an invalid file refuses the whole pack naming it; a
   project with an imported pack opens on another machine (catalogue copied).
2. Platforms of 0.55 m and 0.76 m in one project, each by rule; a rule placing a slab and canopy assembly.
3. A two-track portal laid out by rule; masts moved off a platform's range with the moves reported; the contact
   height passed to the assembly.
4. Main and shunting signals with different approach limits; posts every 1000 m and 100 m with their texts.
5. A double-track section with the other track on the right; a spacing differing by 10 mm gives the warning; the
   checks name the owning design.
6. Client: Import pack… with the summary and conflict choice (gdUnit with the mock backend); sign materials shown
   in a capture (on screen 0).

## Verification

Targeted backend runs of the catalogue, placement, rules, sections and checks tests, the golden tests, the
cross-cutting tests (common.md); the client catalogue and placement tests; a capture with
`COYPU_CAPTURE_SCREEN=0`.

## As built (2026-12-22)

- **Import pack.** `catalogue.inspect_pack {path}` (a read) gives the summary: the counts by kind, the
  conflicts by id (`<kind>/<name>`), how many the project holds unchanged, the ignored files and the rule
  packs' modes. `catalogue.import_pack {path, conflicts, activate}` (a command, one history entry) applies it.
  Both are in `coypu_protocol/messages_packs.py`, `coypu_server/pack_views.py` and `pack_commands.py`.
  - A pack is a folder or a ZIP, at its root or under one top folder; a ZIP entry that names a path outside
    the pack is refused (`pack.unsafe_name`), and the pack is capped at 1024 files, a file at the project
    file's definition cap and the whole at 64 MiB. Files outside the five folders are listed as ignored.
  - Every file is loaded by its kind's loader before anything changes; the first that does not load refuses
    the pack with `pack.invalid_file {file, reason}`. An item in `assemblies/` (or the reverse) is invalid.
    Parts and roles are resolved at import, against the project and the pack together; a missing part refuses
    the pack the same way.
  - Conflicts are with the project's own definitions and rule packs only, never the built-ins. `keep` leaves
    the pack's out; `replace` re-points the project's objects and generators (GUIDs kept) and drops the old
    record; `rename` takes `<name>_<n>`, and the pack's assemblies and layouts that name it follow it, and so
    does a dependant that then conflicts with the project's own copy. A conflict without a choice refuses the
    import with `pack.conflict_unresolved`.
  - Rule packs are stored as `rules.import` stores them; `activate` makes each the active pack of its modes and
    runs their layout rules again; two for one mode are refused with `pack.activate_twice`. A refused import
    restores the project's definitions, design rows and rule settings, so nothing is half-imported.
- **Client.** `PackImportDialog` (`client/addons/coypu_library/pack_import_dialog.gd`): the path and Choose…,
  the summary, one Keep / Replace / Rename menu per conflict, Make its rule packs active, and the refusal by its
  key. It opens from **Import pack…** on the Model tab's Library group and from the library panel's button.
  Not from the File group: a seventh File command makes the Engineering ribbon 1286 px wide against the
  1256 px it must keep at 1280 px (`test_file_workflow.gd`), so it sits beside **Import model…**. The posts'
  board text is drawn by the object layer as a label above each post.
- **Layout rules.** Optional roles and parameters per kind (`KindSpec.optional_roles`, `optional_parameters`,
  `covers`): a platform's `height_above_rail` and `edge_offset` replace the pack's limits when they have a
  value; a catenary rule's optional `portal` and `system_height`; signals' `signal_type` (`main`,
  `shunting`) with `signals.<type>.approach_distance_m` in the rule pack schema; a new `posts` kind. A rule
  passes a definition only the parameters it declares (`RuleInputs.role_parameters`). The catenary march
  takes `offsets` per station range and `avoid`, which moves a support off the platforms on its track and
  reports `rule.mast_moved {design, from, to}` in the reply's `moved`. The generator row keeps `offsets` and
  `avoid`, and an object row its `text`, each written only when set.
- **Sign materials.** `sign_white`, `sign_yellow`, `sign_red` and `sign_black` in `ObjectMeshes.COLOURS` and
  `shared/materials.json`, and `sign_*` in the presentation look's fallback list (both copies).
- **Double track.** `other_track: {target, side, spacing}` in `section/1`; the right side mirrors the
  components; the sweep takes the spacing from the bound track's real offset per station; the new check
  `earthworks.double_track` warns beyond 5 mm. `corridor_not_built` entries now name their design; a design
  bound only as another's other track is reported under the owner, and only when the owner has no build
  (`DocumentView.bound_by`).
- **Chapter 33**, in both languages, with three images from the capture `tutorial_33_packs`.
