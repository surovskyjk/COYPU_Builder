# Starting Builder from another program

What COYPU Launcher, or any other program, may rely on when it starts COYPU Builder and shows its projects (T-343). A change here is
agreed with the Launcher first. The project file itself is in [project-file.md](project-file.md), and a running backend in
[attach.md](../protocol/attach.md).

## Version

    <builder>/backend/.venv/Scripts/coypu-builder-backend.exe --version      (Windows)
    <builder>/backend/.venv/bin/coypu-builder-backend --version              (Linux)
    coypu-builder-backend 0.1.424+1a2b3c4d (protocol 2)

This starts the installed program itself. It contacts no network and changes nothing, and when the file is not there, the backend has not been set
up. `uv run --offline --no-sync --project <builder>/backend coypu-builder-backend --version` gives the same line without network, but in a
copy that was never set up it makes an empty `.venv` and fails. Without the two options `uv run` may download packages.

The version is `<major>.<minor>.<build>+<commit>`:

- `build` is the number of commits up to the running one. It rises with every change merged into `master` and never falls, also when
  `major.minor` changes.
- `commit` is the first 8 hexadecimal digits of the commit. Compare versions by the three numbers and leave `+…` out, as Semantic Versioning
  does. Two copies of `master` with the same number are the same build. A copy of another branch can have any number, so there only the
  commit tells them apart. Local changes that are not committed do not show.
- **`0.1.0`, without `+`, means that the build is not known**: a Builder from before T-343, a copy without git (a ZIP from GitHub), a shallow
  clone, or a `git` that is missing, does not answer within 3 s, or refuses the folder because another user owns it. Do not read it as the
  oldest build.

The discovery record's `backend_version` and the `server_version` of `session.hello` hold the same text. The `tool_version` in a project file and
the `app_version` in a lock file do not: they stay `0.1.0`, since a file must not differ with every commit.

## Start

    godot --path <builder>/client -- --project <absolute path of the .coypub>
    godot --path <builder>/client -- --project <absolute path of the .coypub> --read-only

- **`--read-only`** opens the project for reading. Builder takes no lock, so others can edit the file meanwhile. It refuses every change, and a
  save to the same file. *Save As…* to another file is possible, and that copy is then edited. The window title says
  `<name> (read-only) — COYPU Builder`, in the language of the interface.
- **Check for the switch first.** A Builder without it ignores it, with a warning in its log, and opens the project **for editing**. A build has
  the switch exactly when `<builder>/client/addons/coypu_core/core/cli_args.gd` holds the text `"--read-only"`, with the quotes. This holds
  for every build that runs from the sources, whatever its version, and needs nothing to be run. The path and the text stay as they are.
- **It holds for that one open.** What the user opens later in the same window opens for editing, the same file included. Protect a file that
  nobody may edit with its read-only attribute: Builder then opens it for reading however it is opened.
- When the user enters VR, Builder starts again as a new process, and the switch goes with the project it opened.
- For a `.coypu` run or a `.xml` alignment the switch has no effect. Builder imports these into a new project and never writes to them.

## Recent projects

| System | File |
|---|---|
| Windows | `%LOCALAPPDATA%\COYPU Builder\recent-projects.json` |
| Linux | `$XDG_DATA_HOME/coypu-builder/recent-projects.json`, by default `~/.local/share/coypu-builder/recent-projects.json` |

With `COYPU_BUILDER_HOME` set, which the tests use, the file is directly in that folder.

```json
{
  "format": "coypu-recent-projects",
  "version": 1,
  "projects": [
    {
      "path": "…/projects/line.coypub",
      "used_at": "2026-12-27T09:30:42Z",
      "project_id": "0b6c5a0e6f0e4c0f9f3e0a1b2c3d4e5f"
    }
  ]
}
```

| Member | Meaning |
|---|---|
| `format`, `version` | `coypu-recent-projects` and `1`. Another version means a change that an old reader would misread. |
| `projects` | The projects of Builder's **Recent** menu, the newest first, at most 8. It can be empty. |
| `path` | The absolute path as Builder opened it. On Windows it can hold `\` or `/`. Only `.coypub` files are listed. |
| `used_at` | When the user last opened or saved the project in Builder, in UTC to the second. `null` when not known: it was used before this list existed, or the list was lost and made again. |
| `project_id` | The id in the project file, a UUID with or without dashes, or `null` when not known. A copy of a project has the same id. |

- UTF-8 without a byte order mark. Ignore members you do not know; one may be added without a new `version`.
- **Only read it.** Builder writes the whole file from its own list, so an entry added by another program is lost.
- Builder writes it after each open and save the user makes in the app, after it finds that a file in its menu is gone, and at a start when the file differs from the
  menu. Until the first such start the file does not exist: that means no list, not an error.
- A project opened with `--read-only` is neither added nor moved up. A copy the user saves from it is listed. What an assistant opens or
  saves through the backend is not listed either.
- A listed file may be gone, moved or on a drive that is not connected. Check before offering it.
- The file is replaced by a rename. On Windows it can be missing for a moment, so when it is missing or cannot be read, try once more after a
  short wait. Do not keep it open.
- With two Builders open, the list is that of the one that wrote last.
