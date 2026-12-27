# T-343: Starting Builder from another program

**Milestone:** P4.M4. **Depends on:** nothing. **ADRs:** 0010, 0014 §3. **Beside it:** T-326 (pull request 13) changes the app's start,
restart and end, and T-342 the check before a save, so the edits in the files they share stay small.

## Context

COYPU Launcher, an app of its own, keeps projects in shared folders and starts Builder on them. Builder gives it no way to open a project
only for reading, no list of recent projects it may rely on, and the version 0.1.0 for every build. Jakub asked for all three (2026-12-27).

## Preconditions

`project.open` has `read_only` (T-166 B1). `CliArgs`, `XrRestart` and the `[recent]` section of `UserSettings` exist.

## Deliverables

- Read-only start: `client/addons/coypu_core/core/cli_args.gd`, `core/session.gd`, `client/addons/coypu_shell/ui/shell/project_files.gd`,
  `ui/shell/ui_shell.gd`, `client/addons/coypu_xr/desktop/xr_restart.gd`, `xr_desktop.gd`, `client/scene/main.gd`
- Recent projects: `client/addons/coypu_shell/settings/recent_projects_file.gd` (new), `project_files.gd`, `ui_shell.gd`
- Version: `backend/packages/protocol/src/coypu_protocol/build_version.py` (new), `coypu_server/handlers.py`, `backend/packages/cli/src/coypu_cli/__main__.py`
- The declaration of `kernel` by `protocol`, which ADR 0012 allows: its `pyproject.toml`, `backend/uv.lock`, `tools/restructure/backend_map.toml`,
  `docs/architecture/packages.md`, ADR 0012
- Tests: `client/tests/unit/test_launcher_start.gd`, `client/tests/integration/test_read_only_start_live.gd`, `backend/tests/test_build_version.py`
  (new), `client/tests/unit/test_vr_from_desktop.gd`, and the tests that pin the old version
- `docs/data-contracts/launcher.md` (new, the agreement with the Launcher), `docs/protocol/attach.md`, `docs/data-contracts/project-file.md`,
  manual chapter 1 in both languages, `client/locale/`

## Contract

1. **`--read-only`**, a switch after `--`, beside `--project <file.coypub>`: the project opens with `read_only: true`. It takes no lock, and
   every change is refused; *Save As…* to another file stays possible.
   - It holds for that one open. A project the user opens later, the same file included, opens for editing.
   - A `.coypu` or `.xml` is imported into a new project and its file is never written, so there the switch only gives a warning in the log.
   - *Enter VR* restarts the app: the new start has `--read-only` exactly when the open project is still the one opened by it.
   - The window title of any read-only project says so: `<name> (read-only) — COYPU Builder`.
2. **The list of recent projects**, `recent-projects.json`, in `%LOCALAPPDATA%\COYPU Builder` on Windows, `$XDG_DATA_HOME/coypu-builder` (by
   default `~/.local/share/coypu-builder`) elsewhere, and `$COYPU_BUILDER_HOME` when that is set:

   ```json
   {"format": "coypu-recent-projects", "version": 1,
    "projects": [{"path": "…", "used_at": "2026-12-27T09:30:42Z", "project_id": "…"}]}
   ```

   - A project opened by `--read-only` is not remembered, in the menu or the file. A copy saved from it is.
   - The list is the app's Recent menu: the same projects, newest first, at most 8. `used_at` is the last open or save in UTC, and
     `project_id` the project's id; either is null when not known, as for an entry from before this task.
   - Builder writes it, whole, by a rename: after each open and save, after a missing file is dropped, and at a start that finds it differing
     from the menu. Others only read it. A start of the tests or a capture never writes it.
   - A failed write is a warning in the log and nothing else.
3. **The version** is `<major>.<minor>.<build>+<commit>`, such as `0.1.424+1a2b3c4d`. `build` is the number of commits up to the running one,
   so it rises with every merge into master and never falls, also when `major.minor` changes. `commit` is its first 8 digits.
   - It is what `coypu-builder-backend --version`, the discovery record's `backend_version` and the hello's `server_version` give.
   - Without git, outside a git checkout or in a shallow one the build cannot be known, and the version is the plain `0.1.0`.
   - `coypu_kernel.__version__`, and with it what files, exports and lock files say, stays `0.1.0`: an export must not change with each commit.

## Invariants

No method, message or project file changes. The pure packages do no I/O, so git is asked in `protocol`, beside the discovery record. The client never writes the token or a
project's content into the list. Every wait has a deadline.

## Acceptance criteria

- A start with `--project x.coypub --read-only` against a real backend holds a read-only project, and no `x.coypub.lock` exists.
- The same without the switch is editable. Reopening the file from the menu after a read-only start edits it.
- The restart for VR keeps the switch while the project is the same, and drops it after another project is opened.
- The list follows opens, saves and drops, keeps the time and id of the other entries, and a damaged file is replaced.
- Two commits in a row give rising versions; a shallow copy, a folder without git and a computer without git give `0.1.0`.

## Out of scope

The warning before a replaced file is overwritten (T-342), an exported build, a file association, one window for several starts, and a
command that lists recent projects.

## Decisions taken without asking

- The commits are counted, rather than a number kept in a file: every pull request would have to change that file and would conflict.
- The read-only start does not bind later opens. To protect a file from any editing, the Launcher sets its read-only attribute.
- From the Launcher project, 2026-12-27: read-only starts stay out of the recent projects; the text `"--read-only"` in `cli_args.gd` is the
  agreed check for the switch in every build; the version has a documented form without network.
- The list is a file of its own, since `settings.cfg` is internal and may change.

## Verification

From `backend/`: `uv run pytest tests/test_build_version.py tests/test_ipc_security.py`, the CI gates of `CLAUDE.md`, and
`uv run python ../tools/run_client_tests.py -a tests/unit/test_launcher_start.gd -a tests/integration/test_read_only_start_live.gd` with the suites
of the changed files.

## Report back

The agreed names and formats, what was not proven on Windows, and the edits outside Deliverables.
