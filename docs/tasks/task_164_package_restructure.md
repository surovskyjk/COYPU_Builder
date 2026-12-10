# T-164 — Workspace packages and client addons (P2.M0)

## Context

ADR 0012 (read it first) splits the backend into a uv workspace of packages and the client into feature
addons, with the dependency rules checked in CI. It runs as one scripted move. The script is developed now
against a frozen base, and re-applied once when no other worktree is in flight. This task has two parts that
run in parallel worktrees:

- **Part A, the backend:** `backend/packages/*`, the root meta-package, `tools/check_deps.py` (Python side)
  and CI.
- **Part B, the client:** `client/addons/coypu_{core,shell,viewport}`, `addon.cfg` files, and
  `tools/check_deps.py` (client side, in its own module `tools/check_deps_client.py` so the parts never edit
  the same file).

## Preconditions

- Base: HEAD `2ad1069`. T-156 A2/B2, T-160 and T-161 are in flight. Do not wait for them: your script must
  re-apply cleanly on a later base. The architect re-runs it after they merge.

## Deliverables

- **Part A:**
  - `tools/restructure/backend_map.toml`: every module path, old → new;
  - `tools/restructure/apply_backend.py`: standard library only, idempotent. It applies the map with
    `git mv`, rewrites imports in `backend/`, `tools/` and the docs' code references, writes the package
    `pyproject.toml` files, and prints a summary.
  - The applied result in your worktree: `backend/pyproject.toml` (the workspace root and the meta-package
    `coypu-builder`), `backend/packages/<name>/…`, `backend/uv.lock`.
  - `tools/check_deps.py`.
  - `.github/workflows/ci.yml`: the dependency check step.
  - `docs/architecture/packages.md` (new): the package table, the dependency graph and how to add a package.
- **Part B:**
  - `tools/restructure/client_map.toml`;
  - `tools/restructure/apply_client.py`: idempotent, `git mv` plus rewriting `res://` paths in `.gd`,
    `.tscn`, `.tres`, `project.godot` (autoloads) and the tests;
  - the applied result: `client/addons/coypu_*`, each with an `addon.cfg` that names its allowed addons;
  - `tools/check_deps_client.py`, called by `tools/check_deps.py` if present, otherwise run on its own in CI;
  - `docs/architecture/client-addons.md` (new).

## Contract

- **Package names and layers** are ADR 0012's table. You may move a module to a different package than the
  first cut suggests when its imports demand it, for example when a "pure" module imports another layer. List
  every such choice with its reason.
- **Import names:** `coypu_<name>` (`coypu_kernel`, `coypu_io_landxml`, …).
- **The meta-package `coypu-builder`** at `backend/` depends on every member. It keeps these unchanged:
  - `uv sync --extra gis` and `--extra mcp`, by forwarding the extras to the members;
  - the console scripts: `coypu-builder-backend`, `coypu-builder-mcp`;
  - `uv run pytest` from `backend/`.
  - The client's spawn command and the MCP docs need no change.
- **`tools/check_deps.py`:**
  - it exits 0 when every import of every package is declared in its `pyproject.toml` dependencies and
    respects the layer order;
  - otherwise it exits 1 and lists each violation (file:line, the import, the rule broken);
  - it runs in CI and in under 10 s.
- **Client addons:** `coypu_core`, `coypu_shell`, `coypu_viewport`; the rest of the client root stays the
  composition root.
  - `class_name`s do not change.
  - `addon.cfg` holds `[addon] depends=["coypu_core", …]`.
  - The client checker flags a script that uses another addon's `class_name`, preloads its path, or reaches
    its autoload without declaring it.

## Invariants

- **No behaviour change.**
  - Goldens (`shared/golden/*.json`) stay bit-identical: run `tools/make_golden.py` after the move, and `git
    diff --exit-code shared/`.
  - The wire protocol and `docs/protocol/ipc.md` stay identical (`gen_protocol_docs --check`), except for
    module paths, if the doc names any.
- **History.** Every move is a `git mv`, so `git log --follow` works.
- **Pure packages stay pure:**
  - `kernel`, `params`, `kinematics`, `model` and `design` import no `protocol`, `server` or `io`;
  - heavy optional dependencies stay lazy imports inside their `io-*` packages.
- **No local paths. LF endings.**

## Acceptance criteria

1. **Idempotent:** on a fresh checkout of the base, `apply_*.py` produces your tree exactly. A second run
   changes nothing.
2. **Part A tests:**
   - the full backend suite passes with the same count as the base (or explain each difference);
   - ruff and format are clean;
   - `gen_protocol_docs --check` passes;
   - goldens are unchanged.
3. **Part B tests:**
   - the whole client suite passes, with the declared test count equal to the base's;
   - `--headless --import` gives no errors;
   - a windowed run of the app opens the Kralupy project, and one capture matches the base's (any built-in
     scenario).
4. **The checkers catch violations.** Each checker fails on a planted violation in a scratch copy:
   - a `kernel` module importing `coypu_server`;
   - a `model` module importing `rasterio` at top level;
   - a viewport script naming a shell `class_name` without declaring `coypu_shell`.

   Each passes on the real tree.
5. **The dependency graph is acyclic.** The report includes it, as package → packages.
6. **CI** runs the check step on both runners, and the existing jobs still pass locally.
7. **Re-application:** the report says exactly how the architect re-runs the script on a newer base, and
   what to do if a file the map names has moved or a new file appeared (the script must list unmapped
   modules and stop, rather than guess).

## Out of scope

- Moving the backend tests into packages (ADR 0012, decision 4).
- Any new feature or refactor beyond the move and the import rewrite.
- `CLAUDE.md` and `ROADMAP.md`: propose the `CLAUDE.md` command changes in your report; the architect applies
  them.

## Verification

- Part A: the full backend suite from `backend/` with `--basetemp` on D:, then ruff, format, `gen_protocol_docs
  --check` and `make_golden.py`.
- Part B: the whole client suite.
- Both parts:
  - full suites and captures under the shared suite lock the architect names: `mkdir`, an `owner.txt`,
    remove it when done;
  - client runs with fresh, short `APPDATA` and `LOCALAPPDATA` roots on D:;
  - LF byte checks on every new file.

## Report back

- Deviations first.
- The final map: one line per package or addon listing its modules or folders.
- The dependency graph.
- Each criterion with its evidence.
- The re-application recipe.
- The proposed `CLAUDE.md` changes.
- `git status --short | head`, the count of renames, and the diff stat.
