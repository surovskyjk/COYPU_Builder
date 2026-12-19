# T-217 — Longitudinal profile views with bands, continued across sheets (backend)

**Milestone:** P4.M1 Drawings. **Depends on:** T-215 (A and B), T-216 B (labels, chainage, dimensions); Phase 3:
T-175 (the bands), T-137 (the ground profile), T-195 (structure spans).
**ADRs:** 0023 (§4 profile, §6), 0015 (VPIs, chainage breaks), 0018 (cut and fill).
**Estimate:** high, L, 8–10 h.

## Context

A longitudinal profile shows the ground and the design heights along a track at a vertical exaggeration, with the
vertical alignment's data labelled, and bands of numbers underneath on the same station axis. All of it exists as
backend data: the vertical evaluation, the ground profile, and the bands that `alignment.bands` sends (T-175). This
task draws it as the `profile` view, and continues a profile across sheets.

## Deliverables

- **`coypu_drafting/views/profile.py`** (`ProfileComposer`, registered as `profile`) and **`views/bands.py`**; the
  profile layers, band rows and label templates in `catalogue/drawing_style_neutral.yaml`; the profile keys in
  `coypu_drafting.formats.LABEL_FIELDS`.
- **`coypu_server/drawing_context.py`:** the profile members of the `DrawingView`: the design's vertical evaluation,
  the bands over a range (`coypu_design.alignment.bands`), the ground profile, and the structure spans.
- **Tests:** `backend/tests/test_drafting_profile.py`, `test_drafting_bands.py`,
  `test_drafting_profile_continuation.py`.
- **Docs:** `drawings.md` gains the profile view and its bands.

## Contract

1. **The `profile` viewport.**
   - Target: `AlignmentRange`. `scale_n` is the horizontal scale and `vertical_n` the vertical one.
   - Options:
     - `datum_m` (default automatic);
     - `bands`: the rows in order, default `stations`, `horizontal`, `cant`, `gradient`, `ground`, `design`,
       `difference`;
     - `ground` and `cut_fill` (bool, default true);
     - `grid`: `{major_m: 100, height_step_m: auto}`;
     - `header_mm` (default 40).
2. **Layout of the frame.**
   - A header column of `header_mm` at the left holds the band titles and the height scale.
   - The rest is split into the profile area on top and the band rows below it, each row the style's height for it.
   - The model region covers the profile area only; the bands are paper items.
3. **The model frame** is `(s − s0, (H − H_datum) · Nh / Nv)` with `s0 = s_from` (ADR 0023 §4), and the transform maps
   (0, 0) to the profile area's bottom-left corner. θ is 0.
   - The automatic datum is the lowest ground or design height in the range, minus 2 m, rounded down to a whole metre
     (to 5 m when Nv ≥ 500).
   - Heights above the area's top give `drawing.profile_overflow` and are still drawn.
4. **Model content** (each item keyed as in T-216 A contract 3, with the profile's lineage and range):
   - `profile.design`: the design height H(s) from the kernel's vertical evaluation, vertical curves included, with a
     chord sag of at most 1 mm in true height;
   - `profile.ground`: the ground profile at 1 m, broken over no-ground spans;
   - `profile.tangent`: the VPI tangent polygon, in the style's dashed line type, and a VPI marker symbol at each VPI;
   - `profile.structure`: bridge spans as a deck line with their ends, tunnels as their outline in the hidden line
     type, with `label.structure` (`{kind}`, `{name}`, `{from}`, `{to}`);
   - `profile.cut` and `profile.fill`: the regions between ground and design, hatched by the style. They are split at
     the exact crossings, interpolated linearly between samples;
   - `profile.grid`: vertical lines at displayed chainage multiples of `major_m`, and horizontal lines every
     `height_step_m` (automatic: the smallest of 1, 2, 5, 10 m that keeps the lines at least 10 mm apart).
5. **Annotation** (paper items and label requests):
   - **VPIs**: `label.vpi` with `{station}`, `{height}`, `{radius}`, `{tangent}`, `{ordinate}`, above the design line
     with a vertical leader (priority 10).
     - The values come from the bands: a parabola or circle row gives `T = (s1 − s0) / 2` and `f = T² / (2R)`.
     - A VPI with no curve prints its station and height only (`label.vpi_plain`).
   - **Grades**: `label.grade` (`{grade}` in ‰, `{length}`) along each grade, turned with its exaggerated slope
     (line candidates, priority 20).
   - **The height scale**: ticks and heights in the header at every `height_step_m`, and `label.datum` (`{datum}`).
   - **Chainage**: ticks along the profile area's bottom edge, from T-216 B's chainage rule.
6. **Bands**, one row each, its title from `band.<row>.title` in the header. Values come from the same rows
   `alignment.bands` sends (T-175), through the `DrawingView`:
   - `stations`: the displayed chainage at every tick row (100 m) and every element boundary, as vertical text;
   - `horizontal`: the curvature diagram.
     - A baseline at mid-height; a right curve steps up and a left curve down by 0.35 of the row height; transitions
       are linear ramps.
     - R and A are written inside an element that is wide enough for its text, and otherwise left out and reported;
   - `cant`: the cant diagram, scaled so the largest |D| in the range is 0.35 of the row height; D written on each
     plateau;
   - `gradient`: one cell per grade (‰ and length) and per vertical curve (`R = …`), separated at their bounds;
   - `ground`, `design`: the height at every tick, as vertical text;
   - `difference`: design minus ground at every tick, signed; blank where there is no ground.

   A vertical text closer than its height plus 0.5 mm to the previous one in its row is left out and reported in
   `unplaced` with the key `band:<row>:<station in mm>`. Band texts never overlap.
7. **Across sheets.**
   - A profile viewport draws `[s_from, s_to]` only. A range wider than the profile area at Nh gives T-216 A's
     `drawing.viewport_overflow` with `fits_to`.
   - When the set has a profile viewport on the same alignment that continues it (from `set_layout`), the ends carry
     `label.continued_to` and `label.continued_from` (`{sheet}`).
   - Each sheet keeps its own datum and labels it.
8. **Dimensions** in a profile resolve `TrackPoint`s as (s, h or the design height), through T-216 B's engine.

## Acceptance criteria

1. **Model frame.** At 100 stations, the design line's model y equals `(H(s) − H_datum) · Nh / Nv` within 1e-9 m,
   with H from the kernel, and x equals `s − s0` within 1e-9 m.
2. **Paper.** 100 m of station spans 100 mm at Nh = 1000, and 1 m of height spans 10 mm at Nv = 100 (1e-9 mm).
3. **VPIs.**
   - The labelled height is the VPI's height.
   - T and f equal the analytic values for the VPI's grades and radius within 1e-9. For a parabola, T = R·|g₂ − g₁|/2
     with the grades as ratios.
4. **Bands.**
   - Every band value equals the `alignment.bands` row at that station, in the style's format.
   - Every station text lies at its station's x within 1e-9 mm.
   - No two band texts overlap, and every text left out appears in `unplaced`.
5. **Cut and fill.** The hatched areas, in true metres (exaggeration undone), equal ∫max(ground − design, 0) ds and
   ∫max(design − ground, 0) ds over the same samples within 1e-9 relative. Their boundaries meet at the crossings.
6. **Structures.** A bridge's span ends lie at its s₀ and s₁ within 1e-9 m.
7. **Continuation.**
   - A 3 km profile on two sheets of a set gives the notes with each other's number.
   - With equal datums the two sheets' design lines meet at the shared station within 1e-9 m; with different datums
     each sheet labels its own.
8. **Datum.** The automatic datum is a whole metre at least 2 m below the lowest height. Heights above the area give
   the overflow issue.
9. **Budget.** A 1 km profile at 1:1000/1:100 with all seven bands on an A1 composes in at most 1 s (measured,
   reported).
10. **Mutants:** a tangent length of R·Δg (the half left out); band stations from absolute stations, ignoring breaks;
    the difference row as ground minus design; cut areas measured in exaggerated units. Each must be killed by a
    named test.

## Out of scope

- A mass haul diagram, superelevation diagrams beyond the cant band, and a speed band (later).
- Profiles of several tracks in one viewport.
- Generating the profile sheets of a set (T-220).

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

## As built (2026-12-18)

The review accepted these readings of the contract:

- Bands are spaced by their text boxes. Hidden lines are dashed.
- Heights are labelled at their steps, and each VPI has its label.
- Styled frames come from one registry.
- `profile_bands_dropped` reports the bands a sheet leaves out. The `viewport_overflow` sentence says "view".
- The profile and the cross-section (T-218 A) share one `cut` and one `fill` hatch, with the pen
  `profile_cut_fill`, and one `label.datum`.
