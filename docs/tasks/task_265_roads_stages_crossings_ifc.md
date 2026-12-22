# T-265 — Every mode drawn as itself, stages that reach a generator's objects, crossings of any street, and IFC export fixes (backend, client)

**Milestone:** Phase 4, fix rounds. **Depends on:** batch P4-9 on master.
**ADRs:** 0006 (modes), 0018 (sections and corridors), 0020 (junction families), 0022 (placed objects),
0024 (IFC), 0001 (the client and backend split).
**Estimate:** medium to large, M–L, 7–9 h.

## Context

Scenario 2 (T-242), a tram line with a trolleybus link and a service road, and the scenario reviews found
these defects.

1. **Every design is drawn as a railway (F307).** `client/scene/main.gd` builds a `TrackCorridor` (rails and
   sleepers) for the first alignment whatever its mode, and only rail designs are drawn in 3D, so scenario 2's
   trolleybus street shows rails until its corridor is built, and a road design shows nothing.
2. **A generator's stage does not reach its objects (F302).** `entity.set_stage` on a generator
   (`coypu_server/handlers.py`) sets the generator's stage only; its masts, wires, poles and platforms stay in
   no stage, so the stage view and the staged quantities miss them.
3. **A tram crossing takes tram designs only (F304).** `tram_street_crossing` refuses a trolleybus or road
   design as the street, so a tram crossing a trolleybus street gets no crossing.
4. **A sub-micrometre vertical segment in IFC (F303).** When the last VPI sits just before the alignment's
   end, the IFC export writes a vertical segment under 1 µm, and its own `ifc.alignment_roundtrip` check then
   fails.
5. **Drawings reported as unmapped (F259, F288).** Every IFC export of scenario 1 warns that 34 sheet entities
   and one sheet set have no IFC mapping. Drawings have no IFC class; an expected exclusion reads as a
   warning.
6. **The spacing check guesses a diamond (F322).** It finds a diamond by its shape (a junction with no
   generated leg whose extents lie on two designs), because the check's view holds no junction kind.

## Deliverables

- `client/scene/main.gd` and `client/addons/coypu_viewport/scene/track/` (or a new road presenter in
  `coypu_viewport`), with the layers they define (contract 1).
- `backend/packages/server/src/coypu_server/handlers.py` (`entity.set_stage`) and what the stage view and the
  staged quantities read (contract 2).
- The junction family `tram_street_crossing` and its rule
  (`backend/packages/design/src/coypu_design/junctions/`) (contract 3).
- `backend/packages/io-ifc/` (contracts 4 and 5).
- `backend/packages/design/src/coypu_design/checks/` and the check view it reads (contract 6).
- Manual chapters 32 (scenario 2's tutorial) and 23 (IFC) if a picture or a sentence changes (en, cs).

## Contract

1. **Every mode drawn as itself.**
   - A heavy rail or tram design is drawn with rails and sleepers (or embedded rails for a tram section that
     is embedded), as today.
   - A trolleybus or road design is drawn as a road: a carriageway strip of its section's paved width (or a
     default width per mode when no section is assigned) on its profile, in the road material, with no rails.
     Its built corridor replaces the strip, as a rail design's corridor replaces its track.
   - The first alignment is not special: every design and import is drawn by its mode.
   - A design's 3D layers are named by mode ("Track", "Road"), so the Layers panel can hide each.
2. **A generator's stage reaches its objects.** `entity.set_stage` on a generator sets the stage of the
   objects it makes, now and when it makes them again; an object's own stage, set after, wins. One undo step.
   The stage view and the staged quantities list them under the generator's stage.
3. **A crossing of any street.** `tram_street_crossing` accepts a tram design crossing a trolleybus or road
   design (and a road crossing a road, if the family's geometry allows it; say which in the report), with the
   street's own carriageway width.
4. **No tiny IFC segment.** The IFC export merges a vertical (and a horizontal) segment shorter than 1 mm into
   its neighbour, so `ifc.alignment_roundtrip` passes, and says so in an info note of the export's report.
5. **Drawings are not unmapped.** The IFC export skips sheet and sheet-set entities without a warning; its
   report lists them once as an info ("drawings are exported as PDF and DXF").
6. **The junction's kind in the check.** The spacing check's view carries each junction's family kind, and the
   check reads it; a diamond is known by its kind, not its shape.

## Acceptance criteria

1. Scenario 2 opened in the app shows its trolleybus link and service road as roads, with no rail and no
   sleeper (a client test on the meshes' kinds, and the `tutorial_tram_1280` capture); scenario 1 looks as
   before (`tutorial_31_doubling` capture).
2. A generator staged in Stage 2 puts its 12 masts in Stage 2 in the stage view and in the staged quantities;
   undo restores both; a mast staged on its own keeps its stage.
3. A tram design crossing a trolleybus design gets a `tram_street_crossing` with the trolleybus street's width
   (a backend test).
4. A design whose last VPI is 0.5 µm before its end exports to IFC with no segment under 1 mm, and
   `ifc.alignment_roundtrip` passes (a test).
5. Scenario 1's IFC export gives no unmapped warning for drawings; the info note is there.
6. The spacing check finds scenario 2's diamond by its kind (a test whose diamond has an unusual shape).
7. The scenario suite (`pytest -m scenario`) passes.

## Out of scope

- A one-sided crossfall for `trolleybus_road` (F305): it waits for T-262's station variables.
- Road markings, kerbs and road furniture in 3D.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply. The viewport, stage, junction, IFC and checks tests;
the scenario suite; the client suites of the viewport and the Layers panel; the captures `tutorial_tram_1280`,
`tutorial_tram_plan_1280`, `tutorial_31_doubling` and `ifc_export` on screen 0.

## Report back

Deviations first; the road presenter's design and its cost per kilometre; which crossings the family accepts;
the IFC info notes' text.

## As built (2026-12-22)

- **Roads (contract 1).**
  - `alignment.paved_widths` (new, read-only, experimental; `coypu_protocol/messages_roads.py`,
    `coypu_server/road_views.py`, `coypu_server/paved_widths.py`) gives a street's carriageway as station
    spans, each with its reach left and right of the axis. A design reads its sections' `carriageway_edge`
    points at the middle of each region; a stretch with no section, and an imported street, take the mode's
    default width: 7.0 m for a trolleybus street, 6.0 m for a service road. A rail alignment has no spans.
  - `RoadStrips` (`coypu_viewport/scene/track/road_strips.gd`) draws every trolleybus and road alignment as a
    flat strip in the road material, 5 cm above the profile, cut into 250 m chunks. Each chunk's vertices are
    relative to its first row and placed by `Origin.place`. The client only offsets the frame table's rows by
    the backend's widths. The strip of the design whose corridor surfaces are shown is hidden.
  - `TrackCorridor` draws no rails, sleepers or ballast for a street. `main.gd` draws the tracks and the
    roads by mode (`drawn_by_mode`), so the first alignment is not special.
  - The Layers panel lists the rail alignments under **Track** and the streets under **Road**, which is
    listed only when the project has a street. The tooltip "Not drawn: the view draws the project's first
    alignment." is gone: it had been stale since every design was drawn.
  - Cost: about one row a metre, so about 2000 vertices, 2000 triangles and 4 mesh instances a kilometre,
    and one `alignment.paved_widths` call per street.
- **Stages (contract 2).** `entity.set_stage` on a generator also stages its objects. A generator run gives
  its new objects the generator's stage (`placement_commands._new_row`). An object staged on its own later
  keeps its stage until the generator is staged again. It is one undo step.
- **Crossings (contract 3).** A family may list `streets:` (diamonds only, `family.streets_not_diamond`).
  `tram_street_crossing` lists `trolleybus` and `road_service`. Its second track may then be a street: the
  solver lays the tram's two rails over the street's carriageway, reaching `0.5 · width / sin(angle)` either
  side of the crossing, with no legs, no nodes and no crossing points. The width is the street's own at the
  crossing station. A road crossing a road is refused with `junction.mode_mismatch`: the family's main
  track must be a tram track, and it lays rails only on the main track.
- **IFC (contracts 4 and 5).** Horizontal and vertical segments shorter than 1 mm are merged into a
  neighbour (`alignment_export.merged_segments`). Sheets and sheet sets are skipped and not unmapped. The
  report carries `notes` and `note_refs`:
  - `ifc.drawings_skipped`: "{count} sheets and sheet sets are not written: drawings are exported as PDF and
    DXF";
  - `ifc.merged_segments`: "{count} alignment segments shorter than 1 mm are merged into their neighbours,
    so the alignments read back".

  The IFC export dialog lists the notes below the unmapped kinds.
- **Diamonds (contract 6).** `JunctionExtent.kind` carries the family kind (`check_view.junction_extents`),
  and the spacing check takes a junction as a diamond by its kind only.
- **Manual.** Chapter 32's pictures and the sentences on drawing streets, on a rule's stage and on the
  street crossing; chapter 26 (IFC, not 23, which is Measure) on the notes; chapters 03 and 14 on drawing by
  mode and on a rule's stage; en and cs.
