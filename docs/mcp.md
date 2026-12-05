# COYPU Builder MCP server

`coypu-builder-mcp` lets an AI assistant read a COYPU Builder project through the Model Context Protocol
(MCP). It is a separate stdio process and a client of the backend's IPC protocol (ADR 0010, decision 6). It
adds no backend method and no second API. Every tool wraps one protocol method, and every such method is
**experimental**: its tool description says so, and it may change with a release note.

The server is read-only by default. Tools that change a project or write a file are listed and callable only
when the server starts with `--allow-writes`.

## What the server offers

### Read-only tools

These are listed in every session. The exception is `project_open` and `project_new` in a session joined to the
app's project: there they are write tools (see below).

| Tool | Method | What it returns |
|---|---|---|
| `project_get` | `project.get` | The open project: CRS, base point, alignments, name, path, unsaved changes |
| `source_list` | `source.list` | The data sources of the project, with kind, name, format, object count, licence |
| `source_get` | `source.get` | One source's dataset record, by `source_id` |
| `run_list` | `run.list` | The kinematic runs, with stations, durations, stop counts and warnings |
| `run_get` | `run.get` | One run's summary and stops, by `run_id`; its sampled columns are listed, not sent |
| `alignment_ground_profile` | `alignment.ground_profile` | The ground line's scalars and cut and fill volumes; its arrays are listed, not sent |
| `catalogue_vehicles` | `catalogue.vehicles` | The vehicle specifications of the built-in catalogue |
| `crs_search` | `crs.search` | Coordinate reference systems, by EPSG code or name words |
| `import_formats` | `import.formats` | The file formats the importer reads, with readers and online providers |
| `import_inspect` | `import.inspect` | A file's metadata, without importing it. Its `provider` and `query` arguments need `--allow-writes` |
| `plugins_list` | `plugins.list` | The backend's reader and provider plugins, with their load state; the home folder shows as `~` |
| `view_screenshot` | `view.capture` | A PNG image of the app's 3D view, or of the whole window with `include_ui`. It needs the app running (see below) |
| `project_open` | `project.open` | Opens a saved `.coypub` file as the assistant's private working project; it never changes the app's open project or a file of yours. With the app running it needs `--allow-writes` and replaces the app's project |
| `project_new` | `project.new` | Replaces the assistant's private working project with an empty one; it never changes the app's open project or a file of yours. With the app running it needs `--allow-writes` and replaces the app's project |

### Write tools (need `--allow-writes`)

| Tool | Method | Note |
|---|---|---|
| `project_save` | `project.save` | Saves the open project |
| `import_run` | `import.run` | Imports terrain, imagery or provider data as a source |
| `import_landxml` | `import.landxml` | Imports the alignments of a LandXML file |
| `import_coypu` | `import.coypu` | Imports a COYPU `.coypu` bundle |
| `source_update` | `source.update` | Renames a source or changes its attribution, licence, flags |
| `source_remove` | `source.remove` | Removes a source from the open project; destructive |
| `alignment_update` | `alignment.update` | Renames an alignment or changes its profile flag |
| `alignment_envelope` | `alignment.envelope` | Writes the corridor envelope to a file outside the repository |
| `trainset_create` | `trainset.create` | Creates a trainset from a catalogue specification |

Binary display data (terrain and imagery tiles, frame tables, track meshes) is not exposed.

### Resources

| URI | Content |
|---|---|
| `coypu://project` | The `project.get` result |
| `coypu://alignments` | The alignments list from `project.get` |
| `coypu://sources` | The `source.list` result |

Each resource is JSON and is read live on every request. A resource over the size limit is cut and served as
plain text, with the same notice as a tool result.

### Results and limits

A tool returns its protocol result as JSON. Blobs (binary arrays) are never sent: each one is listed under
`blobs_omitted` with its name, data type, shape and size in bytes. A text over 100 000 characters is cut, and
its last line says how many characters were left out and which argument narrows the result, where one
exists.

### The live screenshot: `view_screenshot`

`view_screenshot` returns what the app shows as an image: the 3D view, or with `include_ui` the whole app
window. It takes two arguments:

- `max_width`, from 320 to 3840 (default 1600): a wider image is scaled down to it, keeping its proportions;
- `include_ui`, false by default: false is the 3D view only, true is the whole window.

The result is a PNG image, which the assistant can look at, and beside it the image's width and height as
text. The app takes the picture on the user's screen, from the view as it is; the capture never moves the
camera or changes the interface. The image is not cut by the 100 000-character limit: the backend limits a
PNG to 16 MiB.

**It needs the app.** The picture comes from the app, which the server reaches as a joined session. With no
app attached (the app is not running, or the session is private), the tool returns an error that says no app
is attached. A capture asks the app and waits up to 10 s; an app that does not answer in time gives an error,
and so does a second capture while one is still running. When the app cannot draw its window, for example
because it is minimized, or has no image of its view yet, the tool says so at once and does not wait.

**What the picture can show.** A screenshot shows whatever the app shows, and the user's session decides it.
`include_ui` is false by default, so the 3D view is what the assistant sees unless you ask for more. With
`include_ui` the picture also shows the app's panels: the names of the sources, alignments and runs, the
dialogs and the status texts as they are on screen. Ask for the window only when the assistant needs to see
those.

## Allowing writes: `--allow-writes`

Start the server with `--allow-writes` to list and allow the write tools, and to allow the online-provider
arguments of `import_inspect`. MCP clients start one server process per session, so this is the opt-in for
that session. Without the flag the write tools are not listed, and a call to one returns an error that names
the flag. Enable it only when the assistant should change the project or write files. With the app running,
the flag also lets the assistant change the project open in the app, through the write tools and through
`project_open` and `project_new`.

## Attach or spawn

    coypu-builder-mcp [--allow-writes] [--spawn | --attach]

- **Default (attach, then spawn).** The server reads the discovery record that a running backend writes in
  the user's runtime directory. If a record names a live backend that answers, the server connects with that
  backend's token. Otherwise it starts `coypu-builder-backend serve` as a child, reads the port and token
  from the child's first output line, and stops the child when the session ends.
- **`--attach`.** Use only a running backend. Without a live discovery record the server exits with a message.
- **`--spawn`.** Always start a backend of the server's own, even if one is running.

A spawned backend stops with the server. It is started with the server's process id, and it stops by itself
when that process is gone, even if the server was killed hard, and removes its discovery record. Stopping
takes about a second.

**The joined session (the app is running).** An attached server joins the backend session that the app
holds, so the assistant sees the project open in the app, live: its edits show up in the app's title and
unsaved-changes marker, and the read tools answer from the same project. Without `--allow-writes` the join is
read-only. Every write tool is refused, and so are `project_open` and `project_new`, which would replace the
project the user has open. The backend refuses a change over that join too, whatever the tool table lists, so
the read-only join cannot write the project even when the table is bypassed. The write tools and those two
tools need `--allow-writes`, and with it the assistant can change the project open in the app. Undo does not
exist yet, so the change cannot be reverted from the app.

The app follows the assistant's changes as it follows its own. Its title and unsaved-changes marker follow every
change. A change inside the open project, such as an import, a rename or a source change, refreshes the app's
alignments, runs and sources, and the terrain and imagery whose sources changed. Many changes in one frame make one
refresh, and the status bar then says "An assistant changed the project." The first alignment into an empty project
moves the camera to the track start, as the app's own first import does. Otherwise the view, the camera and the clock
stay where they are. When the assistant saves the open project, to a new path or to its own, nothing reloads: the app's
title and path follow the file, and the status bar says "An assistant saved the project.". A save changes nothing the
panes show.

When the assistant opens or creates a project, the app reloads and shows it, as it does after its own open, with the
open's warnings. The status bar then says "An assistant opened <name>." or, for a new project, "An assistant created
a new project.". The assistant cannot replace a project that has unsaved changes in the app. `project_open` and
`project_new` are refused with `E_BUSY` until the user saves that project in the app, so no unsaved work is lost to
the assistant. The app's own open and new still ask first, as before. When the assistant takes a screenshot, the
status bar says "An assistant took a screenshot of the view.", or "of the window" for one with the window's interface.

**The private session (no app to join).** When the app is not running, an attached server connects to the
backend's own session instead. It starts with no project, so the assistant begins with `project_open` (a
saved `.coypub` file) or `project_new`; these two then change only that private project, and never the
project of the app or a file of yours. The first tool result says so once.

Two cases end a joined session, and each has one visible step:
- **The app starts after the server.** The server stays private: it does not look for the app while its
  connection is up. It joins the app's session at its next reconnect, and the first tool result after that
  says so. A reconnect happens when the connection breaks, for example when the backend restarts.
- **The app closes while the server is joined to it.** The first tool call after that fails with
  `E_NO_SESSION`, and its result says that the app closed its session. The next call reconnects: if a new app
  is running, the server joins that app's session, and its result says so; otherwise it works on a private
  session, which begins with no project.

A spawned backend always gives a private session: it has no app. A reconnect to the backend starts a new
session: the first tool result after it says so.

**The read-only workflow.** With the app running, query the open project with the read tools: `project_get`,
`source_list`, `run_list`, and the others above. Without it, open a saved `.coypub` file with `project_open`,
which needs no flag, and then query it the same way.

## What a read-only session can still do

"Read-only" means that no tool changes a file of yours or the project open in the app. These things still
happen in a session without `--allow-writes`:

- a backend runs on this machine, bound to `127.0.0.1`, with its own session;
- `project_open` and `project_new` keep working copies of the project's files in a private store;
- `project_open` may fetch the project's online sources again;
- the tools read any absolute path that the user can read, and an error may show whether a path exists;
- `import_inspect` with an online provider is refused without `--allow-writes`. With the flag, the provider's
  network access and its cache writes go to the provider's allow-listed hosts only.

## What the assistant can see

The assistant sees the project's names, paths and data summaries: what the tools and resources return. With
the app running, that is the project open in the app. Namely: the project's name, file path, coordinate
reference system, base point, alignment names and lengths, source names, licences and attributions, run
summaries, stops, and the sizes of the arrays it does not receive. Paths of project files and data sources
are included because they are fields of the project. The server adds nothing beyond the protocol results.
`plugins_list` is the one exception that rewrites a path: the user's home folder is shown as `~`.

With the app running, `view_screenshot` also sends the assistant a picture of the app's view: the 3D view by
default, and the whole window, with the panels and their text, when `include_ui` is true. That is the one
thing the assistant sees beyond the protocol results, and it is what the user has on screen.

The server never sends the backend's session token, environment variables or the server's own paths to the
assistant. Any text that would carry the token is redacted before it leaves the server, and the server writes
nothing to stdout except the MCP protocol. Diagnostics go to stderr.

## Configure a client

Replace `<path to COYPU_Builder>` with the folder that holds your clone of the repository. Use `uv` by its
full path in the `command` field if the client does not find it on its `PATH`. Every entry runs the locked
environment (`--frozen`) with the `gis` and `mcp` extras.

### Claude Desktop

Add the entry to `claude_desktop_config.json` under `mcpServers`:

```json
{
  "mcpServers": {
    "coypu-builder": {
      "command": "uv",
      "args": [
        "run",
        "--frozen",
        "--project",
        "<path to COYPU_Builder>/backend",
        "--extra",
        "gis",
        "--extra",
        "mcp",
        "coypu-builder-mcp"
      ]
    }
  }
}
```

To allow writes in this session, add `"--allow-writes"` after `coypu-builder-mcp` in `args`.

### Claude Code

From a terminal, add the server to your user configuration with one command:

```sh
claude mcp add --scope user coypu-builder -- uv run --frozen --project "<path to COYPU_Builder>/backend" --extra gis --extra mcp coypu-builder-mcp
```

Or add a project entry in `.mcp.json` at the root of the project you work in:

```json
{
  "mcpServers": {
    "coypu-builder": {
      "command": "uv",
      "args": [
        "run",
        "--frozen",
        "--project",
        "<path to COYPU_Builder>/backend",
        "--extra",
        "gis",
        "--extra",
        "mcp",
        "coypu-builder-mcp"
      ]
    }
  }
}
```

Do not commit a `.mcp.json` that names a local path. Keep it out of the repository.

### Google Antigravity

Put the entry in `~/.gemini/config/mcp_config.json`, or in a workspace file `.agents/mcp_config.json`, under
`mcpServers`:

```json
{
  "mcpServers": {
    "coypu-builder": {
      "command": "uv",
      "args": [
        "run",
        "--frozen",
        "--project",
        "<path to COYPU_Builder>/backend",
        "--extra",
        "gis",
        "--extra",
        "mcp",
        "coypu-builder-mcp"
      ],
      "env": {
        "PYTHONUTF8": "1"
      }
    }
  }
}
```

## Status and limits

- The tool descriptions name each method as experimental. Nothing here promotes a method to `stable`.
- The `mcp` extra is needed: `uv sync --extra gis --extra mcp` in the backend folder installs it. The server
  is not in the default install. Without the extra, `coypu-builder-mcp` prints one line and exits.
- The server does not see the project open in the app. Each session works on its own private project.
