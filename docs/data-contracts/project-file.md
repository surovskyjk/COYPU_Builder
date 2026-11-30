# The project file (`.coypub`)

Status: schema version 1, Part A1 of T-145 (the backend half of save and open). ADR 0005 defines the document
format and its 2026-11-27 addendum; this page is the contract the code follows. The sources' files and the
working store come in Part A2.

## Scope of Part A1

- **Stored:** the project row, alignments with their warnings and idealised flag, kinematics runs with their
  source and trainset, trainsets, the stops, and the `source_dataset` record of every source.
- **Not stored yet:** the files a source was imported from. A1 writes the `source_file` table with no rows.
  A source opened from such a file comes back **unavailable** (see "Sources in Part A1" below).
- **Not stored:** client state (camera, playback time, selected tab), undo history, autosave.

## Schema, version 1

One file is one SQLite database. Nothing else in it is read.

| Table | Columns | Holds |
|---|---|---|
| `project` | one row: `id` TEXT, `name` TEXT, `schema_version` INTEGER, `app` TEXT (`"coypu-builder"`), `tool_version` TEXT, `crs` TEXT NULL, `base_point` TEXT NULL (JSON), `created_at` TEXT, `saved_at` TEXT | the project |
| `entity` | `id` TEXT PK, `kind` TEXT, `parent` TEXT NULL, `data` TEXT (JSON) | `alignment`, `run`, `trainset`, `stops` |
| `blob` | `id` TEXT PK, `dtype` TEXT, `shape` TEXT (JSON), `data` BLOB | arrays referenced from `entity.data` and `source_dataset.data` |
| `source_dataset` | `id` TEXT PK, `data` TEXT (JSON) | a source's record |
| `source_file` | `source_id` TEXT, `ordinal` INTEGER, `name` TEXT, `sha256` TEXT, `size` INTEGER, `data` BLOB, PK (`source_id`, `ordinal`) | the bytes of each file a file source imported (empty in A1) |

Rows of each kind in `entity`:

- **`alignment`:** `id` is the alignment id. `data` is `{"alignment": <Alignment>, "warnings": [...],
  "profile_idealised": bool}`.
- **`run`:** `id` is the run id, `parent` its alignment id or NULL. `data` is `{"run": <KinematicsRun>,
  "source": "coypu" | "csv", "trainset_id": id | null}`.
- **`trainset`:** `id` is the trainset id. `data` is the encoded `Trainset`.
- **`stops`:** one row with `id` `"stops"`. `data` is the list of `Stop`.

`source_dataset` rows: `data` is `{"dataset": <SourceDataset>, "warnings": [...], "resolution_m": number |
null, "clip": <ClipRegion> | null}`. The clip is the one the import used, which is also `dataset.settings.clip`.
A reader refuses the row if the two differ, and refuses a `ProviderOrigin` whose provider id is not usable as a
cache folder name.

Unknown tables and columns are ignored on read, so later schemas can add them. The file is written in
rollback-journal mode (`journal_mode=DELETE`). WAL is for Phase 2's incremental saves.

## Codec (`io/project/codec.py`)

- `encode(value, *, prefix) -> (json_obj, blobs)` and `decode(cls, json_obj, blobs) -> value`.
- **Fields.** Every `init` field of a registered dataclass is stored. Construction goes through the
  constructor, so `__post_init__` checks run on read too.
- **Scalars.** `float`, `int`, `str`, `bool` and `None` are JSON values. A float round-trips exactly.
- **Enumerations** are stored by value. Their class comes from the field's hint.
- **Tuples** are lists. A `dict[str, …]` is an object.
- **Numpy arrays** become `{"$blob": id}`. The blob row holds the dtype and shape. Stored arrays are
  little-endian and C-order. The dtypes the file may hold are `<f8`, `<f4`, `<i8`, `<i4`, `|u1` and `|b1`.
- **Objects** carry a tag: `{"$type": "<name>", …}`. The name is looked up in the closed `REGISTRY`.
- **Closed registry.** `REGISTRY` lists the classes a file may hold: `Alignment`, `HorizontalAlignment`,
  `Line`, `CircularArc`, `Clothoid`, `VerticalAlignment`, `VerticalCurve`, `CantProfile`, `KinematicsRun`,
  `Stop`, `Trainset`, `CarSpec`, `SourceDataset`, `ImportSettings`, `CorridorClip`, `BBoxClip`,
  `FileOrigin`, `ProviderOrigin`, `ObjectRecord`. No class or module name is ever read from a file and
  imported. The encoder refuses any other class, so a subclass of a registered class cannot be saved.
- **Protocol-typed fields.** `HorizontalAlignment.segments` is typed as the `HorizontalSegment` protocol. Its
  allowed members are `Line`, `CircularArc` and `Clothoid`. Tests check that every dataclass in
  `domain/geometry/` that implements the protocol is one of these.
- **Coverage.** A test walks the type hints of `Alignment`, `KinematicsRun`, `Trainset`, `Stop` and
  `SourceDataset` and fails on any type that is not a scalar, a container, an enumeration, a numpy array, a
  protocol with registered members, or a registered dataclass.

## Non-finite values

- **NaN is refused wherever it is stored:** in a JSON row, in the base point, and in a float array.
- **±Infinity is refused in the project row** (the base point). Elsewhere it is a domain value, the encoder
  writes it, and the reader accepts it.

## Writing (save)

- **Target.** `project.save` takes an absolute path that ends in `.coypub` (any case). Its folder must exist,
  and the path must not be a folder or lie inside the repository. A save with no path goes to the project's
  own file, and gets the same folder, file and repository checks on that stored path, apart from the suffix
  rule. A folder that has since vanished is "no such folder", not an internal error.
- **Snapshot.** The state is copied on the event loop, then written off the loop.
- **Write.** A temporary file `<name>.coypub.tmp-<random>` in the same folder is written, flushed, fsynced and
  renamed over the target with `os.replace`. A failure removes the temporary file and its `-journal`, and the
  old target is untouched.
- **A locked target.** If another program holds the target, the replace is retried three times over about a
  second. Then the save fails with `E_BAD_PARAMS`, "could not save '<name>': the file is in use by another
  program". The message names the target only, never the temporary file.
- **Temporary files of a killed process** (accepted): if the process is killed during a save, a
  `<name>.coypub.tmp-<random>` file and possibly its `-journal` can remain beside the target. The target itself
  is untouched. These files are git-ignored and may be deleted by hand.
- **Afterwards:** the project's path is the target, its name the file's stem, `dirty` is false and `saved_at`
  is recorded.
- **Size.** SQLite cannot hold a blob over 1 GB. Part A2 adds the check for embedded files.

## Reading (open)

- **Connections.** Every connection the reader uses is set to `trusted_schema=OFF`, and to SQLite's defensive
  mode where the interpreter offers it (Python 3.12 and later). The file is opened read-only (`mode=ro`), and no
  extension is loaded.
- **Checks, in order.** Before anything is decoded:
  1. the file must be SQLite;
  2. `PRAGMA quick_check` must return `ok`; a failure quotes only its first line;
  3. the file must have a `project` table, or it is "not a COYPU Builder project file";
  4. the tables `entity`, `blob`, `source_dataset` and `source_file` must exist too;
  5. `project` must hold one row whose `app` is `coypu-builder`;
  6. `schema_version` must be an integer of at least 1 and no newer than this version reads.
- **Migrations.** A file of the current schema is decoded from the file itself. Only a file that needs a
  migration (`version < CURRENT_SCHEMA_VERSION`) is copied into memory with the SQLite backup API, and the
  migration chain (`io/project/migrations.py`, `MIGRATIONS[v]` from version `v` to `v + 1`) runs on the copy.
  The file on disk changes only when the user saves.
- **Decode.** Every row is decoded and checked. A run's alignment and trainset must exist in the file. Any
  failure while decoding a row refuses the whole file: nothing is partly loaded. The reason is always a plain
  sentence, never the row's content. A type tag outside the registry is the one value quoted.
- **Shapes.** A blob's shape is a list of non-negative integers, never booleans. Its byte count is computed
  with Python integers before anything is reshaped, so a shape cannot overflow or wrap.
- **Replacement.** The new project is built completely and replaces the session's project only then. A refused
  file leaves the session as it was.
- **Ids.** Alignment, run, trainset and source ids are the recorded ones.

## Refusals

Every refusal is `E_BAD_PARAMS` with one of these messages, unless noted. `<name>` is the file's name.

| Case | Message |
|---|---|
| save: path not absolute | `path must be absolute, got '<path>'` |
| save: path inside the repository | `path must be outside the repository (<root>): '<path>'` |
| save: name does not end in `.coypub` | `the project file must end in .coypub, got '<name>'` |
| save: path is a folder | `'<path>' is a folder; give a file name` |
| save: folder missing (also for a plain save to the stored path) | `no such folder: <folder>` |
| save: no path, never saved | `the project has not been saved yet; give a path` |
| save: target in use by another program | `could not save '<name>': the file is in use by another program` |
| save: other write failure | `E_INTERNAL`, `could not save '<name>': <reason>` |
| open: path not absolute | `path must be absolute, got '<path>'` |
| open: no such file | `E_NOT_FOUND`, `no such file: <path>` |
| open: not SQLite | `'<name>' is not a COYPU Builder project file (it is not an SQLite database)` |
| open: no project table | `'<name>' is not a COYPU Builder project file (it has no project table)` |
| open: `app` missing | `'<name>' is not a COYPU Builder project file (no app is recorded)` |
| open: `app` another value | `'<name>' is not a COYPU Builder project file (another application wrote it)` |
| open: a table missing | `'<name>' is damaged: table '<table>' is missing` |
| open: `quick_check` fails | `'<name>' is damaged: SQLite reports '<first line>'` |
| open: schema newer than this version | `'<name>' was made by a newer COYPU Builder (schema <n>, this version reads up to 1)` |
| open: schema not an integer or below 1 | `'<name>' is damaged: its schema version is not valid` |
| open: a row fails to decode | `'<name>' is damaged in table '<table>': <plain reason>` |
| open: a type tag outside the registry | `'<name>' is damaged in table 'entity': unknown object type '<tag>' in the project file` |
| open: a provider id that is not usable | `'<name>' is damaged in table 'source_dataset': a provider id is not usable` |
| open: a coordinate system that is not valid | `'<name>' is damaged in table 'project': the coordinate system is not valid` |
| open: a blob shape that does not match its bytes | `'<name>' is damaged in table 'blob': an array's bytes do not match its shape` |
| open: a blob holding NaN | `'<name>' is damaged in table 'blob': an array holds NaN` |
| open: NaN in a row or the base point | `'<name>' is damaged in table '<table>': a number is not finite` |
| open: a base point that is ±Infinity | `'<name>' is damaged in table 'project': the base point is not finite` |
| open: data nested too deeply | `'<name>' is damaged in table '<table>': the data nests too deeply` |
| open: a required field missing | `'<name>' is damaged in table '<table>': a required field is missing` |
| open: no migration step | `'<name>' cannot be upgraded: no migration from schema <n>` |

The plain reasons a row can give are: "a value has the wrong type", "a value is out of range" (a number too
large for the reader), "a value is not valid", "a required field is missing", "the data nests too deeply", and
"a number is not finite". Errors name the file and the table. They never name row contents.

## Dirty state and the `project.state` event

- `project.get`, `project.new`, `project.open` and every `ProjectInfoResult` carry `name`, `path` and `dirty`.
- **Dirty marking.** A successful mutating method marks the project dirty, except `session.hello`,
  `project.new`, `project.open` and `project.save`. The first changes only the session. The other three replace
  the project or save it. A read-only method never changes the flag.
- **A failed mutating method** marks the project dirty if its contents changed before it failed, so a partial
  change is never hidden. A failure that changed nothing leaves the flag as it was.
- **The event.** After the response to a mutating request, the server sends
  `{"type": "evt", "method": "project.state", "result": {project_id, name, path, dirty}}` if any of those four
  values changed. It is sent only after mutating requests, never after a read or a refused request. Its
  method name and payload are the `EVENTS` registry entry. `docs/protocol/ipc.md` documents it under "Events".

## Sources in Part A1

- A source is saved as its `source_dataset` row only.
- On open, every source comes back with `available: false`, its payloads empty, and the warning
  `'<name>': its files are not in this project file`. The warning is kept once however often the file is
  saved and opened.
- An unavailable source is left out of the terrain stack and the imagery stack, because it has no payloads. It
  is listed by `source.list` with `available: false`, and it is kept on the next save.
- Part A2 replaces this with the embedded files, re-reading and provider re-runs.

## Test seams

- `coypub._insert` is a test seam: the atomic-save test replaces it to fail part way through a write. It is not
  part of the contract.

## Security

- Nothing in a file is executed or imported. Type tags come from the closed registry, and no stored string is
  used as a path.
- Blobs are restricted to the closed dtype set, their shapes are checked in Python integers, and their byte
  counts must match.
- Opening a file never modifies it.
