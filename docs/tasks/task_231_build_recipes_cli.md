# T-231 — Build recipes, the headless CLI, reproducible ids and the I11 proof (backend and client)

**Milestone:** P4.M3 Interoperability and automation. **Depends on:** Part A: Phase 3 on master (commands, history
with params and origins, jobs). Part B: T-231 A; the exports it names as they land (T-213 reports, T-219/T-220
drawings, T-222/T-227 IFC, T-228 glTF, T-229 BCF).
**ADRs:** 0028 §1–§3 (recipes, CLI, reproducible ids), 0016 (definitions), 0013 (commands, history, revisions),
0014 (the document), 0010 (one public API, file rules).
**Estimate:** Part A high, L, 8–10 h; Part B high, M, 7–9 h.

## Context

I11 asks that whatever the app builds, the headless path builds identically. D36 asks for a headless CLI that
builds a project from a description and exports it, for CI and batch work. ADR 0028 decides:
- **A recipe** (`build/1`) is a list of IPC commands with symbolic references, so it is the same API the app uses
  (ADR 0010).
- **The CLI** runs it in process, through the server's own command layer.
- **Ids are reproducible** through a seeded id source, so two builds of one recipe give the same ids, and with them
  the same IFC GlobalIds.
- **The history exports as a recipe**, and a canonical dump of the document compares two builds byte for byte.

Exports named in a recipe are wired in as their tasks land; this task builds the mechanism and wires in what
exists when it runs. Every export added later registers itself in the same table (contract A4), so later tasks add
one row, not code here.

## Parts

- **A**: `build/1`, the runner, the in-process session, the id source, the CLI's `build` and `export`.
- **B**: `history.export_recipe`, the canonical dump, the I11 proof (a client integration test), the recipe of the
  T-241 smoke subset.

## Deliverables

- **A — `backend/packages/kernel/src/coypu_kernel/ids.py`**: `IdSource`, `random_source()`, `seeded_source(seed)`,
  `use_id_source(source)` (a context manager over a `ContextVar`), `new_id() -> uuid.UUID` reading it.
- **A — the id sites.** Every entity-id site in `server`, `design`, `model` and `document` calls `new_id()` and formats
  the value as it does now (`str(u)` or `u.hex`), so no file format changes. The sites include `design_commands`,
  `design_start`, `placement_commands` (its lineage and its guid), `structure_commands`, `junction_follow`,
  `rule_generators`, the handlers for project, alignment, run, variant and stage, and `model.sources`' `make_id` in the
  import workers. Session ids, temp-file names and lock tokens stay random. A test greps `server`, `design`, `model` and
  `document` for `uuid4(` and names each exclusion. The id source is carried into worker threads and process jobs that
  mint ids.
- **A — `backend/packages/server/src/coypu_server/inproc.py`** (new): `InProcessSession`, which opens a project
  with the lock, sends envelopes to the same handlers the socket path uses, runs jobs to completion, and records
  history with origin `cli`.
- **A — `backend/packages/server/src/coypu_server/recipes/`** (new): `schema.py` and `build_1.schema.json`,
  `runner.py`, `exports.py` (the export table).
- **A — `backend/packages/cli/src/coypu_cli/build.py`**, `export.py`; `__main__.py` registers them.
- **B — `backend/packages/document/src/coypu_document/canonical.py`**: `dump(project) -> bytes`.
- **B — `server`:** `history.export_recipe` in `coypu_server/recipes/export_recipe.py`; its message types in
  `coypu_protocol/messages_interop.py`.
- **B — client:** `client/tests/integration/test_i11_headless_equal.gd`, with the helper that starts the backend
  seeded (`COYPU_BUILDER_ID_SEED`).
- **B — `backend/tests/fixtures/recipes/kralupy_smoke/recipe.yaml`**: a small recipe on the Kralupy fixture used by
  the tests here and extended by T-241.
- **Tests:**
  - A: `backend/tests/test_id_source.py`, `test_recipe_schema.py`, `test_recipe_runner.py`, `test_cli_build.py`;
  - B: `test_canonical_dump.py`, `test_export_recipe.py`, `test_i11_backend.py`.
- **Docs:** `docs/data-contracts/build-recipe.md`, new; the CLI page; the protocol pages.
- **Methods.** Add the feature's tuple to `FEATURE_METHODS` (T-208 D), its server modules (`recipes/export_recipe.py`) to T-208 C's map, and every new error sentence to its package's `message_keys` table (ADR 0019; T-184 C's walk checks every module).

## Contract

1. **A — The id source.**
   - `new_id()` returns a `uuid.UUID`. Its callers keep their form (`str(u)` or `u.hex`).
   - `seeded_source(seed: str)` gives `uuid5(namespace, f"{history_cursor}:{sha256(method + canonical params)}:{k}")`,
     where `namespace` is the UUID made from the first 16 bytes of the SHA-256 of `seed`, `history_cursor` the history
     position the command runs at, `method` and the canonical params the command's own, and `k` counts the ids that
     command has made, from 0. The same command at the same history position gives the same ids in the app and in the
     CLI. A different command after an undo gets new ids. The revision is not a key: ADR 0013 §5 bumps it on every undo
     and redo.
   - The server sets the source, the history position and the method and params around each command; outside a command,
     a seeded source raises (an id made outside a command is a bug to find).
   - The app's backend is seeded only when `COYPU_BUILDER_ID_SEED` is set (tests), else random.
2. **A — `build/1`.** A recipe file holds:
   - `schema: coypu/build/1`;
   - `project`: `name`, `crs`, `base_point` (`auto` or `[E, N, H]`), optional `template`;
   - `steps`: each one mapping `{<method>: {params}}`, with optional `as: <symbol>` and `wait: true`;
   - `exports`: a list of `{<kind>: {path, …options}}` for the kinds of the export table.

   **References**: `$symbol` (a whole string) is replaced by the id the step named `symbol` created (its result's `id`,
   else the first entity it added); `$symbol.field` by that field of the step's result. `{file: <relative path>}` is a
   path beside the recipe for a parameter that takes a path, or the file's text for one that takes text (the method's
   parameter type decides). A path leaving the recipe folder is refused (`recipe.path_outside`), unless it starts
   with `${COYPU_DATA}`, which is expanded from the environment.

   **Allowed methods**: every method that mutates, and every read-only method, except those the table
   `RECIPE_EXCLUDED` lists with a reason (session control, file writes, the client's own events, binary display
   reads). An excluded method is refused with `recipe.method_excluded {method, reason}`.
3. **A — The runner.** `run_recipe(path, out, *, seed, clock, keep_partial, cancel) -> BuildReport`:
   - creates the project in a temporary file beside `out`, runs the steps in order with origin `cli`, waits for a
     step's job, and before the exports waits for every background job of the final revision (sweeps, kinematics,
     checks, quantities);
   - an error stops it with the step's index and source line, the method, and the error's code, key and message;
     nothing is written unless `keep_partial`;
   - on success it saves, moves the file to `out` (refusing an existing file unless `--force`), and runs the exports.
4. **A — The export table.** `EXPORTS: dict[str, ExportSpec]`, each with its option type and a function over the
   in-process session. This task registers `landxml` (existing), and the kinds whose methods exist on master when it
   runs. The others (`quantities`, `drawings`, `ifc`, `gltf`, `bcf`) are each registered by the task that adds the export,
   one row each (see Phase 4 conventions in `docs/tasks/README.md`).
5. **A — The CLI.**
   - `coypu-builder-backend build <recipe> -o <project.coypub> [--id-seed <seed>|random] [--time <iso>]
     [--keep-partial] [--force]`: the seed defaults to the recipe's text, so one recipe always builds the same ids;
     `--time` fixes the clock for dates in the document;
   - `coypu-builder-backend export <project.coypub> [--variant …] [--ifc <path>] [--quantities <path>]
     [--drawings <path>] [--gltf <path>] [--bcf <path>] [--force]`: the same export functions, read-only;
   - exit codes: 0 done, 1 a step failed, 2 a usage or file error, 3 an export's validation failed;
   - progress lines on stderr; the final report as JSON on stdout with `--json`.
6. **B — The canonical dump.** `dump(project) -> bytes`: every table as JSON lines sorted by key, the `entity.data`
   JSON re-encoded with sorted keys, floats by `repr`, blobs and file bodies by SHA-256, leaving out the `history`
   table and volatile fields (times, the lock, the history's origins, cache tables). Two documents of the same content
   give the same bytes.
7. **B — `history.export_recipe {path, overwrite}`** (a file-writing read, ADR 0010's rules):
   - writes the applied history up to the cursor as a `build/1` recipe: each entry one step with its stored params;
   - an id that an earlier step created becomes `$s<seq>` (and that step gets `as: s<seq>`);
   - each embedded source file and imported definition is written beside the recipe under `files/<sha256>.<ext>` and
     referenced with `{file: …}`;
   - an untracked entry (one no command made, T-166 B1) refuses the export with `recipe.untracked_entry {seq}`.

## Acceptance criteria

1. **A — Ids.** The seeded source gives the same ids for the same seed, history position, command and count; 10 000 ids
   over 100 different commands have no duplicate; the same command at the same history position gives the same ids, and
   a different command after an undo gets new ones; random mode is unchanged (a test of the form).
2. **A — Recipes.** The schema refuses, each with its key and line: an unknown method, an excluded method, a
   `$symbol` used before it is defined, a duplicate `as`, a path outside the folder, a missing `${COYPU_DATA}` when the
   recipe needs it (the error names the variable).
3. **A — The smoke build.** `build` of `kralupy_smoke` (import the fixture, a design from it, a section, a catenary
   array, a turnout, a variant with a changed VPI) exits 0; two builds give byte-identical canonical dumps; the same
   build with `--id-seed random` gives a different dump that differs only in ids (a test replaces ids by their first
   appearance order and compares).
4. **A — Failure.** A recipe whose 4th step fails exits 1, names step 4 and its line, and leaves no file; with
   `--keep-partial` it leaves the project after step 3, which opens in the app.
5. **B — Export recipe.** On a history of 40 entries made through the server (designs, edits, undo, a variant), the
   exported recipe builds a document whose canonical dump equals the original's when both are seeded with the same seed.
   An untracked entry refuses with its key.
6. **B — I11 in the app.** `test_i11_headless_equal.gd`: the app, seeded, builds a reduced scenario through its tools
   (an imported alignment, a section, a VPI drag, a catenary array, a turnout, a bridge), exports its history as a
   recipe, the CLI builds it with the same seed, and the two canonical dumps are byte-identical.
7. **Budgets.** A recipe from 500 history entries is exported in at most 5 s; the smoke build takes at most 60 s on CI.
8. **Mutants:**
   - A: the counter `k` not reset per command; the seed taken from the recipe's path instead of its text; a step's job
     not awaited; a write left after a failure;
   - B: the history table included in the dump; floats written by `str` with rounding; an id from an earlier step left
     literal in the exported recipe.

   Each must be killed by a named test.

## Out of scope

- The scenario recipes themselves (T-241, T-242).
- Scripting languages in recipes, loops or conditionals (N4: recipes run no code).
- MCP (T-232).

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- The client suite in an isolated run: `uv run python ../tools/run_client_tests.py -a tests`, and
  `check_strings.py` for new user-visible text.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.

## Report back

Deviations from the contract first, each with its reason; files changed outside the deliverables;
each acceptance criterion with its evidence (a test name or a measured number); the mutant table.

## Part A outcome (2026-12-15)

Landed with batch P4-1 (4d47300):
- `coypu_kernel.ids`: the seeded source, scoped per method by the history position and the canonical params,
  carried into threads and process jobs. `new_id()` returns a `uuid.UUID`; every caller keeps its old form.
- `build/1` recipes, the in-process session, and the CLI's `build` and `export`. The Kralupy smoke recipe and
  its copy of the fixture moved in from Part B; a test keeps the copy equal to the original.
- The kernel's own keys (`IDS_MESSAGES`) are developer errors and are not on the messages page.
- Left for Part B: seeded ids of a command that adds no history entry (F147).

## As built, Part B (2026-12-19)

The review accepted these readings of the contract:

- The quantities export's flag is `--report`, from the export table, as every flag is. The new rows `ifc`, `gltf`
  and `bcf` give `--ifc`, `--gltf` and `--bcf` (F181). An export whose validation finds faults exits 3.
- Contract 7 gains three reference forms: `$s<seq>#<n>`, the n-th id a step made, for a seeded build only;
  `$variant/$row`, a variant's copy of a design row; and `$base`, the Base variant.
- **The seeded id key uses the params the journal keeps** (`id_scope.py`): an import's paths, its query and every
  `job_id` are left out, so the app's import and the recipe's import mint the same ids (F236).
- History entries record their variant, in the column ADR 0014 §4 already had.
- F147 is closed by a test: a command that adds no entry keeps none of its ids.
- The canonical dump leaves out the project's name, which a save takes from the file's name.
- Every method that writes a file is in `RECIPE_EXCLUDED`, and a test keeps it so.
