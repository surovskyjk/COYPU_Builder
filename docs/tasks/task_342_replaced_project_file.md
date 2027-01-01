# T-342: A save never overwrites a replaced project file unasked

**Milestone:** P4.M4. **Depends on:** T-166 (the lock and the save), T-341. **ADRs:** 0003, 0014, 0019. **Beside it:** T-326
(pull request 13) changes the open, the close and `project_files.gd`; see "Merging with T-326".

## Context

Builder edits a working copy of its own and writes it over the project file at a save. The lock keeps a second Builder away, but
not another program: a launcher that puts an older revision back, a synchronised folder, or a copy made by hand. Builder did not look
at the file again, so the next save silently overwrote the new file. The user asked for a warning.

## Preconditions

- `WorkingCopy.publish` writes a temporary file and renames it over the target (ADR 0014 §2).
- `ErrorInfo` carries a key and named values (ADR 0019).

## Deliverables

- `backend/packages/document/src/coypu_document/file_stamp.py` (new), `coypub.py` (`replace_file`), `working_copy.py` (`publish`)
- `backend/packages/protocol/src/coypu_protocol/spec.py` (one error code), `messages.py` (`ProjectSaveParams`, the summary of
  `project.save`), `messages_project_file.py` (new)
- `backend/packages/server/src/coypu_server/`: `session.py`, `handlers.py`, `reference_saves.py`, `features.py`, `message_keys.py`,
  `project_file_views.py` (new)
- `backend/tests/test_replaced_project_file.py` (new) and the tests that pin a set of methods
- `client/addons/coypu_shell/ui/dialogs/replaced_file_dialog.gd` (new), `ui/shell/project_files.gd`, `ui/shell/ui_shell.gd`
- `client/tests/unit/test_replaced_file.gd`, `client/tests/integration/test_replaced_file_live.gd` (new)
- `client/tools/capture/`: two poses in `scenario.gd` and a scenario
- `client/locale/`, `docs/adr/0014-document-schema-2.md`, `docs/data-contracts/project-file.md`, `docs/protocol/`, `docs/mcp.md`,
  the manual's chapter 3 in both languages
- `backend/packages/mcp/src/coypu_mcp/tools.py` (the description of `project_save`) with its pinned text in `backend/tests/test_mcp_generated_tools.py`, `tools/strings_allow.txt`, `client/README.md`

## Contract

1. **The stamp.** `FileStamp(size, mtime_ns, file_id, sha256)` says which file the session's project was read from or last written to.
   `ProjectState.file_stamp` holds it. An open takes it **before** it copies the file, and a save takes it from the temporary file
   before the rename, so a replacement at any later moment is noticed.
2. **Is it still that file?** `file_stamp.look(path, known)` compares size, time and file id first and reads the content only when one
   of them differs. The same content is the same file: a touched or copied-back file raises no warning. A missing file is `None`.
3. **The save.** A `project.save` to the project's own file, by no path or by its own path, is refused with **`E_FILE_REPLACED`** when
   another content is there. The error's key is `project.file_replaced`, with the values `name` and `found` (the SHA-256 of that
   content). Nothing is written, and the project stays as it was. The file is looked at when the save starts and again right before
   each attempt of the rename.
4. **Overwriting.** `ProjectSaveParams.overwrite` (text, optional) is the `found` of a refusal. The save then replaces that content and
   no other: a file that was replaced once more is refused again, with its own `found`.
5. **What is no refusal.** A missing file is written again. A Save As to another path is as before: the file dialog has asked.
6. **`project.file_state`** (read, experimental) answers `{path, state, found}`. `state` is `unsaved` (no file yet), `same`,
   `replaced`, `missing` or `unknown` (the file could not be read now); `found` is the SHA-256 with `replaced`, else "".
7. **The app at a save.** A refused save opens a dialog that names the file and offers **Save As…** (the default), **Overwrite** and
   **Cancel**. Save As proposes another file name. Every way out settles the save once, so a close or an open that waits for it goes on
   after a save and stops after a Cancel.
8. **The app before a save.** When the window gets the focus back, the app asks `project.file_state`. For `replaced` it shows a dialog
   with **Open the new file** and **Keep working** (the default). It asks once for each content found, never over another dialog or
   a running file command. Opening asks about unsaved changes first, as every open does.

## Invariants

- The client compares no files and matches no English text: it reads the code and `found`.
- A read-only project gets the notice too, and still writes nothing.
- The hashing runs off the event loop.
- No path of this computer is in the refusal.

## Acceptance criteria

- With another content in place, a save by no path and one by the own path are refused, the file keeps its bytes, no temporary file is
  left, and the project stays dirty. The same holds for a project with linked files.
- A file that is replaced while the save runs, after the first look, is not overwritten.
- `overwrite` with the right value saves; with an old value it is refused with the new one. The next plain save works.
- A touched file, and the same bytes in a new file, save without a warning. A missing file is written again.
- Two saves in a row, a Save As followed by a save, and a reopen followed by a save raise no warning.
- The app's dialogs lead to each outcome above, in a unit test and against a real backend, and are seen in rendered pictures in
  English and Czech.

## Out of scope

Merging two versions of a project, watching the folder while the window has the focus, and the launcher's other wishes (T-343).

## Merging with T-326

An open of a recovery copy reads the copy and saves to the user's own file. `ProjectState.file_stamp` must then describe the user's
file, not the copy. **As built when the two were joined (2026-12-27):** the note of T-326 holds the whole stamp that the session keeps, and
an open of the copy takes it over without reading the user's file. A new look, at the note or at the recovery, would vouch for a file that
was replaced during the open, and the next save would overwrite it unasked.

## Verification

From `backend/`: `uv run pytest tests/test_replaced_project_file.py` and the suites of the files above, the gates of `ci.yml`, then
`uv run python ../tools/run_client_tests.py -a tests/unit/test_replaced_file.gd` and the same for the file workflow and the live suite.

## Report back

What a stamp costs on a large project, what is not proven on Windows, and the decisions taken.

## As built

- **Cost.** Hashing 500 MB took 0.42 s on the build machine. An open and a save pay it once. An unchanged file costs one `stat`.
- **A file that its writer holds.** The look before the rename shares the rename's retries (about one second), then the save is refused as "in
  use by another program". The first look, when the save starts, ignores such a file.
- **After Overwrite in the question about unsaved changes**, the app does not open the file again: the new file is no longer there.
- **Decisions.** The file is looked at when the window gets the focus and at a save, not all the time. The safe button is the default. A
  missing file is written again without a question. An assistant may pass `overwrite`, and its tool tells it to ask first.
- **On Windows (2026-12-27).** The suites pass on NTFS. A file that Builder reads cannot be replaced meanwhile: the other program's
  rename fails until the read is over.
- **Not proven.** Network drives, and the focus event of a real window.
