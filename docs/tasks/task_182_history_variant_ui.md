# T-182 — The history panel, the variant UI, and status and stage in the Inspector (D17, D30, D51, D52)

**Milestone:** P2.M2. **Depends on:** T-166 B1 (the journal, undo and redo), T-167 (variants, status, stages and
property sets in the backend), T-168 (every string through `tr()`, every number through `Fmt`), T-173 (alignment
designs, the first real design objects). **ADRs:** 0001, 0013, 0014, 0019.

## Context

The backend can undo, redo and list the journal (T-166 B1) and can create, switch, compare and delete variants,
and set status, stage and property sets (T-167). The client so far has only Ctrl+Z and Ctrl+Y. D30 asks for a
history list, and D17 for named variants with one preferred and a side-by-side comparison. D51 and D52 put a
status and a construction stage on every design object, and D53 a typed property set. This task gives all of
them a UI, plus one backend method, `history.goto`, so that a jump of many entries is one request and one
redraw.

## Deliverables

- Backend:
  - `coypu_server`: `history.goto` and the paging of `history.list` (Contract 1), with tests in
    `backend/tests/test_history_goto.py` (new).
  - `coypu_protocol`: the new messages. Regenerate `docs/protocol` with `tools/gen_protocol_docs.py`.
- Client, in `coypu_shell` unless stated:
  - `ui/history_panel/` (new): the History tab of the bottom dock.
  - `ui/variants/` (new): the variant switcher, the Variants dialog, the Compare dialog and the Stages dialog.
  - `ui/inspector_panel/`: the Status, Stage and Properties sections.
  - `ui/shell/ui_shell.gd` and the ribbon definition: the Variant group, the status-bar variant label and the
    focus regions.
  - `coypu_core`: the client calls for the new methods, beside the existing ones.
- Tests:
  - `client/tests/unit/test_history_panel.gd`, `test_variants_ui.gd` and `test_inspector_design_fields.gd`;
  - `client/tests/integration/test_history_variants_flow.gd`.
- `client/tools/capture/scenarios/history_variants.json` (new): the captures listed under Acceptance 6.
- `docs/manual/{en,cs}/`: a new chapter on history and variants, plus the index lines. The Czech chapter may
  be a faithful translation of the English one.

## Contract

1. **Backend.**
   - **`history.list {before_seq?: int, limit?: int}`.** `limit` defaults to 200 and is capped at 1,000. It
     returns the entries with `seq < before_seq` (or the latest), oldest first, plus `cursor` and
     `total`. Each entry is `{seq, label, time, origin, tracked}`; `tracked` is false for an untracked entry.
     Without arguments the reply holds the latest 200 entries, so the B1 client keeps working.
   - **`history.goto {seq: int}`.** It undoes or redoes until the last applied entry is `seq`; `seq = 0` means
     before every entry. The rules of single undo and redo apply to each step, so a jump that would cross an
     untracked entry is refused as a whole with `E_HISTORY_BLOCKED`, which names the blocking entry's label.
     - All steps run in one working-copy transaction, so a failure leaves the document, the counters and the
       cursor as they were.
     - It emits one `document.changed`, with the union of the changed row groups.
     - It raises the revision by one. A no-op goto (to the current cursor) changes nothing and emits nothing.
2. **The History tab.** It is a third tab of the bottom dock, after Timeline and Profile, titled "History".
   - Rows are the entries, oldest at the top, with label, time (local, through `Fmt`) and origin when it is
     not the app.
   - The applied entries are drawn normally. The entries after the cursor (the redo entries) are drawn
     dimmed. A "start" row at the top stands for `seq = 0`.
   - An untracked entry carries a marker and a tooltip: "This change cannot be undone; earlier changes are
     kept as they are."
   - The tab loads the latest 200 entries. A "Show earlier changes" row loads the next page.
   - **Going to an entry:** Enter or a double-click on a row calls `history.goto`. A refusal shows its
     message in the status bar, and the list does not move.
   - The tab refreshes on `document.changed` only while it is visible. When it is shown, it refreshes once.
3. **Variants.**
   - **The switcher.** The ribbon has a Variant group with a dropdown of the variants. The preferred one is
     marked. Choosing one calls `variant.activate`, then refreshes the document views the way an open does,
     but keeps the camera.
   - The status bar shows the active variant's name after the alignment.
   - **The Variants dialog** (the group's "Variants…" button) lists the variants with name, note, parent,
     created and design-object count. It has these buttons:
     - New (a copy of the selected variant);
     - Rename;
     - Note;
     - Make preferred;
     - Delete.
     Delete asks first, and says the count of design objects that go with it. Each action is one command, so
     it can be undone.
   - **The Compare dialog.** Opened from the Variants dialog with two variants chosen, it shows the result
     of `variant.compare`:
     - counts at the top (added, removed, changed, the same);
     - then a table: object, kind, change and the changed fields.
     A filter shows one change kind. Enter or a double-click on a row activates the variant that holds the
     object, selects the object and flies to it.
4. **The Inspector, for a design object** (one whose kind `entity.props_schema` accepts):
   - **Status:** a dropdown of existing, new, modified and to be removed. Changing it calls
     `entity.set_status`.
   - **Stage:** a dropdown of the stages in order, plus "No stage". Changing it calls `entity.set_stage`.
     A "Stages…" button opens the Stages dialog:
     - create, rename, reorder and delete;
     - delete asks which stage receives the objects (`stage.delete {reassign_to}`).
   - **Properties:** a form built from `entity.props_schema`:
     - text, number (with its unit), choice and yes/no fields;
     - each field commits on Enter or on leaving it, with `entity.set_props`;
     - a value the backend refuses is restored, and the refusal shown beside the field.
   - A context object shows none of these sections.
5. **Keyboard and focus** (T-162).
   - The History tab, the dialogs and the new Inspector sections are reachable by keyboard: F6 to the bottom
     dock, then the tab bar, then Tab into the list.
   - Each dialog closes on Escape and returns the focus where it came from.
   - Ctrl+Z and Ctrl+Y keep their T-166 meaning everywhere outside a text field.

## Invariants

- ADR 0001: the client computes nothing the backend owns. The comparison, the counts and the goto steps all
  come from the backend.
- Every change the UI makes is one backend command, so it lands in the journal and can be undone.
- Every user-visible string goes through `tr()`, and every number and time through `Fmt` (T-168).
  `tools/check_strings.py` passes.

## Acceptance criteria

1. **`history.goto`:**
   - jumping back 50 entries on the Kralupy project with design edits gives the same document, file content and
     `project.get` as 50 undos, and emits one `document.changed`;
   - a jump across an untracked entry is refused, and nothing changes;
   - a failure injected at the 25th step leaves everything as before (one transaction);
   - jumping 50 entries takes under 1 s.
2. **Paging:** with 10,000 entries, `history.list` with no arguments answers in under 50 ms, and the History tab
   shows its first page in under 200 ms.
3. **The History tab:**
   - after edits, undo and redo, its rows, dimming and cursor match `history.list`;
   - Enter on an earlier row goes there;
   - a refusal leaves the list as it was;
   - the tab makes no request while it is hidden.
4. **Variants:**
   - create "Variant B" from Base;
   - move a PI of the design in B;
   - switch to Base and see the old geometry, then to B and see the new;
   - compare lists exactly that design as changed, with its geometry field;
   - make B preferred, reopen the project, and B is active;
   - deleting Base asks first and then removes it, and one undo brings it back.
5. **Inspector:**
   - status, stage and a property each commit, show in the journal, and undo;
   - a refused property value is restored and explained;
   - a context object shows no design sections.
6. **Captures** (`history_variants`, Engineering and Sandbox):
   - the History tab with applied and redo entries and an untracked marker;
   - the Variants dialog;
   - the Compare dialog with a changed design;
   - the Inspector's design sections with the Stage dropdown open.

   Look at each one; report clipped or overlapping text.
7. **Mutants**, each killed by a named test:
   - goto crosses an untracked entry;
   - goto emits one event per step;
   - the History tab refreshes while hidden;
   - the switcher does not refresh the views after `variant.activate`;
   - a compare row selects the object without activating its variant;
   - the property form keeps a refused value;
   - Delete in the Variants dialog does not ask.
8. No previously passing test is removed, skipped or weakened.

## Out of scope

- **Merging two variants:** Phase 5 backlog.
- **Quantities and cost per variant:** P4.M0.
- **A side-by-side 3D view of two variants:** the Compare dialog is the D17 comparison for the MVP. A split
  view is P4.M4 presentation work.
- **History entries grouped by command group:** T-166 B2 adds groups. This tab shows a group as one entry,
  because the journal does.

## Verification

- The full backend suite and the whole client suite, run through `tools/run_client_tests.py`.
- Ruff and ruff format, `check_deps`, `check_strings.py` and `gen_protocol_docs --check`.
- The CR-byte check and the local-path scan on every changed file.
- The capture scenario in both presets, with each picture looked at.

## Report back

- The deviations first, with every file edited outside Deliverables.
- The test counts: the backend totals, and the client's executed against declared.
- The timings of Acceptance 1 and 2.
- The mutant table.
- The capture paths, with what each one shows.
