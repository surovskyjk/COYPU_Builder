# The exit rehearsal (T-204)

These tests drive a real backend over its WebSocket, through the Python client the MCP server uses
(`coypu_mcp.link`). Each save is reopened in a new backend process, and every assertion after a reopen reads the
reopened project. Nothing here needs the network, `${COYPU_DATA}` or a file outside the test's temporary folder.

- `steps.py`: the shared steps (starts, saves, reopens, design, section, corridor and junction helpers) and the
  timings they record.
- `conftest.py`: prints the medians of those timings after a run; it asserts nothing.
- `test_exit_phase2.py`: P2-1 to P2-7, the design core.
- `test_exit_phase3.py`: P3-1 to P3-8, the station, objects, rules, a bridge, live checks and one saved project,
  and the blank tram project of P3-6.

## Running

```powershell
cd backend
uv run pytest tests/e2e                       # default selection: P2-1, P2-2, P2-4 and P3-6
uv run pytest tests/e2e -m slow               # everything else
$env:COYPU_SOURCE = "<a COYPU checkout>"
$env:COYPU_PYTHON = "<a COYPU checkout>/.venv/Scripts/python.exe"
uv run pytest tests/e2e -m slow               # with COYPU set, P2-6's COYPU reader step runs too
```

`<a COYPU checkout>` is a read-only checkout of COYPU (the thesis project) on your machine. The COYPU step (P2-6)
reads COYPU's own reader through `COYPU_PYTHON`, against the checkout named by `COYPU_SOURCE`. Without them it
skips with its reason.

Nothing fails on a time. After each run `conftest.py` prints the median wall time per kind of request (see
Timings), so a slow machine shows up in the numbers, not in the result.

## Timings

Measured on the laptop used for the rehearsal. `% Processor Performance` was read before and after each series; in these
series it was between 55 and 62 %, so the machine ran slower than its base clock. Nothing is asserted on time.

- Default selection (`pytest tests/e2e`): 12 passed, 13 deselected, 1 xfailed; 101.02 s in pytest, 107 s wall.
- Slow selection (`pytest tests/e2e -m slow`, with `COYPU_SOURCE` and `COYPU_PYTHON` set, so the COYPU reader step
  ran and passed): 12 passed, 13 deselected, 1 xfailed; 192.61 s in pytest, 199 s wall.
- Together, about 5 min of wall time on this laptop.

Median wall time per kind of request, from the summary that `conftest.py` prints after a run (not asserted):

| Kind | Default n | Default median ms | Slow n | Slow median ms | Slow min ms | Slow max ms |
|---|---|---|---|---|---|---|
| backend start | 5 | 7215.4 | 10 | 6711.4 | 6632.1 | 7912.8 |
| preview | 3 | 90.1 | 3 | 76.9 | 67.8 | 130.1 |
| commit: design.edit | 4 | 23.9 | 13 | 71.2 | 11.6 | 2442.7 |
| commit: design.create | 4 | 14.2 | - | - | - | - |
| commit: junction.place | 1 | 274.5 | 4 | 28.3 | 27.1 | 360.0 |
| commit: object.place | - | - | 1 | 717.1 | 717.1 | 717.1 |
| commit: generator.create | 1 | 1081.7 | 5 | 449.6 | 106.7 | 3076.0 |
| corridor build | - | - | 5 | 6154.9 | 1409.3 | 7755.9 |
| full check job | - | - | 2 | 784.2 | 765.9 | 802.4 |

ADR 0013 sections 6 and 7 set two budgets for the editing model. A preview is 16 ms of backend time for a 2 km span: the
slow-run previews take 77 ms at the median on spans well under 2 km, so they exceed the budget on this measurement. A
commit reaches the patched view in 300 ms for a 2 km span: the medians (design.edit 71 ms, junction.place 28 ms) meet
it, and the tails do not (design.edit up to 2443 ms, generator.create up to 3076 ms). The spans differ from 2 km, so
these are reference figures, not pass lines. No ADR sets a budget for a backend start, a corridor build or a full
check job; those rows are measured only.

The long tails were not attributed to a step by the run: the summary names the kind, not the step. Candidates are
the commits on the station project (P3-1 moves a PI that re-solves four junctions, and P3-2 to P3-4 move the same PI
with objects and generators on it) for `design.edit`, and the five rule generators of P3-3 and P3-4 for
`generator.create`. The single `object.place` is the signal post of P3-2, placed by station on the derived main
track; its 717 ms is one placement and was not profiled. A follow-up should print the step name with each timing.

## The steps and the exit sentences they cover

| Step | Proves | Selection | Result |
|---|---|---|---|
| P2-1 | Four starts (blank, the four templates, the `.coypu`, the LandXML) evaluate, save, reopen to the same `project.get` summary and alignment hashes | default | pass (7 cases) |
| P2-2 | A design from the imported alignment; several previews with rising `seq`; a commit with `spans` and checks; a derived parallel track follows a PI move | default | pass |
| P2-3 | Sections, one change of section, corridor volumes, cross-sections on a straight, a transition and the arc (cant shows); `section.replace_text` round-trips byte for byte | slow | pass |
| P2-4 | Undo across save and reopen, step by step, restores geometry, sections and corridor; redo to the end equals the saved file table by table | default | pass |
| P2-5 | Two variants, a PI moved in one, `variant.compare`, switch back leaves the first unchanged | slow | pass; the span of the change is an xfail (see gaps) |
| P2-6 | `design.export_landxml` read back by Builder's reader (no warning; stations and length to 1e-9; every element's type, start, heading, length and curvatures to 1e-9), by `engine_inputs` without warnings, and by COYPU's reader | slow | pass; the COYPU part skips without `COYPU_*` |
| P2-7 | `kinematics.compute` as a job; runs stale after an edit, current after a compute; undo restores; save, reopen and compute give bit-identical runs | slow | pass |
| P3-1 | A turnout, a crossover to the parallel track, a single slip and a diamond (each with a short third track) on the station; each reply has `spans` and `checks`; `alignment.track_mesh` leaves out the junction rails; `topology.validate` passes; a PI move re-solves every junction, none is lost; a reopen keeps their statuses | slow | pass |
| P3-2 | A signal post by station and offset follows its track after a move; a fence and a bench by world coordinates beside it do not move (ADR 0022: world-anchored objects never move with a track) | slow | pass |
| P3-3 | A catenary mast assembly arrayed along the curve with a spacing table by radius (60 m on the 363 m curve); a PI move keeps the GUIDs of the slots the array still reaches | slow | pass |
| P3-4 | The example packs imported from their files (`rules.import`, `rules.set_active`); catenary, platform (its edge offset holds through a track edit), signals and the level-crossing barriers generate; the active packs survive a reopen | slow | pass |
| P3-5 | A bridge over a range with `bridge_beam_spans_max30`; the earthworks inside its cleared range are gone from the volumes; the structure shows in the bands' structures row | slow | pass |
| P3-6 | A blank tram project: a double tram track of 1 km with `tram_embedded`; a cross street at 75 degrees with `trolleybus_road`, its own mode, with no junction where it crosses the tram tracks; `tram_turnout_r50_1in5` on the near track; a tram branch that continues from the turnout's leg end (`continues`); a trolleybus link of 600 m with trolleybus wires by rule; each design keeps its mode; `topology.validate` passes in both the trolleybus and the tram mode; the branch's refusal at the far track names it | default | pass; the crossing of the far track is an xfail (see gaps) |
| P3-7 | Live checks show a radius under its limit, a signal post in the gauge and a mast through the bridge; the full check job lists them with their objects; each fix clears its issue; a save and reopen gives the same issue ids | slow | pass |
| P3-8 | After a save and a reopen the whole state is the same: junctions, objects, generators, structures and their flags, the corridor's structure spans, the active packs and the issue list | slow | pass |

## Gaps and their xfails

Each xfail is `strict=True`: it fails the run as soon as the gap is closed, so the mark must then be removed.

| Gap | Where | Cause | Class |
|---|---|---|---|
| `variant.compare` gives no span of the change | P2-5 | `CompareObjectDTO` has no span field (a contract gap) | report, contract change |
| The tram street crossing cannot be placed where the tram branch meets the far track | P3-6 | `tram_street_crossing` needs 30 to 90 degrees and a 5 m run of the branch either side of its station. The turnout's leg ends 1.96 m off the near track at 11.31 degrees and the far track is 3.0 m out, so the branch meets it about 2 m past the leg end. A 25 m curve (the example tram pack's radius.min for a 40 km/h band) meets it at about 20 degrees; a straight meets it at 11.31 degrees. The server refuses the diamond with `E_BAD_PARAMS` ("changes element inside the junction"). No geometry with the pack's radii and the template spacing meets the rule | report, geometry (a decision on the template spacing or on a kinked continuation) |

Finding, not an xfail: `junction.place` accepts a trolleybus design as the second track of a tram-mode diamond.
`junction_core.solve_placement` checks that the designs exist and that the family's second track is present, but not
that their modes match the family's mode, so a trolleybus street crosses a tram crossing with status `ok`. A fix needs a
new refusal key with its strings (`extract_strings.py`, `check_strings.py`), so it is a separate change.

Not a gap: `alignment.frame_table` is float32 on the wire. That is the invariant "float64 domain, float32 wire"
(CLAUDE.md), so P2-6 compares the design's geometry in float64, from the saved file, element by element.

## Fixed on the way (with a test beside the feature)

- The designs of a project are listed in id order (`coypu_server/design_commands.py`, `active_designs`), so
  `project.get` lists them the same way before a save and after a reopen. Test:
  `tests/test_design_commands.py::test_designs_are_listed_in_id_order_before_and_after_a_reopen`.
- A keep-chainage break stores plain floats (`design_commands.py`, `keep_chainage`): its numpy values made
  `alignment.bands` fail on any edited design that changed its length, so the structures band could not be read.
  Test: `tests/test_design_commands.py::test_a_keep_chainage_break_encodes_on_the_wire_so_bands_are_read`.

## Why the hygiene test did not catch the local paths

`tests/test_repo_hygiene.py` guards the committed Claude Code configuration, the line endings, hidden characters and
the length of tracked paths. It does not read the contents of files for local absolute paths, and no other committed
check does either, so a path in a Markdown file passes it. Keeping the paths out of committed files is therefore a
review rule (CLAUDE.md: refer to the data folder as `${COYPU_DATA}`), not a test. The hygiene test is unchanged.

## The exit tour capture

`client/tools/capture/scenarios/exit_tour_station_1280.json`, `exit_tour_station_1600.json`,
`exit_tour_tram_1280.json` and `exit_tour_tram_1600.json` open the two projects that
`tools/write_exit_tour_samples.py` writes into `${COYPU_CAPTURE_SAMPLES}`: the Kralupy station of the rehearsal
(`exit_station.coypub`) and the blank tram project of P3-6 (`exit_tram.coypub`). `tools/capture.ps1` writes them for
any scenario that names a project in `${COYPU_CAPTURE_SAMPLES}/exit_*`. Each scenario takes one project and one
resolution, so there is one file per pair.

- **The station** (with the synthetic terrain imported): the profile, the 3D view at the stop (station 5038, the
  signal post and the bench beside the train) and among the junctions (the train at about 4870), Compute runs pressed
  and a computed run played with the picker open, then the plan view block, the checks block (a raised radius pack, the
  issue list with the profile's bands, the plan and the Checks view mode) and a cross-section at 5020 to 5060.
- **The tram project**: the profile, the 3D view at the turnout (station 500) and the plan view block. It has no
  run, so it has no Compute shot. The cross-section block is not used: it places the heavy-rail catenary example.

Shots select alignment 0, the import: the sample is written afresh for every capture, and its designs, listed in
id order, change places with their new ids. The capture driver opens a design the project holds already before it
derives one from an import, and takes its picture without a pack only when the project holds none.
