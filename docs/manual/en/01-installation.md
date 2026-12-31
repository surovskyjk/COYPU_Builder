# 1. Getting it running from source

[Contents](index.md) · [Česky](../cs/01-installation.md)

COYPU Builder has no installer and no published release yet (there is nothing to download from GitHub
Releases). You run the development build from a copy of the source code. This chapter follows the commands
of the repository's own scripts; all of them are for Windows PowerShell.

Once COYPU Launcher is released, the application can also be installed and updated from there.

## What you need

| Requirement | Why |
|---|---|
| Windows with PowerShell 5.1 or newer | The helper scripts `tools\install_godot.ps1` and `tools\run_dev.ps1` are PowerShell scripts. |
| `git` | To get the source code and to update it later. |
| `uv` (the Python project tool) | It creates the backend's Python 3.13 environment and starts the backend. The scripts and the client look for `uv` on the `PATH` and in the winget install folders. |
| Godot 4.7.2, standard build | The client runs in it. The script `tools\install_godot.ps1` downloads it for you. |
| A graphics card and driver that run Godot's Forward+ renderer | The 3D view uses it. |
| Internet access | For the first set-up (Python packages, Godot) and later for the online terrain and imagery sources. |

The smallest window the application accepts is 1280 × 680 pixels.

The scripts are written for Windows. The backend and the client also contain the Linux folder locations
listed below, but the repository ships no Linux start script.

## Set-up, step by step

1. Get the source code: clone the COYPU Builder repository with `git clone` into a folder of your choice.
   In this manual that folder is called `<checkout>`.
2. Install `uv`:

   ```powershell
   winget install --id astral-sh.uv -e
   ```

3. Open a new PowerShell window, so that it knows the new `uv` command.
4. Go to the backend folder and create its environment, with all its add-ons:

   ```powershell
   cd <checkout>\backend
   uv sync --extra gis --extra mcp --extra ifc --extra pdf --extra xlsx
   ```

   This creates `<checkout>\backend\.venv`. Each `--extra` is one add-on:

   | Add-on | What needs it |
   |---|---|
   | `gis` | Terrain, imagery and other map data, the corridor envelope, the ČÚZK services |
   | `ifc` | Importing, exporting and checking IFC files |
   | `pdf` | Drawing sheets as PDF |
   | `xlsx` | Reports as an Excel workbook |
   | `mcp` | The server for AI assistants ([chapter 8](08-command-line-tools.md#the-mcp-server-for-ai-assistants-experimental)) |

   Without an add-on the rest of the application still works, and the function that needs it stops with a message.
   **Always give the whole command.** `uv sync` removes every add-on the command does not name, so
   `uv sync --extra gis` alone would take the other four away.
5. Download Godot into `<checkout>\tools\godot`:

   ```powershell
   ..\tools\install_godot.ps1
   ```

   The script prints `Installed: …` and the Godot version when it has finished. If Godot is already there,
   it says so and does nothing.
6. Check the backend (optional):

   ```powershell
   uv run coypu-builder-backend --version
   ```

   It answers with one line:

   ```text
   coypu-builder-backend 0.1.0 (protocol 2)
   ```

## First start

1. Run the start script from the backend folder (or `tools\run_dev.ps1` from `<checkout>`):

   ```powershell
   ..\tools\run_dev.ps1
   ```

2. Wait for the window. The script first starts the backend without a window (it prints
   `Starting backend on ws://127.0.0.1:8765, without a window` and the path of the backend's log file),
   waits until the backend is ready (at most 60 seconds), and then opens the COYPU Builder window.
3. Look at the left end of the status bar at the bottom of the window. When it reads **Ready**,
   the application is ready to use. The **Layers** panel shows the hint *Nothing to show yet. Open a COYPU
   run, or import terrain and imagery with Import… on the Project tab.*
4. Continue with the [Quick start](02-quick-start.md).

When you close the COYPU Builder window, the script stops the backend it started and prints the path of its
log again. The log is in the folder of logs (see [Where settings and data
live](#where-settings-and-data-live)), named `run_dev-backend-<date>-<time>.log`.

### Options of the start script

| Option | Meaning |
|---|---|
| `-Port <number>` | The local port of the backend. The default is `8765`. |
| `-NoBackend` | Do not start a backend; the client attaches to one that is already running. |
| `-VR` | Start in VR mode ([chapter 30](30-vr-review.md#when-vr-does-not-start)). |
| `-Editor` | Open the Godot editor instead of the application (for developers). |
| `-Screen <index>` | The screen the window opens on, counted from 0. Anything but a whole number is refused before anything starts. |

### Starting the client directly

You can also start the client without the script. From `<checkout>`:

```powershell
tools\godot\Godot_v4.7.2-stable_win64.exe --path client
```

Started this way, the client finds `uv`, starts the backend itself on a free local port and stops it when
you close the window. This form also accepts a file to open at start; everything after the lone `--`
belongs to COYPU Builder:

```powershell
tools\godot\Godot_v4.7.2-stable_win64.exe --path client -- --project <full path to a file>
```

The file may be a COYPU Builder project (`.coypub`), a COYPU run (`.coypu`) or a LandXML alignment
(`.xml`). Chapter 3 explains the three kinds.

| Client option (after `--`) | Meaning |
|---|---|
| `--project <file>` | Open this `.coypub`, `.coypu` or `.xml` file at start. |
| `--read-only` | With `--project` and a `.coypub`: open it only for reading. Nothing can be changed in it, and other people can edit it meanwhile. **Save As…** makes a copy you can edit. It applies to this start only: a project you open later opens for editing. |
| `--attach` | Do not start a backend; attach to one that is already running on this computer. |
| `--backend-url ws://127.0.0.1:<port>` | With `--attach`: choose the backend on this port. Only the local address `127.0.0.1` is accepted. |
| `--profile-idealised` | Mark the vertical profile of the alignment opened with `--project` as idealised (see chapter 3). |

The client and the backend talk only over the local address `127.0.0.1`. The backend creates a session
token at start and stores it in a small file that only your Windows account can read; the client reads it
from there. No token appears on a command line.

## Where settings and data live

Nothing is written into `<checkout>` except the two folders the set-up creates (`backend\.venv` and
`tools\godot`) and Godot's own import cache (`client\.godot`).

| What | Windows | Linux |
|---|---|---|
| Client settings (interface style, rendering, diagnostics limits, the list of recent files) | `%APPDATA%\Godot\app_userdata\COYPU Builder\settings.cfg` | `~/.local/share/godot/app_userdata/COYPU Builder/settings.cfg` |
| The list of recent projects for other programs, such as COYPU Launcher | `%LOCALAPPDATA%\COYPU Builder\recent-projects.json` | `$XDG_DATA_HOME/coypu-builder/recent-projects.json`, by default `~/.local/share/coypu-builder/recent-projects.json` |
| Backend configuration (optional, read only; lists allowed reader plug-ins) | `%APPDATA%\COYPU Builder\config.toml` | `$XDG_CONFIG_HOME/coypu-builder/config.toml`, by default `~/.config/coypu-builder/config.toml` |
| Record of the running backend (port, process, session token) | `%LOCALAPPDATA%\COYPU Builder\runtime\backend-<pid>.json` | `$XDG_RUNTIME_DIR/coypu-builder/backend-<pid>.json`, else `~/.cache/coypu-builder/runtime/` |
| Cache of downloaded online data, one folder per source | `%LOCALAPPDATA%\COYPU Builder\cache\providers\<source id>\` | `~/.cache/coypu-builder/providers/<source id>/` |
| Cache of the ČÚZK sheet lists used by the command-line tools | `%LOCALAPPDATA%\COYPU Builder\cache\cuzk-atom\` | `~/.cache/coypu-builder/cuzk-atom/` |
| Working copies of the files imported into the open project | `%LOCALAPPDATA%\COYPU Builder\cache\projects\` | `~/.cache/coypu-builder/projects/` |
| Working folders of offline renders, one per run, kept after a failure for its log | `%LOCALAPPDATA%\COYPU Builder\cache\render-jobs\` | `~/.cache/coypu-builder/render-jobs/` |
| Logs: a backend's failure logs, and the log of the backend `tools\run_dev.ps1` starts | `%LOCALAPPDATA%\COYPU Builder\logs\` | `$XDG_STATE_HOME/coypu-builder/logs/`, by default `~/.local/state/coypu-builder/logs/` |

Your own projects (`.coypub`) are ordinary files that you save where you like. One rule applies: a project
file and an exported envelope must be saved **outside** `<checkout>`; the backend refuses a path inside the
source folder. Keep your data in a separate folder; this manual calls it `${COYPU_DATA}`.

The cache of an online source holds at most 5 GB; when it is full, the files that were used longest ago are
removed first. The cache folders can be deleted by hand while the application is not running; the data is
downloaded again when it is needed.

## Updating

1. Close COYPU Builder and the backend console window.
2. Update the source code:

   ```powershell
   cd <checkout>
   git pull
   ```

3. Bring the backend environment up to date, with the same command as at the set-up:

   ```powershell
   cd backend
   uv sync --extra gis --extra mcp --extra ifc --extra pdf --extra xlsx
   ```

4. Run `..\tools\install_godot.ps1` again. It downloads a newer Godot only when the script asks for a
   version that is not in `tools\godot` yet.

## Removing

1. Close COYPU Builder and the backend console window.
2. Delete the folder `<checkout>`. This removes the source code, the backend environment and Godot.
3. Delete the settings and cache folders from the table above if you do not want to keep them:
   `%APPDATA%\Godot\app_userdata\COYPU Builder`, `%APPDATA%\COYPU Builder` and
   `%LOCALAPPDATA%\COYPU Builder`.

Your `.coypub` project files and exported files are not touched; delete them yourself if you no longer
need them.

---

Previous: [Contents](index.md) · Next: [Quick start](02-quick-start.md)
