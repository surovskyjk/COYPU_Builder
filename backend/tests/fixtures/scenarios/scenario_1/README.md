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
| 0 | 25 | the existing line's inputs, below |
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

- **Speed:** `design.set_line_speed` 70 km/h on the existing design (and on the second track in block 3). It is
  the highest of 80, 70 and 60 km/h at which every curve the second track follows meets `cant_deficiency.max`
  with a cant within `cant.max`, `cant_ramp.max_gradient` over its transitions and `cant_excess.max` at
  `x_min_speed_kmh`. At 80 km/h PIs 11 and 12 need more cant than their transitions take at 2 ‰.
- **Cant:** `design.edit` `set_cant` on the existing design, which the second track takes its cant from. Each
  curve's cant is the least, in 5 mm steps, that the product's checks accept at 70 km/h, found by building and
  reading the issues: PI 4 30 mm, PI 10 25 mm, PI 11 60 mm and PI 12 65 mm. PI 5 takes 5 mm, the most its 3.33 m
  transitions allow at 2 ‰, so its deficiency stays a condition of the existing line. Every other curve needs
  none.
- **Geometry:** the existing design is adjusted at its PIs 13 and 14, which the second track follows, so that
  every element there is 20 m or more on both tracks (T-252). The fixture has a 3.36 m straight between them and a
  19.94 m arc at PI 13. The adjustment moves the existing track by 10.7 mm at most, measured every 0.25 m along
  it; PIs 12 and 15 and every other element stay as they are, but for the straights' lengths either side.

  | PI | Moved | Radius (m) | Transitions (m) |
  |---|---|---|---|
  | 13 | 12 mm west, 2 mm south | 1703.3 to 1503.3 | 26.12 and 26.12 to 40.45 and none |
  | 14 | 27 mm west, 3 mm north | 500.7 to 526.1 | 50.01 and 50.01 to 41.05 and 41.85 |

  The straight between them is then 20.02 m (20.10 m on the second track) and PI 13's arc 20.41 m (20.33 m).
  Neither radius needs cant at 70 km/h (38 and 110 mm of deficiency without it).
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
  buffer stop. The siding is 249.99999999999517 m long, and the recipe places the buffer stop at 250 m: placement
  takes a station up to 1e-6 m past a track's end as the end (T-254), so it stands at the siding's end. Its body
  starts there and reaches 1.3 m beyond the end, so the siding's gauge ends at the buffer stop.
- **Station:** the stop at 15 758 m (from the `.coypu` file). The platforms are 160 m long and centred on it:
  15 678 to 15 838 m on the existing track (right side) and 15 669.015 to 15 829.015 m on the second track (left
  side). A shelter stands on each, at the stop, 3.7 m from the track axis. The stop of the second track's run is
  at 15 749.015 m, with a 30 s dwell.
- **Bridges:** the existing bridge spans 16 640 to 16 760 m on the existing track, across the valley. The new
  bridge, on the second track, spans 16 608.837 to 16 789.048 m: the existing bridge's range mapped to the second
  track (16 638.837 to 16 759.048 m) and one 30 m span more at each end. Each deck reaches 4.5 m on its outer
  side and 1.975 m towards the other track, midway between the tracks less 25 mm (`deck_left_m` on the existing
  bridge, `deck_right_m` on the new one), so the two decks are 50 mm apart.
- **Variant B:** the platforms 200 m towards the bridge (15 878 to 16 038 m, and 15 869.015 to 16 029.015 m on
  the second track), and the new bridge to 16 819.048 m.

## The ground

The ground is synthetic: the repository's analytic surface (`fixtures/synthetic/terrain.py`) as a LandXML TIN at
100 m cells, with a 300 m margin around the box of 13 000 to 17 600 m. A valley is cut into it, so that the
bridges span open ground. The valley is synthetic too: a raised-cosine trough 12 m deep at the existing track's
point at 16 700 m, falling to nothing 200 m either side along the track's heading there, so it lies under 16 500
to 16 900 m.

## The checks

The final `checks.run` has four warnings, no error and no info. The limits are unchanged.

### Warnings

The warnings are the existing line's own conditions (ADR 0021 §2, amended 2026-12-20): findings of the alignment
checks on the existing design alone, which the project finds and does not make. Each carries `existing: true`.

| Check | Count | Where, and why |
|---|---|---|
| `element_length.min_straight` | 2 | the existing track's straights of 16.41 m (PIs 2 to 3) and 4.54 m (PIs 5 to 6), against 20 m. The fixture's geometry. |
| `element_length.min_curve` | 1 | the existing track's arc of 3.51 m (PI 5), against 20 m. The fixture's geometry. |
| `cant_deficiency.max` | 1 | PI 5 of the existing track (R 313.9 m): 179.2 mm against 130 mm at 70 km/h. Its 3.33 m transitions take only 5 mm of cant at the cant ramp's 2 ‰. The second track does not follow it. |

The second track's short elements, which it copied from the existing track at PIs 13 and 14, are removed by
block 0's adjustment, so the second track has no error.

The spacing check leaves out the tracks a junction joins (ADR 0021 §2): a crossover's legs against the two tracks,
and the turnout's diverging leg against the second track and the siding. The siding is compared with the second
track from where it reaches 4 m. The element-length checks do not check the junctions' legs, whose geometry is the
junction family's; they list them as not checked (`junction_geometry`). The earthworks checks of the junction legs
and the siding report `checks.corridor_not_built`, each naming its design. The second track reports nothing of its
own: the existing design's double-track section binds it as its other track and sweeps its earthworks, so the
existing design's build covers it (T-261).

On real terrain the ground under the corridors changes, so the earthworks and drainage checks may report other
values. The real-data test prints its checks.

## The drawings' labels

The set places 1564 labels and leaves 35 unplaced: 2.2 %, raw and distinct, as none of them coincides with a
placed point. That is 2.8 points under the spec's bar of 5 %, which its test holds. By sheet kind, placed and
unplaced:

| Sheet kind | Placed | Unplaced | Raw share | Distinct share |
|---|---|---|---|---|
| plan | 228 | 16 | 6.6 % | 6.6 % |
| profile | 588 | 9 | 1.5 % | 1.5 % |
| cross_section | 735 | 9 | 1.2 % | 1.2 % |
| detail | 5 | 0 | 0 % | 0 % |
| schematic | 8 | 1 | 11.1 % | 11.1 % |

Two rules of T-253 brought it there from 1799 placed and 448 unplaced (19.9 % raw; 183 of them coincided with a
placed point, so 12.8 % distinct):

- The cross-sections' point tables list the codes the drawing style names: by default the track axes, the
  formation edges, the ditch bottoms and the daylight points (`cross_section.table_codes`). They had listed every
  coded point of both tracks, and left 372 out (27.8 % raw, 16.3 % distinct). The 9 left are daylight points
  near a cell's edge or its row titles, as T-253 found them.
- On the plans, a run of key points closer than two key-point labels need on paper (10.05 m at 1:1000, 50.3 m at
  1:5000) has one label holding its stations and its elements' values. The plans had left 54 out (18.1 %), the
  key points and elements of the short straights and arcs. Of the 16 left, 14 are key points and elements at
  1:1000 between km 16.0 and km 17.2, most of them by the bridges, whose deck outlines no leader crosses, and 2
  are the label of one run (km 16.997 to km 17.198) on the two 1:5000 stage plans.

The profile bands' 9 (21 before T-252 changed the geometry and the sections) and the schematic's 1 are not
T-253's. `expected.json` pins the unplaced count.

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
- `items/buffer_stop_simple.yaml`: the buffer stop's geometry moved 0.2 m along the track, so its body starts at
  its anchor and reaches 1.3 m beyond it (T-252). Placed at the siding's end, it stands beyond the siding.
- The bridge family `bridge_beam_spans_max30` has two parameters, `deck_left_m` and `deck_right_m`, each 4.5 m by
  default, the deck's own reach: a reach set below it scales that side of the deck across to it (T-252). The two
  bridges set the side towards the other track to 1.975 m.
- The double-track section `heavy_rail_ballasted_double` has a parameter `ditch_depth`, 0.5 m by default, the
  depth its cut ditch had (T-252). The recipe assigns it in regions that deepen the ditch in a sawtooth where the
  formation is flatter than 2 ‰ in cut on either side: from 0.5 m at each high point to the low point's depth,
  each region blended over its whole length (`transition_m`), so the ditch falls at least 2.6 ‰. Elsewhere the
  depth stays 0.5 m.

  | Run (m) | High points (m) | Depth at the low points |
  |---|---|---|
  | 13 201 to 13 931 | 13 201, 13 383.5, 13 566, 13 748.5, 13 931 | 0.911 m |
  | 14 388 to 14 803 | 14 388, 14 526.333, 14 664.667, 14 803 | 0.811 m |
  | 15 824 to 16 273 | 15 824, 15 973.667, 16 123.333, 16 273 | 0.837 m |
  | 16 850 to 17 400 | 16 850, 17 033.333, 17 216.667, 17 400 | 0.912 m |

  The low points lie midway between the high points. The double track starts at 13 200 m with a 1 m region of
  its own, since a transition cannot blend from the single-track section.
