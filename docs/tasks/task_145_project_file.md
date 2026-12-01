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
| `source_file` | `source_id` TEXT, `ordinal` INTEGER, `name` TEXT, `sha256` TEXT, `size` INTEGER, `data` BLOB, PK (`source_id`, `ordinal`) | the bytes of each file a file source imported |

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
  `<root>/projects/<project_id>/files/`. Files there are named by their SHA-256 plus an extension from a
  fixed allow-list (`.las`, `.laz`, `.tif`, `.tiff`, `.xml`, `.zip`, `.wmts`, `.json`, `.png`, `.jpg`,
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
