# T-243 — The MVP exit gate: both scenarios both ways, the budgets, the headset review and the report

**Milestone:** P4.M4 Presentation and VR, the Phase 4 exit (D41).
**Depends on:** T-241 (A and B), T-242, T-231 B (the I11 harness), T-232 (MCP authoring), T-235 B (video and
360°), T-236 B (the render bridge), T-240 (VR performance and the first headset sessions).
**ADRs:** 0028 §3 (the I11 proof), 0023–0027 (their budgets), 0026 (the VR acceptance route).
**Estimate:** medium, M, 6–8 h, plus at most one short headset re-check with the user (contract 8).

## Context

Phase 4 ends when D41's two scenarios run end to end and every milestone's exit criterion has evidence:

| Milestone | Exit criterion (ROADMAP) |
|---|---|
| P4.M0 | Totals equal the sum of their parts; a variant comparison lists differences in quantity and cost |
| P4.M1 | The scenario-1 drawing set reopens in a DXF reader at true scale |
| P4.M2 | The scenario files pass an offline IfcOpenShell validation; GUIDs are stable across exports |
| P4.M3 | A project built by the CLI from files equals the same project built in the app (I11) |
| P4.M4 | Scenario 1 reviewed on the target headset at its native rate; a VR markup opens as a BCF issue on its object; a still renders through the bridge |

T-241 and T-242 build the scenarios and check their contents. This task proves the rest:
- the same project built two ways;
- the budgets, measured on the target PC;
- the VR acceptance on the final build (T-240's record, re-checked if needed);
- the exports free of local paths;
- the manual's Phase 4 chapters followed once against the app;
- a report that gives each criterion its evidence.

Large findings get their own tasks, T-245 to T-249. This task does not fix them.

## Deliverables

- **`server`:** `recipe.run {path, exports?, job_id?}`, a job (contract 1). It is this task's one new method,
  and MCP exposes it.
- `client/tests/integration/test_scenario_app_build.gd`: builds each scenario in the running app (contract 1).
- `backend/tests/test_scenario_mcp.py`: blocks of scenario 2 authored through MCP (contract 2).
- `backend/tests/test_export_privacy.py`: the output scan (contract 4).
- `tests/test_repo_hygiene.py`: T-207 C's content scan, extended for the scenarios' output paths (contract 5).
- `tools/measure_budgets.py`: the headless budgets, written as JSON (contract 3).
- `docs/acceptance/mvp.md`: the acceptance report (contract 7).
- Fixes to the manual's Phase 4 chapters that following them shows (contract 6).
- `tools/run_client_tests.py`: assembles the scenario before the app build test, and sets `COYPU_TEST_SHEET_FEEDS` (T-242).
- **Methods.** Add the feature's tuple to `FEATURE_METHODS` (T-208 D), its server modules (`recipes/runner.py` (T-231 A)) to T-208 C's map, and every new error sentence to its package's `message_keys` table (ADR 0019; T-184 C's walk checks every module).

## Contract

1. **Both ways (I11).** For each scenario:
   - **`recipe.run {path, exports?, job_id?}`** runs a recipe in the app's own backend session. It uses
     T-231's runner, but each step goes through the session's dispatcher, the path every socket request
     takes. The recipe's `project` block becomes a `project.new` in that session. The client stays attached
     and draws as the build goes. History entries carry the session's origin. The recipe's exports are written
     only when `exports` is true (default false); this test leaves them off.
   - **The app build.** A client integration test starts the app and its backend with the test-only seed of
     ADR 0028 §3 (`COYPU_BUILDER_ID_SEED`, T-231). The scenario is assembled beforehand by the test runner
     (`tools/run_client_tests.py`), with T-241's `assemble_scenario`. The test calls `recipe.run` through the
     `Backend` autoload, waits for the job, and saves. While `recipe.run` runs, the client sends no command. The scenario's
     sheet feeds come from `with synthetic_sheet_service(box) as feeds:` (T-242), set by `COYPU_TEST_SHEET_FEEDS`.
     `tools/run_client_tests.py` assembles the scenario, so it is in this task's Deliverables:
     `client/tests/integration/` and `tools/run_client_tests.py`.
   - **The CLI build.** `coypu-builder-backend build` with the same seed.
   - **The round trip.** `history.export_recipe` of the app-built project, built again by the CLI with the same
     seed.

   The three canonical dumps are compared byte for byte.
2. **MCP authoring (D36).** A test drives the MCP server with `--allow-writes` through the `mcp` package's
   client. It authors scenario 2's blocks 1 to 4 (project, tram line, cross street, junction) with the backend
   seeded. Its canonical dump equals the CLI build of a recipe cut to the same blocks.
3. **Budgets.** `tools/measure_budgets.py` runs every headless budget of ADRs 0023, 0024, 0027 and 0028 on both
   scenarios: builds, quantities, the estimate, the comparison, the drawing set, IFC export and validation, glTF
   and BCF. It runs each three times and writes the median and the worst, as JSON, with the machine described
   generically (CPU class, cores, RAM, OS). The client budgets are taken from their own tests' records:
   - ADR 0025: a 4K still, the 1080p video's frame rate, a 360° image, a still through the render bridge;
   - ADR 0026: the VR frame times.
4. **No local paths in outputs.** `test_export_privacy.py` exports every format from both scenarios:
   - the formats: IFC, DXF, PDF, SVG, CSV, XLSX, glTF, BCF and LandXML;
   - the search: every text field, header, metadata entry and XLSX document property;
   - the targets: absolute paths, the current OS user name, the host name, and the expanded value of
     `COYPU_DATA`.

   A file is searched as text, and inside its zip members for XLSX and BCF. Zero hits is the only pass.
5. **The path scan.** T-207 C's content scan in `tests/test_repo_hygiene.py` covers drive-letter and home-folder paths,
   with its allow-list and the reason for each entry. This task extends that scan; it does not add a second one
   (`tools/check_paths.py` is not added). The worker runs the test on the whole repository and resolves every hit: a
   fix, or an allow-list entry with a reason.
6. **The manual.** The worker follows each Phase 4 chapter once in the app, in English, and checks the Czech
   chapters for the same steps. The chapters cover quantities, drawings, IFC, review and BCF, automation (CLI
   and MCP), presentation and output, VR, and the two tutorials. A step that does not work as written is fixed in
   the text or, if the app is wrong, reported as a finding. Screenshots are made again by the capture tool.
7. **`docs/acceptance/mvp.md`**, in English:
   - one row per exit criterion of the table above and per D41 scenario, with its evidence: a named test, a
     measured number with its limit, or the session record;
   - the budgets table from contract 3;
   - the headset record (contract 8);
   - every open finding, with its severity.

   It names no person, no local path and no product; the PC and the headset are described generically.
8. **The headset record.** T-240's session 2 is the VR acceptance. It covers:
   - scenario 1 at the agreed rate (90 Hz by default) over the cable;
   - T-240's route with the runtime's performance overlay;
   - the user's review, with a markup exported to BCF and opened as a topic on its object in a fresh project.

   This task cites that record. If any change after session 2 touched the client's rendering, streaming or XR
   code, it holds one short re-check on the final build, using T-240's session 3 checklist. That is the last of
   the user's two or three sessions, never an extra one. The user's verdict is recorded in their own words.

## Acceptance criteria

1. For both scenarios, the app build, the CLI build and the round trip give three identical canonical dumps.
2. The MCP-authored blocks give a dump identical to the cut recipe's.
3. Every budget has a measured median and worst value. Each passes, or the report lists it as a finding with
   its number.
4. VR, over the acceptance route, on the final build (session 2, or the re-check):
   - zero reprojected frames, as the runtime's overlay reports them;
   - fewer than 1 % dropped frames;
   - a GPU frame time at the 99th percentile within ADR 0026's limit (9.0 ms at 90 Hz).

   The markup opens as a topic on its object after the BCF round trip.
5. A still of scenario 1 renders through the render bridge with the user's installed program, and the report
   gives its time.
6. `test_export_privacy.py` finds zero hits. `test_repo_hygiene.py` passes in CI, and every allow-list entry has a
   reason.
7. **A clean checkout.** In a fresh clone in a new folder, run the commands of CLAUDE.md:
   - `uv sync` with the project's extras;
   - the Godot import;
   - the backend suite, the client suite, and both scenario tests.

   All pass. With `COYPU_DATA` unset, only tests that need the network, `${COYPU_DATA}`, Blender or `COYPU_SOURCE` skip,
   plus the deselected `slow` marker.
8. The new dependencies in `uv.lock`, compared with the Phase 3 lock, are exactly the ones the user approved
   (P4-D5). Each has its licence noted, and the font's licence text ships beside the font.
9. `docs/acceptance/mvp.md` gives every row of contract 7 its evidence, or names it as open.

## Out of scope

- Fixing findings beyond a few lines: they become T-245 to T-249.
- A standalone headset build, and STEP import (both Phase 5).
- Performance work: a missed budget is reported here and fixed in its own task.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis --extra ifc --extra xlsx --extra pdf`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- The client suite in an isolated run: `uv run python ../tools/run_client_tests.py -a tests`, and
  `check_strings.py` for new user-visible text.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.
- `uv run pytest tests/test_repo_hygiene.py` and `uv run python ../tools/measure_budgets.py` on the target PC.
- The clean-checkout run of acceptance criterion 7, in a new folder outside the working copy.

## Report back

Deviations first; every measured time and count against its limit; the warnings and findings, each
with its severity; for real-data runs, the provider versions and the cache state.
