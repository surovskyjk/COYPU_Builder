# T-204 — The Phase 2 and Phase 3 exit rehearsal: both exits, end to end, on one saved project each

**Milestone:** the exits of Phase 2 (design core) and Phase 3 (network, assets and structures).
**Depends on:** batch 7 (T-202 and T-203 A, landed 2026-12-13) and T-201 (backend start-up, landed on its
own). **Before:** Phase 4's scenario tasks, which turn this
rehearsal's steps into build recipes.
**ADRs:** 0013 (commands, history, jobs), 0014 (the document), 0015 (alignment design), 0017 (kinematics),
0018 (sections and corridors), 0020 (junctions), 0021 (checks), 0022 (placement).

## Context

Each Phase 2 and Phase 3 task proved its own feature with its own fixture. No test yet runs the features
together on one project, saves it, reopens it and goes on. The phase exits are written as such runs:

- **Phase 2:** start a project blank, from a template, from a COYPU file or from LandXML. Design and edit a
  double track in any mode by PI and VPI, with live ghosts, sections and earthworks. Undo across save and
  reopen. Compare two variants. Export LandXML that COYPU reads. The kinematics re-runs in the background.
- **Phase 3:** a station with turnouts, crossovers and slips. Platforms, catenary, signals, barriers and a
  bridge, placed by hand, by array and by rule. A tram junction and a trolleybus link. Live checks with an
  issue list.

This task runs both exits as tests, through the same wire path a script or the MCP server uses. It reports
every gap it finds. Most gaps are expected at the seams between features: an order of hooks, a reply key, a
stale marker, a value lost on save.

It is a rehearsal, not a product. Phase 4's scenario tasks will rebuild the same steps as build recipes, with
quantities, drawings and IFC. Keep the step functions small and named, so they can move there.

## Deliverables

- `backend/tests/e2e/` (new folder) with `conftest.py` and the two test modules below. They drive a real
  backend over the WebSocket, with the Python client the MCP server uses. Reuse the existing helpers that
  start a backend with a deadline; do not write a new start-up path.
  - `test_exit_phase2.py`: steps P2-1 to P2-7 below.
  - `test_exit_phase3.py`: steps P3-1 to P3-8 below.
- `backend/tests/e2e/README.md`: what each step proves, which exit sentence it covers, and how to run the
  slow selection.
- A client capture scenario `exit_tour` in the capture harness. It opens each saved project and captures
  the Engineering workspace at 1280 × 800 and 1600 × 900. Capture the plan view, the profile with bands, a
  cross-section at a station, the 3D view at the station, the Checks panel with its issue list, and Compute
  runs.
- Fixes for the gaps, as below.
- The report: a table of every exit sentence, the step that covers it, pass or fail, and the gap with its
  cause. Add a table of the timings the steps recorded.

### The data

- **Phase 2 and the station:** the Kralupy fixture (`.coypu` and LandXML) and the repository's synthetic
  terrain.
- **The tram junction and the trolleybus link:** a blank project with no source file. Use the synthetic
  terrain in the area the Kralupy fixture covers, away from the track.
- No network, no `${COYPU_DATA}`, nothing but repository fixtures. The run is the same on CI and on a laptop.

## Steps

Each step is a test, or a group of tests sharing one module-scoped project. Every step that saves reopens
the file in a **new backend process** and asserts against the reopened project, never the one in memory.

### Phase 2

- **P2-1. Four starts.** A blank project. A project from each built-in template (`heavy_rail_double`,
  `heavy_rail_single`, `tram`, `trolleybus`). A project from the Kralupy `.coypu` file. A project from the
  Kralupy LandXML. Each opens and evaluates, saves, reopens, and gives the same `project.get` summary and the
  same alignment hashes.
- **P2-2. Design a double track.** On the Kralupy project, start a design from the imported alignment. Move a
  PI and a VPI:
  - several `design.preview` calls first, each with a rising sequence number;
  - then the commit.
  The preview replies carry the ghost and its readouts. The commit reply carries `spans` and the live
  checks. Add the derived parallel track (`design.add_parallel`) and move a PI again. The derived track
  follows in the same revision.
- **P2-3. Sections and earthworks.** Assign the ballasted double section, with one change of section partway
  along. Build the corridor. Read `corridor.volumes` and a cross-section at three stations: on a straight, in
  a transition and in the circular arc. Cant shows in the section at the arc. Cut and fill are non-zero and
  sum to the volumes table.
  - Edit the section text through `section.replace_text`. Read it back with `section.get_text`. The text is
    the same, byte for byte, apart from the edit.
- **P2-4. Undo across save and reopen.** Save after P2-2 and P2-3. Reopen. Undo back to before P2-2, step by
  step: each step restores the earlier geometry, sections and corridor. Redo to the end. The end state equals
  the saved one, table by table.
- **P2-5. Two variants.** Create a variant. Move a PI in it. Compare the two variants (`variant.compare`): the comparison names
  the changed design and its span. Switch back: the first variant is unchanged.
- **P2-6. LandXML that COYPU reads.** Export the design with `design.export_landxml`. Read the file back:
  - Builder's reader gives the same geometry to 1e-9;
  - the engines' input port (`engine_inputs`) reads it without a warning.
  When a COYPU checkout is configured (as T-170's gate does), COYPU's own reader reads it too. Otherwise
  that part skips with its reason.
- **P2-7. The kinematics re-runs.** Run `kinematics.compute` as a job. Edit a PI: the runs become stale.
  Compute again: they become current. Undo: the first runs come back, current. Save, reopen and compute:
  the runs are bit-identical to those before the save (T-170 B2c).

### Phase 3

- **P3-1. A station.** On the Kralupy design's stretch that holds the fixture's stop, with its derived second
  track, place a simple turnout, a crossover between the two tracks, a single slip, and a diamond. The slip
  and the diamond need a third track; create one as a short design. Each reply carries spans and checks.
  `topology.validate` passes. After each place, the main track's mesh in the junction's extent leaves out the
  rails the junction draws (`alignment.track_mesh` reports the range as `excluded`). A `junction.place` reply
  names no changed span of the main track, so the step checks the mesh itself. Move the main track's PI
  before the station: every junction is solved again, and none is lost. Any junction that fails is `flagged`
  with its reason.
- **P3-2. By hand.** Place a bench and a signal post by station and offset, and a fence panel by world
  coordinates. Move the main track: the LRS objects follow, and the fence does not move.
- **P3-3. By array.** Array the catenary mast assembly along the curve with a spacing rule by radius. Move a
  PI: the masts follow, and the slots keep their GUIDs where the array still reaches.
- **P3-4. By rule.** Load the example rule packs from files (`rules.import`, `rules.set_active`). Generate:
  - the catenary, whose spacing respects the radius table;
  - the platforms at the stop, whose edge offset holds through a track edit;
  - the signals;
  - the barriers at a level crossing (the crossing example).
- **P3-5. A bridge.** Draw a bridge over a station range with the beam-spans family. The earthworks in its
  range are gone from the volumes, and the bridge shows in the profile's structures band.
- **P3-6. A tram junction and a trolleybus link.** On the blank project:
  - a double tram track of about 1 km from the `tram` template, with the `tram_embedded` section;
  - a cross street from the `trolleybus` template, with `trolleybus_road`, crossing the tram line at 60°–90°;
  - at the cross street, a `tram_turnout_r50_1in5` on the near track and a `tram_street_crossing` over the
    far track, with the branch continuing along the cross street (`continues`);
  - a trolleybus link of about 600 m from the cross street's far end, with trolleybus wires by rule.
  `topology.validate` passes for both modes. Each design keeps its mode.
- **P3-7. Live checks and the issue list.** With the example packs active, make three issues on purpose:
  - a radius under its limit;
  - a signal post inside the gauge;
  - a mast that clashes with the bridge.
  Each shows in the commit reply's live checks. After the full check job, each is in the issue list and
  linked to its object. Fix each one: its issue clears. Save and reopen: the list is the same, with the same
  issue ids.
- **P3-8. One saved project.** Save the station project, reopen it, and check the whole state once:
  - the junctions, objects, generators, structures and their flags;
  - the corridor with its structures;
  - the active rule packs;
  - the issue list.

## Gaps and fixes

- **A gap** is any step that fails because the features do not work together. Examples: a reply key missing
  on one command path, a value lost on save, a hook in the wrong order, a stale marker that never clears, a
  refusal with a raw message instead of a key.
- **Fix in this task** a gap whose fix is local and small: about 60 changed lines outside the tests, in
  one feature. Each fix gets a test of its own beside the feature, not only the e2e step.
- **Report, do not fix,** a gap that needs a contract change, a new command or a bigger change. Mark the step
  `xfail(strict=True)`, with the gap's one-line description as the reason. The architect turns it into a
  task.
- **A missing feature** that an exit sentence names, with no task yet (for example, a slip that the catalogue
  cannot place on a third track), goes to the report the same way.

## Acceptance criteria

1. Every step above is a test. Each passes, or is `xfail(strict=True)` with a reported gap.
2. Every saved-and-reopened assertion runs against a new backend process.
3. **Time.** The default selection runs P2-1, P2-2, P2-4 and P3-6 in at most 120 s on the dev laptop. The rest
   is marked `slow`. The whole set, under `-m slow`, runs in at most 15 min.
4. Every backend start has a deadline. A hung step fails within its deadline and stops its backend.
5. No network, no `${COYPU_DATA}`, no files outside the test's temporary folder. The tests pass on CI's
   Linux and Windows runners.
6. **Timings.** The steps record, without asserting: the median preview time, the commit time per command
   kind, the corridor build, and the full check job. The report lists them beside their budgets (ADR 0013
   §6–7).
7. **The capture `exit_tour`** runs quiet, at both sizes, with no clipped text in the panels it shows.
8. Each fix made in this task has its own unit test, and a mutant of the fix fails that test.
9. Both full suites pass: the backend's, and then the client's (never at the same time).

## Out of scope

- Quantities, drawings, IFC, rendering and VR (Phase 4).
- Build recipes and the CLI build (Phase 4). Keep the step functions movable.
- Performance work. T-205 takes the timings this task records.
- New catalogue content beyond what a step needs to run. A missing family is a reported gap.

## Decisions made during the work (2026-12-14)

- **P3-2.** The bench is world-anchored by ADR 0022, so it is placed by world coordinates beside the fence. The
  signal post is the step's LRS object. This amends the step above.
- **P2-6.** `alignment.frame_table` is float32 on the wire by design. The 1e-9 comparison reads the design in
  float64 from the saved file, element by element.
- **P3-6.** The branch is a tram design that continues from the turnout's leg. The crossing of the far track
  is a strict xfail: no geometry within the example pack's radii meets `tram_street_crossing`'s rule. T-206
  Part C decides it.
- **The capture.** One scenario per project and size, `exit_tour_{station,tram}_{1280,1600}`. The station
  project gets the synthetic terrain and a raised radius pack for its issue list. The tram project has no run,
  so it has no Compute shot.
