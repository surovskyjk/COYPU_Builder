# T-216 — Plan views and annotation: content by layer, status conventions, labels, chainage and dimensions (backend)

**Milestone:** P4.M1 Drawings. **Depends on:** Part A: T-215 A, and T-215 B for the server's `DrawingView` (batch
P4-2 lands it first). Part B: T-216 A.
**ADRs:** 0023 (§4 plan, §5, §6, §7), 0015 (chainage breaks, D42), 0018 (point and link codes), 0020 (junction
components), 0022 (items, anchors), 0001.
**Estimate:** Part A high, L, 8–10 h; Part B high, L, 8–10 h.

## Context

The plan is the sheet most of a set is made of, and annotation is what turns a picture into a drawing. Part A draws
the plan's content by layer at true geometry and applies the status conventions (D51) to every view. Part B builds
the annotation that every view shares: label placement, chainage with breaks, curve data, the north arrow and
scale bar, match lines, and the dimension engine with `drawing.pick`.

## Parts

- **A**: the `plan` view; corridor feature lines and terrain contours in `coypu_design`; the optional `drawing`
  member of `item/1`; status conventions; layer, status and stage filters.
- **B**: label placement completed; chainage, curve data and object labels; north arrow, scale bar, match lines;
  dimensions; `drawing.pick`.

## Deliverables

- **A — `coypu_drafting/`:** `views/plan.py` (`PlanComposer`, registered as `plan`), `views/plan_layers.py`,
  `status.py`, `filters.py`; the plan layers and symbols in `catalogue/drawing_style_neutral.yaml`.
- **A — `coypu_design/`:**
  - `sections/lines.py`: `feature_lines(sections, frames, point_codes) -> dict[str, tuple[np.ndarray, ...]]`;
  - `analysis/contours.py`: `contours(heights, box, interval_m, step_m) -> tuple[Contour, ...]`;
  - `placement/item.py`: the optional `drawing` member of `item/1` (contract A7).
- **A — `coypu_server/drawing_context.py`:** the plan members of the `DrawingView`.
- **B — `coypu_drafting/annotate/`:** `labels.py` (completed), `candidates.py`, `chainage.py`, `curves.py`,
  `objects.py`, `sheet_marks.py`, `match_lines.py`, `dimensions.py`, `pick.py`; the label templates and dimension
  style in the neutral style.
- **B — `coypu_design/alignment/chainage.py`:** `displayed_station(breaks, s)`, moved from
  `coypu_server/design_commands.py`, which imports it from here (a minimal edit).
- **B — `coypu_server/drawing_views.py`:** `drawing.pick`.
- **Tests:**
  - A: `backend/tests/test_drafting_plan.py`, `test_drafting_status.py`, `test_feature_lines.py`,
    `test_contours.py`, `test_item_drawing_member.py`;
  - B: `test_drafting_labels_full.py`, `test_drafting_chainage.py`, `test_drafting_curve_labels.py`,
    `test_drafting_sheet_marks.py`, `test_drafting_match_lines.py`, `test_drafting_dimensions.py`,
    `test_drawing_pick.py`.
- **Docs:** `drawings.md` gains the plan view, status conventions, annotation and dimensions; `placement.md` the
  `drawing` member; `sections.md` feature lines; the protocol page for `drawing.pick`.

## Contract

1. **A — The `plan` viewport.**
   - Target: `AlignmentRange` or `WorldBox`.
   - Options: `contour_interval_m` (0: none), `base_map` (bool), `context` (a subset of `buildings`, `vegetation`,
     `water`), `corridor_codes` (default: the style's `plan.corridor_codes`).
   - The model frame is the project CRS (E, N) in metres.
2. **A — Orientation and fit.**
   - `north_up`: θ = 0. `Angle(d)`: θ = d.
   - `along_alignment`: θ = −atan2(ΔN, ΔE) of the chord from P(s_from) to P(s_to), so the range runs left to right.
   - `model_origin`: the centre, in the rotated frame, of the bounding box of the range's centreline. For a
     `WorldBox`: its centre.
   - A range that does not fit its frame gives `drawing.viewport_overflow {fits_to}`: the largest `s_to` that fits,
     found by bisection to 0.1 m. The content is still drawn.
3. **A — Culling and keys.**
   - Items are chosen by their bounding box against the frame's model footprint plus 5 mm of paper. They are not
     clipped (T-215 contract 3).
   - Along-track lines are cut at absolute stations that are multiples of 100 m. A piece's key is
     `<layer>:<lineage>:<code>:<start station in mm>`.
   - Lines are discretised at a fixed model tolerance, never one that depends on the viewport's scale: chord sag at
     most 2 mm, segments at most 5 m, element boundaries always vertices.
   - So the same piece has the same key and the same points in every viewport of every sheet, and the DXF writes it
     once (T-219 A).
4. **A — Content by layer** (style layer names; each item carries the entity's `status`, `stage` and id):
   - `track.axis`: the centreline of every track design in the box, from the kernel's evaluation;
   - `track.rail`: the two running edges at y = ±gauge/2 through the track frames, cant applied as
     `coypu_kernel.lrs.frames` does (the style's `max_n` hides them at small scales);
   - `corridor.<point code>`: `feature_lines` of the corridor's swept sections for each code, and
     `corridor.daylight` from the daylight points. A line breaks where its code is missing, and at sections flagged
     no ground (1) or structure (32);
   - `junction.rail.<role>` for the solver's `RAIL_ROLES` (stock, switch_blade, closure, crossing_nose, wing, check,
     through) and `junction.bearer` (each `Bearer(s, y_centre, length, width, angle_rad)` as a rectangle in the main
     track's LRS), from the junction solve;
   - objects:
     - an item with `drawing.plan_symbol` gives a paper `Symbol` at the object's plan position, rotated by its
       heading, on the item's `drawing.layer` (default `object`);
     - any other item gives the convex hull of its mesh's vertices projected to plan, a model `Path`;
   - `structure.<kind>`: deck and tunnel edges along the track (a tunnel in the style's hidden line type), wall faces,
     and piers and abutments as the convex hulls of their parts;
   - `terrain.contour` and `terrain.contour_index` (every fifth) when `contour_interval_m` > 0. The grid step is the
     larger of the terrain's cell and 0.5 mm of paper. Above 10⁶ grid cells the step grows and the issue
     `drawing.contours_coarsened` is given;
   - `basemap`: an `Image` of the base map over the box at 8 px per paper mm, at most 4 096 × 4 096 px
     (`drawing.basemap_capped`); `context.<kind>`: the context outlines in the box.
5. **A — Filters** (`filters.py`, for every view kind): layers by glob; statuses; `StageFilter` `only` (that
   stage) or `up_to` (that stage and every earlier one, in the variant's stage order). An entity with no stage
   passes `up_to`, and fails `only`.
6. **A — Status conventions** (`status.py`, applied by the composer to every view's model items):
   - `existing`: the style's colour, the width times `width_factor` (never below the thinnest pen);
   - `new`: the layer's own pen;
   - `modified`: the layer's pen and markers;
   - `to_be_removed`: the style's line type and colour, and crosses.

   Markers are paper `Symbol`s along the path after the transform: every `marker_spacing_mm`, the first at half the
   spacing; one at the middle of a shorter path. A marker's key is the path's key plus its index.
7. **A — The `drawing` member of `item/1`** (optional; existing files and their hashes unchanged):
   `drawing: {plan_symbol, layer, label}`. `label` is a template over `name`, `item` and the object's parameters
   (used in B). A symbol the style lacks gives `drawing.plan_symbol_unknown` at compose time (the DXF writer owns
   `drawing.symbol_unknown`).
8. **B — Label placement, completed.**
   - Obstacles: placed label boxes; paths on `protect` layers (mapped to paper); dimensions; symbols (markers, the
     north arrow, the scale bar); the title block and revision table; the frames of other viewports.
   - `point_candidates(anchor, gap)`: eight positions in the order NE, NW, SE, SW, E, W, N, S.
   - `line_candidates(path, at, side, gap, step)`: parallel to the path's tangent at `at`. The rotation is normalised
     to (−90°, 90°], so text reads from the left or from below. The preferred side first, then the other, then shifted
     along the path by ±1, ±2 and ±3 steps.
   - Leaders: a request with `leader` and no free candidate tries 3, 6 and 9 mm from its anchor in the eight
     directions, with a leader line to the box's nearest corner. The line crosses no protected path and no box.
   - A uniform grid of 10 mm cells serves the overlap tests. Keys are unique per sheet; a duplicate is a programming
     error and asserts.
9. **B — Chainage** (every chainage on a drawing goes through the design's breaks, D42):
   - Major ticks every `major_m` (style, default 100 m) with a label, minor ticks every `minor_m` (default 20 m)
     without; their stations from `displayed_grid`.
   - Ticks cross the axis, with lengths in paper mm. Labels use `label.chainage` (`{station}`), perpendicular to the
     axis, beyond the tick on the left of increasing station, then the right (priority 10).
   - At a break: a tick with `label.chainage_break` (`{back} = {ahead}`).
10. **B — Curve data**, from the bands' horizontal rows (T-175) over the range:
    - an arc: `label.arc` (`{radius}`, `{length}`) at its middle, outside the curve (priority 20);
    - a transition: `label.transition` (`{a}`, `{length}`) (priority 20);
    - each element boundary: a short tick across the axis and `label.key_point` (`{kind}`, `{station}`), with
      leader (priority 30). The kind names (`key_point.ts` and so on) are style templates, so they can be
      translated.
11. **B — Objects.** An object whose item has `drawing.label` is labelled at its position (priority 50,
    `point_candidates`, leader allowed).
12. **B — North arrow and scale bar** (a sheet annotator):
    - When the sheet has a plan or plan-detail viewport and the template has the slot, the north arrow is drawn in
      the slot, rotated by the first such viewport's θ. Every other plan viewport with a different θ gets its own
      12 mm arrow in its top-right corner.
    - The scale bar is for the first plan viewport's N. Its length L is the largest of {1, 2, 5}·10ᵏ m that fits the
      slot. It is cut into five segments (four for 2·10ᵏ), alternately filled, with labels at 0, the middle and L,
      and `label.scale` (`1:{n}`).
13. **B — Match lines.**
    - A plan viewport with an `AlignmentRange` gets a match line at `s_from` (or `s_to`) when another sheet of its
      set has a plan viewport on the same alignment whose range ends (or starts) there within 1e-6 m (from
      `set_layout`).
    - The line is perpendicular to the axis, across the frame, on `annotation.match_line`, with
      `label.match_line` (`{station}`, `{sheet}`) at priority 5.
    - A range end with no neighbour gets none.
14. **B — Dimensions** (`annotate/dimensions.py`):
    - Kinds:
      - `linear_horizontal`, `linear_vertical`: the distance projected on the viewport's paper axes;
      - `linear_aligned`: the true distance in the view frame;
      - (Amended 2026-12-16: the names the sheet rows store, `coypu_document.sheet_rows.DIMENSION_KINDS`, and no
        short forms.)
      - `radius`: the radius of the element at an anchor's s;
      - `angle`: three anchors (the vertex first), in degrees;
      - `offset`: the perpendicular offset of the second anchor from the first anchor's track;
      - `station`: the displayed chainage of an anchor, a tick and a leader label.
    - Anchors resolve against the current document:
      - plan: a `TrackPoint` is the world point of (s, y) on its track's frames;
      - profile: (s, h, or the design height when h is None);
      - cross-section: (y, h) in the cell of station s (T-218 A uses this resolver);
      - a `WorldPoint` is itself.
    - An anchor whose track is gone, or whose s lies outside it, draws nothing and gives
      `drawing.dimension_anchor_lost {dimension}`.
    - Values are computed in model metres (float64); a profile's vertical distances are divided by the
      exaggeration. They are formatted by the style; a `text` override replaces the value, and `<>` inside it stands
      for the value.
    - Geometry in paper:
      - extension lines from `ext_offset_mm` past the points to `ext_beyond_mm` beyond the dimension line;
      - the dimension line at `offset_mm`, positive to the left of p1→p2;
      - the style's terminator (`tick`, `arrow`, `dot`);
      - the text centred above the line and turned with it, moved outside with a short leader when it does not fit.
    - Dimensions are drawn before labels and are obstacles for them. Their keys are `dim:<viewport>:<id>`.
15. **B — `drawing.pick`** (read): `{sheet_id, viewport_id, x_mm, y_mm, snap, radius_mm = 2}` →
    `{anchor, snapped, paper}`.
    - It reads the composed sheet from the cache only. A sheet never composed, or edited since, is refused with
      `E_NOT_FOUND` (`drawing.pick_not_composed`). (Amended 2026-12-16.)
    - It maps the point to the model through the viewport's transform.
    - It snaps within `radius_mm` of paper to the composed items: a `vertex`, a `key_point` or a `line`.
    - When a track axis lies within 20 mm of paper, it answers a `TrackPoint` on the nearest track, projected by the
      kernel; otherwise a `WorldPoint`.
    - `snapped` says which snap was taken, or `none`; `paper` is the snapped point. T-221 B builds dimensions from it.

## Acceptance criteria

1. **A — True geometry.** On Kralupy's design:
   - every `track.axis` vertex lies on the kernel's centreline within 1e-6 m, and the chord sag measured at 10×
     density is at most 2 mm;
   - key points are vertices;
   - on a straight without cant the running edges are the gauge apart within 1e-9 m, and with 150 mm of cant
     gauge·cos(roll) apart.
2. **A — Keys.** Two overlapping plan viewports (1:1000 and 1:500, two orientations) give bit-identical points for
   every key they share.
3. **A — Orientation.** In an `along_alignment` strip on a straight the axis is level on paper within 1e-9 rad, and
   the strip's centre lies at the frame's centre within 1e-6 mm.
4. **A — Junctions and objects.**
   - Rail vertices equal the solver's within 1e-9 m, and bearer rectangles have their length and width within
     1e-9 m.
   - An object with a plan symbol is drawn at its position (1e-9 m) and heading (1e-12 rad).
   - An object without one is drawn as a hull equal to one computed independently in the test (1e-9 m).
5. **A — Feature lines.** Every vertex equals its section point's world position within 1e-9 m. A missing code and
   a structure-flagged section split the line.
6. **A — Contours.** On a synthetic plane H = aE + bN + c, every vertex satisfies the plane within 1e-9 m, and the
   contours are `interval / |∇H|` apart within 1e-6 m.
7. **A — Status and filters.**
   - Each status gets the style's colour, width and line type.
   - Markers lie at the specified spacing within 1e-9 mm.
   - The status filter hides statuses, and `only` and `up_to` select the stages as contract A5 says.
8. **A — Overflow.** An over-long range reports `fits_to` within 0.1 m, and a range ending at `fits_to` fits.
9. **A — Items.** Every catalogue item keeps its hash; an item with a `drawing` member loads and round-trips.
10. **B — Placement.** On Kralupy plan sheets at 1:1000 and 1:500, and on 200 seeded synthetic sheets:
    - no two label boxes overlap (1e-9 mm);
    - no label box and no leader crosses a protected path;
    - every label lies inside its frame;
    - a second run gives the same placement.
11. **B — The unplaced share** on the budget sheet (criterion 18) is at most 5 % of its labels, and is reported.
12. **B — Chainage.**
    - The tick stations equal `displayed_grid`'s.
    - Every chainage text equals the style's format of `displayed_station(s)`, and a break shows its back and ahead
      values.
    - The km 13.100 tick lies at the kernel's point for its absolute station within 1e-9 m.
13. **B — Curve data.** R and A equal the bands' rows; key-point ticks lie at the element boundaries within 1e-9 m.
14. **B — Sheet marks.**
    - The scale bar's paper length is L·1000/N within 1e-9 mm, and L is the largest that fits.
    - The north arrow's rotation equals θ within 1e-12 rad.
15. **B — Match lines.** Two sheets with abutting ranges each show a match line at the shared station, at the same
    world points (1e-9 m), naming each other's number. An unmatched end shows none.
16. **B — Dimensions.**
    - A `linear_aligned` dimension between two world points 123.456 m apart reads "123.456", and is 123.456 mm long on
      paper at 1:1000 (1e-9 mm).
    - `linear_horizontal` in a rotated viewport measures the projection; `radius` equals the element's radius.
    - A point 3.5 m off a track gives an `offset` of 3.500 (1e-9 m).
    - After an edit that moves the track 1 m sideways, a dimension on `TrackPoint`s follows it and one on
      `WorldPoint`s does not.
    - A lost anchor gives the issue and no geometry.
17. **B — Pick.**
    - Picking at a key point's paper position answers `key_point` and a `TrackPoint` whose s is the key point's
      station within 1e-6 m.
    - Picking in empty space answers a `WorldPoint` that maps back to the click within 1e-6 mm.
18. **Budget** (ADR 0023 §11), measured and reported: an A1 plan sheet at 1:1000 over 1 km of double track with its
    corridor, two turnouts and 50 objects composes with all annotation in at most 2 s (A's content alone: 1.2 s).
19. **Mutants:**
    - A: an `along_alignment` angle with the wrong sign; pieces cut at stations relative to the viewport; `existing`
      drawn with the layer's own pen; `up_to` that leaves out its own stage;
    - B: chainage labels from absolute stations, ignoring breaks; an overlap test on unrotated boxes; a dimension
      measured in paper mm; a match line drawn with no neighbour.

    Each must be killed by a named test.

## Out of scope

- Slope hatching between crest and toe lines in plan, contour labels, curve tables (later).
- Object symbols as model-space blocks in the DXF (they are paper items here).
- The profile, cross-section, detail and schematic views (T-217, T-218); placing dimensions in the client (T-221 B).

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
