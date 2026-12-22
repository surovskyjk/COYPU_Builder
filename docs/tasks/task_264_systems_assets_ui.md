# T-264 — Systems and assets in the app after P4-9: posts and catenary options, post boards, a gauge outline import, the ribbon's File group, and small UI fixes (backend, client)

**Milestone:** Phase 4, fix rounds. **Depends on:** batch P4-9 on master (T-261).
**ADRs:** 0022 (placed objects and generators), 0021 (rules and checks), 0001 (the client and backend
split), 0019 (localisation and message keys).
**Estimate:** medium to large, M–L, 7–9 h.

## Context

T-261's review, the real asset pack built outside the repository, and earlier reviews left these gaps.

1. **No app controls for T-261's options (F342).** Kilometre and hectometre posts, catenary mast offsets per
   station range and moving masts off objects (platforms, structures) are set only by `generator.create` and
   by recipes. The Systems group's buttons and the Catenary dialog do not offer them.
2. **A post's board is blank (F344).** The post's text (its kilometre) is a label floating above the post, not
   on the board, and reaches neither the IFC nor the glTF export.
3. **No gauge outline import (F339).** A rule pack's `gauges` are point lists; a real pack's gauge exists only
   as a drawing, and the app cannot turn a drawn outline into a gauge.
4. **The File group is full (F343).** The Engineering ribbon's File group at 1280 px holds six commands; a
   seventh overflows it, so T-261 put Import pack… on the Model tab.
5. **Import pack…'s Pack field (F351)** shows the middle of a long path.
6. **Small UI defects:**
   - junction leg designs are listed in the Layers panel by their family's id ("heavy_rail_turnout_r300_1in9
     c…") (F297);
   - the Variants dialog's Note column cuts the note with no tooltip (F298);
   - the Profile panel says "no ground data" over a profile that has ground along nearly all of it (F299);
   - the Issues panel shows an empty list with no text when the checks found nothing (F321).

## Deliverables

- `client/addons/coypu_systems/` (the Systems group's posts command and the Catenary dialog's options);
  `client/addons/coypu_shell/ui/top_bar/ribbon.gd` (the File group);
  `client/addons/coypu_library/pack_import_dialog.gd`.
- `backend/packages/design/src/coypu_design/systems/` and the mesh or export code that draws a post's board
  (contract 2): `backend/packages/io-ifc/`, the glTF export, `client/addons/coypu_library/object_meshes.gd`.
- A gauge import (contract 3): a reader in an `io-*` package that already reads DXF or CSV (respect ADR 0012's
  tiers and `tools/check_deps.py`), a command in `coypu_server`, its protocol DTO and the generated docs, and
  a client entry in the rule-pack UI.
- The Layers panel, the Variants dialog, the Profile panel and the Issues panel for contract 6.
- Manual chapters 20, 22 and 33 (en, cs), and the chapter that lists the ribbon's commands.

## Contract

1. **Posts and catenary options in the app.**
   - The Systems group has **Posts**: a dialog with the design, the kind (kilometre, hectometre or both), the
     side, the offset and the item, making the same generator `generator.create` makes.
   - The Catenary dialog gains the offsets per station range (a table of from, to, offset) and **Keep masts
     off platforms and structures** (the avoid option and its clearance).
   - Each is one undoable command, and a generator made by either is edited by the same dialog.
2. **A post's board carries its text.** The text is drawn on the board's faces in 3D (a texture or a mesh
   text), and the IFC export writes it on the post (its `Name` or a property in the post's property set, named
   in the report); the glTF node of the post carries it in its extras. The floating label goes.
3. **Gauge outline import.**
   - **Import gauge…** reads a closed polyline from a DXF (an LWPOLYLINE or POLYLINE on a chosen layer) or a
     CSV of offset and height pairs, in metres, relative to the track centre and the top of rail.
   - It writes a named gauge into a rule pack the project holds (a project copy of a built-in pack, made if
     needed), and the clearance check can use it as `gauge.default` or by name.
   - Refused with keyed errors: an open polyline, fewer than three points, a self-crossing outline, units that
     are not metres (with the DXF's `$INSUNITS` named), or a name already used.
4. **The File group.** The Engineering ribbon's File group takes an overflow menu (a **More** button or a
   split button) at widths where its commands do not fit, and **Import pack…** joins it, staying on the Model
   tab as well.
5. **The Pack field** shows the pack folder's name; the full path is its tooltip.
6. **Small fixes.**
   - A junction leg design is listed as the junction's name and the leg's letter or role ("Turnout 1 ·
     diverging").
   - The Variants dialog's notes have a tooltip with the whole note.
   - The Profile panel says "no ground data" only over the range it hatches.
   - The Issues panel says the checks found nothing when the list is empty.

## Acceptance criteria

1. A client test places kilometre posts through the Posts dialog and gets the same generator definition as the
   recipe's; the Catenary dialog's offsets per range and avoid option round-trip through `generator.update`.
2. A post at km 1.2 shows "1.2" on its board; the IFC export holds the text on the post, and the glTF extras
   hold it (tests on both exports).
3. A synthetic DXF with a closed outline imports as a gauge, and the clearance check of a design uses it; each
   refusal of contract 3 has a test with its key.
4. At 1280 px the File group shows its overflow menu with Import pack… in it (a client test and the
   `ribbon_tabs_1280` capture); at 1600 px nothing overflows that fitted before.
5. The small fixes each have a client test.
6. No new dependency: the DXF reading uses the DXF library the repo already has.

## Out of scope

- Signal aspects and their boards; text on other signs.
- Gauges from IFC or from images.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply. The systems, export, gauge and checks tests; the
client suites of the Systems group, the ribbon, the pack dialog and the panels of contract 6; the captures
`ribbon_tabs_1280`, `systems` and `tutorial_33_packs` on screen 0. Chapter 33's picture of the pack dialog is
taken again.

## Report back

Deviations first; where the post's text lives in the IFC; the gauge command's name and shape; the overflow
widths.

## As built (2026-12-22)

- **Posts and the catenary's options.** The Systems group has a sixth kind, **Posts** (`SystemsText.POSTS`,
  its icon `system_posts.svg`); with no posts rule in the project it is greyed out and its tooltip says to
  import a pack with one, as the built-in examples hold none. The ribbon labels of two kinds are shortened
  (`SystemsText.button_title`: **Trolleybus**, **Crossing**), so the Model tab is 1232 px wide at 1280 px
  against the 1256 px it must keep; tooltips and dialogs keep the whole titles.
  - `RuleDialog` shows a posts part (which posts, the item of each role from the library's track-anchored
    equipment) and a catenary part (offset ranges with from, to and offset, **Keep masts off platforms and
    structures** with **Clearance [m]**). It sends them as the inputs `roles`, `places`, `offsets`, `avoid` and
    `clearance`, each only when set; **Whole design** adds the selected design's whole range.
  - The rule's Inspector section has **Edit…**, which opens the same dialog on the generator
    (`RuleDialog.open_for_generator`); **Apply** sends one `generator.set {id, spec, parameters}`. The
    protocol has no `generator.update`: `generator.set` is the edit command the spec's criterion names.
  - Backend: `RuleSpec` gains `roles`, `places` and `clearance` (`RuleInputsDTO`, the generator row and
    `object.list`, each written only when set). `places` replaces a role's definition, `roles` keeps the run's
    slots of those roles only, both refused with `rule.role` for a role the rule does not place; `clearance`
    replaces `AVOID_MARGIN_M` and is refused below zero with `rule.parameter`. The avoid obstacles now include
    the structures on the track (`rule_generators.structure_obstacles`): a wall on its own side, anything
    else across the whole width. `placement_commands.spec_dto` had dropped `offsets` and `avoid` from
    `object.list`; it now passes every input.
- **The post's board.** `ObjectMeshes.board_box` finds the board (the largest `sign_*` box, not the cap) and
  `ObjectLayer` writes the text on both broad faces of it with two single-sided `Label3D`s, sized to the
  board and placed through `Origin` from the float64 rows. The floating label is gone. IFC: the property
  `COYPU_Design.Text` on the post (`EntityInfo.text`, `psets.py`); glTF: `extras.text` on the post's node.
- **Import gauge.** `rules.import_gauge {pack, name, path, layer?, default}` (a command, one history entry;
  `coypu_protocol/messages_gauges.py`, `coypu_server/gauge_commands.py`) returns `{name, hash, pack_name,
  replaced, points, revision, active_for, default}`.
  - The reader is `coypu_io_gis.vector.gauge_outline.read_outline` (DXF through the existing lazy ezdxf
    loader, or CSV of `offset,height`). It refuses `gauge.open`, `gauge.no_outline`, `gauge.ambiguous`,
    `gauge.too_few`, `gauge.too_many`, `gauge.self_crossing`, `gauge.units` (with `$INSUNITS`; 0 and 6 read
    as metres), `gauge.out_of_range`, `gauge.bad_row` and `gauge.format`.
  - `coypu_design.rules.gauges.with_gauge` writes the gauge into the pack's text, keeping its comments, and
    with `default` sets `common.gauge.default`; it refuses `gauge.bad_name`, `gauge.name_taken`,
    `gauge.pack_full` and `gauge.pack_edit`. A built-in pack is stored as a project copy named
    "<name> (project copy)", which takes its place in every mode that had it active; those modes' layout
    rules run again.
  - Client: **Import gauge…** in the Checks group's pack list while a pack is active, `GaugeImportDialog`
    (file, DXF layer, name, **Make it the pack's default gauge**), `ChecksSession.import_gauge`.
- **The File group.** In the Engineering ribbon the File group holds its own **Import pack…** and a **More ▾**
  menu. `Ribbon.fit_file_group` moves `FILE_OVERFLOW` (Import pack…, Open run…, Save As…, in that order) into
  the menu while the Home row is wider than the ribbon's parent less 24 px, on every resize. Measured: at
  1280 px Import pack… and Open run… are in the menu and Home is 1200 px wide; at 1600 px nothing is (1332 px).
  The compact ribbon has no menu. **Import pack…** stays on the Model tab.
- **Small fixes.** The Pack field shows the folder's name with the whole path in its tooltip, and the path
  while it has the focus. Junction legs are listed as "Turnout 1 · diverging" (`JunctionEditor.leg_names`,
  `LayersPanel.set_leg_names`), and the junction inspector's leg links use the same names. The Variants
  dialog's note is one line, cut with an ellipsis, and its tooltip holds the whole note wrapped at 72
  characters. The Profile panel writes a no-ground label only inside the span it hatches, the short "no
  ground data" when the long one does not fit, else none. The issue list says "The checks found nothing.",
  "No issue matches the filters." or "The checks have not run yet." when it shows no row.
- **Manual.** Chapters 20 (posts, the catenary's options, **Edit…**), 22 (a gauge outline from a drawing),
  33 (Import pack… in the File group, the board text in the exports, posts from the Systems group) and 4 (the
  File group's **More ▾**), in both languages; the pack dialog and post pictures retaken by
  `tutorial_33_packs`.
