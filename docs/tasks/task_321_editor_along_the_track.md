# T-321: The section editor along the track

**Milestone:** Phase 4, interface. **Depends on:** T-180, T-264; written beside T-320, against its contract 2 to 7. **ADRs:** 0018, 0019.
The user wants to set a predefined section's parameters and change them gradually over some distance, without writing a file.

## Contract, in this order (cut from the end)

1. **Three ways for one value.** Under a region, each parameter reads *From the section*, *Same along the region* (today's override) or
   *Changes along the track*. The third opens a small table: station, value; add, delete, and *Add at the cursor*. It is sent as
   `parameter_profiles` of `section.assign` (T-320): `{name: [{station, value}]}`. One change is one history entry.
2. **Seen while edited.** Above the table a small graph shows the value over the region, with its points, the shared cursor and the curves
   as shaded ranges. A point can be dragged along the station and in value; the numbers follow. The value at the cursor is shown.
3. **Change it from here to there.** One command on a parameter asks *from*, *to*, *over how many metres* and *back again after*, and
   writes the points. The start is the cursor.
4. **Named groups, not a list of 40 names.** The parameters stand in groups with plain names: *Track*, *Ballast bed*, *Two tracks*,
   *Formation*, *Slopes and ditches*, *Other*. The group comes from one table in the client; an unknown parameter goes to *Other*.
   Each has a plain title beside its name in the file and, where the section gives one, its source. A search field finds both.
5. **The ballast bed at a glance.** In *Two tracks* and *Ballast bed*: *One bed*, *Two beds* or *By the spacing*, with *over … m* for the
   change (`bed_split`); *Welded rail* yes or no (`welded_rail`); and a line that says which shape the cursor's station has and why, from
   the values the backend gives (basic, widened, widened and raised; radius 350 m; anchors needed).
6. **The cross-section shows it.** At the cursor the panel draws the station's own shape, names each area under the pointer with its size
   in m², and says when the shape is in the middle of a change.

## Limits

The client computes no geometry (ADR 0001): linear interpolation of a table for the graph is allowed, everything else comes from the
backend. A section without the new parameters shows no empty group. A backend without `parameter_profiles` is not supported.

## Acceptance criteria

1. Unit tests per point with a stand-in backend; one live test (skipped with a clear reason until T-320 is merged) that makes two beds out
   of one over 50 m with real clicks and finds the change in the cross-section.
2. Pictures at 1280 × 800 and 1920 × 1080 in English and Czech, nothing cut off.
3. Chapter 22 (en, cs) with one worked example each: a wider crown over 30 m, and two beds that part before a station.

## As built

- **Where.** `client/addons/coypu_cross_section`: `parameter_groups.gd` (search and named groups, shared by the region and by the section's
  own form), `region_parameters.gd` (the three ways, one row per parameter), `profile_editor.gd` (table), `profile_graph.gd` (graph),
  `change_along_dialog.gd` (*from here to there*) with its arithmetic in `change_along.gd`, `bed_glance.gd` (the bed's choice and its shape),
  `section_values.gd` (reading and writing values with their unit, linear interpolation), `section_parameter_groups.gd` (the one table of
  groups and plain titles).
- **The three ways** are a small menu under each value. The table replaces the one value and the other way round, in one
  `section.assign`, so a parameter is never in both and one change is one history entry. A refusal stands under its own row.
- **Edits are steps, not lists.** An edit is a step done on the regions the document has when its turn comes, one after another. A region
  is held by its extent and section, not by its place. Any change of the document that touches the regions, an undo or another
  connection's edit, is read first, and each edit asks for the present regions itself, since an undo's event may still be on its way. If
  the region is gone, a message says so and nothing is written. A click finishes typing first; a redraw stores nothing and keeps the text.
- **The table** sorts by station. Two points typed at one station go to the backend as they are, and its refusal stands under the row.
  Each table opens and folds by itself.
- **The graph** starts on the points with a margin; *Whole region* shows the full length. Curves are shaded from the design's elements.
- **The dialog** takes `+5 cm`, `-5 cm` and `+5 %` as differences and `= -5 cm` as a value; it refuses what is not clear. Without *Back
  again* the new value holds until one ramp length before the table's next point, then goes to that point's value. *Split here* and
  *Join here* drop the points up to the first that already has the new state.
- **Values at the cursor** come from the backend: `parameters` of `corridor.section` at that station, asked for once and shared with
  the cross-section panel. With the cursor elsewhere the region's start is shown.
- **Computed values** (not in the contract). T-320's sections hold up to 74 parameters, of which some 20 are intermediate results. Those stand
  folded under *Computed values* of their group; a changed one comes out of the fold, and the search finds them all.
- **The bed's shape** is read from the eased `wider_*` and `higher_*` at the station, so a run-out is named with its centimetres, both in the
  Inspector and in the cross-section's footer. The radius is the backend's `curve_radius_m`; the anchors come from `radius_anchor_*`.
- **Two fields of `corridor.section`** (not in the contract, since the client computes no geometry): `areas`, the shape's named areas each
  with its outline and size, and `curve_radius_m`, 0 on straight track. `coypu_server/section_areas.py` makes the areas.
- **The cross-section** tints the area under the pointer and names it; a point near the pointer keeps its own name above. The footer
  says which of the region's values are changing at the station. A part of a common bed is named with the whole.
- **The Inspector** (`coypu_shell`) keeps a section marked `KEEP_META` over a rebuild for the same subject, so the focus, the fold, the graph's
  zoom and an open dialog stay.
- **Pictures**: scenarios `section_tables_1280`, `_cs_1280`, `_1920` and `_cs_1920`; they need T-320's backend.
