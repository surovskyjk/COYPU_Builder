# Scenario 1: doubling a stretch of line

The recipe `recipe.yaml` (`coypu/build/1`, ADR 0028) doubles a stretch of the repository's single-track fixture. It
adds a second track with two crossovers, a turnout and a siding, a station with two platforms, the catenary and the
signals, and a new bridge beside the existing one. It then sets up the stages, the WBS, the prices and the drawing
set, and a variant B. It ends with the kinematics. T-241 specifies it. `test_scenario_1.py` builds it with the CLI
and checks what the build writes.

Every input is synthetic or a repository fixture: the track fixture's `.coypu` file, the example catalogues, rule
pack, WBS template and drawing set, a price list with made-up prices, and a synthetic ground. Stations are absolute
metres along the existing track, unless a station is said to be on the second track or the siding.

## Building it

`assemble.py` puts the recipe's inputs beside it, since a recipe names only files beside itself:

```powershell
# from backend/
uv run python -c "import sys; sys.path.insert(0, 'tests'); from pathlib import Path; from fixtures.scenarios.assemble import assemble_scenario; print(assemble_scenario('scenario_1', Path('<an empty folder>')))"
uv run coypu-builder-backend build <the printed recipe> -o <folder>/scenario_1.coypub --time 2026-12-19T12:00:00
```

The exports go to `exports/` beside the recipe. The test runs with `uv run pytest -m scenario
tests/test_scenario_1.py`. `--update-expected` writes `expected.json` again.

### On real terrain

`test_scenario_1_real.py` builds the same recipe with the synthetic ground replaced by the two provider imports
of `real_terrain.yaml`: the detailed terrain (`cuzk-dmr5g`) clipped to the stretch's box, and the generic
landscape (`copernicus-glo30`) 2000 m around it. It downloads them into the providers' cache, so it is marked
`network` and runs only by hand, on the data machine:

```powershell
$env:COYPU_DATA = '<your data folder>'
uv run pytest -m network tests/test_scenario_1_real.py -s
```

It writes every export into `${COYPU_DATA}/Scenarios/scenario_1/`. Without `COYPU_DATA` it is skipped.

## The blocks

The spec's blocks run in its order, with two moves: block 0 edits the existing design, so it runs after block 2's
`design.derive`, and the heavy-rail rule pack is made active in block 1, since the platform and catenary rules of
blocks 5 and 6 read its limits.

| Block | Steps | What it does |
|---|---|---|
| 1 | 5 | `import.coypu` (the alignment, its trainsets and runs), the ground, the two items, and the rule pack |
| 2 | 3 | `design.derive` of the existing track (status `existing`); the existing bridge, status `existing` |
| 0 | 14 | the existing line's inputs, below |
| 3 | 3 | the second track over the extent; the sections; the second track's speed |
| 4 | 6 | two crossovers, the turnout, the siding, its section and the buffer stop |
| 5 | 4 | the two platforms by rule, and a shelter on each |
| 6 | 3 | the catenary of each track and the signals, by rule |
| 7 | 1 | the new bridge |
| corridors | 2 | the corridors of the existing design (which carries the double-track section) and of the siding |
| 8 | 4 | the two stages, and every entity the recipe makes in one of them |
| 9 | 5 | the WBS template, the price list, and the drawing set, defined and generated |
| 10 | 6 | variant B: the platforms 200 m towards the bridge, and the new bridge one span longer |
| 11 | 2 | the kinematics of the existing design and of the second track |
| results | 7 | variant B's corridors and quantities, the base's quantities, and the checks |

The exports: IFC 4.3 of the base variant (terrain off, validated), the quantities and the estimate as CSV and XLSX,
the comparison of the two variants as CSV, the drawing set as PDF, DXF and SVG, glTF, BCF with the checks' issues
as topics, and the second track as LandXML.

### Block 0: the existing line's inputs

- **Speed:** `design.set_line_speed` 80 km/h on the existing design (and on the second track in block 3): the
  example pack's 80 km/h band, whose `radius.min` of 250 m the fixture's curves of about 300 m meet.
- **Profile:** the fixture's VPIs at 16 381, 16 501, 16 601, 16 681 and 16 741 m dip into the valley. Their
  vertical curves are removed first (radius `null`), then the VPIs themselves, last first, since a VPI deleted
  first leaves its neighbours' curves overlapping. The VPIs at 16 281.45 m (180.32 m) and 16 841.50 m (175.17 m)
  then join in one straight grade, the bridge grade, and each gets a vertical curve of radius 4000 m.

## The stations, and why

- **Extent of the second track: 13 200 to 17 400 m.** Both ends lie on straights of the existing track (13 041.7
  to 13 889.7 m and 17 198.0 to 17 653.3 m), so the parallel track starts and ends with no curve to offset, and
  the crossovers stand on straight track. The range with 200 m at each end, 13 000 to 17 600 m, is where the
  single-track section, the catenary of the existing track, the corridors, the drawing set and the ground lie.
- **Second track:** `design.add_parallel` at 4.0 m on the left (`side: 1`). Its own stations start at 13 200 m and
  end at 17 400.111 m. The existing stop at 15 758 m maps to 15 749.015 m on it.
- **Crossovers:** at 13 300 m (towards rising stations) and 17 300 m (towards falling stations, so the hand is
  `right`), 100 m inside each end of the extent, on the straights above.
- **Turnout and siding:** the turnout at 15 400 m on the second track, before the station, on the straight from
  14 786.8 to 16 011.2 m. The siding continues from its diverging leg for 250 m, falling 0.625 m, and ends at a
  buffer stop at 248 m on the siding.
- **Station:** the stop at 15 758 m (from the `.coypu` file). The platforms are 160 m long and centred on it:
  15 678 to 15 838 m on the existing track (right side) and 15 669.015 to 15 829.015 m on the second track (left
  side). A shelter stands on each, at the stop, 3.7 m from the track axis. The stop of the second track's run is
  at 15 749.015 m, with a 30 s dwell.
- **Bridges:** the existing bridge spans 16 640 to 16 760 m on the existing track, across the valley. The new
  bridge, on the second track, spans 16 608.837 to 16 789.048 m: the existing bridge's range mapped to the second
  track (16 638.837 to 16 759.048 m) and one 30 m span more at each end.
- **Variant B:** the platforms 200 m towards the bridge (15 878 to 16 038 m, and 15 869.015 to 16 029.015 m on
  the second track), and the new bridge to 16 819.048 m.

## The ground

The ground is synthetic: the repository's analytic surface (`fixtures/synthetic/terrain.py`) as a LandXML TIN at
100 m cells, with a 300 m margin around the box of 13 000 to 17 600 m. A valley is cut into it, so that the
bridges span open ground. The valley is synthetic too: a raised-cosine trough 12 m deep at the existing track's
point at 16 700 m, falling to nothing 200 m either side along the track's heading there, so it lies under 16 500
to 16 900 m.

## The checks

The final `checks.run` has no warning and no info. It does have 43 errors, all of which the spec's inputs or the
products' current rules give. The limits are unchanged, so the test of zero errors is kept as a strict `xfail`.
The other check tests pin the counts below.

| Check | Count | Where, and why |
|---|---|---|
| `cant_deficiency.max` | 13 | PIs 2, 4, 5, 8, 9, 10, 11, 12 and 14 of the existing track and PIs 1, 2, 3 and 5 of the second: 132 to 252 mm against 130 mm. The fixture has no cant, and 80 km/h on curves of about 300 m needs more than the pack's cant ramp allows on the fixture's transitions. An input (block 0's speed). |
| `drainage.gradient` | 12 | the existing track, both sides: the formation is flatter than 2 ‰ for 366 to 1055 m, against 200 m. The fixture's own profile is flat there, and the bridge grade replaces the dip. An input. |
| `track_spacing.min` | 7 | each crossover's connecting leg against both tracks, the turnout's diverging leg against the second track and the siding, and the siding against the second track (1.8 m where it leaves). The spacing check does not leave out a track's own junction legs. A product's rule. |
| `element_length.min_straight` | 6 | the fixture's short straights (16.41, 4.54 and 3.36 m on the existing track, 3.47 m copied to the second) and each crossover's 2.99 m straight between its two turnouts, against 20 m. The fixture's geometry and the catalogue crossover. |
| `element_length.min_curve` | 3 | the fixture's short arcs (3.51 and 19.94 m on the existing track, 19.86 m on the second), against 20 m. The fixture's geometry. |
| `clash.objects` | 1 | the existing and the new bridge overlap by 2.0 m: the family's deck is 9 m wide and the tracks are 4 m apart. The spec's inputs. |
| `clearance.gauge` | 1 | the buffer stop stands inside the siding's gauge at 247.8 m, as a buffer stop does. A product's rule. |

The earthworks checks of the second track, the junction legs and the siding report `checks.corridor_not_built`:
the existing design's double-track section sweeps the second track's earthworks.

On real terrain the ground under the corridors changes, so the earthworks and drainage checks may report other
values. The real-data test prints its checks.

## The drawings' labels

The set places 1799 labels and leaves 448 unplaced (19.9 %). 183 of those are cross-section table points that
coincide with a placed one, so 265 distinct labels are unplaced (12.8 %), against the spec's bar of 5 %. By sheet
kind: the cross-sections 372 (their point tables, with both tracks' points in one window), the plans 54 (the key
points and elements of the fixture's short straights and arcs at 1:1000 and 1:5000), the profile bands 21 and
the schematic 1. The bar is kept, so its test is a strict `xfail`; `expected.json` pins the unplaced count.

## What the scenario adds or changes, and why

- `prices.yaml`: the example price list (T-212), unchanged, with four more prices: the two items, which the
  starter catalogue lacks, and the side slopes and the ditches, which the example leaves unpriced on purpose.
  Without them the estimate has unpriced lines.
- `drawing_set.yaml`: the example set (T-220) with every sheet on A1, the stage plans at 1:5000, no extension
  (the set is generated over 13 000 to 17 600 m), and a cross-section window of 13 m each side, which holds both
  tracks and fits nine sections on a sheet. It gives 26 sheets.
- The terrain is imported with `import.run` (`landxml-surface`), the method a terrain file is imported with.
- Block 11 runs the trainsets the `.coypu` file brings. The catalogue's trainset of the same vehicle cannot run
  there (`no vehicle of the project can run`), so it is not created.
- `kralupy_neratovice_092_stops.csv` is put beside the recipe as the spec asks. The stops the runs use come from
  the `.coypu` file, and the second track's stop from block 11.
- The full recipe names the siding's leg with `$turnout#2`, which needs a seeded build. So `--id-seed random` is
  tested on the reduced recipe (blocks 1, 2, 0 and 11), as is the existing design's run.
