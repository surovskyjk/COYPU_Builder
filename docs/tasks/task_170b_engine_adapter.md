# T-170 Part B — Builder computes COYPU's speeds, cant design and runs through the shared engines

**Milestone:** P2.M1. **Depends on:**
- T-164: the `engines` package is a workspace member;
- T-169: the LandXML writer;
- T-170 Part A.

It uses T-163 B's job machinery when that has landed (contract 6).
**ADRs:** 0017 (shared kinematics), 0012 (packages), 0013 §5 and §8 (revisions, jobs). **Definition:** D13, D55.

## Context

T-170 Part A moved COYPU's `geometry_engine.py` and `vehicle_engine.py` into `backend/packages/engines`,
byte-identical to COYPU v0.4.0. COYPU's branch imports them from there. D13 and D55 promise that after an
edit, Builder gives exactly COYPU's permissible speeds, cant design and runs. P2.M1's exit asks for it on
Kralupy.

Today Builder only imports runs: from a `.coypu` archive, or from COYPU's kinematics CSV.

### What the architect's survey of both code bases found

**The engines' interface.**
- Both engines take one dict, `dataStorage`, and fill it in place.
- The geometry engine reads `LandXML.stationHorizontal`, in absolute km with two nodes per element, plus
  `geometryType`, a signed `curvature` per node, and `curvatureSign`. As-built mode also reads `cant` and
  `stationCant`. It reads the norm settings too.
- The vehicle engine reads stations, curvature, `stationVertical` and `slope` (‰), a speed profile by name,
  `settingsData.vehicles[]` in COYPU's raw units (km/h, t, kN bands), and `trainStops` in km.

**The engines are discontinuous.**
- Speeds round down to the iteration step (5 km/h by default).
- Cant rounds down and cant deficiency rounds up.
- Node stations and curvatures are compared with `==`.
- So a last-bit difference in an input can move a speed by a whole step. **Only bit-identical inputs give
  identical outputs.**

**COYPU's inputs come from `ParseLandXML`** (`readfile.py`, lines 89 to 493 in v0.4.0). It reads from the
text:
- each element's `staStart` and `length`, and the alignment's `length`;
- curvature as `1/float(radius…)`, with `INF` giving 0;
- the sign: −1 only for an exact lowercase `rot="ccw"`;
- cant as `|cant|` times the sign of its element, with an end point appended;
- the vertical, from the text of `PVI` and `CircCurve` only.

Builder's `Alignment` differs from that in several places:
- an arc's curvature is computed from its points, not its `radius`;
- the opposite sign convention;
- cant stored unsigned;
- `ParaCurve` stations included;
- exact spiral shapes.

Feeding the engines from `Alignment` directly would therefore differ.

**There is one wall-clock budget.** Each descent of `GeometryCalculator` stops after 20 s
(`ITERATION_TIME_BUDGET_S`). An unconverged result depends on the machine.

### The decision

The adapter reproduces COYPU's inputs exactly by reading LandXML text the way COYPU does:
- for a design or an edited alignment, the text that T-169's writer produces;
- for an imported alignment that has not been edited, the source file stored in the project.

The writer prints every float with `repr`, so the text carries Builder's numbers exactly. The port of
COYPU's input stage then gives what COYPU would compute from the same file. An exported file opened in COYPU
gives the same speeds.

The task has two parts, one after another, in one worktree:
- **B1, the adapter and its proof:** no server, no client.
- **B2, the service:** computing, serving, and showing in the client.

## Deliverables

**Part B1:**
- `backend/packages/io-coypu/src/coypu_io_coypu/engine_inputs.py` (new): the port of `ParseLandXML`'s
  engine-relevant part. It keeps the stations, element kinds, curvature and signs, cant, and the vertical,
  and drops the coordinates and map sampling. It parses through the same hardened `ElementTree` setup as
  `coypu_io_landxml.reader`. The port is written to be read beside COYPU's function: the same order of
  steps, with a comment naming COYPU's line ranges at each step.
- `coypu_io_coypu/engine_defaults.py` (new): COYPU v0.4.0's default settings and norm tables
  (`default_values.py`), as data.
- `coypu_io_coypu/engine_adapter.py` (new):
  - `build_data_storage(landxml_text, vehicles, stops, settings) -> dict`;
  - `run_cant_design(storage, mode) -> CantSpeedResult`;
  - `run_vehicles(storage, tiers, directions) -> list[KinematicsRun]`.
- `coypu_kinematics` (pure):
  - `speeds.py` (new): `CantSpeedResult`, holding per tier (I100, I130, I150, K) the stations in m, the
    permissible speed in m/s, cant D in mm, cant deficiency I in mm, `converged` and `iteration_count`;
  - `CoypuVehicleRows`: COYPU's raw vehicle rows, kept beside `VehicleSpec`.
- `coypu_io_coypu/vehicles.py` and `archive.py`: they keep each COYPU vehicle's raw rows (`trainParam`,
  `trainRes`, `trainTrac`, `lengthM`, `maxCantDeficiencyMm`, initial and final speed), and the stops in km,
  instead of only the SI conversion.
- `io-coypu`'s `pyproject.toml` declares `coypu-engines`.
- Tests:
  - `backend/tests/test_engine_inputs.py`;
  - `test_engine_adapter.py`;
  - `test_engine_equivalence.py`: a gate that needs COYPU and skips without it. It reads `COYPU_SOURCE` and
    `COYPU_PYTHON`, as T-169's interop test does.

**Part B2:**
- `coypu_protocol`:
  - `kinematics.compute {alignment_id, vehicle_ids?, stops?, tiers?, mode = "design", job_id?}`;
  - `speeds.get {alignment_id}`, which returns `CantSpeedResult` as float32 arrays relative to nothing
    (stations in m, speeds in m/s, mm);
  - computed runs listed by the existing `run.list` and served by `run.get`, with `origin: "computed"` and
    the revision.
- `coypu_server`:
  - the handler, run as a job: under T-163 B's token when it has landed, otherwise through `_offload` with
    the revision stamped;
  - a session cache keyed by the input hash and revision;
  - stale marking when the revision moves.
- Client:
  - a "Compute runs" action on the Run ribbon tab: the project's vehicles, both directions, the design tier
    and the current stops;
  - computed runs in the run picker, marked "computed" and, when stale, "stale";
  - a permissible-speed line in the profile panel, per tier, with a tier selector.
- The manual: the "Runs" page gains "Computing runs", in `en` and `cs`.

## Contract

1. **The input stage is exact.** For any LandXML text that COYPU's `ParseLandXML` accepts,
   `engine_inputs.parse(text, alignment_index)` returns the same keys COYPU puts into `dataStorage["LandXML"]`
   for the engines. Arrays are equal bit for bit, in the same dtype and order. COYPU's quirks are kept:
   - a missing `staStart` takes the previous station;
   - an element's end is taken from the next start or from `length`;
   - the sign is −1 only for `rot == "ccw"`;
   - the cant gets an appended end point and the sign of its element;
   - only `PVI` and `CircCurve` texts form the vertical.

   Where COYPU raises an error, the port raises a refusal with a sentence. The port first decodes bytes as
   COYPU's `ReadFile.Read` does: `utf-8-sig`, falling back to `cp1250`.

   **Undefined input (architect's amendment, 2026-12-10).** COYPU accepts some input whose result is
   undefined, and the port refuses it with a sentence:
   - non-finite numbers;
   - horizontal stations that decrease;
   - a span over 1,000 km.

   For such input COYPU's arrays depend on the numpy version, or the engines fail with a raw error. ADR 0017
   records this departure.
2. **The text the adapter reads:**
   - **An imported alignment that has not been edited:** the stored source file's text from the project,
     never a re-read of the user's disk.
   - **A design, or an edited or derived alignment:** `write_landxml` of its evaluated `Alignment`, in
     memory, with the writer's defaults.
3. **Vehicles, stops and settings.**
   - **Vehicles from COYPU** use their kept raw rows.
   - **Builder catalogue vehicles** are converted to rows by the inverse of today's SI conversion. Their
     result is documented as not bit-comparable to COYPU, because COYPU never saw those vehicles.
   - **Stops from COYPU** keep their km. Builder stops are converted with `s_m / 1000`.
   - **Settings** are COYPU v0.4.0's defaults, or the settings carried in an imported `.coypu` archive. The
     project stores which.
4. **Runs.** The vehicle engine's arrays become `KinematicsRun`s:
   - stations in m, speed in m/s, time in s with dwells, acceleration and the forces;
   - with `direction`, `vehicle_index` and the stops.

   The tier gating of COYPU's simulation runner applies: a vehicle whose `maxCantDeficiencyMm` is below a
   tier's ceiling gets no run for that tier. `normalise_run` applies as for imported runs.
5. **Convergence.**
   - **The flag.** `CantSpeedResult.converged` is per tier.
   - **A tier that did not converge** within the engine's budget is still returned. Its warning names the
     tier and the iteration count, and the client shows the warning beside the result.
   - **Equivalence** is claimed and tested only for converged tiers.
6. **Jobs (B2).**
   - **The revision.** `kinematics.compute` is stamped with the revision it read.
   - **When T-163 B has landed,** the job runs under its token and is cancellable. The engines cannot be
     interrupted, so a cancel discards the result when the engine returns, and the reply is `E_CANCELLED`.
     **The architect's call (2026-12-10):** the engines run in a child process, which a cancel kills. Report
     the start-up and transfer cost.
   - **A newer revision** marks every older computed result stale. The client shows stale results subdued
     until a new compute finishes.

## Invariants

- The engines are never edited (their README's rule). The adapter does not monkeypatch them or reach into
  their internals beyond the `dataStorage` keys COYPU itself uses.
- `coypu_kinematics` stays pure. The adapter lives in `io-coypu`, where km already lives (`CLAUDE.md`).
- Privacy:
  - nothing from COYPU's `tests/` or any COYPU data file is read or copied;
  - the equivalence fixtures are Builder's own (Kralupy, which is already in Builder's tests, plus
    synthetic corridors built in code);
  - `engine_defaults.py` holds COYPU's default values, which are the user's own code.
- No local paths in committed files. The gate reads its paths from environment variables.

## Acceptance criteria

1. **The input stage, against COYPU.** The gate runs COYPU's own `ParseLandXML` from `COYPU_SOURCE` with
   `COYPU_PYTHON` in a subprocess. On these inputs:
   - Kralupy's original file;
   - Kralupy as Builder writes it;
   - three synthetic corridors with clothoid, Bloss and cubic transitions, left and right curves, cant, and
     vertical curves;
   - a file with a missing `staStart`;
   - a file with an uppercase `rot`.

   Every engine key is bit-identical to the port's. Without COYPU, the gate skips with its reason.
2. **The outputs, against COYPU.** On the same inputs, COYPU's pipeline (parse, cant design, vehicles) and
   the adapter give bit-identical:
   - `cantPossible`, `cDef*` and `speedLimits*` for every converged tier;
   - the vehicle arrays for two COYPU-style vehicles in both directions, with stops.

   Report the number of values compared.
3. **Pinned without COYPU.** The converged outputs on Kralupy are pinned by SHA-256 in an ordinary test, so CI
   catches a change without COYPU present. A change to the pins is a finding to report.
4. **Edits.** After a T-172 edit of a synthetic design (a radius change), the computed speeds equal COYPU's on
   the exported file. Checked by the gate.
5. **Vehicles and stops.** A `.coypu` archive's vehicles and stops round-trip into the engine's rows exactly.
   Builder catalogue vehicles compute, and are marked "not COYPU-comparable" in the result.
6. **B2, the service.**
   - **Computing.** `kinematics.compute` on Kralupy returns within the engines' own time plus 0.5 s.
   - **Reading.** `run.get` serves the computed runs as the imported ones are served, and `speeds.get`
     serves the tiers.
   - **Stale.** A later edit marks them stale.
   - **The client.** The run picker shows them, and the profile shows the speed line. Integration tests cover
     both.
7. **Mutants**, each failing a test:
   - the sign taken from `rot.lower()`;
   - the arc curvature taken from the geometry instead of `radius`;
   - `ParaCurve` included in the vertical;
   - the cant appended end point dropped;
   - the tier gating ignored;
   - the unconverged warning dropped.

## Out of scope

- Automatic re-runs after every edit (P2.M2 wires them with T-173 and the bands).
- COYPU's optimisation, and projects whose geometry COYPU optimised: these are excluded and reported.
- COYPU's own `spiType` handling (F99). The engines use node curvatures only, so it does not affect them.
- Changing the engines' wall-clock budget: a COYPU-first change.

## Verification

- The full backend suite. The gate is run once with COYPU present: use a COYPU clone the architect names in
  the brief. Report its counts.
- The whole client suite for B2.
- `check_deps`, ruff, ruff format, `gen_protocol_docs --check`, and the goldens unchanged.

## Report back (per part)

- Deviations first.
- Each criterion with its evidence.
- The number of values compared, and the gate's counts.
- The mutant table.
- The files changed, with the diff stat.
