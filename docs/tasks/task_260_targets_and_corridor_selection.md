# T-260 — Section targets and picking the corridor: daylight to a chosen surface, widths and levels to targets, and selecting a corridor surface or a section part to edit it (backend, client)

**Milestone:** Phase 4, P4-9. **Depends on:** master after P4-8; lands after T-257 if both touch the regions
panel (rebase on it).
**ADRs:** 0018 (sections: amend with the target kinds of contract 1 and 2), 0019, and the ADR that defines
the client's selection (find it; amend it with the `corridor` and `structure` kinds).
**Estimate:** large, L, 9–12 h.

## Context

An audit (2026-12-21) found:

1. **Targets exist only per component and only to an alignment** (`target: <role>`, `attach: axis`;
   `coypu_design/sections/evaluate.py` `target_crossing`). The client's picker offers derived parallel tracks only,
   although the backend accepts any alignment. No point or width can target a polyline or an offset alignment, no
   level can target a profile, and the daylight always runs to the whole terrain stack's bare ground
   (`handlers.py` with `bare_ground=True`), whichever source the user would prefer.
2. **The corridor cannot be picked on the desktop.** `SelectionState` knows alignment, source, context, object and
   junction (`coypu_core/domain_mirror/selection_state.gd`); the corridor surfaces have no collision
   (`corridor_surfaces.gd`); only VR registers corridor chunks for pointing (`main.gd` `wire_xr_review`). In the
   cross-section view a hover shows a point's code and clicks do nothing.

## Deliverables

- `backend/packages/design/src/coypu_design/sections/` (schema, compile, evaluate), `coypu_kernel/terrain_surface.py`
  if the stack needs a single-source view, `coypu_server/sections.py`, `handlers.py` (daylight surface choice).
- `client/addons/coypu_core/domain_mirror/selection_state.gd` (a `corridor` kind), `client/addons/coypu_viewport/
  scene/corridor/` (pick collision per chunk, by link code), `client/addons/coypu_cross_section/` (click to select
  in the section view; a target picker for polylines, alignments, profiles and surfaces), the Inspector section
  for a corridor selection.
- Tests, goldens through `tools/make_golden.py` only (existing sections unchanged: prove it), manual chapters (EN,
  CS), ADR amendments, this spec copied to `docs/tasks/task_260_targets_and_corridor_selection.md`.

## Contract

1. **Daylight surface.** A section region has `daylight_surface`: `stack` (today's behaviour, the default), or a
   terrain source id, or a design surface id (another corridor's finished surface, for a corridor beside another).
   The region's daylight runs only to that surface; where it has no data, the side is "open" as today, with the
   reason "no data in <surface>".
2. **Point and level targets.** A component point may carry `target_offset: {to: <polyline source id or alignment
   id>, side: left|right}`: its dx becomes the horizontal distance to that line at the station (clamped by
   `min`/`max` in the component's parameters), and `target_level: {to: <alignment id with a profile, or a 3D
   polyline>}`: its dy becomes the level of the target minus the attach point's level. Points without targets
   are unchanged. When the target is missing at a station, the point keeps its untargeted value and the station
   range is reported once (`section.target_missing`, with the range).
3. **Target picker.** In the regions panel, a component's targets are chosen from the project's alignments (all,
   not only derived tracks), its polyline sources (DXF base map polylines, GeoJSON lines) and terrain or design
   surfaces, each by name.
4. **Picking the corridor on the desktop.** Each corridor chunk gets a pick shape per link code (top, formation,
   slope, ditch, berm, wall), on a dedicated physics layer, built from the chunk's mesh without a second backend
   call. A click selects `{kind: corridor, design_id, station, link_code, region_id}`; hover highlights the link's
   strip within ±10 m of the station. The selection shows in the Inspector: the region, its section, the station,
   the link code and the parameters that drive that link (from the section's compiled dependency of points on
   parameters, e.g. `fill_slope` for a slope link in fill), editable in place (writing a region override, T-257
   contract 4, or the section's parameter when the user chooses "for all regions").
5. **Picking in the cross-section view.** A click on a link or point in the cross-section view selects the same
   `corridor` selection (at the view's station) and shows the same Inspector section; the 3D view highlights it.
6. **Structures pickable.** Structure meshes get pick shapes; a click selects `{kind: structure, id}` and opens
   T-257's Structure Inspector (or the list if T-257 has not landed).

## Acceptance criteria

1. A region daylighting to a single terrain source differs from the stack where the sources differ and matches it
   where they agree (test on two synthetic surfaces).
2. A shoulder point with `target_offset` to a polyline follows it (analytic test on a polyline at a varying
   offset), clamped by its min and max; a platform edge with `target_level` to a profile follows that profile.
3. Existing sections' goldens are bit-identical.
4. In the client, a click on a fill slope in the 3D view selects the corridor at that station with link code
   `slope`; the Inspector shows `fill_slope` and editing it changes the region's override and the slope
   (gdUnit with the mock backend, through the real pick shapes).
5. A click in the cross-section view selects the same; the 3D view highlights the strip.
6. A structure click opens its Inspector.
7. A capture of a selected slope with its Inspector (on screen 0).

## Verification

Targeted backend runs of design sections, server sections and the golden tests, the cross-cutting tests
(common.md); the client viewport, cross-section and inspector tests; a capture with `COYPU_CAPTURE_SCREEN=0`.

## As built (2026-12-22)

- **Targets.**
  - A point's `target_offset` and `target_level` name a line, bound in the region's `bindings` like a role:
    an alignment id, or a context source with lines (a DXF base map's polylines; a GIS source's line
    features, without heights).
  - Each line's crossing of the section line is found once per station, before the section is placed. A section
    without point targets takes the old path, and its results are bit-identical: the five built-in sections
    on a canted, curved design with a bound parallel track and rolling ground hash the same as at `bcb391a`.
  - A missing target sets flag 64. `corridor.build` reports each run of flagged sections once
    (`section.target_missing`), and `corridor.section` notes it at its station.
- **Daylight surface.**
  - `daylight_surface` is stored only when it is not `stack`, so older files and their region rows are
    unchanged. The codec refuses an empty value and an explicit `stack`.
  - A terrain source is read alone through `TerrainStack.only` (new in `coypu_kernel`), without the stack's
    bare-ground filter.
  - A design surface is that design's built `top`, read across its sections. A design not built yet holds no
    data, and the side is open with `section.no_surface_data`.
- **`section.targets`** (new, read-only, experimental) lists the alignments, the line sources and the surfaces
  for the regions panel. `section.list` gives each section's point and level target names.
- **Driving parameters.** `corridor.section` gives `link_parameters` per link, from
  `coypu_design.sections.drivers`:
  - a link's points' expressions and those of the points it hangs from, back to the axis;
  - for a daylight link, its rule (a fill slope by `fill_slope`, a cut slope by `cut_slope`);
  - closed over the parameters those name.

  At `bcb391a` the built-in sections' slopes are literals, so their slopes have no driver there. T-257's
  parameterised built-ins give them one, under the same names. At integration a daylight link reads its side's
  rule (T-257's `left:` and `right:` blocks), the shared rule where the side has none, and a cut's bench and a
  fill's toe ditch name their own values.
- **Picking.**
  - Pick shapes are made lazily, the first time a ray comes near a chunk, on physics layer bit 20, from the
    mesh arrays the client already keeps (`PickBodies`).
  - Where `top` and another code hold the same face, within 0.15 m along the ray, the other code wins.
  - The station and offset come from the chunk's UVs at the hit.
  - The region id is found among the regions the corridor editor reads (`design.get`) after each build.
  - The context picker takes pick sources (`ContextField.add_pick_source`); `main.gd` adds the corridor's and
    the structures'. One ray serves all of them, and the nearest hit wins.
  - The hover strip is drawn only while the corridor editor is set up, once a frame at most.
- **The Inspector.** `CorridorInspectorSection` shows the region, section, station and link, and a field per
  driving parameter.
  - *This region only* writes the region's `parameter_overrides` through `section.assign`, T-257's path.
    Typing the section's own value removes the override.
  - *Every region of this section* sends `section.update_parameters` for a project section. A built-in
    section cannot change, so there it overrides every region that uses it.
  - Either way, the corridor is built again.
- **Structures.** A click selects `{kind: structure, id}`. T-257's `StructureEditor.edit_structure(id)` opens
  its Inspector when it is there. At `bcb391a` the Structures section lists only the picked structure's row.
  At integration the click calls `edit_structure(id)`; the picked structure's section is wired as a design's is
  (`attach_section`), and the Inspector's rebuild keeps an edit of the structure it shows and opens its form there.
- **Mirrored sections.** On a section whose other track lies on the right (T-261), a point's horizontal target
  side turns with its component.
- **Regions panel.** Only the target picker was added: a row per line name, *Daylight to*, and every alignment
  in a role's list. T-257 owned the overrides.
- **The selection.** `SelectionState` gains the kinds `corridor` (with its detail) and `structure`. No ADR
  defined the selection, so ADR 0026 §3 records it beside the picking rule.
- **Capture.** `client/tools/capture/scenarios/corridor_pick_1280.json` (`double_track_section` with
  `pick_slope`) copies the double-track section into the project with its fill slope made `fill_slope`. It
  then picks a left fill slope and saves `corridor_pick_slope`: the manual's `34-selected-slope.png` (chapter 34 at integration: T-261 holds 33).
