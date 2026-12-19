# T-227 — IFC acceptance: the full fixture validated, GlobalId stability, the export dialog, class overrides and the import entries (backend and client)

**Milestone:** P4.M2 IFC 4.3 (its exit). **Depends on:** T-223 A and B, T-224 B, T-225, and T-226 for criterion 5.
**ADRs:** 0024 §4, §9, §10, §12; 0010 (file writes), 0013 (jobs), 0019 (tr, Fmt, keyed messages), 0028 §2 (CLI
exit codes).
**Estimate:** medium, M, 6–8 h.

## Context

P4.M2's exit: the scenario files pass an offline IfcOpenShell validation, and GlobalIds are stable across
exports. The scenario recipes come later (T-241, T-242, which depend on this task), so this task proves the exit on
an **IFC acceptance fixture** of scenario-1 size and gives those tasks one command to run on their own files. It
also gives the user the export dialog, the class override in the Inspector, and the import entries for IFC 4.3
alignments.

**Client placement:** everything goes in `coypu_shell`, not a new addon.
- The export dialog sits beside `envelope_export_dialog.gd` under File ▸ Export.
- The override is a section of the common entity sections (`ui/inspector_panel/`), beside status and stage.
- A separate addon for one dialog and one section would need a new Inspector seam for nothing.

## Deliverables

- **Backend:**
  - `backend/tests/ifc_fixture.py`: builds the acceptance fixture (contract 1) through commands, seeded;
  - `backend/tests/test_ifc_acceptance.py` and `test_ifc_guid_stability.py`, run by CI's backend job with the
    `ifc` extra;
  - `coypu_cli/ifc.py`: `coypu-builder-backend ifc validate <file> [--json]`, registered in `__main__.py`, with
    `backend/tests/test_cli_ifc.py`. The cli's `pyproject.toml` declares `coypu-io-ifc`.
- **Client (`coypu_shell`):**
  - `ui/dialogs/ifc_export_dialog.gd`, opened from File ▸ Export ▸ IFC 4.3…;
  - `ui/inspector_panel/ifc_section.gd`, added for every design-object selection;
  - File ▸ Import ▸ IFC 4.3 alignments…, and the new-project start `START_IFC` ("From IFC 4.3 alignments") in
    `new_project_dialog.gd` and `project_files.gd`. A re-import's `changes` are shown in the existing
    `change_report_dialog.gd`;
  - tests: `client/tests/unit/test_ifc_export_dialog.gd`, `test_ifc_section.gd`, and
    `client/tests/integration/test_ifc_flow.gd` against a running backend;
  - capture scenario `client/tools/capture/scenarios/ifc_export.json`.
- **Docs:** the manual chapter `26-ifc.md` in `docs/manual/en/` and `docs/manual/cs/` (export,
  validation, overrides, alignment import, IFC context); the translation template regenerated;
  `docs/data-contracts/ifc-mapping.md` completed with the acceptance fixture's product table.

## Contract

1. **The acceptance fixture** (`ifc_fixture.build(project_dir, seed) -> Path`), built through the server's
   commands:
   - the Kralupy design over its whole length, a derived parallel track, one section region per track;
   - two turnouts with their generated legs;
   - a catenary array on both tracks with contact wires, a platform, a level crossing;
   - a bridge with three piers, a tunnel, a culvert, a retaining wall;
   - 300 placed objects, a third of them world-anchored;
   - four stages (one `to_be_removed` only), every status, the common sets on twenty objects;
   - three class overrides;
   - quantities computed;
   - synthetic terrain.

   Its expected product counts per class are a table in the test, written from this definition, not from a run.
2. **`coypu-builder-backend ifc validate <file> [--json]`** runs the three layers of ADR 0024 §10 and prints the
   keyed report (text, or JSON with `--json`). Exit codes follow ADR 0028 §2: 0 valid, 3 findings, 2 a usage or
   file error. T-241, T-242 and T-243 run it on the scenario files. (Amended 2026-12-18: `ifc.export`'s own
   validation runs layers 1 and 2 only. It gains layer 3, with the exported alignments as the expected ones, so
   that an export reports what `ifc validate` reports (F197).)
3. **The export dialog.**
   - **Fields:**
     - an absolute path ending in `.ifc`, with a file picker;
     - the variant, the preferred one by default;
     - terrain (off) and its buffer;
     - sleepers (instances or none);
     - "Validate after export" (on).
   - **Overwrite:** confirmed in a second step, never assumed.
   - **The job:** `ifc.export`, then `ifc.validate`, with progress and cancel through `job.progress` and
     `job.cancel`.
   - **The result:** the product count, the unmapped kinds with counts, and the findings grouped by layer. Each
     finding is a translated sentence from its key and arguments, and its GlobalId can be copied.
   - **Refusals** are shown in the dialog with their keys translated, and leave it open.
4. **The IFC section** in the Inspector shows, through `ifc.mapping`:
   - the effective class and predefined type;
   - where they come from (override, item, mapping table);
   - the GlobalId, with a copy button.

   Editing:
   - the class picker lists `ifc.classes`, searchable;
   - the type picker shows the class's enumeration and `USERDEFINED` with a text field;
   - Apply sends `entity.set_ifc` for the whole selection;
   - Reset clears the override.

   The section refreshes on every revision change.
5. All strings go through `tr()`, and numbers through `Fmt`. No backend sentence is shown untranslated where a
   key exists.

## Acceptance criteria

1. **Validation.** The fixture's export has no finding at any layer, with layer 3 given the expected
   alignments, and none with the terrain option either. `unmapped` is empty, and the product counts per class
   equal the test's table.
2. **GlobalId stability.**
   - Two exports of the unchanged fixture with a fixed time are byte-identical.
   - An export after an edit and its undo is byte-identical to the one before the edit.
   - Edits and what they may change:

     | Edit | GlobalIds that may change |
     |---|---|
     | move an object; change its parameters; add a stage; set an override | none |
     | move a PI of the main design | only those whose path names that design or its derived track |
     | regenerate the catenary array | none of the masts' |
     | delete one object | only that object's and its relationships' |

     Every other GlobalId of the earlier export is present and unchanged.
3. **Budgets** (ADR 0024 §12), measured on CI's runner and on the target laptop, and reported:
   - exporting the fixture's preferred variant: at most 60 s as a job;
   - validating it: at most 120 s;
   - peak memory during the export: at most 2 GB.
4. **CLI.** `ifc validate` returns 0 for the fixture's file, 3 for each defective file of T-222's criterion 7
   (with its key in the JSON), and 2 for a missing file.
5. **A cross-check.** The fixture's export, imported as IFC context into a new project with the same CRS (T-226),
   gives one context object per element product. Each product's mesh lies within 1e-6 m of the source
   project's backend mesh, which proves the georeferencing end to end.
6. **Client.**
   - **The dialog** refuses a relative path and a non-`.ifc` path before sending, shows unmapped kinds and
     findings from a stubbed answer, and its cancel sends `job.cancel`.
   - **The section** shows the three sources, and Apply and Reset send the right parameters for a multiple
     selection.
   - **The integration test**, against a running backend: export, validate and override, then undo the
     override.
   - **The import entries** reach `import.ifc_alignments`. A re-import opens the change report.
   - `check_strings` passes.
7. **Capture.** `ifc_export.json` shows the dialog with its options, the result panel after a validation, and the
   IFC section of a mast with an override. The reviewer judges it.
8. **Mutants:**
   - the dialog sending a relative path;
   - Apply sending only the first selected id;
   - the stability test comparing only the count of GlobalIds;
   - `ifc validate` exiting 0 with findings;
   - the acceptance test skipping layer 3.

   Each must be killed by a named test.

## Out of scope

- The scenario recipes and their IFC files (T-241, T-242).
- Validation by third-party viewers or online services (ADR 0024 rejects the online service).
- Editing property sets in the IFC section: the common sets are edited where they are today (T-167).

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis --extra ifc`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- The client suite in an isolated run: `uv run python ../tools/run_client_tests.py -a tests`, and
  `check_strings.py` for new user-visible text.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.

## Report back

Deviations from the contract first, each with its reason; files changed outside the deliverables;
each acceptance criterion with its evidence (a test name or a measured number); the mutant table.

## As built (2026-12-19)

The review accepted these readings of the contract, and these decisions:

- **The IFC entries are one menu button on the Model tab, "IFC ▾",** with "Export IFC…" and "Import IFC
  alignments…" (`Ribbon.CMD_IFC_MENU`; `UiShell` owns the menu, as it owns Recent). Two buttons made the Model tab
  1351 px wide at 1280 px in engineering, over its 1256 px. The commands `CMD_IFC_EXPORT` and
  `CMD_IFC_IMPORT_ALIGNMENTS` keep their ids and have no buttons of their own.
- Criterion 2's "no change" means no GlobalId is removed or renamed. A new stage or override may add its own
  entities, checked by path. A PI move may change the ids of what is placed along the design, the array's
  regenerated members included (F250). Two exports are byte-identical when written to the same file name.
- **Criterion 5 holds for absolute and site placements only.** Products with an `IfcLinearPlacement` come back
  moved, up to metres (F247); the cross-check is a strict xfail with the gaps per class in its message. It counts
  every non-feature element with a body, and parses in process, because the child parse of the 81 MB export
  passes its deadline (F248).
- **The class override offers the class's enumeration only,** `USERDEFINED` included. The backend refuses other
  text, and the protocol summary now says so. Keeping the user's text as `ObjectType` is F249.
- `validate()` turns a file ifcopenshell cannot parse into `ifc.cannot_read`. `ifc.validate` passes the
  alignments of a file the backend wrote and has not seen change to layer 3 (F197).
- **Two fixes at the integration.** The `ifc_export` capture waits for the Inspector's WBS row (T-214 B) before
  it scrolls to the IFC section, since the row arrives later and pushed the Apply button out of view. T-231 B's
  recipe-export tests give their stand-in for `validate` the expected alignments, its new third argument.
