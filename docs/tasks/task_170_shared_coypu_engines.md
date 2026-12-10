# T-170 — The shared COYPU engines (P2.M1)

## Context

The user decided (Phase 2 definition D13 and D55, 2026-12-10) that two parts of COYPU become one package
shared by COYPU and Builder:
- COYPU's vehicle engine;
- COYPU's permissible-speed and cant design.

After an edit, Builder then gives exactly COYPU's speeds and run.

The user's condition: **COYPU's results must not change.** On 2026-12-10 the user allowed the work in the
COYPU repository on a branch, and a push of that branch to GitHub.

Both repositories are public and MIT-licensed by the same author. The package lives in Builder's repository.

This task has two parts:
- **A**, here: the package and COYPU's switch to it, proven bit for bit.
- **B**, later, after T-164: Builder's adapter from its `Alignment`, catalogue and stops to the engines and
  back to `KinematicsRun`.

## Preconditions

- COYPU at tag `v0.4.0` (commit `4b295ff`). Its engine files have these SHA-256 values:
  - `vehicle_engine.py`: `2c1df35db025576a155c0ad4a06817577e4cf0d0dc6cd4f74189bcd813a403d5`;
  - `geometry_engine.py`: `d76dd0d55f7254ed6bdb11b075daeb7a3feba25da29978d3f430f800219d628f`.
- The user's own COYPU checkout must not be touched; the architect's environment notes say where it is. Work
  in a fresh clone on D:, with `origin` pointing at the GitHub repository `surovskyjk/COYPU`.
- Builder base: HEAD `2ad1069`. T-164 is turning `backend/` into a workspace with members in
  `backend/packages/*`. Your package is one more member there; it depends on no other Builder package.

## Deliverables

- **Builder:**
  - `backend/packages/engines/`:
    - `pyproject.toml`: the distribution `coypu-engines`, `requires-python >=3.13`, dependencies `numpy` and
      `pyclothoids` with ranges compatible with COYPU's pins;
    - `LICENSE`: a copy of Builder's;
    - `README.md`: what the package is, its origin (COYPU v0.4.0) and the rule that its modules change only
      with a proven-equal result;
    - `src/coypu_engines/__init__.py`;
    - `src/coypu_engines/vehicle_engine.py` and `src/coypu_engines/geometry_engine.py`, byte-identical to
      COYPU v0.4.0.
  - `backend/tests/test_coypu_engines.py`:
    - the two modules' SHA-256 equal the values above;
    - the package imports;
    - a smoke run of `GeometryCalculator` and `VehicleCalculator` on a small synthetic corridor built in code.
  - The backend's dependency on the package, wherever the current `backend/pyproject.toml` (or T-164's
    workspace, if it has landed) declares path dependencies.
  - `docs/data-contracts/coypu-kinematics.md`: a section on the shared package.
- **COYPU** (branch `feature/shared-engines` from `v0.4.0`, in a fresh clone):
  - `vehicle_engine.py` and `geometry_engine.py` become re-export shims (`from coypu_engines.vehicle_engine
    import *` plus any names `*` misses, such as private names and module constants that callers or tests
    use). No caller changes.
  - `requirements.txt` gains `coypu-engines`.
    - During development, as an editable path to your Builder worktree's package.
    - In the final commit, as `coypu-engines @
      git+https://github.com/surovskyjk/COYPU_Builder.git@<ref>#subdirectory=backend/packages/engines`. The
      architect supplies `<ref>` after the Builder side is committed; leave a clearly marked placeholder
      commit, or report what to change.
  - `COYPU.spec` (PyInstaller): it includes the package.
  - `tests/test_shared_engines_equivalence.py` (new): the gate below.

## Contract

- **Nothing inside the two modules changes.**
  - The package's modules are byte-identical to v0.4.0.
  - If an import inside them must change for the package layout, for example a sibling import, stop and
    report it instead of editing.
- **The gate:**
  - It loads the v0.4.0 modules from git (`git show v0.4.0:<file>`, loaded as modules under other names) and
    the package's modules, and runs both on the same inputs.
  - It compares every output array and every warning with `np.array_equal`, or exact equality for
    non-arrays.
  - The inputs:
    - every catalogue vehicle;
    - every speed profile (I100, I130, I150, K);
    - both directions;
    - with and without stops;
    - every `designApproach`;
    - both `runCalculationLoop` and `runCalculationLoopI` (`currentCant=True`);
    - over every corridor in COYPU's `tests/data` and its test helpers, the Kralupy corridor included;
    - then `VehicleCalculator` fed by each `GeometryCalculator` result, comparing all eight
      `KINEMATICS_RESULT_KEYS` arrays.
  - **Determinism:**
    - `GeometryCalculator` stops on a 20 s wall-clock budget (`ITERATION_TIME_BUDGET_S`), so the gate
      compares only cases where every `converged_<profile>` is True, and asserts that they are.
    - It reports how many cases it compared, and lists any skipped as unconverged. There should be none on
      the test corridors; if there are, report them.

## Invariants

- **Privacy:**
  - nothing from COYPU's `tests/data`, and no file of the user's other line data, enters Builder's
    repository;
  - Builder's tests build their corridor in code;
  - apply Builder's privacy, secret and hidden-character scans to every file you add in either repository.
- No local paths in committed files. LF endings in Builder (match COYPU's own convention in COYPU).
- Builder's `domain/` does not import `coypu_engines` in this part. Part B decides where the adapter lives.

## Acceptance criteria

1. **The package is identical:** the SHA-256 of both package modules equals v0.4.0's, by test.
2. **COYPU's gate passes with zero differences.** Report the case count, the corridor names and the run time.
3. **COYPU's whole test suite passes on the branch** with the same count as on `v0.4.0`. Run both and report
   both counts.
4. **The frozen build:**
   - `pyinstaller COYPU.spec` builds;
   - the frozen app computes one corridor's speeds and run headless or by its batch path, and they equal the
     source run's;
   - if the frozen app cannot run headless, report how you checked it.
5. **Builder:** `test_coypu_engines.py` passes, the full backend suite still passes, and ruff and format are
   clean. Report whether `pyclothoids` installs from wheels on Python 3.13 (Windows), and say whether Linux
   CI will need anything.
6. **COYPU's branch is pushed** to `origin` as `feature/shared-engines`, after the scans, with commits that
   say what moved and that results are proven unchanged.
   - No force-push.
   - No other branch is touched.
   - No pull request.
   - No merge to `main`.
7. **Builder:** nothing is committed. The architect commits through the usual path, then gives you `<ref>`
   for COYPU's final requirement.

## Out of scope

- Part B, Builder's adapter and its Kralupy equivalence.
- Any change to the engines' behaviour, performance or style.
- COYPU's other modules beyond the shims, `requirements.txt` and `COYPU.spec`.

## Verification

Builder:
- `uv run --no-sync pytest -q tests/test_coypu_engines.py`;
- ruff and format;
- the full backend suite under the shared lock.

COYPU:
- the gate;
- the whole suite on the branch and on `v0.4.0`;
- the frozen build check.

## Report back

- Deviations first.
- The gate's numbers.
- Both suite counts.
- The frozen-build evidence.
- The Builder files.
- The COYPU branch, its commits (hashes) and the push result.
- What `<ref>` must replace.
- Anything about `pyclothoids` wheels.
