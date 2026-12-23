# Scenario 2: a tram line from a blank project

The recipe `recipe.yaml` (`coypu/build/1`, ADR 0028) starts from a blank project with the built-in `tram`
template and the provider's terrain. It builds:

- a double-track tram line of about 1.2 km along a new street;
- a street junction: a turnout on the near track, a crossing over the far track, and a branch along a cross
  street, ending at a buffer stop;
- a street crossing where each track of the tram line crosses the cross street;
- a tram stop and the overhead line;
- a trolleybus link and a service road.

It then sets up the stages, the WBS, the prices and the drawing sets. T-242 specifies it. `test_scenario_2.py`
builds it with the CLI and checks what the build writes.

Every input is synthetic: the example catalogues, rule packs, WBS template and sections, two layout rules copied
for tram mode, a price list with made-up prices, the buffer-stop item of scenario 1, and the terrain of the
synthetic sheet service. Coordinates are EPSG:5514 (E, N), and stations are absolute metres along each design
from its start.

## Building it

`assemble.py` puts the recipe's inputs beside it, and starts the synthetic sheet service for the box, which the
recipe's terrain import reads:

```powershell
# from backend/
uv run python -c "import sys; sys.path.insert(0, 'tests'); from pathlib import Path; from fixtures.scenarios.assemble import assemble_scenario; print(assemble_scenario('scenario_2', Path('<an empty folder>')))"
```

That service lives as long as the Python process that started it, so the build that reads it runs in the same
process, or in a process started while it runs with `COYPU_TEST_SHEET_FEEDS` set to the service's URL (the
test-only hook of `coypu_io_gis.cuzk_atom`, read once when a backend starts). The test starts the service, sets
the hook, and runs the CLI:

```powershell
uv run coypu-builder-backend build <the printed recipe> -o <folder>/scenario_2.coypub --time 2026-12-21T12:00:00
```

The exports go to `exports/` beside the recipe. The test runs with `uv run pytest -m scenario
tests/test_scenario_2.py`. `--update-expected` writes `expected.json` again.

### On real terrain

`test_scenario_2_real.py` builds the same recipe with its terrain step replaced by the two provider imports of
`real_terrain.yaml`, and no sheet service: the detailed terrain (`cuzk-dmr5g`) from the live provider, clipped to
the box with its 200 m margin, and the generic landscape (`copernicus-glo30`) 2000 m around that clip for the
surroundings. It downloads them into the providers' cache, so it is marked `network` and runs only by hand, on
the data machine:

```powershell
$env:COYPU_DATA = '<your data folder>'
uv run pytest -m network tests/test_scenario_2_real.py -s
```

It writes every export into `${COYPU_DATA}/Scenarios/scenario_2/`. Without `COYPU_DATA` it is skipped.

## The box

The box is min E −746 000.0, min N −1 026 100.0, max E −744 850.0, max N −1 025 100.0: 1.15 km by 1.0 km,
inside the synthetic terrain's box and within 2 km of the repository's track fixture. Its base point is its
centre, (−745 425.0, −1 025 600.0), at 178.3 m. It was read from open land-use map data:

- it is farmland, crossed in its northern third by an existing county road and by two overhead power lines;
- a strip of scrub crosses its middle;
- a few houses of a village stand in its south-west corner.

On the synthetic ground none of this exists. Every design stays out of that corner, the part where
E < −745 700 and N < −1 025 800 both hold, and inside the box. The terrain is imported over the box with a 200 m
margin: −746 200 to −744 650 E, −1 026 300 to −1 024 900 N. The synthetic sheet service publishes the 16 sheets of
500 m that this clip touches.

## The layout

The box is 1.15 km wide, under the spec's "about 1.5 km". So the tram line runs west to east as an S, with two
curves of R 200 m: its 1165 m fit in the box's 1150 m width with 10 m to spare at its west end and 20 m at its
east end.

| Design | Mode | Length (m) | Start (E, N) | End (E, N) |
|---|---|---|---|---|
| Track 1 | `light_rail_tram` | 1165.045 | −745 990.0, −1 025 700.0 | −744 870.0, −1 025 530.0 |
| Track 2 | `light_rail_tram` | 1164.804 | −745 989.9, −1 025 697.0 | −744 870.1, −1 025 527.0 |
| Branch | `light_rail_tram` | 296.221 | −745 675.3, −1 025 708.4 | −745 605.2, −1 025 429.0 |
| Cross street | `trolleybus` | 460.000 | −745 659.4, −1 025 805.4 | −745 579.5, −1 025 352.3 |
| Trolleybus link | `trolleybus` | 622.827 | −745 578.7, −1 025 347.4 | −744 990.0, −1 025 500.0 |
| Service road | `road_service` | 404.948 | −745 659.4, −1 025 805.4 | −745 400.0, −1 026 100.0 |

The turnout's diverging leg, `tram_turnout_r50_1in5 diverging`, is a seventh design the junction generates:
14.968 m from Track 1's station 300 m.

- **Track 1** is `design.create_from_points` through four points, (−745 990, −1 025 700), (−745 380, −1 025 720),
  (−745 080, −1 025 540) and (−744 870, −1 025 530), with the template's defaults, then R 200 m with 20 m
  clothoids at both PIs. The template's 100 m radius and 10 m transitions leave too short a transition for the
  0.15 m of track widening the template asks at R ≤ 100 m, so the parallel track is refused there
  (`design.add_parallel`); at R 200 m there is no widening.
- **Track 2** is `design.add_parallel` on the left (north, `side: 1`) at the template's 3.0 m.
- **The profile** of each design is one grade between its two VPIs, at the ground's height plus 1.2 m at its
  ends. So every formation lies in fill. `tram_embedded` cuts at 1:1, steeper than the tram pack's
  `cut_slope.max` of 1:1.25, so a tram corridor in cut would be an error.
- **The sections:** `tram_embedded` along the street, from 0 to 900 m on both tracks, and `tram_grass` from
  900 m to the end. The branch is `tram_embedded`; the cross street and the link are `trolleybus_road`.
- **The cross street** crosses the tram line at 81.9°, at heading 80° (from east), from the service road's start
  to the link's start.
- **The street crossings** (T-270): a `tram_street_crossing` on each track where it crosses the cross street,
  placed at 347 m, the cross street as its second track. Track 1 crosses it at 347.346 m, Track 2 at
  347.774 m, and the street at its 95.427 m and 98.458 m. Each lays its track's rails over the street's
  7.0 m carriageway, `0.5 · 7.0 / sin 81.9°` = 3.535 m either side: 343.811 to 350.882 m on Track 1 and
  344.239 to 351.310 m on Track 2. Their extents on the street are 5 m (the family's `b_m`) either side of
  the crossing. The street's strip leaves out each crossing's rails, gauge faces and heads, along the street:
  `0.5 · 7.0 / tan 81.9° + (1.435 / 2 + 0.06) · sin 81.9°` = 1.269 m either side, 94.158 to 96.697 m and
  97.189 to 99.727 m. The two lie 0.49 m apart, under the 1 m at which gaps join, so the street has one gap,
  94.158 to 99.727 m. The 3D view draws it as a paved panel just under the rails' head, which lies 4 to 5 cm
  under the street's profile there.
- **The junction:** the turnout on Track 1 at 300 m (hand left, towards rising stations), before the cross
  street. The branch continues from the leg's end (`continues`): a lead of 0.5 m, an arc of R 30 m turning to
  heading 80°, and a straight 12 m west of the cross street to its end at 296.221 m. The crossing
  `tram_branch_crossing` is placed on Track 2 at 318 m with the branch as its second track; its extent is 313.851
  to 323.851 m on Track 2, 14.147 to 14.968 m on the leg and 0 to 9.179 m on the branch. The two tracks cross at
  18.3°, inside the family's 15° to 90°, and the branch starts on the leg's end to well under a micrometre.
- **The buffer stop** (`buffer_stop_simple`, scenario 1's item) stands at the branch's end less a micrometre,
  296.220701 m, since a station is placed within the design's length.
- **The stop:** a platform by rule on each track from 760 to 820 m, 60 m long, on the outer side (Track 1's
  right, Track 2's left), with the rule's tram platform height.
- **The overhead line:** catenary by rule on each track and the branch, its masts 6 m from the track axis, beyond
  the platforms. Track 1's runs 0 to 300 m and 380 to 1165 m, Track 2's 0 to 290 m and 380 to 1164 m, and the
  branch's 40 to 290 m. The junction and the cross street are left out, so that no mast stands between the
  junction's tracks or in the street.
- **The trolleybus link** starts 5 m along the cross street's heading beyond its end, at a corner of 80°, so it
  does not run on in line with the street (the spacing check pairs designs of one mode). It is one curve of
  R 150 m with 30 m clothoids. The trolleybus wires by rule (`example_trolleybus`) run on its left from 10 m to
  its end. At the template's R 50 m the wires' spans would be under the rule's minimum of 10 m.
- **The service road** is `design.create` in `road_service` mode, from the cross street's start to the box's
  south edge, with one curve of R 100 m and 20 m clothoids.

## The blocks

The spec's blocks run in its order, with one move: the three example rule packs (tram, trolleybus and road) are
made active in block 1, since the platform, catenary and wire rules of blocks 5 to 7 read their limits.

| Block | Steps | What it does |
|---|---|---|
| 1 | 7 | the provider's terrain, the buffer-stop item, the two tram rules and the three rule packs |
| 2 | 10 | Track 1 from its points, its radii and transitions, its profile, Track 2, and both tracks' sections |
| 3 | 6 | the cross street from the `trolleybus` template, its profile, its section and the two street crossings |
| 4 | 5 | the turnout, the branch, the crossing, the branch's section and the buffer stop |
| 5 | 2 | the two platforms by rule |
| 6 | 3 | the catenary of each track and of the branch, by rule |
| 7 | 7 | the trolleybus link, its curve, its profile, its section and the wires by rule |
| 8 | 2 | the service road and its section |
| corridors | 6 | the six designs' corridors, once every section and junction is in place |
| 9 | 7 | the two stages and their entities, the WBS template, and the price list |
| drawings | 8 | the drawing sets, defined and generated |
| results | 2 | the quantities and the checks |

The exports: IFC 4.3 (terrain off, validated), the quantities and the estimate as CSV and XLSX, the drawing sets as
PDF and DXF, and glTF of the box.

- **Stage 1** builds the tram line, the junction (the turnout, the crossing and the branch), the street
  crossings, the buffer stop, the stop and the overhead line, and the cross street, since the branch runs
  along it. **Stage 2** builds the trolleybus link, its wires and the service road. A generator's stage
  reaches the objects it makes (the masts, the wires, the poles and the platform sections, T-265), so their
  quantities are in their generator's stage.
- **The drawings:** `drawing_set.yaml` over Track 1, and `profiles.yaml` once over each other design (below).

## The checks

The final `checks.run` gives no warning, no info and no error. The limits are unchanged.

### Warnings

| Check | Count | Where, and why |
|---|---|---|

The checks find nothing to warn of: every formation is in fill, where the drainage check does not apply (T-252),
and no design has an existing status.

### Errors

| Check | Count | Where, and why |
|---|---|---|

A street crossing has no switch and no frog, so it takes no part in the junction spacing (ADR 0021, amended
2026-12-22, T-270); it would be an error only if its extent on its track overlapped another junction's there,
and neither does. The branch crossing's own tracks give no error. A diamond's two designs, here Track 2 and
the branch, and a leg one of them continues from, here the turnout's leg, are compared only from where, going
away from the crossing, their spacing reaches `track_spacing.min` or stops growing (ADR 0021 §2, amended
2026-12-21, T-242). Before that rule, Track 2 against the leg (1.961 m at Track 2's 310 m) and the branch
against Track 2 (0.443 m at the branch's 5.5 m) were errors under the tram pack's 2.8 m. The element-length
checks do not check the leg, whose geometry is the junction family's; they list it as not checked
(`junction_geometry`). The leg has no corridor, so the earthworks checks list it as
`checks.corridor_not_built`.

On real terrain the ground under the corridors changes, so the earthworks and drainage checks may report other
values. The real-data test prints its checks.

## The ground

The synthetic sheet service samples the repository's analytic surface (`fixtures/synthetic/terrain.py`) at a mean
spacing of 2 m over each 500 m sheet, as LAZ in the provider's zip and ATOM feeds. The ground profile under Track
1, every 10 m, differs from the surface by 0.4 mm at most (at 420 m), against the spec's 0.05 m: inside the box
the surface is nearly a plane, so the triangulation of the 2 m points is exact to well under a millimetre.

## What the scenario adds or changes, and why

- **The sheet service and the hook.** `cuzk_service.py` gains `synthetic_sheet_service(box)`. It serves the box's
  sheets on the loopback host, and `COYPU_TEST_SHEET_FEEDS` points the `cuzk-dmr5g` provider at it (contract 1).
  The hook takes only a bare `http` URL on the loopback host. Unset, the provider is unchanged. The feed URL
  is in no canonical dump and in no source the project lists (the attribution and licence are the provider's).
- **The tutorial's captures** (chapter 32) open the project `tools/write_scenario_2_sample.py` builds with the
  CLI's default seed. The script leaves its sheet service running for the app, since an open of the project reads
  the provider source again. `tools/capture.ps1` sets the hook for the app, and closes every other host to the run
  with proxy variables that name a closed loopback port, so a capture cannot reach the real service.
- **The canonical dump** leaves out a source's `fetched_at`: when the provider cache fetched the files, which a
  build cannot fix. Two builds fetch at different times, and the dump left out every other time already.
- `rules/tram_platform.yaml` and `rules/tram_catenary.yaml`: the example heavy-rail platform and catenary
  rules with other names and `mode: light_rail_tram`, since a rule runs only on designs of its own mode, and
  without the messenger wire. They are older than the built-in tram rules (T-300). The trolleybus wires use the built-in `example_trolleybus`.
- `prices.yaml`: the example price list (T-212), unchanged, with three more prices: the buffer stop, which the
  starter catalogue lacks, and the side slopes and the ditches, which the example leaves unpriced on purpose.
  Without them the estimate has unpriced lines.
- `drawing_set.yaml`: the example set (T-220) with every sheet on A1, one plan series at 1:500 (no stage plans),
  the profile at 1:500/1:50, cross-sections every 50 m at 1:100, and a junction detail at 1:200 (`at: junctions`).
  It is generated over the whole of Track 1. `profiles.yaml` is a profile-only set at 1:500/1:50, generated once
  over each other design, as "Profile of" the design. Each set numbers its own sheets, so the five profile sets
  are each numbered from P-001.
- **The service road's section.** The spec asks for one 4.5 m carriageway with a 2.5 % one-sided crossfall.
  `trolleybus_road` mirrors its lanes about the axis, with a crossfall falling outward from it, and has no
  parameter for a one-sided crossfall. The closest it allows is `lane_width: 2.25 m`: one 4.5 m carriageway of
  two 2.25 m halves, each falling 2.5 % from a crown on the axis. A new section file is out of scope.
- **The street crossings (T-270).** The spec places a `tram_street_crossing` where the cross street crosses the
  tram line. When the scenario was written the family took `light_rail_tram` designs only; since T-265 it also
  crosses a `trolleybus` or `road_service` street, and the recipe places one on each track. They add, against
  the scenario as T-242 built it:
  - two junctions (4 in all), in Stage 1, and no check issue: a street crossing takes no part in the junction
    spacing, and neither overlaps the turnout or the branch crossing on its track;
  - in the IFC, a junction part (`TURNOUTTRACK`), its assembly (`TURNOUTPANEL`), its bearers (`SLEEPER`) and its
    two rails for each crossing; and on each track the piece the crossing lies in is split in two around it,
    so one more piece with its two rails, its course and its embankment: `IfcRail/RAIL` 40 to 48,
    `IfcCourse/USERDEFINED` and `IfcEarthworksFill/EMBANKMENT` 16 to 18, `TURNOUTPANEL`, `TURNOUTTRACK` and
    `SLEEPER` 2 to 4;
  - in the quantities and the estimate, the two junctions (50 000.00 each), their 18 bearers (43.2 m of bearer
    length) and their four rails of 7.071 m (28.284 m of junction rail): 108 274.55 more priced, and with the
    site setup and the contingency the estimate goes from 7 314 089.69 to 7 451 056.99;
  - in the drawings, the junction detail: the street crossings lie within 50 m of the turnout and the branch
    crossing, so they join its one cluster, and its box grows 27.218 m east and 1.176 m south, still at 1:200.
    The sheets (23), the unplaced labels (10), the earthworks and the lengths stay as they were: the crossings'
    rails lie on the tracks as they were.
- **The modes.** The spec's `tram` and `road` are the product's `light_rail_tram` and `road_service`.
- **The VPIs at a design's end.** The branch's and the service road's last VPI stand at the whole metre under the
  design's end (296 m and 404 m), so the last grade runs on to the end. A VPI less than a micrometre before the
  end used to leave a vertical segment of that length, which the IFC export wrote but its own validation did not
  read back. Since T-265 the export merges a segment under 1 mm into its neighbour and says so in a note.
