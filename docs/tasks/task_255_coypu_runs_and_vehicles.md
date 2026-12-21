# T-255 — Newer COYPU archives: open them without saved runs, choose vehicles, tiers, patterns and directions, pick between runs (backend, client)

**Milestone:** Phase 4, the MVP's COYPU interoperability. **Depends on:** T-170 (the shared engines, the compute),
T-200 (computed runs per design, trainset and direction), T-250 (keyed import warnings).
**ADRs:** 0017 (shared kinematics), 0019 (message keys), 0013 §4 (derived data), 0014 (the document).
**Estimate:** large, L, 10–12 h. Part A (backend) first, then Part B (client), by one worker.

## Context

COYPU's newer archives (`formatVersion` 2, written by COYPU 0.3 and 0.4) often save no computed run. Their
`calculationCache.dataStorage` has either no `kinematics*_<i>` arrays at all or empty ones. COYPU 0.4 saves a
`scenarioMatrix` instead: summary travel times over stopping pattern, speed tier, vehicle and direction, without
trajectories. Builder's import refuses such an archive whole (`archive.py`'s `kinematics_run`, and "kinematics run
has no time column" in `coypu_kinematics/run.py`), so the user cannot open its alignment, its stops or its
vehicles at all. A local pass over eleven real archives of nine lines found ten refused this way (F290).

Builder already has most of what the user needs once an archive opens. `kinematics.compute` runs COYPU's own
engines (ADR 0017) on the archive's settings and its vehicles' raw rows, for a set of trainsets and tiers, in both
directions. The stops carry COYPU's stopping patterns (`Os`, `Sp`, `Ex`). What is missing:

- the import keeps a vehicle's rows only for a vehicle whose run it imported, so an archive without runs leaves no
  vehicle to compute with;
- a computed run is identified by its design, trainset and direction (T-200), so computing a second tier or a
  second pattern replaces the first;
- the ribbon's Compute runs command computes every vehicle at the settings' design tier with the active pattern:
  the user cannot choose;
- the timeline's run picker is one flat list of names, which does not scale to tens of runs.

COYPU's own semantics are the reference: `scenario_matrix.py`, `stops_model.py`, `profile_state.py` and
`simulation_runner.py` of COYPU v0.4.0 (the reference implementation `CLAUDE.md` names).

## Deliverables

- **A (backend):**
  - `backend/packages/io-coypu/src/coypu_io_coypu/archive.py`: runs absent or empty, the vehicles list, the
    scenario matrix (contracts 1, 2 and 5); `engine_adapter.py` beside it: `TTP` (contract 3).
  - The `import.coypu` handler (`coypu_server/handlers.py`) and the code it calls that keeps the engine sources
    (contracts 1 and 2).
  - `backend/packages/server/src/coypu_server/computed_runs.py` and `coypu_protocol` messages: the compute's
    choices and the run's identity (contracts 3 and 4).
  - A method that lists the archive's scenarios (contract 5), in its feature module.
  - Tests beside each, with synthetic archives built at test time from the repository's COYPU fixture.
- **B (client):**
  - `client/addons/coypu_shell/ui/shell/run_compute.gd` and a new compute dialog beside it (contract 6).
  - `client/addons/coypu_shell/ui/timeline_bar/timeline_bar.gd`: the run picker (contract 7).
  - Unit and integration tests; a capture scenario; the manual's chapter on kinematic playback (05), English and
    Czech.
- The generated files: `docs/protocol/ipc.md`, `docs/protocol/messages.md`, `client/locale/coypu.pot`.

## Contract

1. **An archive without saved runs opens.**
   - `import.coypu` imports the alignment(s), the stops with their patterns, the settings and every vehicle, and
     skips each vehicle whose run arrays are absent or all empty.
   - It reports the skipped vehicles in one keyed warning per archive (`coypu.runs_not_saved {vehicles}`), in the
     import result's warnings, which the client shows as it shows other imports' warnings. If the result has no
     warnings field, add one with a default.
   - A run with some arrays present and others absent or of different lengths stays refused, as today.
2. **Every archive vehicle is a trainset.**
   - Each vehicle of the archive's `settingsData.vehicles` (or COYPU's single legacy vehicle when the list is
     absent, as `scenario_matrix.matrixVehicles` reads it) becomes a project trainset with its raw rows kept in the
     engine sources, whether its run was saved or not. Its name is COYPU's (`trainParam[0][0]`); a vehicle without
     one gets "Vehicle <n>".
   - A vehicle whose name matches a catalogue entry is linked to it for its consist and look, as today; one that
     does not gets a generic consist of its length. Its rows, not the catalogue's, drive the engines.
   - The archive's vehicle index is kept with the trainset, so a scenario cell (contract 5) can name it.
3. **The compute's choices.** `kinematics.compute` gains, with defaults that keep today's behaviour:
   - `directions`: a subset of forward and reverse, default both;
   - `pattern`: a stopping pattern (`Os`, `Sp`, `Ex`), default the archive's active one; the stops of that pattern
     are the run's stops unless `stops` names others;
   - `tiers` and `vehicle_ids` as today; `tiers` also takes `TTP`, the archive's published line speed (its
     `stationSpeedLimits` and `speedLimits`), when the project's kept settings carry both with data. `TTP` is
     not a cant-design tier: it runs no cant design and every vehicle is permitted on it, as in COYPU.

   A tier a vehicle is not permitted for (COYPU's `profile_state.isProfilePermitted`, which the adapter already
   has as `engine_adapter.is_profile_permitted`) gives no run for that pair, and a keyed warning names the pair,
   as COYPU's matrix marks the cell "not certified". A vehicle on its own profile (`manualSpeedLimits` or
   `unlimited`) is permitted on every tier and runs its own profile, as in COYPU; its run says so.
4. **A run's identity.** A computed run is identified by its design, trainset, direction, tier and pattern. A
   compute replaces only the runs with the same five. `RunSummary` gains `tier` and `pattern`, with defaults for
   imported runs (the archive's design tier and active pattern). Its `name` stays the vehicle's; the client
   builds the rest of the label from `tier`, `pattern` and `direction` (contract 7).
5. **The archive's scenarios.**
   - The import keeps the archive's `scenarioMatrix`, if any, in the engine sources, with its cells' vehicle
     index, pattern, tier, direction, status and times. COYPU's profile keys `TTP`, `100`, `130`, `150` and `K`
     are Builder's tiers `TTP`, `I100`, `I130`, `I150` and `K`; its direction keys `forward` and `reverse` are
     Builder's two directions.
   - A read-only method, `coypu.scenarios {alignment_id}`, lists the cells of the archive that made the alignment,
     each with COYPU's `rawTotalRunS` and `rawOriginDestS`, and, where a computed run of the same five exists, that
     run's id and its times from the same origin and destination stops.
   - Reading the matrix makes no run. The client's "the archive's scenarios" choice (contract 6) computes them.
6. **The compute dialog (client).** The ribbon's Compute runs opens a dialog, not a direct compute:
   - the alignment or design (the selected one, else the project's only one);
   - the vehicles, a checklist of the project's trainsets with each one's source (archive or catalogue), with
     all and none;
   - the tiers (`TTP` when the project has the published line speed, `I100`, `I130`, `I150`, `K`), the
     stopping pattern of the stops, and the directions;
   - a preset, "The archive's scenarios", that fills the choices from the matrix, when the archive has one;
   - a line with the number of runs the choice makes (vehicles × tiers × directions, less the not-permitted
     pairs it knows), and Compute.
   - While a compute runs, the dialog shows its progress and Cancel cancels the job, as the command does today.
7. **The run picker (client).** The timeline's picker groups the runs by vehicle, and each run's label reads its
   tier, pattern and direction, for example "I130 · Os · forward". A stale or unplayable run is marked as today.
   Picking a run binds it as today. With more than 12 runs, the picker offers a filter by vehicle, tier and
   direction. Where a run has a matching scenario cell, its tooltip gives COYPU's time beside Builder's.

## Acceptance criteria

1. Contract 1: synthetic archives built at test time from the repository's COYPU fixture by rewriting its
   `project.json`: (a) no run arrays, (b) empty run arrays, (c) a partial run. (a) and (b) import with their
   alignment, stops, vehicles and the one warning; (c) is refused as today.
2. Contract 2: archive (a) gives one trainset per vehicle of its list, with kept rows, and a compute on it gives
   runs whose times equal those of the same compute on the original fixture (which saved its runs) bit for bit.
3. Contracts 3 and 4: a compute of two tiers, one pattern and both directions for two vehicles gives eight runs;
   a second compute of one tier replaces only its four. A not-permitted pair gives no run and its warning.
4. Contract 5: an archive with a synthetic `scenarioMatrix` of four cells lists them; after the preset's compute,
   each cell names its run, and Builder's origin-to-destination time equals COYPU's within 0.5 s, or the report
   gives the difference and its cause.
5. Contracts 6 and 7: client tests of the dialog's choices and the count line, of the preset, and of the picker's
   grouping, labels and filter; one integration test that computes through the dialog against the real backend.
6. A capture of the dialog and of the grouped picker, at 1280 × 800 and 1600 × 900.
7. Mutants, each killed by a named test: the import refusing an archive without runs; a computed run's identity
   without its tier; the preset ignoring the matrix's vehicle indices.

## Out of scope

- Writing COYPU archives. COYPU's batch export and its matrix's CSV.
- The optimiser's geometry (T-129 covers its chainage maps).
- Any real archive in the repository: every test archive is synthetic, built from the existing fixture.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply. The gates and the hygiene set; the targeted backend runs
of the COYPU import, the compute, the protocol and the exact sets; the client unit and integration suites of
`coypu_shell` and `coypu_core`; the captures of criterion 6, each exit 0.

## As built (2026-12-21)

- **The wire.** `directions` are the ints 1 and −1. `coypu.scenarios` also lists what the dialog needs, so it
  makes no other call:
  - the vehicles, with their source, archive index, permitted tiers and whether each runs its own profile;
  - the tiers (TTP only when the published line speed is kept);
  - the patterns, the active pattern and the design tier.
- **The runs.** A computed run's `name` is the vehicle's name; its tier and pattern are fields. A recompute
  replaces only the runs of the same five (ADR 0013's amendment), so stale runs of other tiers or patterns stay
  listed.
- **TTP.** `engine_adapter` puts TTP in its run tiers with its storage keys. Every vehicle is permitted on it.
  The published line speed is copied into the engines' storage, and `has_published_speed` gates the tier.
  `engines` is unchanged.
- **Kept with the project.** The engine sources keep each vehicle's archive index, the scenario cells and the
  imported runs' tiers and patterns. A project saved with them reads as damaged in an older build (F311).
- **The client.**
  - The ribbon's Compute runs opens the dialog; a second press while a compute runs cancels it.
  - The picker groups by vehicle with headed sections (an OptionButton has no submenus). It does so only when a
    vehicle has two or more runs with a tier, so legacy and CSV runs stay flat in the project's order.
  - A Filter menu appears above 12 runs.
- **Criteria.**
  - 2: the compute on an archive without runs equals the compute on the fixture, bit for bit.
  - 4: Builder's origin-to-destination times equal COYPU's in the four cells of a synthetic matrix, 0.0 s.
    The reverse cells' COYPU times come from the shared engines under COYPU's rule, as COYPU itself cannot
    run here.
- **Findings:** F311 to F313.
