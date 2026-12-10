# T-160 — Isolated, parallel-safe test runs

## Context

Phase 2 runs several workers at once, each in its own git worktree, on one machine. Today that does not
work without a machine-wide lock:

- **F78.** Every client suite shares Godot's `user://` folder (on Windows `%APPDATA%\Godot\app_userdata\COYPU
  Builder`). One suite's cleanup deletes another suite's fixtures, and every test run writes into the user's
  real folder.
- **F73.** Live tests spawn `coypu-builder-backend serve` under the user's real `%LOCALAPPDATA%`. Each test
  backend writes its discovery record, provider cache and logs there.
- **F92.** Under load, a client suite misses the backend's 10 s port wait and fails, while the same suite
  passes alone.
- The usual workaround redirects `APPDATA` and `LOCALAPPDATA`. That has costs:
  - it hides the client's `uv` fallback, which looks under the real `%LOCALAPPDATA%\Microsoft\WinGet`;
  - a long redirected root trips the project store's 259-character limit (`io/project/store.py`,
    `LONG_PATH_LIMIT`).

This task makes every test run isolated by construction: any number of client and backend suites can run side
by side, and no test touches the user's own folders. It is the runway for Phase 2. It also re-checks F80: the
capture script appears to kill only its own process tree since T-155 C.

## Preconditions

- HEAD as of T-156 B1 (`2ad1069`). T-156 A2 and B2 are in flight in other worktrees. They touch
  `io/providers/cache.py` and `io/gis/cuzk_atom.py`, so keep your edits to those files to the path function
  alone; the architect merges.
- Godot 4.7.2 in `tools/godot` (from the main checkout; your worktree may lack it, so use the main checkout's
  binary with `--path <your worktree>/client`).

## Deliverables

- `backend/src/coypu_builder/paths.py` (new): the per-user folders.
- `backend/src/coypu_builder/config.py`, `server/discovery.py`, `io/providers/cache.py`,
  `io/gis/cuzk_atom.py`: each derives its folder from `paths.py`, with no other change.
- `backend/tests/conftest.py`: an autouse, session-scoped fixture that points `COYPU_BUILDER_HOME` at a
  folder under pytest's basetemp.
- `backend/tests/test_paths.py` (new).
- `client/ipc/discovery.gd` and `client/ipc/process_supervisor.gd`: the runtime and log folders honour the
  override, and the port wait honours the test override.
  - `client/core/backend.gd`'s `uv` lookup keeps reading the real `LOCALAPPDATA`; check that nothing here
    breaks it.
- `tools/run_client_tests.py` (new): the client test runner (see Contract).
- `.github/workflows/ci.yml`: the client job runs the suite through the runner.
- `client/tests/integration/test_isolated_run.gd` (new), or an equivalent test that proves the isolation.
- `docs/manual/` or the existing testing notes: how to run tests, and that runs may now go side by side.
  Name the file you chose in the report.

## Contract

1. **`COYPU_BUILDER_HOME`**, an environment variable naming a folder.
   - When it is set, every per-user folder of both the backend and the client lives under it:
     - backend: config (`config.toml`), runtime discovery records, provider cache, ČÚZK ATOM cache, logs;
     - client: the discovery folder it reads, and its failure logs.
   - When it is unset, every folder is exactly what it is today, so the interactive app is unchanged.
   - `coypu_builder/paths.py` exposes `home() -> Path | None`, `config_dir()`, `runtime_dir()`, `cache_dir()`
     and `logs_dir()`.
     - The sub-paths under the home are the worker's to choose, as long as they are short.
     - `domain/` must not import it; it is an `io`/`server`-level module.
2. **`tools/run_client_tests.py [--root DIR] [--keep] [gdUnit args…]`**, standard library only, runnable as
   `uv run --no-sync python ../tools/run_client_tests.py -a tests` from `backend/`, or with any Python 3.11+.
   - It creates a fresh, short, per-run root, by default under the system temp folder; `--root` puts it
     elsewhere, for example on D:.
   - It points `user://` there: `APPDATA` on Windows, `XDG_DATA_HOME` elsewhere. It sets `COYPU_BUILDER_HOME`
     under it and leaves `LOCALAPPDATA` alone.
   - It runs the gdUnit command line with stdin closed, using the Godot binary from `tools/godot` or the
     `GODOT` variable.
   - It prints gdUnit's Overall Summary and exits with gdUnit's exit code. It removes the root unless `--keep`
     is given.
   - It sets `COYPU_BUILDER_PORT_WAIT_SEC=60`.
3. **Port wait.** `ProcessSupervisor` reads `COYPU_BUILDER_PORT_WAIT_SEC` when it is set, and keeps 10 s
   otherwise. A port-wait timeout names the wait it used in its message.

## Invariants

- The interactive app's folders do not move when no override is set (CLAUDE.md: no surprise for users).
- No local absolute paths in committed files. LF line endings.
- `domain/` stays pure.
- No test may need the network. Tests skip, rather than fail, when `COYPU_DATA` is unset.

## Acceptance criteria

1. **Side by side.**
   - Two whole client suites run through the runner from the same worktree at the same time, with the full
     backend suite beside them; all three pass.
   - Record the three summaries and the wall times.
2. **The user's folders stay untouched.**
   - List these folders (names, sizes, mtimes) before and after a whole client suite run through the runner
     and after a full backend suite run; nothing is created, changed or removed:
     - `%APPDATA%\Godot\app_userdata\COYPU Builder`;
     - `%APPDATA%\COYPU Builder`;
     - `%LOCALAPPDATA%\COYPU Builder`.
   - A test proves this mechanically where it can, for example by asserting that every folder the client and
     a spawned backend report lies under `COYPU_BUILDER_HOME`.
3. **`uv` is still found** through the WinGet fallback when it is not on `PATH`.
   - A unit test may fake `PATH`.
   - Run once by hand with `uv` removed from `PATH`.
4. **The backend suite is isolated.**
   - `test_paths.py` covers each folder with and without the variable.
   - With the fixture in place, no backend test writes outside basetemp: show it by listing the real folders
     before and after.
5. **Port wait.** The runner's runs use 60 s, and interactive use keeps 10 s. A test covers the variable and
   the failure message.
6. **F80 re-check.** A capture (`tools/capture.ps1`, any short scenario) runs while a whole client suite runs
   through the runner. The suite passes, and the capture kills only its own tree. Say whether F80 can close.
7. **CI uses the runner** on both runners, and the documented command in your doc page matches it.
8. Mutants on scratch copies, each failing a test:
   - the override ignored in each of `paths.py`'s functions;
   - the client's discovery folder ignoring the override;
   - the port-wait variable ignored.

## Out of scope

- Moving the product's own `user://` files (settings, recent files): `user://` is redirected per run, not
  rewritten.
- The lock-free running of timing-sensitive tests: state which tests, if any, still need a quiet machine.
- `CLAUDE.md` (the architect updates the commands) and `ROADMAP.md`.

## Verification

- `uv run --no-sync pytest -q` (full backend suite) with `--basetemp` on D: if C: is short of space.
- `uv run --no-sync ruff check . ../tools` and `uv run --no-sync ruff format --check . ../tools`.
- The whole client suite through the runner; the touched suites in isolation.
- The side-by-side run of criterion 1, under the shared suite lock (the folder the architect names in the
  brief; create it with `mkdir`, write an `owner.txt`, remove it when done), since other agents still use it
  until this lands.
- LF byte checks on new files.

## Report back

- Any contract deviation first, with the reason.
- Per criterion: what ran, and the result.
- The mutant table.
- The folder listings of criterion 2.
- Whether F78, F73, F92 and F80 can close.
- `git status --short` and the diff stat.
