# T-145 — The project file: save and reopen (`.coypub`), and the File group

**Milestone:** P1.M4 (first task) · **Depends on:** T-110, T-114, T-130, T-136, T-137 ·
**Blocks:** T-142 (adds a `layer` table), T-143, T-146

## Context

Today a project lives only in the backend's memory. It is opened from the command line (`--project`) and
lost when the app closes. M4's exit criteria need two things:
- a session, including its imported sources and their settings, survives save and reopen;
- the Kralupy corridor works end to end from a cold start.

The user decided on 2026-11-27 (ROADMAP, M4 "Decisions"):
- **The project file is self-contained.** Imported terrain and imagery files are copied into the
  `.coypub`, so it opens on any machine. Online sources store only their query, and re-download into the
  provider cache when the cache is missing.
- **The file workflow is basic.** A File group with New, Open, Save, Save As, Open COYPU run… and a
  recent-files list, plus an unsaved-changes prompt. There is no autosave, and no undo or redo.

ADR 0005 defines the `.coypub` as one SQLite file. This task writes its first, partial schema. Its
addendum of 2026-11-27 records two things: M4 saves a whole file atomically, and the file embeds the files
that were imported.

## How this task runs

| Part | What | Can start when |
|---|---|---|
| **A1 — backend: the file** | the codec and its registry, the schema and migrations, `project.save` / `project.open` for the project row, alignments, runs, trainsets and stops; atomic save; refusals; dirty state and the `project.state` event. Acceptance 1, 2, 5, 6 (the parts without sources), 7, 8 | now |
| **A2 — backend: the sources** | the working store, `source_dataset` and `source_file`, re-reading file sources and re-running provider sources on open, `available`, the source refusals and size caps. Acceptance 3, 4, 6 (the source parts), 9, 10 | A1 is committed |
| **B — client** | the File group, shortcuts, recent files, the title and dirty marker, the unsaved-changes prompt, switching projects, `--project` for `.coypub`, a live round-trip test and captures | A2 is committed |

Part A1 saves a project that has sources by writing the `source_dataset` rows only. On open, those sources
come back with `available: false` and the warning "'<name>': its files are not in this project file". A2
replaces that with the real behaviour. A1 does not ship on its own to users, so the stopgap is not a
regression.

## Preconditions

- **Project state.** `server/session.py: ProjectState` holds:
  - `project_id`, `crs`, `base_point`;
  - `alignments` (`AlignmentEntry`: the domain `Alignment`, `warnings`, `profile_idealised`);
  - `runs` (`RunEntry`), `trainsets`, `stops`;
  - `sources` (`SourceEntry`: `dataset`, `payloads`, `warnings`, `coverage`, `resolution_m`).
- **Domain values** are frozen dataclasses: `domain/geometry/*`, `domain/kinematics/*` and
  `domain/model/trainset.py`. Arrays are float64 numpy.
- **Sources.** `domain/sources.py` holds `SourceDataset`, `ImportSettings` (including `surface_model`),
  `FileOrigin(paths, sha256)`, `ProviderOrigin(provider_id, query, sha256)` and `ObjectRecord(key, id,
  content_hash)`.
- **Reconciliation.** `io/sources/runner.py` runs file and provider imports. A re-import reconciles objects
  by key and keeps their GUIDs (T-130).
- **The provider cache.** It lives under `io/providers/cache.py: providers_cache_root()`, and
  `release_provider_pins` frees its pins when a project is replaced.
- **Dispatch.** `server/app.py: _dispatch` and `_respond` handle each request. The method registry
  (`protocol/messages.py`) marks every method `mutates: true|false`. The client already routes `evt`
  envelopes (`client/core/backend.gd`: `event_received`), but the backend sends none yet.
- **Read first:**
  - `docs/adr/0003-ipc-protocol.md` (with its addendum), `0005-document-format.md`,
    `0009-context-data-import.md` and `0010-extensibility-api-plugins-mcp.md`;
  - `docs/data-contracts/import-framework.md`.

## Deliverables

| Path | Part | Action |
|---|---|---|
| `backend/src/coypu_builder/io/project/codec.py` | A | new: dataclass ⇄ JSON + blobs, with a closed type registry |
| `backend/src/coypu_builder/io/project/coypub.py` | A | new: the schema, the writer and the reader |
| `backend/src/coypu_builder/io/project/migrations.py` | A | new: the migration chain keyed by `schema_version` |
| `backend/src/coypu_builder/io/project/store.py` | A | new: the per-project working store of imported files |
| `backend/src/coypu_builder/io/sources/runner.py` | A | a file import copies its inputs into the working store |
| `backend/src/coypu_builder/server/session.py` | A | `ProjectState.path`, `name`, `dirty` |
| `backend/src/coypu_builder/server/handlers.py`, `server/app.py` | A | `project.save`, `project.open`, dirty marking, the `project.state` event |
| `backend/src/coypu_builder/protocol/messages.py` | A | params and results; `ProjectInfoResult` gains `name`, `path`, `dirty` |
| `docs/protocol/ipc.md` | A | regenerate |
| `docs/data-contracts/project-file.md` | A | new: the schema, the codec rules, open and save semantics |
| `backend/tests/test_project_codec.py`, `test_project_file.py` | A | new |
| `client/ui/shell/ui_shell.gd`, `client/ui/shell/*` | B | the File group, the Recent menu, shortcuts |
| `client/ui/dialogs/unsaved_changes_dialog.gd` | B | new |
| `client/core/session.gd`, `client/core/event_bus.gd`, `client/core/cli_args.gd`, `client/scene/main.gd` | B | project state, switching, `--project` for `.coypub` |
| `client/core/settings` (wherever the shell's settings live) | B | the recent-files list |
| `client/tests/unit/test_file_workflow.gd`, `client/tests/integration/test_project_roundtrip_live.gd` | B | new |
| `client/tools/capture/scenarios/project_roundtrip.json`, `capture_driver.gd`, `scenario.gd` | B | the round-trip scenario and its keys |
| `client/README.md` | B | the File group |

## Contract

### The file, schema version 1

A `.coypub` is one SQLite database with these tables. Nothing else in it is read.

| Table | Columns | Holds |
|---|---|---|
| `project` | one row: `id` TEXT, `name` TEXT, `schema_version` INTEGER, `app` TEXT (`"coypu-builder"`), `tool_version` TEXT, `crs` TEXT NULL, `base_point` TEXT NULL (JSON), `created_at` TEXT, `saved_at` TEXT | the project |
| `entity` | `id` TEXT PK, `kind` TEXT, `parent` TEXT NULL, `data` TEXT (JSON) | `alignment`, `run`, `trainset`, `stops` (one row per project) |
| `blob` | `id` TEXT PK, `dtype` TEXT, `shape` TEXT (JSON), `data` BLOB | arrays referenced from `entity.data` |
| `source_dataset` | `id` TEXT PK, `data` TEXT (JSON) | a `SourceDataset`, its `warnings`, `resolution_m`, and the clip it was imported with |
| `source_file` | `source_id` TEXT, `ordinal` INTEGER, `name` TEXT, `sha256` TEXT, `size` INTEGER, `data` BLOB, `companion_of` INTEGER NULL, PK (`source_id`, `ordinal`) | the bytes of each file a file source imported, and of each companion file its reader read beside it (A2 decision 1) |

The rows of each kind:
- **`alignment`:** `data` holds the encoded `Alignment` plus `warnings` and `profile_idealised`.
- **`run`:** `parent` is its alignment id, or NULL. `data` holds the `KinematicsRun`, its `source` and its
  `trainset_id`.
- **`trainset`:** the encoded `Trainset`.
- **`stops`:** the tuple of `Stop`.

How it is written and read:
- **Times** are ISO 8601 UTC. `app` and `schema_version` identify the file.
- **Journal mode.** The file is written in rollback-journal mode (`journal_mode=DELETE`). WAL is for
  Phase 2's incremental saves (ADR 0005 addendum).
- **Unknown tables and columns** are ignored when reading, so later schemas can add them.
- **Migrations.**
  - `io/project/migrations.py` holds `MIGRATIONS: dict[int, Callable[[sqlite3.Connection], None]]`, which
    maps a version to the step to the next one, and `CURRENT_SCHEMA_VERSION = 1`.
  - Opening an older file applies the chain to an in-memory copy. The file on disk is not touched until
    the user saves.
  - A file whose `schema_version` is newer is refused with `E_BAD_PARAMS`: "made by a newer COYPU Builder
    (schema N, this version reads up to 1)".

### The codec (`io/project/codec.py`)

`encode(value) -> (json_obj, blobs: dict[str, np.ndarray])` and `decode(cls, json_obj, blobs) -> cls` cover
the frozen dataclasses of the project model:
- **Fields.** Every `init` field is encoded. Construction goes through the constructor, so `__post_init__`
  recomputes derived state.
- **Scalars.** `float`, `int`, `str`, `bool` and `None` map to JSON. A float must round-trip exactly; use
  `repr`, which Python's `json` does.
- **Other values.**
  - An `Enum` is stored as its value.
  - A `tuple` is a list, and a `dict[str, …]` is an object.
  - A numpy array becomes `{"$blob": id}`, with its dtype and shape kept.
  - The type comes from the static type hints of the declared class (`typing.get_type_hints`).
- **Unions** of dataclasses, such as horizontal elements, carry a tag: `{"$type": "<name>", …}`. The name
  comes from a closed registry: `REGISTRY: dict[str, type]`, listed in the module. An unknown tag refuses
  the file (`E_BAD_PARAMS`, "unknown object type '<name>' in the project file"). No class or module name is
  ever read from the file and imported.
- **Coverage.** The registry must cover everything `ProjectState` holds in `alignments`, `runs`,
  `trainsets` and `stops`, including every horizontal, vertical and cant element type. A test walks the
  type hints from `Alignment`, `KinematicsRun`, `Trainset` and `Stop`, and fails on a type that is
  neither a scalar, a container, a numpy array nor registered.
- **Purity.** No I/O: `encode` and `decode` work on values. `coypub.py` writes the rows.

### Imported files: the working store (`io/project/store.py`)

- **Location.** Each project owns a working folder under the cache root, beside the providers' folder:
  `<root>/projects/<store id>/files/`, where the store id is generated by the backend (A2 decision 2).
  Files there are named by their SHA-256 plus an extension from a fixed allow-list (`.las`, `.laz`, `.tif`, `.tiff`, `.xml`, `.zip`, `.wmts`, `.json`, `.png`, `.jpg`,
  `.jpeg`, `.tfw`, `.jgw`, `.pgw`, `.prj`, …). The worker lists the extensions the readers accept. A
  stored name is never used as a path.
- **On import.** A **file** import copies each input file into the store as part of the import. The copy
  is content-addressed, so a file imported twice is stored once. The runner already hashes the inputs for
  `FileOrigin.sha256`, and the copy reuses that hash.
  - The copy is made before the reader runs, so the stored bytes are exactly the bytes that were read.
  - If the copy fails (for example, the disk is full), the import fails with the same error code the
    runner already uses for an unreadable input file, and a sentence that names the cause. No new error
    code.
- **On save.** The `source_file` rows are written from the store, never from the user's original paths.
- **On open.** The `source_file` rows are extracted into the opened project's store:
  - each row's SHA-256 is checked against both its row and the dataset's `FileOrigin.sha256`; a mismatch
    refuses the file;
  - the reader then runs on the extracted copies.
- **Clean-up.** `project.new`, `project.open` and the end of the session delete the store of the project
  they replace. At start-up, the backend deletes stores more than 7 days old whose project is not open.

### Methods

All new methods are `experimental`. `project.save` and `project.open` run off the event loop through the
session gate (ADR 0003 addendum), and so does a file import's copy into the store.

- **`project.save {path: str | None = None} → ProjectInfoResult`** (`mutates: true`).
  - **The target.** `path` None saves to the project's current path, and fails with `E_BAD_PARAMS`, "the
    project has not been saved yet; give a path", when it has none. A `path` is Save As.
  - **The path** must be absolute and end in `.coypub` (case-insensitive). Its folder must exist. It may
    not be a folder, and may not lie inside the repository (`ensure_outside_repository`).
  - **The snapshot** of the project state is taken on the loop. The domain values are frozen, so
    shallow-copying the dicts is enough.
  - **The write** goes to a temporary file in the same folder (`<name>.coypub.tmp-<random>`), is flushed
    and fsynced, and replaces the target with `os.replace`. Any failure removes the temporary file and
    leaves the old target untouched.
  - **Afterwards:** `path` is set, `name` becomes the file's stem, `dirty` becomes false, and `saved_at`
    is recorded.
  - **Size.** SQLite cannot hold a blob over 1 GB. A larger embedded file fails the save with
    `E_BAD_PARAMS`, naming the file.
- **`project.open {path: str} → ProjectOpenResult`** (`ProjectInfoResult` fields plus `warnings:
  tuple[str, ...]`, `mutates: true`).
  - **Validation.** The file is opened read-only (`mode=ro` URI) with `PRAGMA trusted_schema=OFF`, and no
    extension may load. Before anything is decoded, it must pass `PRAGMA quick_check`, have the tables and
    the `app` value, and a `schema_version` this version reads.
  - **Replacement.** The new `ProjectState` is built completely, and replaces the session's project only
    when it is complete. A refused file leaves the current project as it was.
  - **File sources** are re-read from their extracted files, with the recorded settings and clip.
    Reconcile against the recorded `objects`. Matched keys keep their GUIDs. If the reader now yields
    different objects, the source opens with them and a warning, "'<name>': the reader now reads N objects
    differently than when it was imported".
  - **Provider sources** are re-run from `ProviderOrigin.query`, through the provider cache. When the
    cache is missing they re-download, as the user decided. When the provider cannot be reached, the
    source opens with its dataset record and no payloads, and a warning, "'<name>' is not available:
    <reason>". Such a source:
    - is kept on the next save;
    - is listed in `source.list` with `available: false`;
    - is left out of the terrain stack and the imagery stack.
  - **IDs.** Alignment, run, trainset and source ids are the recorded ones.
  - **Afterwards:** `path` is the opened file, `name` is its stem, and `dirty` is false.
  - **The terrain** cache is rebuilt lazily, as after an import.
- **`project.new`** sets `path` to None, `name` to "Untitled" and `dirty` to false.
- **`project.get`** and every `ProjectInfoResult` gain `name: str`, `path: str | None` and `dirty: bool`.
- **`source.list`** entries gain `available: bool`. It is true except as described above.

### Dirty state and the `project.state` event

- **Marking dirty.** After a successful `mutates: true` method, the project is marked dirty. The
  exceptions are `session.hello`, `project.new`, `project.open`, `project.save`, and any method that
  changes only session state, not the project; the worker lists these.
- **The event.** After sending a response, `server/app.py` compares the project's `(project_id, name,
  path, dirty)` with its value before the request. When they differ, it sends `{"type": "evt", "method":
  "project.state", "result": {project_id, name, path, dirty}}`. This is the first backend event:
  - document it in `docs/protocol/ipc.md`, through the registry, if events can be described there, and
    otherwise in the protocol docs' prose;
  - add it to `docs/data-contracts/project-file.md`.
- **Scope.** Dirty marking errs on the side of dirty. A method that might change the project counts.

### Security (ADR 0010)

- **No code or paths from the file.** A project file can come from anyone. Nothing in it is executed or
  imported (the codec's closed registry), and no stored string is used as a path (the store names files by
  hash).
- **Size caps.** A source with more than 1,000 files, or more than 4 GiB of embedded bytes in total, is
  refused when the file is opened.
- **Readers.** The readers keep their own guards (T-131: ZIP bombs, sizes).
- **Logging.** Errors name the project file and the table, never row contents.

### Client (Part B)

- **The File group** comes first in the ribbon, in both presets:
  - the commands are New, Open…, Save, Save As…, Open COYPU run… and Recent ▸ (a menu of up to 8
    entries);
  - the shortcuts are Ctrl+N, Ctrl+O, Ctrl+S and Ctrl+Shift+S;
  - icons and tooltips follow the ribbon's pattern;
  - in the Sandbox pill each command is an icon with its tooltip.
- **File dialogs** are native (`use_native_dialog = true`).
  - Open filters `*.coypub`. Save As filters `*.coypub` and adds the extension if it is missing.
  - Open COYPU run… filters `*.coypu`. It creates a new project (after the unsaved-changes prompt) and
    imports the run, which is today's `--project` behaviour.
- **The unsaved-changes prompt** appears before New, Open, Open COYPU run…, opening a recent file, and
  closing the window (`NOTIFICATION_WM_CLOSE_REQUEST`, with the tree's auto-accept-quit off), whenever the
  project is dirty.
  - It reads "Save changes to <name>?", with the buttons Save, Don't Save and Cancel.
  - Save on a never-saved project opens Save As first. A cancelled Save As cancels the whole action.
- **Project state.** `Session` keeps `project_state` from `project.get` and from the `project.state`
  event, and emits `EventBus.project_state_changed()`. The window title reads "<name> — COYPU Builder",
  with "• " before the name when dirty. The status bar's project field shows the name, with the path as
  its tooltip.
- **Switching projects.** After a successful `project.new`, `project.open` or Open COYPU run, the client
  reloads the main scene (`get_tree().reload_current_scene()`).
  - The autoloads (`Backend`, `Session`, `Origin`, `EventBus`) persist.
  - `Session` clears every per-project cache on `project_changed`: alignment and run tables, trainsets,
    ground profiles, data sources and imagery warnings.
  - The reloaded scene mirrors the backend's open project, as `_bootstrap_session` does today.
  - A failure leaves the current scene and project as they were and shows the error sentence.
- **Opening** a large project shows a modal "Opening <name>…" with no cancel. The warnings from
  `project.open` appear once in the status bar ("Opened with N warnings — see Data sources"), and in the
  Data sources popover under a "Project warnings" heading.
  - Sources with `available: false` are listed there with their reason.
- **Recent files** are kept in the shell's settings file (`user://`):
  - absolute paths, most recent first, at most 8, with duplicates removed;
  - a successful open or save moves its path to the top;
  - a recent entry whose file no longer exists is removed when chosen, with the message "<path> no longer
    exists".
- **`--project`** accepts a `.coypub` (through `project.open`), as well as `.coypu` and `.xml` as today.

## Review decisions (Part A1, 2026-11-27)

The review passed A1 with findings. The same worker fixes them, each with a test that fails without the
fix.

1. **An unusable provider id jams the session (S1).**
   - A source whose `ProviderOrigin.provider_id` is not usable for a cache folder is refused when the
     file is opened, as damage, by checking it through `provider_cache_dir`.
   - `release_provider_pins` also skips an unusable id instead of raising. Then `project.new`, `project.open`
     and closing the connection can never fail on it.
   - Test: open a crafted file with `provider_id = "bad id"`. It is refused, and a later `project.new`
     succeeds.
2. **Every failure while reading a crafted file is a refusal (S2).**
   - `read_document` turns any exception raised while decoding rows into a `ProjectFileError`, which
     reaches the user as `E_BAD_PARAMS` with "'<name>' is damaged in table '<table>': <plain reason>". The
     reason never quotes row contents.
   - A shape is a list of non-negative `int` values, never `bool`.
   - The byte count is computed with `math.prod` in Python integers before any reshape.
   - Deep nesting (`RecursionError`) and an invalid CRS (`pyproj` `CRSError`) are refusals.
   - Test each crafted case the review lists: a shape over 2^63, a product that wraps, a `[true, true]`
     shape, deep JSON, and a bad CRS.
3. **The registry check finds new element types (S3).** Add a test that finds every dataclass in
   `domain/geometry/` implementing `HorizontalSegment` (with `kind` and `heading_start`), and asserts it is
   in `PROTOCOLS[HorizontalSegment]`. Add another asserting that the array fields' dtypes are in
   `ARRAY_DTYPES`.
4. **Tests must fail when a feature is removed (S4).**
   - The wire round trip imports with `profile_idealised: true`.
   - It includes an alignment that carries warnings.
   - It asserts `created_at` and `saved_at` by reading the document.
   - It asserts the project's `stops` through the reader.
   - Add the second `quick_check` case, one byte at `4096 + 1` set to `0xFF`, which reaches the
     rows-returned branch.
   - The refusal tests for a missing path, a relative path, and a save with no path assert that the
     project is unchanged.
   - The repository-path test cleans up even if the refusal regressed.
5. **Memory on open (S5).**
   - Copy the file into memory only when it needs a migration (`version < CURRENT_SCHEMA_VERSION`).
   - Set `trusted_schema=OFF` on every connection the reader uses, and set `SQLITE_DBCONFIG_DEFENSIVE` where
     Python 3.13's `sqlite3` offers `setconfig`.
6. **Save without a path checks its target (S6).** A plain Save runs the same folder, file and repository
   checks on the stored path as Save As, apart from the suffix rule. A vanished folder gives "no such
   folder", not `E_INTERNAL`.
7. **Small items.**
   - **Partial failures (N1).** A mutating method that fails after changing the project still marks it
     dirty: mark it in the error path when the project's state changed.
   - **A locked target (N2).** A `PermissionError` on the replace is retried three times over about one
     second. After that it fails with "could not save '<name>': the file is in use by another program" as
     `E_BAD_PARAMS`, without the temporary path.
   - **`.gitignore` (N3)** gains `*.coypub`, `*.coypub.tmp-*` and `*.coypub-journal`.
   - **Non-finite values (N4).** The reader refuses NaN anywhere, and refuses ±Infinity in the project row
     (the base point). ±Infinity stays allowed in domain values, where the encoder writes it.
     `project-file.md` says so.
   - **Wording (N5).**
     - A SQLite file without the `project` table is "not a COYPU Builder project file".
     - The `quick_check` message quotes its first line only.
     - Wrapped `KeyError` and `TypeError` reasons read as plain sentences.
   - **Code (N6).**
     - Delete the unused `ENUMS`.
     - A test ties `_event_frame` to the `EVENTS` registry.
     - Move the helpers that `test_project_file.py` imports from another test module into a shared test
       helper.
   - **The `recv` shim** becomes an autouse fixture that patches through `monkeypatch`, so each test
     undoes it, and it cannot recurse on a second import.
   - **Accepted:**
     - temporary files left by a killed process (N8), recorded in `project-file.md`;
     - `coypub._insert` as a test seam.
8. **For A2 (the architect's decision, recorded here).**
   - **Privacy (N7).** A project file is something users share. The `source_dataset` rows written on save
     keep only each file's name in `FileOrigin.paths`, not its folder. The SHA-256 identifies the file. The
     in-memory dataset keeps the full path for the session.
   - **Warnings.** A2 strips the "not in this project file" stopgap warning before it saves.
   - **Coverage.** A2 restores `coverage`.
   - **Where to start.** A2's work begins at `_project_from_document` and `read_document`.

## CI fix (2026-11-30): nesting depth that does not depend on the platform

`1ed6a45` failed on the Ubuntu runner: 3 cases of `test_a_crafted_row_is_refused_with_a_plain_reason`.
The reader relied on `json.loads` raising `RecursionError` on 5000-deep JSON. Python 3.13's C recursion
limit differs by platform, so Windows raises and Linux parses the data. The decoder then refuses it later
with another sentence.

- **The limit.** `coypub.py` gains `MAX_JSON_DEPTH = 64`. Before `json.loads`, a scan of the text measures
  the bracket depth, ignoring brackets inside JSON strings and their escapes, and stops as soon as the limit
  is passed. A row deeper than 64 is refused with "the data nests too deeply".
- **The backstop.** The `RecursionError` handler stays.
- **Tests.**
  - Depth 64 is accepted by the scan, and depth 65 is refused.
  - A bracket inside a string, including after an escaped quote, does not count.
  - The three crafted cases pass on any platform.
  - The deepest row of the saved Kralupy test project is well under the limit. Assert that it is under 16,
    and report the value.

## Part A2 decisions (the architect, 2026-12-01)

These close gaps the Contract left. Where they differ from it, they win; the Contract's table and the
store's location above are already amended.

1. **Companion files.**
   - **The gap.** The raster readers open their input through GDAL, which reads files beside it. A JPEG
     or GeoTIFF is georeferenced by a world file (`raster_image._WORLD_FILE_EXTENSIONS`: `.jgw`, `.tfw`,
     `.wld` and the rest), and GDAL also reads `<file>.aux.xml`. `FileOrigin.paths` lists only the files
     the user chose. A store that holds only those files would reopen such an image without its
     georeferencing.
   - **The rule.** The copy into the store takes each input file together with its companions: the files
     its reader reads beside it that exist.
     - Each reader that reads beside its input declares them in one place, for example a
       `companions(path) -> tuple[Path, ...]` on the reader or a table in `store.py` that the reader
       shares. `raster_image._sidecars` becomes that declaration for imagery, and `terrain/raster.py` gets
       the same for a GeoTIFF terrain with a world file.
     - The worker checks which sibling files GDAL opens for these formats, and lists them in the report.
   - **In the file.** A companion is a `source_file` row whose `companion_of` is the ordinal of its input
     file's row. Input rows have `companion_of` NULL, come first, and appear in `FileOrigin.paths` order.
   - **On open.**
     - The input rows must match `FileOrigin.paths` and `FileOrigin.sha256` in number and order. Each
       row's SHA-256 is checked against its own bytes.
     - A companion row is checked against its own row only.
     - Any mismatch refuses the file as damage.
     - The file cap of 1,000 counts companions.
   - **The test.** Import a JPEG with a world file, save, delete the originals, then open. The source has
     the same objects, footprint and pixels.
2. **The store's folder.**
   - **Naming.** It is named by a random id the backend generates (`uuid4().hex`), never by the project
     id. Nothing read from a project file is ever part of a path.
     - Two backends that open the same project never share a store.
   - **Inside it,** an input file and its companions share one stem, so GDAL still finds them:
     - `files/<group>/data<ext>`;
     - `<group>` is the SHA-256 over the hashes of the input file and its companions, as
       `raster_image._content_hash` forms it, so a file imported twice is still stored once;
     - `<ext>` comes from the allow-list, lower-cased, and may be a double extension such as `.aux.xml`.
   - **Clean-up.**
     - A store holds a marker file that its backend touches when it creates the store, and on each import,
       save and open.
     - At start-up the backend deletes the stores whose marker is more than 7 days old.
     - A store that cannot be deleted because a file is still open (Windows) is left for a later
       clean-up. That never fails `project.new`, `project.open` or the end of a session.
   - **Tests.** An autouse fixture in `backend/tests/conftest.py` points the store root at a temporary
     folder, so no test writes to the user's real cache. Edit that file as needed.
3. **Order on open.**
   - The opened project's files are extracted into a new store.
   - When the open is refused at any step, that new store is deleted, and the current project and its
     store stay as they were.
   - The replaced project's store is deleted only after the new project has replaced it.
   - A file import whose reader fails removes the files it copied, unless another source uses them.
4. **Streaming.** Files can be gigabytes.
   - `source_file.data` is written by streaming from the store, through a `zeroblob` and
     `Connection.blobopen`.
   - It is extracted on open the same way, in chunks, with the SHA-256 computed while streaming.
   - A whole file is never read into memory.
5. **A migration copies to disk.** A1 migrated an older file in an in-memory copy. With embedded files
   that copy could be gigabytes, so the migration copy is a temporary file in the store. It is deleted
   once the open ends, whether it succeeded or not. Acceptance 7 reads "a copy" instead of "an in-memory
   copy".
6. **What is saved, and what is regenerated.**
   - A source's saved `warnings` are only those from its import. These are never saved:
     - "its files are not in this project file";
     - "is not available";
     - "the reader now reads N objects differently";
     - any other warning raised on open.
   - Each open raises its own warnings again, so they never pile up over repeated saves.
   - A file source whose dataset has no `source_file` rows still opens unavailable, with "'<name>': its
     files are not in this project file". This covers a file from A1. It is a warning, not a refusal.
7. **Privacy.** This is review decision 8's names-only rule, extended.
   - Nothing written to the file names a folder on the user's machine. That covers `FileOrigin.paths`,
     `source_file.name`, saved warnings, and any setting that holds a path.
   - The test imports from a temporary folder with a distinctive name, saves, and asserts that the
     `.coypub`'s bytes do not contain that folder's name. Search them as UTF-8, and as UTF-16-LE if SQLite
     could store text that way.
8. **Portability.** `1ed6a45` went red on Ubuntu because a test relied on a platform's behaviour.
   - The new tests must pass on Linux and on Windows.
   - Do not rely on path case, on Windows file locks, on recursion limits, or on deleting a file that is
     still open.
   - A behaviour that only one platform has gets a test that is skipped by name on the other.

## Review decisions (Part A2, 2026-12-01)

The review passed A2 with findings. A fresh worker fixes them, each with a test that fails without the
fix. R-numbers are the review's findings.

1. **A store path is never checked as a user path (R1).**
   - Two byte-identical inputs in one source share a group. On open, `run_import` refuses the repeated store
     path as "given twice", so the source opens unavailable.
   - The duplicate-path check applies to the paths the user gives at import. A re-read on open passes the
     recorded names, each read from its own alias folder, and never repeats a path.
   - Test: import two byte-identical LAS files as one source, save, open. The source is available with two
     objects.
2. **The group key covers the stored extensions (R2).**
   - `<group>` is the SHA-256 over each member's hash and its stored extension, in order. The same bytes as
     `.tif` and as `.tiff`, or a companion as `.jgw` and as `.wld`, are then two groups.
   - `commit` reuses a group only when every `data<ext>` it expects is there.
   - This amends A2 decision 2. `raster_image._content_hash` keeps its own role, an object's hash.
   - Test: import `grid.tif`, then a byte-identical `grid_copy.tiff`. Both import, save and reopen.
3. **No saved file can be refused on open (R3).** These limits apply to each source:
   - at most 1,000 files, companions included;
   - at most 4 GiB of embedded bytes;
   - at most 1 GB per file (SQLite's blob limit).

   A source over a limit:
   - **imports with a warning:** "'<name>' is larger than a project file can hold (<limit>), so the
     project cannot be saved with it";
   - **makes save refuse** with `E_BAD_PARAMS`: "could not save: '<name>' is larger than a project file can
     hold (<limit>)". `<limit>` names the limit that was passed, for example "1000 files". Nothing is
     written.

   Open keeps its refusals for crafted files. Test both caps at the boundary: 1,000 files is accepted and
   1,001 refused, on import, save and open. Lifting the 1 GB limit, by splitting a file over several rows, is
   out of scope (Phase 2).
4. **Input types are closed (R4).**
   - An input's extension must be on `ALLOWED_SUFFIXES`, or among the suffixes its registered reader
     declares (the reader that `format_id` names). This applies on import and on open.
   - On open, a source whose reader is not registered, with an input type off the allow-list, refuses the
     file: "'<name>' needs the reader '<format_id>', which is not installed".
   - Test: a crafted file with an `a.exe` input is refused, and nothing reaches the store.
5. **A default source name may be the folder's leaf name (R5, declined).**
   - For several files from one folder, a source's default name is that folder's name, for example
     "DMR5G". The user sees it as the source's name in the Data sources list and can change it.
   - So it is visible content, not a hidden path, and it stays. Decision 7 is about folders the user does
     not see.
   - `project-file.md` says that the source name is saved as shown, and how the default is formed.
6. **Companions are closed too (R6, the architect's A1).**
   - A companion's stored extension must come from a `COMPANION_SUFFIXES` table for its input's
     extension: the world files, `<name>.aux.xml`, and, by decision 8, `.ovr` and `.msk`.
   - Within a group it must differ from the input's and from every other companion's, ignoring case.
   - Anything else refuses the file as damage (`E_BAD_PARAMS`), before any byte is extracted.
   - Tests: a companion with the input's own suffix; `a.tfw` with `a.TFW`; `a.TIF` with `a.tif`; and a `.las`
     companion beside a `.tif`.
7. **The alias folder lives in the store (R7, the architect's A3).**
   - It moves to `<store>/read/<uuid>`, on the store's volume, so links work.
   - `discard` and `remove_stale` clean it.
   - `_link_or_copy` never falls back on `FileExistsError`, and its copy opens the target exclusively.
   - `safe_name` also refuses Windows device names (CON, PRN, AUX, NUL, COM1–9, LPT1–9, with or without an
     extension) and names ending in a dot or a space.
   - The error names the file: "'<name>' cannot be read from the project's working store".
   - No test writes outside its temporary folders; the test that patches `shutil.rmtree` leaked into the
     real `%TEMP%`.
8. **Overviews and masks are companions (R8).**
   - GDAL reads `<name>.ovr` for a decimated read, which the imagery reader makes, and `<name>.msk` for a
     mask. Both change the pixels or the nodata.
   - Add them to the companions and the allow-list, after checking `.msk` with the same probe.
   - An object's content hash covers every companion its reader declares, not only the world files.
   - Test: an image with an `.ovr` reopens with the same decimated pixels.
9. **Paths never reach a message.**
   - A reason given on open replaces every working-copy path in an exception's text (store or alias) with
     the file's recorded name. Today only an `OSError`'s `strerror` is cleaned.
   - The same applies to the "given twice" text and to a `FileExistsError` from extraction, if either can
     still occur.
   - Test: a reader raising an error whose text holds its path gives a warning that contains no folder.
10. **The order on open (nit).** Release the old project's pins, assign the new project, then discard the old
    store, so an exception between them cannot leave the old project without its store. Pins are still
    released before the new project pins, because source ids repeat across Save As copies.
11. **Work off the event loop (deviation 5).**
    - `remove_stale` at start-up and the deletion of a replaced or closed store run in a worker thread.
      Nothing waits for them, and they never raise.
    - While the backend runs, it touches the marker of each store it holds once an hour, so an idle
      session's store is never taken as stale.
12. **Small items.**
    - **The rename.** `commit` retries a `PermissionError` on the rename three times over about one second,
      as the save does.
    - **Groups no source uses.** A re-import, or a removed source, drops each group that no remaining
      source uses.
    - **Caps before the rows are read.** Open checks the counts and sizes per source with `COUNT` and `SUM`
      before it reads any row's metadata.
    - **The source cap.** A file with more than 256 sources is refused: "a project file holds at most 256
      sources". This caps the provider fetches a crafted file can cause.
    - **The docs.** `project-file.md`'s garbled sentence about refused names is rewritten. Its claim of
      "never a path" is made true by item 9. Offline opening is recorded as F58.
    - **Shared test helpers.** `test_project_sources.py` imports helpers from other test modules; they move
      to a shared test helper (A1 review item N6).
    - **Wrapping.** Re-wrap the docstrings and comments wrapped mid-sentence in `store.py`, `coypub.py`,
      `handlers.py`, `session.py` and `app.py`, the review's A4.
13. **Tests that must fail when a feature is removed** (the review's mutations).
    - The migration copy is on disk, not in memory (M3).
    - A reader failure after the copy removes the copied groups (M10). Use a valid LAS with a clip that names
      an unknown alignment; a garbage LAS is refused before any copy.
    - A refused open leaves the current project's store and provider pins in place (M24, M25).
    - An unavailable file source keeps its file rows on the next save, and a later open restores it (M26,
      deviation 4).
    - Open pins a provider source, and `project.new` unpins it (M21).
    - Import, save and open each touch the marker (M17, M20).
    - `remove_stale` keeps a store this process holds (M18).
    - An A1 file that saved the stopgap warning reopens without it (M15).
    - A file spanning several chunks streams correctly, with `CHUNK` patched small.
    - The wire round trip deletes the originals before it reopens.

## Re-review decisions (Part A2, 2026-12-01)

The re-review passed the fix round with findings. The same worker fixes them, each with a test that fails
without the fix. Q-numbers are the re-review's findings.

1. **`.msk` is a companion (Q1).**
   - The worker's probe did not use a mask that GDAL wrote. A GeoTIFF's mask written by GDAL
     (`<name>.msk`) changes `read(masked=True)`, which the terrain reader uses. Imported through the
     store without it, the masked cells became ground.
   - Fix:
     - add `<name>.msk` for `.tif`, `.tiff`, `.png`, `.jpg` and `.jpeg` to `COMPANION_SUFFIXES`, the
       allow-list and `companions_beside`;
     - invert `test_a_mask_beside_an_image_is_not_a_companion`;
     - add a reopen test with a GDAL-written mask on a terrain GeoTIFF, which keeps its masked cell count;
     - correct `project-file.md`.
2. **Deleting is a rename on the calling thread, then a background delete (Q2, Q3).**
   - **Pruning.** A pruned group is renamed to `<store>/.trash-<uuid>` before `prune` returns. Only the
     delete runs in the background. A re-import of the same content therefore makes a new group, and never
     reuses one being deleted.
   - **Discarding.** `discard` renames the whole store to `<stores root>/.trash-<uuid>`, then deletes it in
     the background.
     - If the rename fails, for example because Windows holds a file open, `discard` writes a `closed`
       marker in the store instead.
   - **Start-up.** `remove_stale` deletes every `.trash-*` folder and every store with a `closed` marker
     at once, whatever their age.
   - **Reusing a group.** `commit` reuses a group only when each expected `data<ext>` exists with the
     expected size. Otherwise it replaces the group. This is the untested check of review item 2 (N5).
   - Tests:
     - replay the three imports with `run_in_background` queued;
     - discard and then end without running the queue, and start-up removes the store;
     - an incomplete group is replaced.
3. **Save refuses more than 256 sources (Q4).**
   - The message is "could not save: a project file holds at most 256 sources".
   - Test that 256 sources save and open, and that 257 are refused on save and on open.
4. **`scrub` covers every form of a path (Q5).**
   - It replaces a working path written:
     - with single or doubled backslashes (`OSError.__str__` doubles them);
     - with forward slashes;
     - in any letter case on Windows;
     - and its `str(path.resolve())` form.
   - Also scrub the `(GisExtraMissing, ReaderFailure)` branch of `handle_import_run`, and the open
     refusal (N22).
   - Test each form, and the open refusal.
5. **Small items.**
   - **The unsafe-name message.** A refused name at import names the file: "'<name>' cannot be held in a
     project file: <reason>", where the reason is a hidden name, a device name, or a name ending in a dot
     or a space.
   - **The terrain content hash** covers the companions its reader declares, as the imagery hash does
     (review item 8).
   - **Closed input types at inspect.** `import.inspect` applies the same type check as `import.run`, so
     the dialog refuses at its first step. The message names what is accepted: "'<name>' cannot be held in a
     project file: rename it to end in one of <the reader's suffixes>".
   - **Companions in any case on Linux.** `companions_beside` finds companions whatever the case of their
     extension, as GDAL does, with one folder listing per import.
   - **Quoted values.** Names and `format_id` values quoted from a project file in a message are cut to 80
     characters, with non-printable characters removed.
   - **The keeper.** `_keep_fresh_forever` waits on a stop event instead of `time.sleep`, and a test proves
     that it touches the markers (N1).
   - **The cap test.** `test_a_source_of_1001_files_imports_with_a_warning_and_will_not_save` patches
     `MAX_FILES_PER_SOURCE` to 3. 3 files import without the warning and save; 4 import with it, and the
     save is refused. The unit and open tests keep the literal 1,000 and 1,001.
   - **Accepted.** The docstring reflow beyond the five files is accepted as it is. Do not revert it.

## Third-review decisions (Part A2, 2026-12-02)

The third review passed the second fix round with findings. The same worker fixes them, each with a test that
fails without the fix. T-numbers are the third review's findings.

1. **GDAL names the companions (T1, T3).** Hand-made tables keep missing files that GDAL reads beside an
   image. The review found MapInfo `<stem>.tab`, which georeferences `.jpg` and `.tif`, then `.tiffw`, and
   `<stem>.aux`. A `.jpg` with a `.tab` imports in place but fails through the store with "the image is not
   georeferenced".
   - **Discovery.** For a raster input, the companions are the files GDAL itself lists for the dataset
     (`rasterio` `dataset.files`, which is `GDALGetFileList`), less the input. They are read when the input
     is opened before staging. `companions_beside` no longer lists or stats the folder.
   - **The gate.** Each listed file must:
     - sit in the input's folder;
     - have a name that begins with the input's stem, ignoring case;
     - have a stored extension on `COMPANION_SUFFIXES`, which gains `<stem>.tab`, `.tiffw`, `<stem>.aux`
       and `<name>.aux`.
   - **A file off the table** that GDAL lists refuses the import: "'<file>' beside '<name>' changes how it
     is read, and a project file cannot hold it". So a file GDAL reads is never silently left out.
   - **On open,** the table stays the gate for crafted files, as now.
   - **A guard test.** For each raster format, create each candidate sibling in turn: the world files, `.tab`,
     `.aux.xml`, `.aux`, `.ovr`, `.msk` and `.prj`. Assert that GDAL's list, less the input, is on the table.
     A GDAL upgrade that reads a new sibling then fails the suite, instead of changing data silently.
   - **Performance.** Importing 100 tiles from a folder of 2,000 files adds less than 1 s for companion
     discovery. Measure it and report the figure.
2. **No crafted text reaches a warning unbounded (T2).**
   - `_failure_reason` keeps printable characters only, and cuts the whole reason to 300 characters.
   - On decode, a `format_id` over 80 characters or holding a non-printable character refuses the file as
     damage.
   - Test: a 5,000-character `format_id` with control characters, and a 3,000-character `horizontal_crs`.
3. **A live store is known by a lock, not by its age (T5, T4).**
   - **The lock.** A backend holds an exclusive OS lock on `<store>/lock` for as long as it holds the store:
     `msvcrt.locking` on Windows, `fcntl.flock` elsewhere. The OS releases it when the process ends, even
     after a crash.
   - **Deleting stale stores.** `remove_stale` deletes a store only if its lock can be taken. Such a store
     has no live owner, so it is deleted at once, whatever its age.
     - A suspended or hibernated backend's store is never taken.
   - **When the lock cannot be tried.** If locking fails for a reason other than another holder, for
     example a file system without locks, the store counts as live unless its marker is more than 7 days
     old. The marker and its hourly touch stay for this case only.
   - **Discarding.** `discard` releases and closes the lock before it renames the store.
   - **The hourly sweep.** The keeper's hourly tick also deletes this process's `.trash-*` folders and
     `closed` stores that it can now delete, so a backend that runs for days does not keep them.
   - Tests:
     - a store locked by a second process (a subprocess holding the lock) survives `remove_stale` with an
       8-day-old marker;
     - an unlocked fresh store is removed;
     - the hourly sweep removes a `closed` store once it can.
4. **Small items (T6, T7).**
   - **`scrub`** iterates over a copy of `ProjectStore.names`.
   - **`touch()` and `touch_held()`** never recreate a store folder that is gone. No `parents=True`; a
     missing folder is skipped.
   - **One deletion worker.** `run_in_background` hands deletions to one worker thread with a queue,
     not one thread per group.
   - **The keeper at shutdown.** `serve()` calls `stop_keeper()` and drains the deletion queue for at most
     2 s when the server shuts down.
   - **Long paths on Windows.** An alias path longer than 259 characters refuses the import: "'<name>' has
     too long a name for the project's working store". Test it with a long name.
   - **Cosmetic.** Re-wrap the trailing comments at `app.py` (about 184–186) and in `handlers._store_import`,
     and the test docstrings broken mid-sentence.
5. **Tests that must fail when a feature is removed.**
   - **The mask, in the payload.** `test_a_gdal_mask_beside_a_grid_is_kept_on_reopen` asserts the reopened
     source's own NaN count, through `terrain.tile` or the ground profile, not only the stored `data.tif`.
     The review's surviving mutation linked every companion except `.msk`.
   - **`_drop_trash_in`** has a test.
   - **`stop_keeper()`** and the `RuntimeError` branch of `run_in_background` are exercised.

## Fourth-review decisions (Part A2, 2026-12-02)

The fourth review passed the third round, with one security finding. A fresh worker fixes the items below,
each with a test that fails without the fix. V-numbers are the fourth review's findings.

1. **GDAL opens a stored file only with the driver its extension names (V1, security).**
   - **The attack.** A crafted `.coypub` can hold a `source_file` row named `x.tif` whose bytes are VRT XML
     that points at another raster on the user's disk. GDAL chooses its driver by content, so on open the
     project read that file into its terrain (the review reproduced it). That breaks "no stored string is
     used as a path" (Security). At import the staging gate refuses such a file, but the open path skips the
     gate.
   - **The fix.**
     - Every `rasterio.open` of an input passes the driver its lower-cased extension names: `GTiff` for
       `.tif` and `.tiff`, `JPEG` for `.jpg` and `.jpeg`, `PNG` for `.png`. This applies in
       `terrain/raster.py`, in `imagery/raster_image.py` (ZIP members included), and in the companion
       discovery in `runner.py`.
     - A file the driver refuses gives the reader's existing "not a readable …" refusal on import, and opens
       unavailable on open.
     - Defence in depth: the re-read on open applies the staging gate too. GDAL's file list for the alias
       input must contain only that input and its alias members. Anything else leaves the source unavailable,
       with a reason that names no path.
   - **Tests.**
     - A `.tif` row holding VRT XML that points at a raster in `tmp_path` opens unavailable, and that raster's
       heights reach no tile.
     - The same file is refused at import with a plain sentence.
     - A `.png` holding a GeoTIFF is refused too, which shows the driver is pinned.
2. **Small items (V2–V5).**
   - **The shutdown drain** runs after the server's `wait_closed()`, for example in `__main__`, so the last
     project's store deletion is queued before the drain.
   - **New stores.** `remove_stale` and the sweep skip a store folder younger than 60 s, which a backend may
     have created but not yet locked.
   - **The keeper can start again.** `keep_stores_fresh` clears the stop event and starts a keeper if none is
     alive, so a second `serve()` in one process works.
   - **`.tiff` world files.** `runner.WORLD_FILE_EXTENSIONS[".tiff"]` lists `tfw`, `tiffw` and `wld`, as
     GDAL reads them.
   - **`.aux` in the guard and the docs.** The guard test builds a real HFA `.aux` with
     `rasterio.Env(USE_RRD="YES")` and `build_overviews`, in both the `<stem>.aux` and `<name>.aux` forms,
     and asserts that GDAL lists it. `project-file.md` says that GDAL reads a real `.aux` (overviews), and
     drops "not produced".
3. **Weak tests (fourth review).**
   - `_drop_trash_in` is tested through its two call sites: one test through `sweep()`, one through
     `remove_stale()` with a store that has no lock.
   - The mask test waits through `drain_deletions` instead of polling for 10 s.
   - The subprocess lock test's `readline()` has a timeout, so a broken holder fails the test instead of
     hanging it.

The review accepted: companion types also admitted as input types (the driver pin is the real closure);
the Linux `flock` branch as written; companion discovery at about 9 ms per tile.

## Part B decisions (the architect, 2026-12-02)

A2 is committed as `d7fdab9`. Today's client was written for one project per process. These decisions
settle where that assumption breaks. They are binding for Part B.

1. **One owner for the close request.**
   - Today `Backend._notification` shuts the backend down on `NOTIFICATION_WM_CLOSE_REQUEST`, and so does
     `main.gd`. With the prompt, a Cancel would leave a dead backend.
   - From now on, `main.gd` alone handles the close request, with `get_tree().auto_accept_quit = false`. It
     prompts when dirty. Only a confirmed close calls `Backend.shutdown()` and then `get_tree().quit()`.
   - `Backend` no longer reacts to the close request. As a safety net, its `_exit_tree` still shuts a running
     backend down; autoloads leave the tree only at quit.
   - Test: Cancel on a close request keeps `Backend` READY and the window open.
2. **A scene reload switches the project. It does not restart the app.** The reloaded `main.gd` must not:
   - call `Backend.start()` again when the backend is already started (make the call idempotent, or guard
     it);
   - re-apply `--project`. The command-line project is consumed once per process, and the flag lives in an
     autoload;
   - set up `--capture` again (see 3).

   It bootstraps from the backend's current project, through `project.get`, as `_bootstrap_session` does.
3. **The capture driver survives a reload.** It is added under the tree root, not under `main`, and finds
   the new main scene again after each switch. The project round-trip scenario depends on this.
4. **The order of a switch:**
   1. the unsaved-changes prompt;
   2. the backend call: `project.new`, `project.open`, or `project.new` and then the run import for Open COYPU
      run…;
   3. on success: `Session` replaces `project_info` and `project_state`, clears its per-project caches,
      stores the open warnings, and emits `project_changed`;
   4. the reload.

   On failure there is no reload, and the error sentence appears in the status bar.
   - **The one exception:** Open COYPU run… whose import fails after `project.new` succeeded. The backend
     now holds the new, empty project, so the client reloads to mirror it and then shows the error. Nothing
     unsaved is lost, because the prompt came first.
   - **While a switch is in flight,** the File commands and the prompt are disabled, so a double Ctrl+O
     cannot start two switches.
5. **The "Opening <name>…" modal** covers the `project.open` call, which is the slow part because it re-reads
   the sources. It closes before the reload. The open warnings are kept in `Session`, set after the caches
   are cleared, so they survive the reload. The reloaded shell shows them once in the status bar and in
   the Data sources popover.
6. **Recent files** live in `UserSettings` (`user://settings.cfg`), in their own section. They are absolute
   OS paths. They are never written to a committed file. Tests use test-only settings paths, as
   `test_user_settings.gd` does, and never the real file.
7. **Shortcuts and tooltips.**
   - Each tooltip names its shortcut, for example "Save (Ctrl+S)".
   - The shortcuts do not fire while a text field has focus or a modal dialog is open.
   - They follow the ribbon's existing pattern.
8. **Save on a clean project** still saves. The user may want to rewrite the file. Save on a never-saved
   project opens Save As. A cancelled Save As cancels the whole action, including a pending New, Open or
   close.
9. **Messages.** Backend refusals are already plain sentences without working paths (A2). The client shows
   them as they are and adds no paths of its own, except the recent-file sentence "<path> no longer exists",
   which names the user's own path.

## Review decisions (Part B, 2026-12-02)

The review passed the round trip: the before and after shots are identical, nothing loses data, and
performance is unchanged (an A/B against HEAD gave a visible p50 of 0.51 ms against 0.54 ms). The worker's
deviations are accepted:
- the unlisted `backend.gd`, `project.godot`, icon and `test_ui_preset.gd` edits, and `ribbon.gd`, which the
  report did not declare;
- `Session.fetch_runs()` after every bootstrap;
- the track-mesh cache clears;
- an empty alignment list counting as built;
- `round_trip.reopen_before`;
- `UserSettings.shared_memory()`;
- Recent on open and save only.

`str_to_var` in `_load_recent` is accepted: only a quoted string reaches it, it prints nothing, and it
cannot build an object. These must be fixed:

1. **The ribbon at 1280 px (high).** The File group widened the Engineering ribbon from 840 to 1389 px, so at
   1280 px wide Settings… is off the screen.
   - **The Engineering File group labels** become "New", "Open…", "Save", "Save As…", "Open run…" and
     "Recent". "New" has no ellipsis, because no dialog follows it. "Recent" drops its glyph, which made
     the line 1 px taller and moved the whole shell.
   - **The full names stay in the tooltips:** "Open a COYPU run…" and the rest.
   - **1280 × 720 is the supported minimum.** `main.gd` sets `get_window().min_size` to it.
   - **A unit test** asserts that the Engineering ribbon's `get_combined_minimum_size().x`, with its margins,
     fits in 1280 px, and so does the Sandbox pill. If the labels alone do not fit, the Engineering File
     group becomes icon-only, as in Sandbox.
   - **The group id** becomes `&"file"`, and the node `FileGroup`, so that T-143 can add a real Project
     group.
2. **The "Opening <name>…" modal (high).**
   - **Position.** It is centred in the app window, as every other dialog is. `parent.position`, the window's
     position on the screen, is not added, because the modal is an embedded window.
   - **Legibility.** It gets the dialogs' themed panel, for example an `AcceptDialog` with its button hidden
     or a themed `PanelContainer`. Its text must reach a contrast of at least 4.5:1.
   - **Capture.** The round-trip scenario adds a shot of it.
3. **Timeouts and the save's feedback.**
   - `project.new`, `project.save` and `project.open` wait as long as an open does (`OPEN_TIMEOUT_SEC`).
     These requests are barriers, and can queue behind an import of up to 600 s.
   - While a save runs, the status bar reads "Saving <name>…".
   - **`E_TIMEOUT`, `E_BUSY` and `E_DISCONNECTED`** show as plain sentences, not method names or counts:
     - "The backend did not answer in time."
     - "The backend is busy with other work; try again when it finishes."
     - "The backend is not connected."
   - **After any failed `project.new`, `project.open` or `project.save`,** the client re-reads `project.get`.
     If the backend's `project_id` differs from the client's, the client reloads to mirror it. That covers a
     late `project.new`.
   - **A failed Save, Open or Open run** also shows its whole sentence in a small message dialog, because the
     status line cuts long sentences.
4. **Closing while busy.**
   - **During a New, Open or Open run,** a close request quits without a further prompt. The prompt was
     already answered, and an open changes nothing until it replaces the project.
   - **During a save,** the close waits for the save. The status bar reads "Closing when the save finishes".
     A successful save then quits. A failed one keeps the window open and shows the failure.
5. **No work for the new project in the old scene.** On the switch path, `Session` updates its mirror and
   clears its caches without emitting:
   - `project_changed`;
   - `alignments_changed`;
   - `runs_changed`;
   - `data_sources_changed`.

   Only `project_state_changed` fires before the reload, for the title. Open COYPU run does not call
   `set_import_coypu_result`. The reloaded scene's bootstrap (`project.get`, `fetch_runs`) fills the mirror
   and emits the signals. A test asserts that none of those signals fires between the backend's answer and
   the reload.
6. **Dead guards.** `main.gd`'s `is_queued_for_deletion()` checks become `is_inside_tree()`. After
   `reload_current_scene()`, the old scene is out of the tree at once but is not queued for deletion.
7. **A backend restart.**
   - **The trigger:** READY arrives, `project.get` answers `E_NO_PROJECT`, and `Session` still holds a
     project.
   - **The client:**
     - resets `Session` to no project;
     - reloads;
     - shows "The backend restarted, so the project was closed. Changes since the last save are lost."
       When the project was clean, it shows "The backend restarted, so the project was closed." instead.
   - **Reopening the saved file automatically** is F61 (roadmap).
8. **Start-up warnings.** An open from `--project` shows the warnings sentence too. The sentence counts
   correctly: "Opened with 1 warning — see Data sources" and "Opened with 2 warnings — …".
9. **Tests that can fail.** Each of these removals must fail at least one test:
   - the `_begin()` busy gate;
   - the consume-once in `take_startup_project`. Seed `_startup_project` first, because the test command
     line has no `--project`;
   - the LineEdit and TextEdit focus gate;
   - the track-mesh clears;
   - the window title;
   - `_add_project_warnings()`;
   - `_show_notices_of_the_switch()`;
   - `_remember` after a save;
   - the key dispatch in `_unhandled_key_input`;
   - the busy disabling of the File group;
   - `confirm_close`.

   **Add:**
   - **`confirm_close` cases:** clean, discard, cancel, a failed save, a successful save, busy in a save, and
     busy in an open. Give `main.gd` a quit seam, so a test asserts that Cancel neither shuts the backend
     down nor quits.
   - **`Backend._exit_tree`:** a second instance in READY, freed, emits DISCONNECTED.
   - **`_pick`** with `use_native_dialog = false`, through `file_selected` and `canceled`.
   - **Recent:** a backslash path and a damaged `[recent]` section.
   - **Text:** the project-warnings popover, the "Opened with" sentence, and the status bar's project field
     with its tooltip.
   - **In-flight commands:** strengthen `test_a_command_in_flight_drops_the_next_one`. Assert one prompt and
     no backend call for the dropped command.

   The worker reruns the list above as mutations and reports each failing test.
10. **Small items.**
    - **The Recent shot.** The capture opens the Recent menu one frame after the preset change, so the menu
      sits under its button.
    - **The capture's temporary folder.** The driver removes `user://capture_round_trip` when it finishes.
    - **Recent names.** When two Recent entries share a file name, each shows its parent folder in
      parentheses.
    - **Where the file dialogs start.** Save As starts in the project's folder when there is one. Open starts
      in the folder of the top Recent entry. Otherwise both start in the user's Documents folder.
    - **`client/assets/icons/LICENSE`** lists the six `file_*` icons.
    - **`client/README.md`** documents `round_trip`, `recent_menu` and `unsaved_changes`.

Accepted as they are: `Origin` keeps the previous base point until a project has one, because no position is
shown before that; Open COYPU run… and Recent have no shortcut. Follow-ups in the roadmap:
- **F60:** `source.list`'s `available` is not read by the client, and the project warnings stay after a
  re-import repairs a source. This goes to T-156.
- **F61:** after a backend restart, reopen the saved file automatically.

## Re-review decisions (Part B, 2026-12-02)

The re-review confirmed decisions 1–10 and all eleven mutations. The run measured 584/584, and the visible
p50 was 0.54 ms against a hidden 0.49 ms. These remain:

1. **The Opening modal can be dismissed.** Escape or its ✕ hides the modal while the open runs. The File
   group stays disabled, and an Import started then lands in the newly opened project.
   - **Fix:** `borderless = true` and `dialog_close_on_escape = false`.
   - **Test:** a close request and `ui_cancel` leave the modal visible.
2. **The failure dialog does not wrap.** A long sentence made it 2855 px wide, with OK off the screen.
   - **Fix:** `dialog_autowrap = true`, set at construction, and `popup_centered(Vector2i(560, 0))`.
   - **Test:** a 400-character sentence fits inside a 1280 px window.
3. **The exit warning** ("2 resources still in use") comes from
   `test_the_opening_modal_is_gone_before_the_reload`. Its reload lambda captures `files`, which makes a
   reference cycle.
   - **Fix:** capture a `WeakRef`.
   - **The run must print** no orphaned lambdas, no leaked instances and no resource warning.
4. **The Engineering File group gets its labels back.**
   - **The icon-only fallback is withdrawn.** The Engineering preset is the labelled one, and Save should not
     be found only through a tooltip.
   - **The File labels** are "New", "Open…", "Save", "Save As…", "Open run…" and "Recent".
   - **Two other Engineering labels shorten,** and their tooltips keep the full names:
     - "Import terrain or imagery…" becomes "Import…";
     - "Export corridor envelope…" becomes "Export envelope…".
   - **`docked_icon_only`** goes, unless something else uses it.
   - **The fit test still holds:** the Engineering ribbon fits in 1280 px with at least 24 px to spare.
5. **The minimum window size** becomes 1280 × 680. On a 1366 × 768 laptop the client area is about 697 px
   high with the taskbar.
   - **A capture at 1280 × 680** shows the shell is still usable: nothing overlaps, and the bottom dock and
     the status bar are visible.
6. **Tests that still survive a removal.**
   - **The dialog's start folder:** `_pick` sets `current_dir` from `start_folder(kind)`. Test it through
     the signals.
   - **The modal's position:** host the shell in a `Window` placed at (300, 200), and assert that the modal
     is centred in it. This is the first review's exact regression.
   - **Decision 8:** `ProjectFiles.open_at_startup` shows the start-up notices itself, so `main.gd` needs no
     separate call and a unit test covers it.
   - **Decision 7:** the trigger moves into a static, `ProjectFiles.restart_detected(got: IpcEnvelope,
     project_id: String) -> bool`, which `main.gd` calls and a unit test covers.
   - **Not tested, accepted:** `min_size` and `main.gd`'s `is_inside_tree()` guards. The re-review checked
     both with probes.
7. **The capture's exact match.** The driver clears the status message after its round-trip save, so the
   before and after profile shots match exactly again.
8. **Small items.**
   - **"Saved <name>"** is cleared when the project turns dirty.
   - **`stage_project_switch({})`** on the restart path also resets `project_state()`'s `project_id` to "".

## Invariants

- `domain/` stays pure. The codec and the schema live in `io/project`, and only `server/` knows the wire.
- **Stations stay absolute metres** and float64. A saved and reopened alignment gives `frames()`
  bit-identical to the original at every golden station.
- **GUIDs never change on save or open:** project, alignments, runs, trainsets, sources and objects.
- **Settings are stored exactly as confirmed**, including a nodata recorded as cast (F51), `surface_model`,
  attribution and licence.
- **No local absolute path in a committed file.** Tests write project files under `tmp_path` or `user://`.

## Acceptance criteria

### Part A (backend)

1. **Codec.**
   - `test_codec_round_trips_every_project_type`: `decode(encode(x)) == x` for the Kralupy alignment, a
     clothoid-bearing synthetic alignment, the tram fixture, a `KinematicsRun`, a `Trainset` and the
     stops, with numpy arrays compared bit for bit.
   - `test_registry_covers_the_project_model`: the type-walk check described above.
   - `test_unknown_type_tag_is_refused`.
2. **Alignment fidelity.** `test_saved_alignment_frames_are_bit_identical`: save and open, then
   `frames()` at the golden stations of `shared/golden` equals the original exactly.
3. **Round trip over the wire.** `test_project_round_trip_over_the_wire`:
   - Build a project: import the Kralupy `.coypu` with `profile_idealised`, a synthetic LAS terrain with
     attribution and licence, a synthetic GeoTIFF with a nodata recorded as cast, a file marked
     `surface_model: true`, and one trainset.
   - Save, `project.new`, open.
   - Then these must be equal: `project.get` (apart from `dirty`, `path` and `name`); `source.list` and
     `source.get` for every source (settings, attribution, licence, `surface_model`, objects and GUIDs);
     the alignment and run tables; a `terrain.tile` at levels 0 and 2 (heights and source map); and
     `alignment.ground_profile` at 10 m.
4. **Provider sources.** Use the existing local provider test server.
   - `test_provider_source_reopens_from_its_cache`.
   - `test_provider_source_reopens_by_downloading_when_the_cache_is_gone`.
   - `test_unreachable_provider_source_opens_unavailable_and_is_kept`. It opens with a warning and
     `available: false`, and is left out of the stack. The next save keeps the record, and a later open
     with the provider reachable restores it.
5. **Atomic save.** `test_a_failed_save_leaves_the_old_file_intact`: an injected failure after half the
   rows leaves the previous file byte-identical, and leaves no temporary file.
6. **Refusals.** Tests for each refusal:
   - not SQLite;
   - `app` missing;
   - a newer `schema_version`;
   - a failing `quick_check`;
   - a `source_file` whose SHA-256 does not match;
   - a source with too many files;
   - a path not ending in `.coypub`;
   - a relative path;
   - a save with no path on a never-saved project.

   Each leaves the current project unchanged.
7. **Migrations.** `test_migration_chain_runs_in_order`: a test-registered step from version 1 to 2 is
   applied to an in-memory copy, and the file on disk is unchanged.
8. **Dirty state and the event.**
   - `test_dirty_follows_mutations`:
     - `project.new` is clean;
     - an import makes the project dirty;
     - a save makes it clean;
     - a read-only method does not change it.
   - `test_project_state_event_is_sent_on_change`: the event arrives after the response of the request that
     changed the state, and only then.
9. **Working store.**
   - `test_file_import_copies_into_the_store`: the store's file equals the input bytes, and deleting the
     user's original after the import does not affect the save.
   - `test_store_is_removed_when_the_project_is_replaced`.
10. **Size, reported only, not asserted on CI.** Report the Kralupy project's `.coypub` size and its save
    and open times, run locally with `COYPU_DATA`. The project holds the `.coypu`, the 15 DMR 5G sheets,
    GLO-30 and the WMTS orthophoto.
11. **No regressions.** Both suites green, goldens unchanged, `gen_protocol_docs.py --check` exits 0.

### Part B (client)

12. **Unit tests**, with a canned backend:
    - the File group exists in both presets, with its shortcuts and tooltips;
    - the prompt appears only when dirty, and each of its three buttons does what it says;
    - Save on a never-saved project goes through Save As;
    - Recent keeps 8, de-duplicates, and drops a missing file with its message;
    - the title follows `project_state`;
    - `Session` clears its per-project caches on `project_changed`;
    - `cli_args` accepts `.coypub`.
13. **Live**, in `test_project_roundtrip_live.gd`: open the Kralupy `.coypu` fixture and import
    `client/tests/fixtures/terrain/synthetic_tin.xml`. Save to a temporary path, create a new project,
    then open the saved file. These must be equal after the round trip:
    - the alignments, the runs and the data sources;
    - a terrain tile's heights;
    - the ground profile.
14. **Capture.** `project_roundtrip.json` uses the synthetic scenario's sources.
    - It saves, reopens and takes the synthetic scene's overview and profile shots. The shots before and
      after must match, and the reviewer compares them.
    - Add shots of the File group in both presets, the Recent menu, and the unsaved-changes dialog.
15. **No regressions.** gdUnit green with 0 orphans and the executed count equal to the declared count.
    Performance is unchanged.

## Out of scope

- **Undo and redo**, the `history` table, and the dedicated `alignment_geometry`, `run` and `layer`
  tables: Phase 2, except `layer`, which T-142 adds through a migration.
- **Autosave**, by the user's decision.
- **Saving client state:** the camera, the playback time and the selected bottom tab.
- **Inspector editing** of names and flags: T-143.
- **IFC export:** Phase 3.

## Verification

```bash
cd backend
uv run ruff check . ../tools && uv run ruff format --check . ../tools
uv run pytest -q
uv run python ../tools/gen_protocol_docs.py --check
```

```bash
tools\godot\Godot_v4.7.2-stable_win64_console.exe --headless --path client --editor --quit
tools\godot\Godot_v4.7.2-stable_win64_console.exe --headless --path client -s addons/gdUnit4/bin/GdUnitCmdTool.gd -a tests --ignoreHeadlessMode
powershell -ExecutionPolicy Bypass -File tools\capture.ps1 -Scenario project_roundtrip
```

## Report back

- **Part A:**
  - the codec's registry;
  - the schema as built;
  - the Kralupy file's size and its save and open times;
  - every refusal message;
  - the methods you excluded from dirty marking, and why.
- **Part B:**
  - the shots described;
  - the before and after comparison of the round-trip shots;
  - the perf numbers.
