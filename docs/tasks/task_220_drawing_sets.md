# T-220 — Drawing sets: `drawing_set/1`, generated sets, the export job, and the scenario-1 set at true scale (backend)

**Milestone:** P4.M1 Drawings (its exit). **Depends on:** T-215 B (sheets, `drawing.compose`), T-216 B, T-217, T-218
(A and B), T-219 (A and B).
**ADRs:** 0023 (§2 `drawing_set/1`, §9, §11), 0010 (writing files), 0013 (one command, jobs), 0016 (definitions),
0014 (stages).
**Estimate:** medium, M, 6–8 h.

## Context

P4.M1 ends when "the scenario-1 drawing set reopens in a DXF reader at true scale". The views exist (T-216 to
T-218), and so do the writers (T-219). What is missing is a set: a definition that says which sheets a track's
drawings need, a command that lays them out over a station range in one undoable step, and an export job that
composes and writes them. The CLI's export (T-231 A, through this task's `EXPORTS` row) calls the same function as the job.

## Deliverables

- **`coypu_drafting/sets.py`:** the `drawing_set/1` loader and `plan_set(...) -> SetPlan` (pure);
  **`catalogue/drawing_set_default.yaml`**, opening with a comment that it is an example.
- **`coypu_server/drawing_sets.py`** (`drawing.generate_set`), **`drawing_export.py`** (`export_sheets`, the
  `drawing.export` job), their lines in `drawing_views.py` and `messages_drawings.py`; the `DrawingView`'s
  `crs_bounds` (the project's extent) for the model regions.
- **Tests:** `backend/tests/test_drawing_set_schema.py`, `test_drawing_set_plan.py`, `test_drawing_generate_set.py`,
  `test_drawing_export.py`, `test_drawing_set_scenario.py`.
- **Docs:** `drawings.md` gains drawing sets and the export; the protocol pages.
- **`EXPORTS`:** this task adds its row for drawings to the export table of T-231 A. Each export task adds its own
  row (see Phase 4 conventions in `docs/tasks/README.md`); T-241 adds none for drawings.
- **Methods.** Add the feature's tuple to `FEATURE_METHODS` (T-208 D), its server modules (`drawing_sets.py` and `drawing_views.py`) to T-208 C's map, and every new error sentence to its package's `message_keys` table (ADR 0019; T-184 C's walk checks every module).

## Contract

1. **`drawing_set/1`** (strict YAML; `schema: coypu/drawing_set/1`):
   - `name`; `style` (a built-in name or a hash); `numbering: {prefix, start, digits}`;
   - `sheets`: a list of series, each with `kind`, `template` (a built-in name or a hash) and `title` (a template
     over `{set}`, `{from}`, `{to}`, `{stage}`, `{label}`, `{n}`), and the kind's members:
     - `cover`: a legend viewport over the template's drawing area;
     - `plan`: `scale`, `overlap_m`, `extend_m`, `orientation`, `layers`, `statuses`, `options`, and `per_stage`
       (bool) for a stage plan;
     - `profile`: `scale`, `vertical_scale`, `bands`, `options`;
     - `cross_sections`: `scale`, `spacing_m`, `include`, `options`;
     - `detail`: `scale`, `at: platforms|junctions`, `base: plan`, `margin_m`;
     - `schematic`: `options`.

   Refusals carry `file:line:column` and `drawing_set.*` keys. The example holds:
   - a cover with the legend;
   - plans at 1:1000 extended 200 m, and stage plans;
   - profiles at 1:1000/1:100 with all seven bands;
   - cross-sections at 1:100 every 100 m plus the structure ends;
   - details of the platforms at 1:200;
   - a schematic.

   That is the set scenario 1 needs (T-241).
2. **`plan_set(view, definition, alignment_id, s_from, s_to, definitions, metrics) -> SetPlan`** (pure,
   deterministic). A `SetPlan` is the sheets in order, each with its number, title, template, style and viewports
   (T-215 contract 2):
   - **plan strips** cover `[s_from − extend_m, s_to + extend_m]`, clamped to the alignment.
     - The strips abut: one ends where the next starts, which is where T-216 B draws their match lines.
     - Each strip is the longest range, found by bisection to 1 m, whose centreline and corridor (the widest daylight
       extent over the strip, plus 10 m) fit the drawing area at the scale, oriented `along_alignment`, with
       `overlap_m` of the frame left free at each end;
   - **stage plans**: with `per_stage`, the plan series once per stage of the variant (ADR 0014), each viewport with
     `StageFilter(stage, up_to)` and `{stage}` in its title;
   - **profiles**: abutting ranges, each as long as the profile area at the horizontal scale;
   - **cross-sections**: the stations of `spacing_m` and `include`, sorted and merged within 0.5 m. One cell size is
     used for the whole series (from the largest section). Each sheet holds what its grid holds, and the next sheet
     continues;
   - **details**: one per cluster of the selected objects in the range. Objects closer than 50 m form a cluster.
     The box is the cluster's bounds plus `margin_m`, at the detail's scale. A box larger than the drawing area is
     cut to it around its centre, with `drawing.detail_too_large`. Details are labelled A, B, C… and name the plan
     strip that holds their centre as their parent;
   - **cover** and **schematic**: one sheet each.
3. **`drawing.generate_set {drawing_set, alignment, s_from, s_to, name?, variant?}`** (command): creates one sheet
   set with all its sheets in **one change set**, so one undo removes it.
   - The set definition, the templates and the style are embedded by hash.
   - Answer: `{sheet_set_id, sheet_ids, issues}`.
   - More than 500 sheets is refused with `drawing.set_too_large`.
4. **`drawing.export {job_id?, sheet_ids | sheet_set_id, format: pdf|dxf|svg, path, overwrite, time?}`** (a long
   request, a job):
   - **Path rules (ADR 0010).** `path` is absolute, outside the repository, in an existing folder. Every file the
     writer would create (the SVG per sheet, the DXF's images) is checked before anything is written. Existing files
     are refused unless `overwrite`.
   - **Work.** It runs in a worker thread with progress phases `composing` (sheets done of total; the cache serves
     current compositions) and `writing`. Then it calls the writer, with `layout_regions` and the project's
     `crs_bounds` for the DXF.
   - **`time`** (ISO 8601) fixes every date in the files, for reproducible bytes.
   - **Answer:** `{files, sheets, unplaced (the count), issues: [{sheet_id, key, args}]}`.
   - **Cancel:** `job.cancel` ends it with `E_CANCELLED` within 0.5 s, and no file is left.
   - **`export_sheets(state, sheet_ids, format, path, *, overwrite, time, cancel, progress) -> ExportResult`** is
     the in-process function the job runs. The CLI's `EXPORTS` row for drawings (this task) calls it too.

## Acceptance criteria

1. **Schema.** The example loads. Mutated files (an unknown kind, a missing scale, a title with an unknown field) are
   refused with their keys and positions.
2. **Plan strips.** On Kralupy's design:
   - the strips cover `[s_from − 200, s_to + 200]` with no gap, each ending where the next starts within 1e-9 m;
   - each strip's centreline and corridor lie inside its frame (1e-6 mm);
   - each strip is longest within 1 m: one 1 m longer would not fit.
3. **Other series.**
   - Profile ranges abut.
   - Cross-section stations are the multiples of 100 m and the bridge's ends.
   - Each platform cluster gets one detail whose box holds it.
   - A variant with two stages gets two stage-plan series.
4. **One step.** One undo removes the generated set; redo restores identical rows.
5. **True scale (the exit).** On a scenario-1-sized project built in the test (Kralupy's design over 3 km with a
   parallel second track and its corridor on synthetic terrain, two turnouts, a bridge and platforms), with the set
   generated from the example. T-241 repeats this on the scenario's own recipe:
   - the DXF is read by ezdxf, and `audit()` reports no errors;
   - the distance between two key points measured in model space equals the domain's within 1e-6 m;
   - every viewport's scale is 1000/N within 1e-12 relative;
   - every layout's paper size is its A size within 0.01 mm;
   - the PDF has one page per sheet, and there is one SVG per sheet, each parsing.
6. **Path rules.** A relative path, a path inside the repository, a missing folder, and an existing file without
   `overwrite` are each refused with their key, before any file is written.
7. **Budget** (ADR 0023 §11), measured and reported:
   - the set of criterion 5 (about 20 sheets), composed and written as PDF, DXF and SVG in three exports: at most
     60 s in total;
   - a cancel takes at most 0.5 s and leaves no file.
8. **Labels.** The share of labels reported `unplaced` over the set of criterion 5 is reported, and is under 5 %
   (T-241's bar).
9. **Mutants:** strips that overlap instead of abutting; a set generated as many undo steps; an export that leaves
   a partial file after a cancel. Each must be killed by a named test.

## Out of scope

- A sheet index table on the cover; sets spanning several alignments (one alignment per call; a project with
  several runs the command per alignment).
- The client's dialogs (T-221 A).

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis --extra pdf`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- The written DXF of the true-scale test reopened by `ezdxf.readfile` and checked by ezdxf's `audit()`.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.

## Report back

Deviations from the contract first, each with its reason; files changed outside the deliverables;
each acceptance criterion with its evidence (a test name or a measured number); the composition times
against ADR 0023's budgets; the mutant table.

## As built (2026-12-19)

The review accepted these readings of the contract:

- `DrawingView` also has `stage_names()`, which `{stage}` needs.
- `{n}` is the sheet's code, the prefix and the number padded to `digits`, kept in the sheet's user field
  `sheet.code`. The DXF layouts are named by it. `{from}` and `{to}` are displayed chainages.
- `include` also takes `structure_ends` and `region_changes`; `orientation` takes `along_alignment`, `north_up` or
  an angle in degrees.
- A detail's parent is the strip of the first plan series without `per_stage`.
- `drawing.generate_set` plans on a worker and refuses with `drawing.set_changed` when the content changed
  meanwhile. The export fills the composition cache, so a second export composes nothing.
- The recipes' `drawings` row exports every sheet of every set when no `sheet_set_id` is given.
- **Criterion 8 is measured on distinct labels.** A cross-section table point that coincides with a placed point,
  such as the cess edge on the formation edge, is left out (T-218 A's contract A5 reports it by design). On the
  scenario the raw share is 9.1 % and the distinct share 3.5 %; the test prints both, and the export's `unplaced`
  stays raw (F233).
- The content key read the terrain's revision too early, so a fresh project's first composition was never served
  from the cache. Fixed here, with a test (F234).
