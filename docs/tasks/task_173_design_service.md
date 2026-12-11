# T-173 — Alignment designs in the document: commands, previews and export (P2.M2, backend)

## Context

Several pieces are already settled:
- T-172 gives the pure `AlignmentDesign` core (ADR 0015): evaluation, feasibility, derivation from an
  import, and span-local edits returning `EditResult(design, span, evaluation)`;
- T-166 gives the command layer, the history journal and schema 2 (ADRs 0013 and 0014);
- T-169 gives the LandXML writer.

This task joins them. A design lives in the project as an entity of its variant. Every change to it is an
undoable command. While a handle is dragged, the backend answers previews at drag rate.

The client tools (PI and VPI handles, ghosts, readouts) are T-174. This task is backend only, and proves its
budgets in process and over IPC.

## Preconditions

- T-164, T-166 (A, B1, B2), T-169 and T-172 have landed. Work on the base the architect names.
- Paths use the package layout of ADR 0012: `coypu_design.alignment` holds T-172's core.

## Deliverables

- `backend/packages/document/…`:
  - the migration from 2 to 3, adding the `alignment_design` table;
  - the codec for `AlignmentDesign`;
  - `CURRENT_SCHEMA_VERSION = 3`.
- `backend/packages/server/…`:
  - `design_commands.py` (new): `design.create`, `design.derive`, `design.edit` and `design.delete`, as
    commands;
  - `design.preview`, read-only and coalesced;
  - `design.export_landxml`;
  - the evaluation cache;
  - designs served by the existing `alignment.*` read methods.
- `backend/packages/protocol/…`: the new messages. `docs/protocol/ipc.md` is regenerated.
- `backend/packages/io-landxml/…`: writing chainage breaks as `StaEquation`, and reading them back.
- `docs/data-contracts/project-file.md`: schema 3.
- Tests:
  - `backend/tests/test_design_document.py`;
  - `test_design_commands.py`;
  - `test_design_preview.py`;
  - `test_design_export.py` (all new).

## Contract

1. **Storage.**
   - `alignment_design` has these columns:
     - `entity_id`, the primary key, referencing `entity`;
     - `design`: the `AlignmentDesign` as msgspec JSON, with floats written so that they read back
       bit-identical;
     - `source_alignment_id`: the imported alignment it was derived from, or null;
     - `derivation`: the derivation report as JSON, or null.
   - The design's entity row carries the common columns of ADR 0014 §5, including `variant_id` and `status`:
     - a derived design is `existing`;
     - a new design is `new`;
     - the first edit of an `existing` design sets it to `modified`, in the same command.
   - Decoding then encoding gives the identical row, byte for byte.
2. **Evaluation is derived data (ADR 0013 §4).**
   - The session keeps an `Evaluation` per design, keyed by the content hash of the design's JSON.
   - An edit takes the cached evaluation as its base (T-172), so a commit costs one span evaluation.
   - Undo restores the old design, whose hash finds its old evaluation again.
   - The cache is bounded: the last 64 evaluations per design, least recently used out.
3. **Designs are alignments to every reader.**
   - `alignment.list`, `alignment.frame_table`, `alignment.get` and the kinematics accept a design's entity id.
     They serve its evaluated `Alignment`, with `mode`, `name` and the design flag in the summary.
   - An imported alignment with a derived design stays listed as the source. The design is listed separately,
     and the summary names its source.
   - `alignment.frame_table` gains optional `station_from` and `station_to` (added 2026-12-10 for T-174's
     span patching). The rows are those of the whole table that fall in the range, the same rows at the same
     spacing, bit-identical to the full table's. A range outside the alignment is refused.
4. **Commands** (ADR 0013; each is one history entry, labelled for the history list):
   - `design.create {name, mode, pis, vpis, cant?}`: a new design in the current variant. It is refused,
     with the feasibility sentence, if it has an `error` issue; warnings are returned with the new design.
   - `design.derive {alignment_id, tolerances?}`: runs T-172's `derive`.
     - On success it stores the design with its report.
     - When the import cannot be represented, nothing is stored, and the reply carries the report with its
       sentences and element lines.
   - `design.edit {design_id, edit, keep_chainage?}`:
     - `edit` is a tagged union of T-172's edit kinds: `move_pi`, `insert_pi`, `delete_pi`, `set_radius`,
       `set_transition`, `move_vpi`, `set_vertical_radius`, `set_cant`.
     - `keep_chainage` defaults to on for an `existing` or `modified` design, and off for a `new` one
       (ADR 0015 §6).
     - The reply and the `document.changed` notification carry the span before and after, Δ and the revision.
     - An edit with an `error` issue is refused with its sentence, and changes nothing. Warnings (T-177's
       `Issue.severity`) do not refuse: the edit is applied, and the reply carries them.
   - `design.delete {design_id}`.
   - A drag ends with one `design.edit`, which is one history entry.
5. **`design.preview {design_id, edit, step_m?}`** (ADR 0013 §6):
   - It evaluates the edit span-locally on the cached base. It writes nothing.
   - It returns:
     - the ghost centreline of the span, as a float32 polyline relative to the Project Base Point, with its
       stations;
     - the span's profile polyline;
     - the readouts: the new length, Δ, R, the clothoid parameter A where one applies, the deflection
       angle, the grades either side of a VPI, and the vertical curve's length. The permitted speed joins
       when T-170 Part B lands;
     - the feasibility issues, if any, each with its severity (`error` or `warning`).
   - **Coalescing.** A preview carries a client sequence number. The backend drops a preview that a newer one
     for the same design has superseded, if it has not started, and answers it with `superseded`.
   - **Budget.** 16 ms of backend time for a 2 km span. Measure it from receipt to reply on the
     Kralupy-derived design, with `step_m` at its default of 1 m.
5a. **`design.get {design_id}`** (read-only, added 2026-12-10 for T-174's handles). It returns `revision`,
   `status`, `keep_chainage_default`, the design itself (`pis`, `vpis`, `cant`, `base_mm`, `mode`, `name`) and
   these derived values, from the cached evaluation:
   - Per PI: its position relative to the Project Base Point in Godot axes (float32), the deflection, T1 and
     T2, and the stations of TS, SC, CS and ST. The first and last PIs are the alignment's ends.
   - Per VPI: its station and height, the grades either side, and the vertical curve's start and end
     stations.
   - The feasibility issues, if any, as `(kind, index, severity, sentence)`, with severity `error` or
     `warning` (T-177).

   A reply for 50 PIs fits in one frame, and is answered within 5 ms in process.
6. **`design.export_landxml {design_ids, path, krovak_tokens?}`**:
   - It writes the designs' evaluated alignments with T-169's writer, plus their chainage breaks as
     `StaEquation`.
   - It is read-only, and not a command.
   - The path rules are those of `project.save` (ADR 0010's path checks).
7. **MCP.** The new commands and the preview go through the same registry, so MCP with `--allow-writes`
   reaches them. Their origin is recorded in the history (ADR 0013 §9).

## Acceptance criteria

1. **Undo is exact.**
   - For each command: execute, undo and redo leave every table byte-identical to its state at each step.
     Use T-166's generic check.
   - Twenty random edits, undone and redone, give the identical document.
   - After saving and reopening, the history still undoes them.
2. **The commit budget.**
   - Over IPC, a `design.edit` `move_pi` on a 2 km span of the Kralupy-derived design replies within 300 ms,
     including the change set and the journal write.
   - In process, it takes under 50 ms.
   - Report the median and maximum of 40 edits.
3. **The preview budget.**
   - Backend time under 16 ms for a 2 km span, as a median of 100.
   - With 50 previews sent back to back without waiting, at most two are evaluated after the newest arrives.
     The others are answered `superseded`.
   - Report the timings.
4. **Readers see designs.**
   - The frame table of a design equals the frames of its evaluated alignment (golden tolerance).
   - After an edit, the frames outside the span are those of before, at stations shifted by Δ: compare a
     re-fetched table with the old one.
5. **Export closes the loop.**
   - Export the Kralupy-derived design, edited once, then import the file again.
   - The import equals the design's evaluated alignment within T-169's tolerances.
   - Chainage breaks read back with their back and ahead values.
6. **Status, variant and lineage.**
   - A derived design is `existing`, and becomes `modified` on its first edit; undo restores `existing`.
   - A design belongs to the current variant.
   - Deleting a design and undoing the delete restores it with its id and lineage.
7. **Migration.** A schema-2 file opens: it migrates to 3 on the working copy, and the user's file is never
   touched. A schema-3 file opened by an older build is refused with the version sentence.
8. **Mutants**, each failing a test:
   - the cache key ignoring the cant;
   - a preview writing to the document;
   - `keep_chainage` ignored;
   - the status left `existing` after an edit;
   - superseded previews still evaluated.

## Carried over from T-172

- `alignment_design.py` words a transition of kind "none" with a length as "the none entry transition at PI 3
  has length 12 m". Reword it, because the user will read it in the preview: "PI 3 has no entry transition,
  but a transition length of 12 m". Check T-172's other sentences the same way, since this task is where
  they first reach the user.

## Carried over from T-169 (F99, F100)

- COYPU reads every `Spiral` as a clothoid. When `design.export_landxml` writes a Bloss or cubic-parabola
  transition, its result carries one warning per file: "COYPU reads the N Bloss and cubic-parabola
  transitions in this file as clothoids, up to about 2 m off". Test it with one Bloss PI.
- Positive Křovák tokens stay the default. When the caller asks for negative tokens, the result warns that
  COYPU reads only positive tokens.

## Out of scope

- The client: handles, ghosts, panels and readout display (T-174).
- The 2D plan and profile views (T-175).
- Starting a project from a template, and the CSV of PIs and VPIs (T-176).
- The variant UI.
- Derived parallel tracks (P2.M3).

## Verification

- The four new modules.
- T-166's undo modules.
- `test_lrs_golden.py` and the protocol contract test.
- `gen_protocol_docs.py --check`, after regenerating.
- Ruff and format, and `check_deps.py`. Count CR bytes with Python.
- The IPC timing tests run under the T-160 runner's environment.
