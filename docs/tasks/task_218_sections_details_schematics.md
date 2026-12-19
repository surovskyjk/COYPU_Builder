# T-218 — Cross-section sheets, details and the track schematic (backend)

**Milestone:** P4.M1 Drawings. **Depends on:** T-215 (A and B), T-216 B (labels, dimensions); Phase 3: T-179
(sections, sweep), T-187 (the derived network), T-195 (structures), T-197 (platforms); T-211 A for the section
`areas` (a plain dependency: T-211 A lands in P4-2, before this task).
**ADRs:** 0023 (§4 cross-section, detail, schematic), 0018 (codes, daylight, areas), 0020 (§4, the derived
network).
**Estimate:** Part A medium, M, 6–8 h; Part B medium, M, 6–8 h.

## Context

A drawing set needs cross-sections at regular stations, details of places that a 1:1000 plan cannot show, and a
schematic of the track layout. The sections and the network already exist in the backend. Part A draws sections in
a grid on a sheet, at one transform, so a DXF viewport shows them at true scale. Part B reuses the plan and section
composers for details, and draws a schematic with no model space.

## Parts

- **A**: the `cross_section` view: the grid, the sections by link code, the ground, the point table, the areas.
- **B**: the `detail` view with callouts on its parent; the `schematic` view and its layout.

## Deliverables

- **A — `coypu_drafting/views/cross_section.py`** (`CrossSectionComposer`, registered as `cross_section`); its
  layers and label templates in the neutral style; the `DrawingView`'s section members in
  `coypu_server/drawing_context.py` (sections from the sweep cache, by station).
- **B — `coypu_drafting/views/detail.py`** (registered as `detail`), **`views/callouts.py`**,
  **`views/schematic.py`** (registered as `schematic`) and **`schematic_layout.py`**; the schematic symbols in the
  neutral style; the network and platform members of the `DrawingView`.
- **Tests:**
  - A: `backend/tests/test_drafting_cross_sections.py`;
  - B: `test_drafting_details.py`, `test_drafting_schematic.py`.
- **Docs:** `drawings.md` gains the three views.

## Contract

1. **A — The `cross_section` viewport.**
   - Target: `Stations(alignment_id, stations)`, or `AlignmentRange` with the option `spacing_m`, which gives the
     stations whose displayed chainage is a multiple of it (`displayed_grid`).
   - Options: `extra_stations`, `include` (a subset of `structure_ends`, `region_changes`), `cell_mm` (`[w, h]` or
     automatic), `side_m` (`[left, right]`, the width shown; default the sections' extents plus 2 m),
     `point_table` (bool), `areas` (bool).
   - Stations are sorted and merged within 0.5 m.
2. **A — The grid.**
   - Sections fill the frame in station order, down each column from the top, columns left to right.
   - An automatic cell is the widest section plus 4 m wide, and its height range plus 3 m tall, at the viewport's
     scale. A point table and an 8 mm title are added, and both sizes are rounded up to 5 mm.
   - The stations that do not fit give `drawing.sections_overflow {first_station, count}`; T-220 puts them on the
     next sheet.
3. **A — One transform.**
   - The whole grid is one model region: a section is seen looking towards increasing station, so a point at offset
     y (left positive, ADR 0018) is drawn at `x = −y`.
   - Each section is placed at its cell's offset in model metres (`cell paper offset · N / 1000`), relative to its own
     datum. So one viewport transform at scale N (vertical equal to horizontal) shows every cell, and a DXF viewport
     measures every section at true scale (T-219 A).
   - A cell's datum is its lowest height minus 1 m, rounded down to a whole metre, labelled with `label.datum`.
4. **A — Content of a section** (from the same `CrossSection` values `corridor.section` sends):
   - `xsec.ground`: the ground samples, broken where a sample has no ground;
   - `xsec.link.<code>`: the design's links by link code, each code on its style layer (fallback `xsec.link`), the
     slopes to the daylight points included;
   - `xsec.axis`: a vertical line at y = 0 and a marker at the design height;
   - coded points: a short tick at each point;
   - title: `label.xsec_title` (`{station}` as chainage, `{section}`, `{region}`) above the cell;
   - a structure section (flag 32): `label.xsec_structure` (`{kind}`, `{name}`) and no earthworks;
   - a section with no ground (flag 1): `label.xsec_no_ground`.
5. **A — The point table and areas.**
   - Under each section, two rows, `band.offset.title` and `band.height.title`, with vertical texts at each coded
     point's x: its offset and height.
     - Points too close for their text are left out in the order daylight, then formation edges, then the rest by
       growing |y|.
     - Each left out is reported in `unplaced` as `xsec:<station in mm>:<code>`.
   - Cut and fill: polygons between the ground and the section's top surface, hatched `cut` and `fill`, with
     `label.xsec_areas` (`{cut}`, `{fill}`). The numbers are the section's `cut_area` and `fill_area`, and the polygons
     drawn have exactly those areas.
   - Each section's `areas` (T-211 A) is outlined on `xsec.area.<code>` and labelled
     `label.xsec_layer_area` (`{code}`, `{area}`).
6. **A — Dimensions** in a cell resolve `TrackPoint(s = the cell's station, y, h)` through T-216 B's engine.
7. **B — The `detail` viewport.**
   - Options: `base: plan|cross_section`, `label` (such as "A"), `parent: {sheet_id, viewport_id} | None`.
   - Target: a `WorldBox` for a plan detail, a `Stations` with one station for a section detail.
   - It is composed by the plan or cross-section composer at its own scale. Its keys are the parent's (the
     tolerances never depend on scale, T-216 A contract 3), so the DXF writes shared geometry once.
   - Layers whose `max_n` hides them on the parent (bearers, rails) appear.
   - A title `label.detail_title` (`{label}`, `{scale}`) sits above its frame.
8. **B — Callouts.**
   - A plan detail's box is outlined on its parent viewport; a section detail is marked as a cut line across the
     track at its station, with arrows.
   - Each callout has `label.callout` (`{label}`), plus `{sheet}` when the detail is on another sheet.
   - Details are listed in `set_layout` by parent, so a parent recomposes when its details change.
9. **B — The `schematic` viewport** (paper only, not to scale).
   - Target: `NoTarget`.
   - Options: `mode` (default `heavy_rail`), `reference` (a design id; default the longest design of the variant in
     that mode, ties by lineage), `min_gap_mm` (12), `lane_mm` (10), `show` (`junctions`, `platforms`,
     `track_names`).
   - The layout (`schematic_layout.py`, pure and deterministic), from the derived network's nodes and links:
     1. each node's abscissa is its station projected on the reference track (kernel projection);
     2. paper x is proportional to the abscissa, then a forward pass keeps `min_gap_mm` between successive x, then
        everything is scaled to the frame's width. When it cannot fit at `min_gap_mm`, it gives
        `drawing.schematic_crowded`, and the gaps shrink evenly;
     3. lanes: the reference track is lane 0. The other tracks are taken in order of their first abscissa, ties by
        lineage. Each takes the nearest free lane on the side it leaves its parent (left of the reference is up) that
        no other track uses over an overlapping x range;
     4. a track is a horizontal line in its lane between its end nodes' x. A turnout is a diagonal between its legs'
        lanes over half of `min_gap_mm`.
   - Symbols `schematic.turnout`, `schematic.crossing`, `schematic.buffer_stop`.
   - Labels, through the placer:
     - `label.schematic_junction` (`{name}`, `{station}` as the junction's displayed chainage);
     - platforms as rectangles beside their lane on their side, with `label.schematic_platform` (`{name}`, `{from}`,
       `{to}`);
     - track names at the left ends.
10. **B — Another variant's sheet** (F194; added 2026-12-18).
    - `sections.corridor_design` reads the clearances of the sheet's own variant, not the active one's.
    - A section sheet of another variant is drawn with that variant's clearances and is served from the cache
      as the active variant's is.

## Acceptance criteria

1. **A — Geometry.**
   - Every drawn point's model position equals `(−y, H − datum)` plus its cell's offset, with y and H from
     `corridor.section`, within 1e-9 m.
   - Cells do not overlap and lie inside the frame (1e-9 mm).
   - The grid is filled in station order, down each column.
2. **A — Areas.** On 50 stations of Kralupy's corridor, transitions included, the cut and fill polygons' areas equal
   `cut_area` and `fill_area` within 1e-9 relative, so the drawing and the volumes agree. A layer area
   equals its record's area.
3. **A — Point table.**
   - Every offset and height text equals its point's value in the style's format.
   - No two texts overlap, and every one left out is reported.
4. **A — Stations.** `spacing_m` gives `displayed_grid`'s stations; `structure_ends` adds the bridge's ends exactly.
5. **A — Flags.** A structure section and a no-ground section are drawn as contract A4 says.
6. **A — Budget.** An A1 sheet of 20 sections at 1:100 composes in at most 1 s with the sweep cached (measured,
   reported).
7. **B — Details.**
   - A 1:200 detail of a turnout draws the same points as its 1:1000 parent for every shared key, plus the bearers.
   - The callout on the parent is the detail's model box mapped by the parent's transform within 1e-9 mm.
   - A detail on another sheet names that sheet.
8. **B — Schematic.** For Kralupy's network with a second track and two crossovers:
   - every link is drawn once;
   - the nodes' x order equals their abscissas' order;
   - every turnout's diagonal joins its legs' lanes, and no two tracks share a lane over overlapping x;
   - a second run gives the same drawing.
9. **B — Labels.** A junction's chainage text equals the style's format of `displayed_station` at its station.
10. **B — Crowding.** 40 junctions in 200 m on an A3 give the crowding issue and no overlapping symbols.
11. **B — Another variant.** A section sheet of a variant that is not active shows that variant's clearances, and
    a second compose of it is a cache hit.
12. **Mutants:**
    - A: sections drawn at `x = +y` (mirrored); cut and fill polygons down to the formation instead of the top
      surface; a cell datum not rounded;
    - B: lanes chosen without the overlap check; x positions in link order instead of abscissa order; a detail
      discretised at a tolerance that depends on its scale.

    Each must be killed by a named test.

## Out of scope

- Cross-sections across several tracks' corridors in one cell beyond what the sweep gives; structure sections drawn
  from the structure's own profile (later).
- A schematic with signals, routes or interlocking data.
- Generating the section, detail and schematic sheets of a set (T-220).

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.

## Report back

Deviations from the contract first, each with its reason; files changed outside the deliverables;
each acceptance criterion with its evidence (a test name or a measured number); the composition times
against ADR 0023's budgets; the mutant table.

## As built, Part A (2026-12-18)

The review accepted these readings of the contract:

- The point table keeps the daylight points first, then the formation edges, then the rest by |y|.
- The cut and fill polygons are bounded by the top surface, the earthwork datum.
- Of two stations within 0.5 m, the named one wins. The automatic cell size is taken over all stations.
- A cold cache is evaluated in one batch on the worker thread. Its cost grows with the number of stations (F196).
- List options also accept comma-separated text on the wire. `section_missing` is reported off the track too.
- The profile (T-217) and the cross-section share one `cut` and one `fill` hatch, with the pen
  `profile_cut_fill`.
- A section sheet of another variant reads the active variant's clearances (F194); contract 10 fixes it in
  Part B.

## As built, Part B (2026-12-19)

The review accepted these readings of the contract:

- A symbol's name may be dotted, for symbols only.
- Bearers have `max_n` 500 in both styles, so they are hidden on plans coarser than 1:500, as contract 7
  presupposes.
- The section functions take a `variant_id` that defaults to the active variant. A section sheet of another
  variant uses that variant's clearances (F194).
- `layout_digest` gains `details`; `content_key` is unchanged.
- The schematic's budget is the plan sheet's 2 s (ADR 0023 §11, amended 2026-12-19).
- The schematic and a plan of another variant still draw the active variant's junctions (F220, T-250 contract 8).
