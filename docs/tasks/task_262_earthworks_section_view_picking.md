# T-262 — Earthworks, the cross-section and picking after P4-9: a broken fill slope, station variables in sections, structures in the cross-section, terrain that hides a pick (backend, client)

**Milestone:** Phase 4, fix rounds. **Depends on:** batch P4-9 on master (T-257, T-260, T-261).
**ADRs:** 0018 (sections and corridors), 0029 (structures), 0001 (the client and backend split).
**Estimate:** medium to large, M–L, 7–9 h.

## Context

Building a real asset pack outside the repository, and the reviews of T-257 and T-260, found these gaps.

1. **No broken fill slope (F331, the part T-257 left).** A high fill is often built steeper at the top and
   flatter below a break, without a berm. `fill:` has `slope`, berms (`berm_width`, `berm_every`) and a toe
   ditch (T-257), but no break.
2. **A section cannot change shape with the curve (F331).** A formation that is roof-shaped on the straight
   is often one-sided in a canted curve, falling to the low side. Points on the `track` plane rotate with the
   cant's roll, but no expression can tell which side is low, so a section cannot switch its shape.
3. **The cross-section view draws no structure (F348).** At a station inside a bridge, tunnel or wall,
   `corridor.section` sets `FLAG_STRUCTURE` and the view
   (`client/addons/coypu_cross_section/cross_section_view.gd`) says so in its footer but draws nothing of the
   structure.
4. **Terrain does not hide a pick (F345).** A click in 3D can select a corridor surface or structure under
   the terrain, because the terrain takes no part in the pick's nearest-hit comparison
   (`client/addons/coypu_viewport/scene/pick/`).
5. **Unmet targets reach no panel (F346).** `corridor.build`'s `section.target_missing` ranges (T-260) show
   only as the cross-section footer's note at one station.
6. **No capture fixture has a fill (F350).** Kralupy on the synthetic coarse surface is in cut at every probed
   station, so `corridor_pick_1280` falls back to a cut slope and no capture shows a fill.
7. **The corridor surface chunks may end with an empty chunk (F316)**, as the track chunks did before F279.

## Deliverables

- `backend/packages/design/src/coypu_design/sections/` (schema, evaluate, the daylight), with tests
  (contracts 1 and 2); `docs/data-contracts/sections.md`; ADR 0018 or 0029, amended.
- `backend/packages/server/src/coypu_server/` where `corridor.section` builds its reply (contract 3), and
  `corridor.build`'s reply or the checks (contract 5); the protocol DTOs and the generated docs.
- `client/addons/coypu_cross_section/cross_section_view.gd` (contract 3); the pick code under
  `client/addons/coypu_viewport/scene/pick/` and the terrain it asks (contract 4); the checks panel or the
  corridor editor (contract 5).
- A synthetic fixture with a fill, and the `corridor_pick_1280` capture scenario (contract 6).
- `backend/packages/design/src/coypu_design/sections/surfaces.py` or its chunker, if contract 7 finds the
  defect.
- Manual chapters 19 and 34 (en, cs).

## Contract

1. **Broken fill slope.** `fill:` (shared, `left:` or `right:`) takes two optional members: `break_height`
   (a length expression) and `lower_slope` (a slope ratio, as `slope`).
   - Where the fill is higher than `break_height` below the daylight's start, the slope runs at `slope` down
     to the break, then at `lower_slope` to the ground. Lower, the fill is one slope, as today.
   - Both or neither must be given. With berms (`berm_every`) as well, the file is refused with a keyed error
     naming the side (a new key under `section.*`, with its English row).
   - The lower part is a `slope` link; `link_parameters` names the parameter that drives it (for example
     `fill_lower_slope`), so T-260's picking edits it.
   - A section without the members gives the same geometry, bit for bit (the golden tests prove it).
2. **Station variables.** Section expressions can read three read-only names at the evaluated station:
   - `cant_side`: +1 where the left rail is higher, −1 where the right rail is, 0 with no cant;
   - `curve_side`: +1 in a left-hand curve or its transition, −1 in a right-hand one, 0 on a straight;
   - `cant_m`: the applied cant in metres, signed as `cant_side`.
   - A parameter may not take one of these names (a keyed error). The sweep's quiet test keeps its stations:
     the variables change only where the cant or the curvature changes, which are kept stations already.
   - The built-in sections do not use them; their geometry is unchanged.
3. **Structures in the cross-section.** `corridor.section` at a station inside a structure also returns the
   structure's outline in the section plane: one closed polygon per structure part (deck, walls, lining,
   backfill), each with its structure id, family, part name and material code. The view draws them filled
   with the material's hatch or tint and lists them in its legend. A click on one selects the structure, as a
   3D pick does (T-260).
4. **Terrain hides a pick.** A ray that hits the terrain before a corridor surface, a structure or an object
   selects nothing behind it. The terrain's own hit is not selectable. With the terrain's layer hidden or its
   opacity below 50 %, the terrain hides nothing.
5. **Unmet targets listed.** Each `section.target_missing` range of the last build is an issue in the checks
   report (its design, station range, the target's name and the region), shown in the Issues panel like any
   other check, so a click goes to its first station.
6. **A fixture with a fill.** A synthetic surface or a synthetic design (in
   `backend/tests/fixtures/synthetic/`) gives `corridor_pick_1280` a station in fill; its picture shows a fill
   slope picked.
7. **No empty corridor chunk.** Check `chunk_count` for a corridor a hair longer than a chunk; if the last
   chunk can be empty, fix it as F279 was fixed.

## Acceptance criteria

1. A section with `break_height: 4 m` and `lower_slope: "1:2"` gives, at a 7 m fill, a slope 1:1.5 for 4 m and
   1:2 below it, on each side that has the rule; a 3 m fill is one slope. Mutants (no break; the slopes
   swapped) fail a test.
2. `break_height` with `berm_every` on the same side is refused with the new key, naming the side.
3. A test section whose formation edge uses `cant_side` is one-sided in a canted curve and roof-shaped on the
   straight; `cant_side`, `curve_side` and `cant_m` read right in both hands of curve and on a straight.
4. The built-in sections and every golden file are unchanged (`tools/make_golden.py` shows no change).
5. `corridor.section` inside a bridge and inside a tunnel returns closed outlines with ids and materials; the
   view draws them (a client test and a capture picture), and a click on one selects the structure.
6. A client test: a ray over a corridor surface buried under the terrain selects nothing; with the terrain
   hidden, it selects the surface.
7. A region whose target does not cross gives one issue per range in `checks.issues`, listed in the panel.
8. `corridor_pick_1280` shows a fill slope picked; no capture reaches a host other than loopback.
9. Contract 7 is answered: a test proves no empty chunk, with the fix if one was needed.

## Out of scope

- Cut slopes with a break (a later task, if a pack asks for it).
- Curve-dependent widening of the formation by a rule (the station variables let a pack write it).
- Structures in the sheets' cross-section views (T-263 draws them in plan; the drafting section view is
  later).

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply. The section, sweep, corridor and checks tests; the
golden tests; the client suites of the cross-section view, picking and the checks panel; the captures
`corridor_pick_1280` and `structures_authoring` on screen 0 (`COYPU_CAPTURE_SCREEN=0`).

## Report back

Deviations first; the new keys; the station variables' names as built; the pick change's cost per click; the
fixture chosen for contract 6; contract 7's answer.

## As built (2026-12-22)

- **Broken fill slope.**
  - A fill rule (shared, or a side's) takes `break_height` and `lower_slope`, both expressions. Only one of them
    is refused with `section.fill_break_pair`, both together with `berm_every_m` with `section.fill_break_berms`;
    each names the side (`shared`, `left` or `right`).
  - A fill higher than the break is two `slope` links: the upper at `slope` down to the break, the lower at
    `lower_slope` to the ground. A lower fill is one slope at `slope`. Blending and the transition check mix the
    break as they mix berms.
  - `drivers.py` drives the first slope link by the fill slope and the break height, and the second by the
    lower slope and the break height, so a pick on either shows the parameter that shapes it.
  - A section without the members takes the old path; `make_golden.py` changes no golden file.
- **Station variables.**
  - The names are `cant_side`, `curve_side` and `cant_m` (`schema.STATION_NAMES`). `cant_side` is the sign of
    the track plane's roll where the cant is not zero (1: the left rail higher), so it follows `lrs.frames`;
    `curve_side` is the sign of the curvature, 0 below `CURVATURE_EPS`; `cant_m` is the cant in metres with the
    sign of `cant_side`.
  - A parameter with one of the names is refused with `section.station_name`.
  - The compiler records the names a section's expressions read (`Section.station_names`), and
    `station_names_of` adds those its region overrides read. A region that reads none is resolved once, as
    before. One that reads them is resolved per distinct triple; the template key holds the triple, the cant
    rounded to 1e-6 m, and the sweep's frame fingerprint ends with it. Where no station is given (the
    parameter form, `resolve` without one) the three are 0.
  - The built-in sections read none of them, and the sweep's quiet test keeps its stations.
- **Structures in `corridor.section`.**
  - `coypu_design.structures.outline.section_parts` gives the parts the section cuts, each a `SectionPart`
    (part name, material, ring in `(offset, height)`). The server's `structure_views.section_structures` turns
    them into `SectionStructureDTO {id, name, kind, family, part, material, polygon}` in
    `CorridorSectionResult.structures` (default empty), only for shown structures whose range holds the station.
  - Parts: a bridge's `deck`, a `pier` within half its width of its station, an `abutment` within its
    thickness (`ABUTMENT_THICKNESS_M`); a bored tunnel's `lining` (the family's face, as the family gives no
    thickness); a cut-and-cover box's `roof`, `floor`, `wall.L`, `wall.R` and the `backfill` up to the ground; an
    underpass's `deck` and `floor`; a noise wall's `panel`; a retaining wall's `wall`. A culvert and a portal's
    headwall give none. Materials are `concrete` and `backfill`.
  - The cross-section view draws them first, filled with a tint per material and the concrete hatched, lists
    `name: material` rows in a legend at the lower left (each fitted with an ellipsis), and a click on a part
    (after the links) emits `structure_clicked`, which the corridor editor hands to the structure editor's
    `select_structure` (renamed from `_select_structure`), as a 3D pick does.
  - A part that holds one of the section's rail heads encloses the track (a bored tunnel's lining, the family's
    face): it is drawn as a thick outline without fill or hatch, so the track inside shows, and it is named by a
    click within 10 px of its outline only. The first capture filled the lining and hid the track; this rule
    came from that picture.
  - The capture `structures_authoring` gains `section_shots` (`{station, shot}`): after its placements it builds
    the design's corridor and shows the cross-section panel at the existing bridge (16 700 m) and in the placed
    tunnel (17 500 m), `structures_section_bridge` and `structures_section_tunnel`, each checked to draw parts
    and a legend.
- **Terrain hides a pick.** `TerrainOcclusion` (`client/addons/coypu_viewport/scene/pick/terrain_occlusion.gd`)
  walks the ray over each loaded terrain tile's 129 × 129 grid (a cell walk, `Geometry3D.ray_intersects_triangle`
  on the tile's own two triangles per cell), skipping a tile whose height range the ray misses.
  `ContextField.set_terrain_occlusion` gives it to the picker, and a hit further than the terrain's plus 0.3 m is
  dropped; the terrain itself is never selected. It hides only while the terrain layer is visible with an
  opacity of at least 0.5. The cost per click is a median of 0.48 ms for a 470 m oblique ray over nine tiles
  (the test's budget is 2 ms). X-ray picking and the VR pointer's `pick_ray` are not occluded.
- **Unmet targets in the checks.** `earthworks.target_missing` (warning, no limit, value the range's length in
  metres) gives one issue per run of sections missing one target, split by region, with `design`, `target` and
  `region` (1-based) and the run's first and last station. `CrossSection.missing_targets` keeps the names a
  section missed. Without a corridor the check reports nothing. `check_view.message_of` formats a message
  without a limit. The Issues panel lists them under "Unmet section targets"; a click goes to the first station.
- **The fill fixture.** `backend/tests/fixtures/synthetic/fill_valley_tin.xml` (25 kB), written by
  `fill_valley.py` beside it from `tools/make_synthetic_terrain.py`: that tool's coarse surface with a valley
  7 m deep across the corridor, 600 m long from the straight's start (station 14 787 m), with ramps 50 m long.
  `corridor_pick_1280` imports it in place of the coarse TIN, so its first probe with a fill side gives a fill
  slope picked.
  `test_fill_valley_fixture.py` checks that it regenerates byte for byte and that 15 100 is fill on both sides.
- **Contract 7.** The defect was real: a corridor 250 m + 1e-7 m long gave a second chunk with no triangle,
  because the last section merges with the 250 m grid station. `surfaces.chunk_count` now folds a last chunk that
  holds no pair's middle into the one before (`test_corridor_chunk_tail.py`).
