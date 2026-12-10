# T-166 — The editing core: schema 2, the working copy, commands and the history journal (P2.M0)

## Context

ADR 0013 (commands, the journal, ghosts, jobs) and ADR 0014 (schema 2) are binding: read them first. The
user decided:
- every document change is a command;
- undo is unlimited, saved in the file, and survives reopen;
- imports can be undone;
- there is a history list (D30);
- one editor per file, with a lock (D33);
- a variant, a status and a construction stage on every design object (D17, D51–D53).

Phase 1's project lives in memory (`ProjectDocument` in the session) and is written whole on save. This task
gives it a schema-2 working copy that every command commits to. It runs in three parts, one after another, in
one worktree:

- **A. Schema 2 and the lock.** The migration from version 1, the new tables and columns, and the project lock.
  Saving is still whole-file, but it writes version 2.
- **B1. The engine.** The working copy, the change-set recorder, the history journal, undo and redo, the
  document revision, incremental saves through the backup API, and the T-157 edits and the T-156 per-object
  overrides as commands.
- **B2. Imports as commands.** `import.run`, re-imports, source removal with its files, and their undo,
  including blobs and the working store.

## Preconditions

- T-164 has landed: the `document` package (formerly `io/project`), `server`, and the rest. Work on the
  post-restructure base the architect names. Package paths below use the new names.
- T-156 has landed: provider snapshots, change reports, overrides.

## Deliverables

- `backend/packages/document/…`: `migrations.py`, `coypub.py` and the codec where needed, plus `lock.py`,
  `working_copy.py`, `recorder.py` and `history.py` (new).
- `backend/packages/server/…`:
  - `commands.py` (new): the registry, dispatch, origin and revision;
  - handlers converted to commands;
  - `history.list`, `history.undo` and `history.redo`;
  - the `document.changed` notification.
- `backend/packages/protocol/…`: the new messages. `docs/protocol/ipc.md` is regenerated.
- `docs/data-contracts/project-file.md`: schema 2.
- Tests: `backend/tests/test_schema2.py`, `test_project_lock.py`, `test_commands_undo.py`,
  `test_history_persistence.py` and `test_import_undo.py` (all new).
- Client:
  - `Backend` and `Session` learn the revision and `document.changed`;
  - Ctrl+Z and Ctrl+Y (Ctrl+Shift+Z) call undo and redo;
  - the unsaved-changes prompt uses the revision.
- **No history panel UI in this task**: it comes with P2.M2.

## Contract

1. **Version 2.**
   - `CURRENT_SCHEMA_VERSION = 2`. The migration from 1 to 2 runs on the working copy, never on the user's
     file.
   - It adds:
     - the `entity` columns of ADR 0014 §5, null for every Phase 1 row: Phase 1 rows are context;
     - the tables of §4;
     - `project.revision` and `project.history_cursor`;
     - one variant "Base", which is the preferred one.
   - A version 2 file opened by a version 1 app is refused by that app's own check. Confirm it.
2. **The lock:**
   - `<file>.lock` (JSON: pid, host, user, time, app version), written atomically on open-for-edit and
     removed on close and on exit;
   - a live lock held by another process gives a read-only open, with a message naming its holder;
   - a dead lock on the same host is taken over, with a warning;
   - a lock from another host is treated as live.
   - **Wire:** `project.open` reports `read_only` and the holder. Commands in a read-only session are refused
     with `E_READ_ONLY`.
3. **Commands:**
   - `Command` has a name (the IPC method), a msgspec params type, a label and an executor. The executor
     changes the in-memory document and declares the row keys it touches.
   - The recorder serialises those rows before and after through the codec. It writes the after-images and
     one `history` row in one transaction on the working copy, and increments the revision.
   - A command that changes nothing writes no history.
   - A drag that ends in one commit is one command. Commands may be grouped under one label as one entry.
4. **Undo and redo:**
   - `history.undo` applies the current entry's before-images and decodes the touched rows into memory;
     `history.redo` applies its after-images.
   - Both increment the revision and send `document.changed`.
   - A new command after an undo deletes the entries beyond the cursor.
   - No command code runs on undo or redo.
5. **`document.changed`** (a notification): `revision`; entity ids added, changed and removed; per alignment,
   the station range to refetch; tile ids to refetch. Part B1 fills what the converted commands can know;
   later tasks fill more.
6. **Saving:**
   - *Save* and *Save As* copy the working copy through SQLite's backup API into a temporary file beside the
     target, sync it, then replace the target atomically, as today's `_replace` does.
   - The file then holds the history.
   - The unsaved-changes state is `revision != saved_revision`.
7. **Blobs:**
   - stored by content hash, never rewritten;
   - a blob referenced by any history entry is kept;
   - an imported file's working-store copy is kept while any history entry can bring it back.

## Invariants

- ADR 0001: the client sends commands and patches views. It computes nothing it does not compute today.
- The T-156 guarantees hold through undo: GUIDs are kept, overrides survive, and change reports are kept.
- The file stays self-contained (2026-11-27).
- Goldens do not move. The wire stays float32 and local.

## Acceptance criteria

1. **Migration.** Every Phase 1 test fixture `.coypub`, and every file the Phase 1 tests write, opens, migrates
   and round-trips. Saved again, it reopens with equal content.
2. **Undo by construction.** For every converted command:
   - execute, then undo, leaves every table of the working copy row-identical to before (compare sorted
     dumps) and the in-memory document equal to before;
   - redo gives the after state exactly;
   - property-based tests run random sequences of commands, undos and redos against a replay model.
3. **Persistence:** after N commands, save, close and reopen, the history holds them, and undo all the way back
   to the opened state works.
4. **Imports (B2):**
   - undoing an import removes its source, entities, blobs it alone used, and its working-store files' claims;
   - redo restores them byte-identical, without re-reading the original file;
   - a re-import's undo restores the previous GUIDs, overrides and report.
5. **The lock:** two backends opening one file give one editable and one read-only session. A killed holder's
   lock is taken over.
6. **Performance:**
   - a T-157 edit commits in under 50 ms;
   - undo and redo of it in under 50 ms;
   - Save of a 100 MB project is under 2 s on this machine (report the numbers);
   - an import's undo is under 1 s for the Kralupy context sources.
7. **Client:**
   - Ctrl+Z and Ctrl+Y work in the shell, and not while a text field has focus;
   - the Layers and Inspector panels show the undone state;
   - the title or status shows unsaved changes by revision;
   - integration tests for each.
8. **Mutants**, each failing a test:
   - the recorder skips a touched row;
   - undo forgets to decode into memory;
   - the cursor is not truncated on a new command;
   - the save copies the user's file instead of the working copy;
   - the lock is ignored;
   - the migration leaves `status` unset on a design row (use a synthetic design entity kind added in the
     test only).

## Out of scope

- The history panel and the variant UI (P2.M2).
- Variant creation commands (T-167).
- Ghost previews (P2.M2).
- Background jobs (T-163 and after).
- Crash recovery from the working copy: keep it possible, don't build it.

## Verification

- The full backend suite and the whole client suite, through T-160's runner if it has landed, otherwise under
  the shared lock.
- Ruff, format, `gen_protocol_docs`, golden.
- LF byte checks.
- Each part ends with its own report, before the next part starts.

## Report back (per part)

- Deviations first.
- Each criterion with its evidence.
- Timings.
- The mutant table.
- The files changed, with the diff stat.
