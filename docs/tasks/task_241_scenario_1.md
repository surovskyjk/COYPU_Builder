# T-241 — Scenario 1: doubling a section of the Kralupy line, end to end (backend, then client)

**Milestone:** P4.M4 Presentation and VR, the MVP exit (D41, scenario 1).
**Depends on:** T-244 (partial derived tracks); T-212 B (variant comparison); T-213 (reports); T-220 (drawing
sets); T-225 (work schedule); T-227 (IFC acceptance); T-228 (glTF); T-229 B (BCF export); T-231 B (the CLI
`build` and `export`). Part B also needs T-234 (presentation look) and T-239 (VR markups).
**ADRs:** 0028 (recipes, seeded ids), 0027, 0023, 0024, 0025, 0026, and Phase 3's 0015, 0018, 0020–0022.
**Estimate:** A large, L, 8–10 h; B medium, M, 5–7 h.

## Context

D41's first scenario: "From the Kralupy COYPU file: double a section of line with a station, platforms,
turnouts, crossovers, catenary and a bridge. Checks pass. Quantities, drawings and validated IFC 4.3 are
exported, the kinematics re-run, and the result is reviewed in VR." Both scenarios use open or synthetic data
only.

This task writes the scenario as a `build/1` recipe (ADR 0028), so the CLI builds it in CI and the exit gate
(T-243) can build it again in the app and compare. The recipe is the scenario's single definition: the tests,
the tutorial chapter and the headset sessions all use the project it builds.

**The stretch.** The repository's synthetic terrain (`backend/tests/fixtures/synthetic/terrain.py`) covers the
fixture's stations 12 700 to 17 500 m. Inside it lie a stop of the fixture's stops file (15 758 m) and a
place for a river bridge (about 16 700 m). The fixture has no bridge or river, so the recipe adds a synthetic existing
bridge there, and the README says so. The scenario doubles a stretch of 3 to 4.5 km that holds both, roughly
13 000 to 17 200 m. The worker sets the exact ends so that both lie on straights (T-244) and records them, and
why, in the scenario's README. No place name is needed in any file: stations are enough.

**Doubling.** The second track is a partial derived track (T-244) over the stretch, at the template's spacing,
on the side with room for it. A crossover near each end joins the two tracks. A turnout at the station leads
to a short siding. The existing track and the existing bridge keep the status `existing`. Everything the
scenario adds is `new`, so quantities price only the new work, and drawings and IFC show both.

## Parts

- **A (backend):** the recipe, its inputs, the expected results, the CI test and the real-data test.
- **B (client and docs):** the project opened in the app, a simulated VR review with one markup, and the
  tutorial chapter.

## Deliverables

- **A:**
  - `backend/tests/fixtures/scenarios/scenario_1/`:
    - `recipe.yaml`, a `build/1` recipe (contract 2);
    - `drawing_set.yaml`, a `drawing_set/1`: T-220's example set over the scenario's range, changed only where
      contract 4 needs it;
    - `items/buffer_stop_simple.yaml` and `items/shelter_simple.yaml`: two small procedural `item/1` files,
      original and `CC0-1.0` like the starter catalogue, imported by the recipe with `catalogue.import`. The
      starter catalogue has neither;
    - `expected.json` (contract 5);
    - `README.md`: what each block of steps builds, the stations chosen, and how to run the real-data build.
  - `backend/tests/fixtures/scenarios/assemble.py`: `assemble_scenario(name, dest, *, real=False) -> Path`
    (contract 1). Scenario 2 (T-242) uses it too.
  - `backend/tests/test_scenario_1.py`, marked `scenario`;
  - `backend/tests/test_scenario_1_real.py`, marked `network`, skipped when `COYPU_DATA` is unset;
  - `backend/tests/conftest.py`: registers the `scenario` marker, which is deselected unless `-m` selects it, as
    `network` and `slow` are;
  - `.github/workflows/ci.yml`: one step that runs `-m scenario` after the unit tests.
- **B:**
  - `client/tests/integration/test_scenario_1_review.gd`;
  - a tutorial chapter, "Doubling a section of line", in `docs/manual/en/` and `docs/manual/cs/`, numbered after
    the Phase 4 chapters, with screenshots made by the capture tool.

## Contract

1. **`assemble_scenario(name, dest, *, real=False) -> Path`** copies the scenario folder into `dest` and puts the
   recipe's inputs beside it. It returns the recipe's path. A recipe may only name files beside itself (ADR 0028
   §1), so the repository's fixtures are copied, never referenced.
   - **Inputs:** `kralupy_neratovice_092.coypu` and `kralupy_neratovice_092_stops.csv` from
     `backend/tests/fixtures/kralupy/`.
   - **Terrain, `real=False`:** `e2e/steps.write_synthetic_ground(path, bbox)` writes a LandXML TIN at 100 m cells, with
     a 300 m margin around the stretch's bounding box. It is imported with `import.terrain`, so every backend, the app's
     included, reads it. The scenario's ground adds a valley term under 16 500–16 900 m, so that the new bridge spans open
     ground. The README says that the valley is synthetic.
   - **Terrain, `real=True`:** the recipe's terrain step is replaced by two provider imports, the detailed
     terrain (`cuzk-dmr5g`) clipped to the box and the generic landscape (`copernicus-glo30`) around it. The
     files go to the provider cache, never into the repository.
2. **The recipe**, `schema: coypu/build/1`, in this order. Each block is a few steps; the worker writes the
   exact parameters.
   0. **Inputs of the existing line.** `design.set_line_speed` sets the design's speed to the 80 km/h band of the
      example heavy-rail pack. Its `radius.min` is 250 m, which the fixture's curves of about 300 m meet. The VPIs between
      16 281 and 16 841 m, which dip into the valley, are replaced by a bridge grade. The README records both as inputs.
   1. **Project and data:** `project.new` (EPSG:5514, base point `auto`); `import.coypu`; the terrain import;
      `catalogue.import` of the two scenario items.
   2. **The existing line:** `design.derive` on the imported alignment, status `existing`. The existing bridge as
      a structure from the synthetic catalogue (`bridge_beam_spans_max30`) over its station range on that
      design, status `existing`.
   3. **The second track:** `design.add_parallel` with `extent` over the stretch, status `new`. Sections:
      `heavy_rail_ballasted_double` on the existing design over the extent, bound to the second track, and
      `heavy_rail_ballasted_single` outside it.
   4. **Junctions:** a `heavy_rail_crossover_r300_1in9` 100 to 300 m inside each end of the extent. A
      `heavy_rail_turnout_r300_1in9` on the second track before the station, and a 250 m siding that continues
      from its diverging leg (T-187), ending at a buffer stop.
   5. **The station:** platforms by rule on both tracks, 160 m long, centred on the stop's station. One shelter
      on each platform. A stop for the second track at the same station.
   6. **Systems:** catenary by rule on both tracks over the extent plus 200 m; signals by rule at the junction
      nodes.
   7. **The new bridge:** on the second track, over the existing bridge's range plus one span at each end, from
      the same family, status `new`.
   8. **Stages:** "Stage 1": the second track, its earthworks and the new bridge. "Stage 2": the crossovers, the
      siding, the station and the catenary. Every new entity is in exactly one stage.
   9. **Rules, WBS and prices:** the built-in heavy-rail example rule pack active; the example WBS template
      (T-210) and the example price list (T-212) active.
   10. **Variant B:** `variant.create` from the main variant. In B, the platforms move 200 m towards the bridge
       and the new bridge is one span longer. Then the main variant is active again.
   11. **Kinematics:** a trainset from the catalogue (the `.coypu` file's vehicle, if it has one); then
       `kinematics.compute` on the existing design and on the second track, with the project's stops, at the
       design tier.

   **Exports:**
   - IFC 4.3 of the main variant, terrain off, validated (T-227);
   - quantities and the estimate as CSV and XLSX;
   - the comparison of the two variants as CSV;
   - the drawing set as PDF, DXF and SVG;
   - glTF;
   - BCF, with the checks' issues as topics;
   - the second track as LandXML.
3. **Checks pass.** The final `checks.run` has zero errors. The limits stay as they are: if a check still fails with
   these inputs, the worker reports it and does not loosen the limit. Each remaining warning is listed in the README with
   its reason. A warning that only real terrain raises is listed separately.
4. **The drawing set** follows T-220's series kinds, on A1 sheets, and has at least 15 sheets:
   - a cover with the legend;
   - plan sheets at 1:1000 covering the extent plus 200 m at each end (`plan`);
   - longitudinal profile sheets at 1:1000/1:100 with all seven bands, abutting, over the same range (`profile`,
     four to six sheets);
   - cross-section sheets at 1:100, every 100 m and at the structure ends (`cross_sections` with
     `include: [structure_ends]`);
   - a station detail at 1:200 (`detail` with `at: platforms`);
   - a schematic track layout;
   - a stage plan per stage at 1:5000, one sheet each, with the status conventions (ADR 0023 §5), through the
     viewport's stage filter (a second `plan` series with `per_stage`).

   That comes to about 20 to 25 sheets. Composing and writing the set stays within ADR 0023's budget.
5. **`expected.json`** records what the build must produce:
   - counts: designs, junctions, structures, objects by item, generated objects by kind, sheets, and IFC
     entities by class;
   - totals: the second track's length, cut, fill, the estimate's total for each variant, and the comparison's
     cost delta;
   - the checks' counts by severity.

   Integer counts compare exactly, and totals within 1e-6 relative, money to the cent. The file is written by
   `test_scenario_1.py --update-expected` and reviewed by hand. An unexpected change is a finding to report, as
   a golden change is.

## Acceptance criteria

**A**
1. `coypu-builder-backend build` builds the assembled recipe with exit code 0, through the CLI's in-process runner.
   It takes at most 5 min on the target PC and at most 12 min on a CI runner. Both times go in the report.
2. Every count and total in `expected.json` matches.
3. Checks: zero errors, and the warnings match the README's list.
4. Quantities:
   - the second track's length equals its own LRS length to 1e-9 m;
   - every total equals the sum of its parts within 1e-9 relative (ADR 0027);
   - the estimate's total equals the sum of its lines to the cent;
   - there are no unpriced lines;
   - the existing design and the existing bridge appear with the status `existing` and are not priced.
5. The variant comparison lists the platforms and the bridge as changed, and nothing else. Its cost delta equals
   the difference of the two estimates to the cent.
6. Drawings:
   - the set has the sheets of contract 4;
   - each PDF page carries the title block with its sheet number;
   - the DXF reopens with `$INSUNITS` in metres. The distance between the two crossover centres, measured in
     model space, equals the recipe's value within 1 mm, and in each plan viewport it measures that value
     times 1000/N within 0.01 mm of paper;
   - every SVG parses as XML;
   - the share of labels reported `unplaced` is in the report, and is under 5 %. (Amended 2026-12-19: the
     share of distinct labels, as T-220 criterion 8 measures it; the raw share is reported too.)
7. IFC:
   - the file passes T-227's three validation layers;
   - it holds one `IfcRailway`, the existing and second tracks' and the siding's alignments, two `IfcBridge`s
     with their status, and a work schedule with two tasks;
   - two exports of the same project give the same GlobalIds. Two CLI builds with the default seed and the
     same `--time` give IFC files that are byte-identical apart from the header's time stamp.
8. Kinematics:
   - both runs exist at the final revision;
   - the run on the second track stops at the station: speed 0 within 1 m of the stop's station;
   - the run on the existing design equals its run in a build of blocks 1, 2 and 11 only, within 1e-6 s at
     every sample. This proves the doubling did not move the existing track.
9. The glTF file reads back with T-192's reader, with one node per exported entity.
10. Two CLI builds with the default seed give byte-identical canonical dumps.
11. **Negative controls**, each a test that must fail as stated:
    - a price item removed from the price list gives an unpriced line;
    - a crossover moved 50 m beyond the extent stops the build at its step with `junction.outside_track`;
    - `--id-seed random` gives different dumps.
12. The real-data test, run by hand with `-m network` and `COYPU_DATA` set, builds the same recipe on provider
    terrain and writes every export into `${COYPU_DATA}/Scenarios/scenario_1/`. Its times and its warnings go
    in the report. An error is a finding.

**B**

13. The client test opens the built project. It switches to the presentation look and back, then enters VR on
    the simulated XR interface (T-237). It teleports to the platform and places one markup on the new bridge
    (T-239). The BCF export then holds a topic whose component is the bridge's IFC GlobalId.
14. The tutorial chapter walks through the recipe's blocks in the app's own tools, in both languages. It gives
    the stations used and shows at least six screenshots made by the capture tool. A reader can follow it from
    a fresh install with only the repository's fixtures.

## Out of scope

- The headset sessions and the frame-rate acceptance (T-240), and the exit report (T-243).
- Signalling logic beyond the signal objects generated by rule.
- Any real survey, operator or standard data: the rule pack, WBS template, prices and families are the
  synthetic examples.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis --extra ifc --extra xlsx --extra pdf`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- The client suite in an isolated run: `uv run python ../tools/run_client_tests.py -a tests`, and
  `check_strings.py` for new user-visible text.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.
- `uv run pytest -m scenario -k scenario_1`, then by hand on the target PC with `COYPU_DATA` set:
  `uv run pytest -m network -k scenario_1_real`.

## Report back

Deviations first; every measured time and count against its limit; the warnings and findings, each
with its severity; for real-data runs, the provider versions and the cache state.

## As built, Part A (2026-12-20)

- **Two criteria are open.** With the spec's inputs, criterion 3 gives 43 errors (F253) and criterion 6 a
  distinct unplaced share of 12.8 % (F254). Both are strict `xfail`s, with the exact errors and the unplaced
  count pinned. T-252 and T-253 close them.
- **The recipe** has 65 steps.
  - Block 0 runs after block 2's `design.derive`, since it edits that design.
  - The rule pack is made active in block 1, since blocks 5 and 6 read its limits.
  - The terrain is imported with `import.run` (`landxml-surface`).
  - Block 11 runs the trainsets the `.coypu` file brings; the catalogue's cannot run on this project.
  - The second track has no corridor of its own: the existing design's double-track section sweeps it.
- **Inputs beyond the spec:**
  - `prices.yaml`: the example list with the four prices the scenario needs;
  - `real_terrain.yaml`: the two provider imports;
  - the cross-sections' window `side_m: "13,13"`, which gives 26 sheets.
- **The random-seed control** builds blocks 1, 2, 0 and 11 only. The full recipe names the siding's leg as
  `$turnout#2`, which a random seed refuses (F261).
- **Two product fixes.**
  - `corridor_solids._lerp` blends rings of different point counts. The IFC export crashed where a fill lobe
    gains ground points between two sections (F263).
  - An import's `imported_at` comes from the document clock, which a recipe's `--time` fixes (F264).
- **Measured:** the CLI build's median is 72.6 s of 5 min on the target PC.

## As built, Part B (2026-12-21)

- **The review in the app.** `client/tests/integration/test_scenario_1_review.gd` has three cases: the
  presentation look and back, a VR teleport onto a platform of Track 2, and a markup on the new bridge that
  names the bridge's IFC GlobalId in the BCF topic and in the IFC export.
- **The built project.** `tools/write_scenario_1_sample.py` builds scenario 1 with the CLI at a fixed time,
  within 900 s, and refuses an output folder inside the repository. `tools/run_client_tests.py` builds it only
  when the selected suite needs it (`COYPU_TEST_SCENARIO_1`, within 1200 s), and `capture.ps1` builds it for a
  capture that opens it.
- **Chapter 31**, a tutorial in both languages, with seven images. A shared test helper,
  `client/tests/helpers/live_markup.gd`, aims a markup at a point in the live view.
- **Findings:** F293 (fixed in chapter 20 at the integration), F294 to F299.
