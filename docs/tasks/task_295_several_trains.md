# T-295 — Several trains at once, and the time-distance diagram

**Milestone:** Phase 4, animation. **Depends on:** T-170, T-276, T-280, T-281. **ADRs:** 0010, 0014, 0018.

Today one run plays at a time. A designer wants to see trains meet, follow and wait: on a double track, at a
crossing, at a stop.

## Contract

1. **A service plan** in the project (`run_plan`, an entity with commands, undo and history like the others):
   a name and its services, each a run (computed or imported, of any alignment or design), a departure offset
   in seconds, an optional repeat (every n seconds, m times) and a colour. Methods for list, set and remove in
   a new module; the engines are not touched, and no new kinematics: a service is its run shifted in time.
2. **Playing it.** The Timeline tab gets a chooser: a run (as today) or a plan. With a plan, every service
   that is under way at the clock's time is drawn (at most 24 trains), each on its own alignment. The cameras,
   the read-outs and the VR ride follow one chosen service; a click on a train chooses it. Level crossings and
   signals react to **every** train: a crossing closes for the first and opens after the last. One train costs
   what it costs today; shared meshes, no work for a train that is out of its run or beyond the far limit.
3. **The time-distance diagram.** A view in the bottom dock: time across, distance up (a switch turns it, as
   is usual for timetables), one line per service in its colour, stops as horizontal bands with their names,
   the clock as a cursor that can be dragged. Lines of the same track in the opposite direction that cross
   outside a place with two tracks, and followers closer than a set headway (default 120 s), are marked and
   listed. Only runs of one alignment and the parallel tracks derived from it share a diagram.
4. **A quick start:** *Make a plan…* from the project's runs: forward and reverse, a headway,
   the number of services.

## Acceptance criteria

1. Backend: commands, undo, persistence and reopening, refusals with keys; the exact-set tests.
2. Client: positions of three services against their runs at five times (golden tolerance), a crossing with
   two trains (closed from the first to the last), the diagram's points by formula, the headway marks.
3. Frame time with 12 trains in the fixture against one (state both), and the draw calls.
4. Captures: two trams meeting at a stop, and the diagram, at 1280 × 800. Manual: a section in chapter 5 (en,
   cs) with one picture.

## As built

- **Document:** `coypu_design/run_plan.py` holds and checks a plan, `run_plan_rows.py` stores it as a design
  row. `run_plan.set` creates or changes one, `run_plan.remove` deletes it, `run_plan.list` and
  `run_plan.tracks` read. The contract is in `docs/data-contracts/entity-model.md`.
- **A service keeps its run's identity** (alignment, trainset, direction, tier, pattern) beside the run's id,
  since a new compute makes new ids. The list gives the run it has now; without one the service is left out
  and the status bar says so.
- **A plan command leaves the computed runs current:** `ComputedRuns.carry` takes them to the new history
  position. Any other command still makes them stale.
- **The clock:** `RunTable.shifted` is the same run on the plan's clock with shared columns. The
  `PlaybackController` is bound to the followed train's, so the transport, the scrub row, the cameras and VR
  needed no other rule; `PlanPlayback` poses the others from a pool of nodes. A train more than 4 km from the
  camera is hidden, and its wheels turn only within 80 m.
- **Crossings:** a window per train, joined where the arms would not be up before the next lights.
  **Signals:** in a plan with two or more trains a signal shows stop while a train is between it and the next
  one of its facing; a run on its own keeps the rule of T-281.
- **The diagram** (`client/addons/coypu_trains`, the Trains tab): a parallel track's stations are read onto
  its reference from pairs every 50 m that the kernel projects. A meeting is allowed where another track of
  the group lies beside; junctions and passing loops of other designs are not read. Followers are compared
  front to front, each with the one that departed before it. At most 100 marks are shown.
- **Cost:** in the capture's view (three-section trams, 1280 × 800) one train and twelve take 95 and 161 draw
  calls, about 1.4 and 2.7 ms on the GPU, and 0.5 and 0.75 ms to render on the CPU. The whole frame's process
  time was too noisy to compare: other work ran on the machine. A tick of the posing alone took 0.34 and 2.28
  ms in the unit test, headless.
- **Tests:** `test_run_plans.py` (9), `test_plan_playback.gd` (11), `test_plan_diagram.gd` (10) and
  `test_run_plans_live.gd` (1, the whole app). **Capture:** `run_plans_1280`, on the street project of T-287
  with a tram and a run each way from round values (`tools/write_run_plans_sample.py`): the built-in vehicles
  have no driving data, so the engines cannot run a tram without an archive.
- **Not built:** printing the diagram. A path that follows a run is rendered with its run alone; any other
  camera path is rendered with the plan that plays.
