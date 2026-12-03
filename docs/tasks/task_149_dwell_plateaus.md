# T-149 — Dwell plateaus in the baked run table, and stop times in `run.get`

**Milestone:** P1.M4 (found while verifying T-141, 2026-12-03) · **Depends on:** T-114, T-115 · **Blocks:** T-141
(its stop markers and next/previous stop)

## Context

COYPU integrates `t[i] = t[i−1] + Δs/v_avg + dwell[i]`, with the speed in `Δs/v_avg` floored at
`CREEP_SPEED_MS` (0.5 m/s) near stops (`docs/data-contracts/coypu-kinematics.md`). A stop is therefore one
source row `i` at the stop's station whose time step from row `i−1` also holds the dwell. The train reaches
that station at `t[i] − dwell[i]` and leaves at `t[i]`.

`domain/kinematics/table.py: bake_run_table` interpolates linearly across the whole step, so the dwell is
smeared over the last grid metre. In the Kralupy `.coypu`, vehicle 0, around the Neratovice stop:

| row | station m | t s | speed m/s | accel m/s² | F_traction kN | F_braking kN |
|---|---|---|---|---|---|---|
| 375 | 375.000 | 46.320 | 0.949 | 0.000 | 0.0 | 21.79 |
| 376 | 376.000 | 78.320 | 0.000 | 1.330 | 0.9 | 0.0 |
| 377 | 377.000 | 79.546 | 1.631 | 1.330 | 68.0 | 0.0 |

The step from row 375 to 376 is 32 s: 2 s of travel at the creep floor, then the 30 s dwell. Baked today, the
train creeps from 375.0 m to 376.0 m over those 32 s, its speed falls linearly from 0.95 m/s to 0, and it
departs at once. It never stands still. The consequences:
- the speed readout shows 3.4 km/h falling to 0 through a dwell;
- the first time the lead reaches a stop's station is the departure, not the arrival. T-141's stop markers
  land 30 s late, and its shaded dwell spans cover the departure;
- the data contract says "A dwell falls out of this scheme automatically as a flat run of stations at ~0
  speed". That holds only for the synthetic `dwell_run` fixture, which has speed 0 on both sides of the dwell.
  The COYPU engine never produces that: the row before the stop row still moves.

The fix belongs in the backend, which owns the kinematics semantics (ADR 0007). The client keeps
interpolating the baked table.

## Preconditions

- `domain/kinematics/run.py`: `KinematicsRun` (station, time from 0, speed, accel, optional forces, direction,
  `stops`), `Stop(station_m, dwell_s, name, stop_id, patterns)`. A run's stops come from its own dwell rows:
  `_stops_from_dwell_array` (the `.coypu` path, `station_m[i]`) or `_detect_dwells_from_time_jumps` (the CSV
  path, `station_m[i + 1]`, the dwell being the excess over the creep floor's travel time).
- `domain/kinematics/table.py`: `RunTable`, `bake_run_table`, `_collapse_duplicate_times`.
- `server/handlers.py: handle_run_get` bakes and sends `RunGetResult(…, stops=tuple(_stop_dto(s) …))`.
- `protocol/messages.py: StopDTO`, `RunGetResult`.
- `shared/golden/run_table.json` from `tools/make_golden.py: run_table()`. The client's
  `client/tests/unit/test_run_table.gd` reads it.
- **Read first:** `docs/adr/0007-evaluation-locality.md`, `docs/data-contracts/coypu-kinematics.md`,
  `docs/tasks/task_141_timeline_bar.md` (Contract, `RunTable.stop_times`).

## Deliverables

| Path | Action |
|---|---|
| `backend/src/coypu_builder/domain/kinematics/table.py` | the plateaus; `RunTable.stop_times` |
| `backend/src/coypu_builder/protocol/messages.py` | `StopDTO.arrive_s`, `StopDTO.depart_s` |
| `backend/src/coypu_builder/server/handlers.py` | `run.get` fills them |
| `backend/tests/fixtures/synthetic/kinematics.py` | a COYPU-shaped dwell fixture, forward and reverse |
| `backend/tests/test_run_table.py`, `backend/tests/test_server_runs.py` | tests |
| `shared/golden/run_table.json` | regenerated with `tools/make_golden.py`, never hand-edited |
| `tools/make_golden.py` | only if the dwell sample's selection needs it |
| `docs/data-contracts/coypu-kinematics.md` | the bake paragraph and the stop times |
| the generated protocol docs | regenerated with the project's `gen_protocol_docs` (CI runs it with `--check`) |

## Contract

### The dwell row and its times

For each stop of a run, its **dwell row** is the source row `i ≥ 1` (after `_collapse_duplicate_times`) whose
station equals `stop.station_m` within 1e-6 m and whose step `t[i] − t[i−1]` is at least `stop.dwell_s`.
(Superseded by review decisions 1 and 2: the nearest such row within 1.5 m, one row per stop, in order along
the run.)
- `arrive_s = t[i] − stop.dwell_s` and `depart_s = t[i]`, on the table's time axis (it starts at 0).
- A stop with no dwell row, or with `dwell_s <= 0`, has no times and no plateau. It is not an error.

```python
@dataclass(frozen=True)
class StopTime:
    arrive_s: float
    depart_s: float

# RunTable gains, index-aligned with `stops`:
stop_times: tuple[StopTime | None, ...]
```

### The plateau

`bake_run_table` inserts the stand before resampling. For each stop with times, on `[arrive_s, depart_s)`:
- station is the dwell row's station, exactly (float64);
- speed and accel are 0;
- each force column that exists is 0.

At `depart_s` the table takes the dwell row's own values, which are the departure's. Between `t[i−1]` and
`arrive_s` it interpolates linearly from row `i−1` to the arrival (station `i−1` → station `i`, speed
`v[i−1]` → 0): the approach at the creep floor.

Outside the intervals `[t[i−1], t[i]]` of the dwell rows, every baked column is bit-identical to today's
bake. `dt_actual`, `row_count` and `duration` do not change.

### The wire

```python
class StopDTO(msgspec.Struct, frozen=True):
    station_m: float
    dwell_s: float
    name: str = ""
    stop_id: str = ""
    patterns: tuple[str, ...] = ()
    arrive_s: float | None = None   # T-149: set by run.get only
    depart_s: float | None = None
```

`run.get` fills `arrive_s` and `depart_s` from `RunTable.stop_times`, as float64 seconds. Every other method
that returns a `StopDTO` leaves them `None`. The fields are additive: follow the protocol's rule for an
additive field, and regenerate the protocol docs.

## Invariants

- **`domain/` stays pure:** numpy only, no I/O, no protocol types. `StopTime` lives in `domain/kinematics`.
- **float64 domain, float32 wire.** The columns go out as float32 as today; the stop times go out as JSON
  numbers.
- **Stations are absolute metres.**
- **Multi-modal.** A dwell is a stop of any mode, so no rail-only assumption.
- **Golden files are regenerated, never hand-edited.** The golden diff is a finding to report in full.
- **No paths that look local** in any file, tests included: no drive letters, even in made-up sample paths.
  Use `/projects/…` or paths built at runtime from `tmp_path` (the user, 2026-12-02).
- **LF line endings.**

## Acceptance criteria

1. **Kralupy, vehicle 0, Neratovice** (`station_m = 376.0`):
   - `arrive_s = t[376] − 30.0` and `depart_s = t[376]`, about 48.32 s and 78.32 s;
   - every baked row with `arrive_s ≤ t < depart_s` has station exactly 376.0, speed 0 and accel 0;
   - the rows between `t[375]` and `arrive_s` rise from 375 m to 376 m, and their speed falls from 0.949 to 0.
2. **All six stops** of both Kralupy runs have times, in increasing order, each with `depart_s − arrive_s` equal
   to its dwell.
3. **Outside the dwell intervals,** the baked columns are bit-identical to an `np.interp` of the source
   (today's bake), for both Kralupy runs. `row_count`, `dt` and `duration` are unchanged.
4. **Synthetic, COYPU-shaped:**
   - a fixture whose row before the stop still moves (`v > 0` at `station − 1 m`) and whose stop row carries
     departure values (`a > 0`, a traction force) gives an exact plateau with forces 0, and no speed spike;
   - the same run through the CSV path, with no dwell column (`_detect_dwells_from_time_jumps`), gives the
     same plateau and the same times;
   - a reverse run (direction −1) gives its plateau;
   - a stop with no dwell row gives `None` and no plateau, without an exception.
5. **`run.get`** returns `arrive_s` and `depart_s` on each stop. `import.coypu`'s stops carry `None` for both.
6. **The golden** is regenerated. Report every sample that changed, with old and new values. Only samples
   inside a dwell interval, and `dwell_index`, may change. `max_speed_index` does not.
7. **No regressions:**
   - `uv run pytest` is green;
   - `ruff check` and `ruff format --check` pass on `.` and `../tools`;
   - `gen_protocol_docs --check` passes;
   - the client's `test_run_table.gd` passes against the new golden.
8. **Bake time** for the Kralupy run is within 10 % of today's, measured as the median of 5 bakes.

## Out of scope

- **The client's use of the stop times.** T-141's `RunTable.stop_times()` reads them in its next round.
- **Stop patterns,** and which stops a run serves.
- **The creep floor,** and COYPU's parser.
- **A holding-brake force during a dwell.** The source gives none, so the forces are 0.

## Verification

```bash
cd backend
uv run pytest
uv run ruff check . ../tools ; uv run ruff format --check . ../tools
uv run python ../tools/make_golden.py
cd ..
tools\godot\Godot_v4.7.2-stable_win64_console.exe --headless --path client -s addons/gdUnit4/bin/GdUnitCmdTool.gd -a tests/unit/test_run_table.gd --ignoreHeadlessMode
```

Run the protocol docs generator the way CI does (see `.github/workflows`), with `--check` after regenerating.

## Report back

- Any contract deviation first, with its reason.
- The files changed, with every edit outside the Deliverables marked.
- Each acceptance criterion with its evidence.
- The golden diff, sample by sample.
- The bake timings.
- A mutation list: for each of the plateau's station, its speed, the arrival time and the "no dwell row" case,
  one removal and the test that fails.

## Decisions (the architect, 2026-12-03)

1. **Round 1 accepted these deviations:**
   - `test_coypu_v2.py` expects `arrive_s`/`depart_s` as `None` in `import.coypu`'s stop;
   - `docs/protocol/ipc.md` is unchanged, because the generator does not render `StopDTO` fields;
   - no protocol version bump for the additive fields;
   - the first qualifying row is the dwell row when a station is passed twice.

   Round 2 re-exports `StopTime` from `domain/kinematics/__init__.py`, and `handlers.py` imports it from
   there.
2. **Round 2: the stands are knots, not a patch.**
   - Round 1 patched each column after `np.interp`, with about 110 lines of helpers.
   - Round 2 inserts two knots per dwell row before the interpolation:
     - the arrival, moved up one float when it would sit on `t[i−1]`;
     - `nextafter(depart, −inf)`.

     Both hold the stand values.
   - One `np.interp` per column then gives the approach, the exact stand and the departure. Every other row
     is bit-identical to HEAD by construction.
   - A stand of one float or less is dropped and reports `None`.
   - The golden is byte-identical between the two rounds.
3. **Acceptance criterion 8 is relaxed.**
   - The bake is about 1.16 × HEAD on the Kralupy run (median of 300 interleaved pairs: 1.82 ms against
     1.57 ms). That is +0.25 ms: seven `np.insert` calls and the dwell search.
   - `run.get` bakes once per request, never per frame, and its float32 transfer costs more than that.
   - The gate is therefore an absolute one: at most 0.5 ms more than HEAD per bake of the Kralupy run.

## Review decisions (the architect, 2026-12-03)

The review passed with findings. Round 3 applies them; the wire, `StopTime` and the knot design stay.

1. **A stop matches its dwell row within the grid, not within 1e-6 m.**
   - Format-2 `.coypu` archives replace a run's stops with the stop records' stations (km × 1000,
     `io/coypu/archive.py`). The engine puts the dwell on the nearest grid row within 1 m, and the grid
     starts at `min(stationHorizontal) × 1000`, which is rarely a whole metre. A stop can therefore sit up to
     about 0.5 m from its dwell row, and today it would get no stand.
   - The dwell row of a stop is now the long-step row (`t[i] − t[i−1] ≥ dwell_s`) **nearest in station**,
     within `STATION_EPSILON_M_DEFAULT` (1.5 m).
   - The stand stays at the row's own station.
   - Test it with the Kralupy run's stops shifted by +0.3 m and −0.4 m (all six stand), and by 2 m (none
     does).
2. **Each dwell row serves at most one stop.**
   - Stops are assigned in their order along the run: by station in the run's direction (ascending for +1,
     descending for −1), with ties in their order in `stops`. `stop_times` stays index-aligned with `stops`.
   - Each stop takes the nearest qualifying row that comes after the previous stop's row in time.
   - A stop with no such row reports `None`.
   - So a station passed twice gives its two stops two rows, and two stops on one row give the second
     `None`, instead of reporting times that are not drawn.
   - Test both.
3. **The six surviving mutants are killed:**
   - the approach row in `coypu_dwell_raw` gets accel −0.45 and a nonzero traction force, so a stand that kept
     row i−1's accel or traction fails;
   - the tolerance is pinned by decision 1's tests;
   - "first row after the previous stop" is pinned by decision 2's tests;
   - a 20 s stop beside a 30 s stop pins the pre-filter's `min`;
   - a dwell row whose own speed is 0.3 m/s pins the stand's speed at 0;
   - the bit-identity test compares all six columns.
4. **The data contract** says three more things:
   - a duplicate timestamp right after a dwell row collapses it, and that stop then reports `None`;
   - when a dwell equals its step, the grid sample exactly at `arrive_s` still reads row i−1;
   - on the CSV path, `arrive_s` assumes the creep floor, so it is up to about 0.6 s late where the approach
     was faster; `depart_s` is exact.
5. **The wire is discoverable.** The `run.get` `MethodSpec` summary names `arrive_s` and `depart_s` on its
   stops, and `docs/protocol/ipc.md` is regenerated.
6. **Readability.** `column()` no longer closes over names that exist only under `if rows.size:`, and the
   comment that restates the code goes.
7. **Bake time.** The review measured +0.44 ms on vehicle 0 against the 0.5 ms gate; the worker measured
   +0.25 ms. The architect measures it again on an idle machine after round 3.
8. **Bake time after round 3** (the architect, 2026-12-03).
   - The machine could not be made idle, because other sessions kept the CPU at about 60 %.
   - Measured as the median of 400 interleaved pairs in one process:
     - vehicle 0: HEAD 1.71 ms, T-149 2.20 ms, +0.48 ms;
     - vehicle 1: HEAD 1.26 ms, T-149 1.66 ms, +0.34 ms.
   - This meets the 0.5 ms gate. The cost is mostly the seven `np.insert` copies; the matching loop is
     small.
   - No further tuning: `run.get` sends about 0.5 MB of float32 columns for the same run.

## Re-review decisions (the architect, 2026-12-03)

The re-review passed round 3 with findings. These go into one last round.

1. **A reverse run with two stops** is tested: the reviewer's `test_reverse_run_two_stops_both_stand`
   (300 m and 200 m, expecting `StopTime(12, 42)` and `StopTime(102, 132)`). It kills the mutant that drops
   `int(direction)` from the assignment order.
2. **The 1.5 m tolerance is pinned exactly:** Kralupy shifts of 1.4 m (all six stand) and 1.6 m (none does).
3. **A zero-dwell stop does not consume a row:** a zero-dwell stop before a real stop at the same station
   leaves the real stop its stand.
4. **The data contract** states the greedy rule, with the example of stops at 100 m and 102 m and one dwell
   row at 101.4 m: the first stop takes the row. It also states that the order by station assumes a run that
   does not reverse; an out-and-back run is out of scope, because `RunDirection` has only forward and reverse.
5. **No early return** for a run without stands. The 0.14 ms is accepted under Decision 8.
