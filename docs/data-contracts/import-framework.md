# Import framework

How every context source (terrain, imagery, buildings, vegetation, water, IFC models,
[point clouds](point-clouds.md) and [photogrammetric meshes](reality-meshes.md)) enters a project. The
decisions are in ADR 0009 (explicit settings, identity, provenance) and ADR 0010 decision 4 (plugins). The code
is `coypu_model/sources.py` (settings and records, pure), `coypu_io_gis/sources/registry.py` (readers, providers, plugins),
`coypu_io_gis/sources/runner.py` (CRS resolution, clipping, the import itself) and `config.py` (per-user configuration).
Format-specific readers are separate tasks; this framework only fixes the seams they plug into.

## The flow

1. **Inspect** (`import.inspect`). A reader reports what the source holds: format, declared CRS, extent,
   counts, a proposed `ImportSettings`, a licence hint and warnings. For files, the file-name hints of F53 add an
   `attribution_hint` (see "File attribution and licence hints" below). A source that declares no CRS is reported
   with `declared_crs: null` and a warning, whatever the reader says.
2. **Confirm.** The caller keeps or overrides the proposed settings.
3. **Import** (`import.run`) with exactly those settings. They are stored in the `SourceDataset` as confirmed, with
   one exception: a raster's confirmed `nodata` is recorded as cast to the raster's sample type (F51, ADR 0009).
   For file attribution and licence (F53), an empty string (or one of spaces only, which is stripped) means "not
   sent", not a value to record.

A source with no declared CRS and no `settings.horizontal_crs` is refused with `E_CRS_REQUIRED`; it is never
guessed. The project must also have a CRS (open it with one, or import an alignment first), otherwise
`import.run` also answers `E_CRS_REQUIRED`.

## `ImportSettings`

| Field | Meaning |
|---|---|
| `horizontal_crs` | EPSG code, WKT or PROJ string. `null` = the source's declared CRS. Must be a horizontal 2D CRS; a compound CRS contributes its horizontal part and a warning. |
| `vertical_crs` | e.g. `"EPSG:5705"`. Validated and recorded; heights are not transformed. When its height system is not the project's, or it is absent, a terrain and a model carry a warning (`import.heights_*`, T-309, `accuracy.md`). |
| `coordinate_order` | `auto`, `EN` or `NE`: which token holds the east-axis and which the north-axis value (`NE` = north first). `auto` means the reader's native order (below). Applied through `coypu_io_landxml/dialects.py: resolve_coordinates`, which also holds the Křovák sign rule. |
| `linear_unit_m` | Source unit in metres; scales all three columns. Must be finite and > 0. |
| `clip` | `CorridorClip` or `BBoxClip`, below. |
| `point_classes` | Point-cloud classification codes to keep; `null` = all. Used by point-cloud readers. |
| `display_resolution_m` | Target resolution of display tiles; recorded for T-132. |
| `nodata` | Value that marks a missing height. Must be finite: NaN and infinity cannot ride the JSON wire and a NaN would make the stored settings unequal to themselves, so a reader handles a NaN marker in a raster natively. |
| `insertion_point` | `null` by default, else the (E, N, H) in the source CRS where the origin of an IFC model without a map conversion goes (T-226). Each value must be finite and within 1e8 m (`import.insertion_point`). Other readers ignore it. |
| `insertion_rotation_deg` | `0.0` by default: the model's turn about the vertical axis through its origin, counter-clockwise from east, in degrees within ±360 (`import.insertion_rotation`). Used with `insertion_point`. |
| `surface_model` | `false` by default. `true` says the source is a surface model (it includes vegetation and buildings), not bare ground. It is recorded with the dataset and round-trips like the other settings. Earthworks sample bare ground only, so a surface model is display terrain (F57). A provider declares its data as a surface model (its class attribute `surface_model`), and the import records `true` whatever the request sent; for example Copernicus GLO-30 is always one, and `inspect` suggests it. |

Invalid values (an unknown `coordinate_order`, a non-positive or non-finite unit, resolution, `nodata`, buffer
or box bound, an empty box) raise `ValueError` when the settings are constructed, which the handlers map to
`E_BAD_PARAMS`.

### Token order and the Křovák sign

Order and sign are independent. The order says which token is the east-axis value and which the north-axis
value: `NE` = `(north-axis, east-axis)`, `EN` = `(east-axis, north-axis)`. `auto` is the reader's **native
order**: a reader declares it with a `native_order` attribute (`"NE"` when absent, as for LandXML; point-cloud
and raster readers declare `"EN"`). For a Křovák CRS the east-axis value is Y (westing, positive) or E
(negative) and the north-axis value is X (southing, positive) or N (negative). The sign rule then applies to
the values: when every value is positive they are negated into `(E, N)`, otherwise they already are East-North.
So `coordinate_order="EN"` with EPSG:5514 `(E, N)` tokens is read as written, and a wrong order swaps the axes
visibly (about 280 km at Kralupy) instead of passing silently. See also `landxml-dialects.md`.

### Clip regions

Both are resolved to a shapely polygon in the project CRS, which readers receive as `clip_polygon`:

- `CorridorClip(buffer_m, alignment_ids=(), station_from=None, station_to=None)` goes through T-138's
  `corridor_envelope`, so the polygon is the one the portal export shows (`docs/data-contracts/corridor-envelope.md`).
  Empty `alignment_ids` means every alignment in the project; a station range needs exactly one alignment.
  An unknown id is `E_NOT_FOUND`; a project without alignments is `E_EMPTY`.
- `BBoxClip(min_e, min_n, max_e, max_n)` is a box in the project CRS.

Needs the backend's `gis` extra (shapely); without it the call fails with an error naming `uv sync --extra gis`.

## Coordinate transform

`resolve_transform(settings, declared_crs, project_crs, probe=None) -> CrsTransform`:

- the source CRS is `settings.horizontal_crs`, else `declared_crs`, else `CrsRequired`;
- a reader calls the transform with `(n, 2)` or `(n, 3)` raw tokens in file order; it scales them by
  `linear_unit_m`, reads them as (E, N) through `resolve_coordinates` (the order rule above, with the reader's
  `native_order`), then reprojects to the project CRS through `coypu_kernel/crs.py`. Heights are scaled only;
- for the Křovák families whose axes are south/west positive (EPSG:5513, 2065, 8352) the sign rule yields
  East-North values, so they are reprojected from the East-North twin (5514, 5221, 8353). This changes
  axis signs only, never the datum, so declaring EPSG:5513 and EPSG:5514 land on the same points;
- an identical source and project CRS is `transformation: "none"`, accuracy 0.0 m;
- otherwise the record holds pyproj's description and stated accuracy of the operation applied at the
  project's location (the clip's centroid, else the start of the first alignment, else the centre of the
  project CRS's area of use). pyproj's own `Transformer.description` is "unavailable until proj_trans is called"
  when several operations compete, so the applied one is identified from `TransformerGroup`;
- overriding a declared CRS with a different one adds a warning to the import result and the record;
- `import.inspect` always adds the "declares no coordinate reference system" warning when `declared_crs` is
  null, in addition to whatever the reader reported. The warning starts with the prefix "the source declares no
  coordinate reference system" (`NO_CRS_WARNING_PREFIX` in `coypu_io_gis/sources/runner.py`). That prefix is stable for
  clients, which match it rather than the whole sentence; the wording after it may change.

## Records and identity

`SourceDataset` (`coypu_model/sources.py`) holds: `id`, `kind`, `name`, `format_id`, `origin` (`FileOrigin` with the
absolute paths and SHA-256 of every input file, or `ProviderOrigin` with provider id and canonical query JSON),
`settings` as confirmed, `declared_crs`, `effective_crs`, `transformation`, `transformation_accuracy_m`,
`licence`, `attribution`, `imported_at` (ISO 8601 UTC, whole seconds), `tool_version`
(`coypu-builder <version>`) and `objects`. The server also keeps the import's `warnings` with the source, and
`source.get` returns them.

For a file, `licence` and `attribution` are the `licence` and `attribution` that `import.run` was sent when they
are non-empty (F53). Otherwise `licence` is the reader's `licence_hint` (or `"unknown"`) and `attribution` is
empty, and a re-import (`reimport_of`) that sends neither keeps the previous dataset's values. A provider
supplies both and refuses these two fields with `E_BAD_PARAMS`.

A confirmed `nodata` of a floating-point raster is recorded as cast to the raster's sample type (F51, ADR 0009).

### File attribution and licence hints (F53)

`import.inspect` on files (`path` / `paths`) returns `attribution_hint`, and fills `licence_hint` only where the
reader gave none. `coypu_io_gis/sources/hints.py: product_hints(paths, kind)` recognises a ČÚZK SM5 map sheet: every file name
starts with four upper-case ASCII letters and two digits, followed by `.`, `_` or the end of the name
(`SM5_SHEET_CODE`; `krav82.tif`, `KRAV82-x.laz`, `data01.tif` and `site02.laz` are not codes), and
the kind is `terrain` or `imagery`. Then the hint is `licence` `"CC BY 4.0"` and `attribution` `"© ČÚZK"`. Otherwise
both are absent. The hint is a guess: the client shows it prefilled and editable, and the backend records nothing
from it unless `import.run` sends the values back in `attribution` and `licence`. Providers never get a hint.

Each `ObjectRecord` is `(key, id, content_hash)`:

- `key` is the object's own source key (a file plus sheet or feature index, a tile id, an OSM element id);
- `id` is a uuid4 hex `EntityId` minted at first import. **GUIDs are never derived from keys**, so two projects
  importing the same object do not collide when federated as IFC;
- `content_hash` is the reader's hash of the imported object, so a change shows up as `changed`.

The products of an IFC model (`models`) are the one exception to the rule above, because their source already
gives each object a global identity. A product's id is `entity_id_of(GlobalId)`, the UUID its GlobalId expands to
(T-222), when the project uses no such id yet. Otherwise, for example on a second, separate import of the same
file, it is `uuid5(source id, GlobalId)`. Its key is the GlobalId. See "IFC models" below.

`reconcile(previous, current, make_id)` matches a re-import on keys: a matched key keeps its GUID whether or not
its hash changed; a new key gets a fresh GUID; a key missing from the new import is `removed`. Only
`reimport_of` reconciles. Two separate imports of one file are two sources with disjoint GUIDs. A re-import
keeps the source's id, replaces its record and payloads, and leaves the old state untouched if it fails.
`reimport_of` must name a source of the same kind and format, and it keeps its origin: a provider source re-imports
only from its own provider, and a file source only from files. Any other combination is refused before anything is
read or fetched, with `E_BAD_PARAMS` naming both kinds, and the project is unchanged.

## Editing a source

T-157 lets the user edit an imported source without re-importing it. `source.update` changes the name; a file
source's attribution, licence and surface-model flag; and the `shown` flag. `source.remove` removes a source.
`alignment.update` changes an alignment's name and its idealised flag. Nothing geometric is editable: not the
settings an import used (other than `surface_model`), not the CRS, the clip or a station.

- A provider source's attribution, licence and surface-model flag come from the provider, and `source.list`
  names them in `read_only`. Each refused field is `E_BAD_PARAMS`, and the call changes nothing.
- A name, attribution or licence gives no new terrain or imagery revision. The surface-model flag, and the
  shown flag of a terrain source, give a new terrain revision; the shown flag of an imagery source gives a
  new imagery revision. A hidden source is left out of the display tiles, the source map, the seam warnings,
  every ground query, the imagery layers, and the attributions and notices of `imagery.tiles` (review 3).
- A terrain warning names its sources by their current names: the build keeps each source's name when it
  was made, and the answer renders the text with the names the project holds now.
- Every edit marks the project unsaved. The project file on disk changes only at the next save.

## Readers and providers

A `SourceReader` has `format_id`, `kinds`, `suffixes`, `sniff(path)`, `inspect(path)` and
`read(path, settings, transform, clip_polygon)`, which yields `ImportedObject(key, content_hash, payload)`.
`reader_for(path, format_id=None)` picks the named reader, else the first registered whose `sniff` accepts the
file (suffix matches first), else raises `ValueError`. Built-in readers register directly with
`register_reader`; the three terrain readers (`las`, `geotiff`, `landxml-surface`) are described in
`terrain-payloads.md`. A `SourceProvider` (`provider_id`, `kinds`, `licence`, `attribution`,
`inspect`, `fetch`) sits behind the same seam; its files go through the readers (ADR 0009 decision 7). The
built-in providers (ČÚZK DMR 5G and DMR 4G, Copernicus GLO-30), the `provider` / `query` form of `import.inspect`
and `import.run`, and the provider cache are in `terrain-providers.md`.

A reader's `ValueError` and `OSError` become `E_BAD_PARAMS`. Everything else is a reader bug and becomes
`E_INTERNAL`, never a dropped connection: any other exception from `sniff`, `inspect` or `read`, a malformed
inspect report, and an object that is not an `ImportedObject` with string `key` and `content_hash`. A raising
`sniff` is skipped in favour of another reader that matches; it is only reported when nothing else does.

## IFC models

T-226. The built-in reader `ifc` (`coypu_io_gis/models/ifc_reader.py`, kind `models`, suffix `.ifc`) imports another
party's IFC 4, IFC 4.3 or IFC 2X3 model as context: one object per element product, keyed by its GlobalId. It needs
the backend's `ifc` extra. Without it `import.formats` lists the reader with `available: false`, and `import.inspect`
and `import.run` answer `E_BAD_PARAMS` with the key `ifc.unavailable`.

- **Inspect** reports the schema (`schema`, for example `IFC4X3_ADD2`), the counts `{products, <class>: n}` for the
  ten largest classes, the CRS of the map conversion's `IfcProjectedCRS` when its name is an EPSG code, and the
  extent of the product placements, placed as `read` places them. A file without a map conversion is reported
  with `declared_crs: null` and the warning `ifc.no_map_conversion`; an IFC 2X3 file adds `ifc.ifc2x3_best_effort`.
- **Products** are the `IfcElement`s minus the `IfcFeatureElement`s (openings and other features). An opening is
  never an object: it is cut from its element's body. Each product carries its class, name and containers (the
  names of its spatial structure, outermost first). The payload is `ContextProduct` (`coypu_model/context_models.py`):
  its world triangles, E, N, H in the project CRS, and its anchor, the centre of its bounding box.
- **Placement.** With a map conversion, a model point (x, y, z) in metres goes to
  `E = E0 + a·sx·x − b·sy·y`, `N = N0 + b·sx·x + a·sy·y`, `H = H0 + sz·z`. (a, b) is the unit x axis
  (`XAxisAbscissa`, `XAxisOrdinate`). The scales are the map conversion's `Scale`, and IFC 4.3's `ScaleY` and
  `ScaleZ` when given, with the map unit's ratio to the metre. Without one, the model is turned by
  `insertion_rotation_deg` about its vertical axis and moved to `insertion_point`. A file with neither is refused
  with `ifc.insertion_required` before any geometry is read; it is never placed at the origin. Then the source CRS
  goes through the framework's `CrsTransform`, as for every source; heights are not transformed. The coordinate
  order of an IFC model is `EN`.
- **Caps.** A file over 512 MiB is refused with `ifc.file_too_large`. A product over 2 M triangles is skipped and
  counted in the warning `ifc.product_too_large`, and a source over 20 M triangles stops with
  `ifc.source_too_large`. A product over 180 000 triangles (`MAX_DRAWN_TRIANGLES`) is imported but never drawn: its
  mesh would not fit one frame of `context.mesh`. The import counts such products in the warning
  `context.product_frame_too_large`, and each tile leaves them out and counts them in `skipped` (T-246).
- **Work.** A file over 1 MiB is opened and meshed in a child process (`jobs.run_job`), so a cancel ends it within the
  job poll and the server keeps answering. The child's reply is a checked frame (`ifc.child_reply` when it is
  malformed). `import.run` reuses the inspection of the request's parse scope.
- **Re-import** reconciles on GlobalIds, and the change report compares `product_hash`: the class, the name and the
  vertices rounded to 1 mm. A product whose GlobalId stays keeps its id, whatever its name.
- **Display.** `context.tiles` and `context.mesh` serve the kind `models`: a tile holds the products whose anchor
  falls in it, baked flat-shaded on one surface per class family (`coypu_io_mesh/models.py`: walls, slabs and
  roofs, columns and beams, railings and members, geographic elements, others; materials `ifc_wall` to
  `ifc_other`). The object summary gives `global_id`, `ifc_class`, `name` and `container`. `context.tile`, the
  draped outlines, refuses the kind with `context.models_not_draped`.
- **Dense tiles** (T-246). A models tile whose mesh would pass 15 MiB, the frame limit, is answered in parts
  (`coypu_server/context.py`, `mesh_parts`). Each part holds whole products in the order of their GlobalIds (then
  their object ids) and stays under the limit less 64 KiB for the header. `context.mesh` takes `part` (0 by
  default) and answers `part` and `parts`; the client asks for part 0, then for each further part, and draws them
  as one tile, so a pick finds the same product as in an unsplit tile. A tile that fits is one part, in its own
  order, and so is every tile of the other kinds.
- **Stored reading** (T-246). The products are kept in the project file as `context-products`
  (`payload_codec`, see the project-file contract), with their keys, class, name, containers, anchor, float64
  triangles and family. The reader's `READING_VERSION` is 2, so a project saved before reads its models once more,
  with the warning that its reading version changed, or that the project file keeps no stored reading of it, and
  the next save stores them. A project holding an IFC source then opens without reading the IFC file.
- **The import dialog** (T-246). "Import data…" offers the kind Models, under Import as and as the reader's kind.
  When the inspection reports `ifc.no_map_conversion`, the Settings step shows the insertion point (E, N and H in
  the project's coordinate system, which it takes as the import's horizontal CRS) and the rotation in degrees, and
  Import stays disabled until the three coordinates are entered, so the dialog never places a model at the origin.
  The point is sent as `insertion_point`, the rotation as `insertion_rotation_deg`. A model with a map conversion
  hides the fields and states the CRS the inspection found.
- **Never re-exported.** `ifc.export` leaves out every context source, so no product of an IFC context source
  reaches an export.

## Plugins

Third-party readers and providers are Python entry points in the groups `coypu_builder.readers` and
`coypu_builder.providers`. The entry point may name a reader or provider instance, a class, or a zero-argument
factory.

| State | Meaning |
|---|---|
| `available` | discovered but not in the allow-list. `EntryPoint.load()` is never called, so none of its code runs. |
| `loaded` | allow-listed, imported and registered. |
| `failed` | allow-listed but raised while loading or registering (including a duplicate `format_id`); `error` holds `ExceptionType: message`. Loading continues with the others. |

Plugins are trusted code. They are loaded once per process: at backend startup (problems go to stderr, never to
the stdout startup line) and lazily before the first `import.inspect`, `import.run` or `plugins.list`.

### Per-user `config.toml`

Windows: `%APPDATA%\COYPU Builder\config.toml`. Elsewhere: `$XDG_CONFIG_HOME/coypu-builder/config.toml`,
defaulting to `~/.config/coypu-builder/config.toml`. The backend only reads it.

```toml
[plugins]
allow = ["example-reader"]        # entry-point names
```

A missing file gives the defaults. An unreadable or malformed file, or a wrongly typed value, gives the
defaults and a warning, which `plugins.list` returns in `warnings`. The file is decoded as UTF-8 with an
optional BOM, so a file saved by Windows PowerShell keeps its allow-list.

If the package metadata itself cannot be enumerated, each plugin group is reported as one `failed` entry named
`<group>`; the backend keeps serving.

## Protocol

All five methods are `experimental` (`docs/protocol/ipc.md`): `import.inspect`, `import.run`, `source.list`,
`source.get`, `plugins.list`. Paths must be absolute; `import.inspect` and `import.run` take either `path` or `paths` (several files of one
format are one source, one object per file; see `terrain-payloads.md`). `ImportSettingsDTO.clip` is a tagged union on `type`:
`{"type": "corridor", ...}` or `{"type": "bbox", ...}`, or `null`. `SourceDatasetDTO.origin` is tagged
`"file"` or `"provider"`. `import.run` takes optional `attribution` and `licence` for file imports only; with
`provider` either one is `E_BAD_PARAMS`.

| Condition | Error |
|---|---|
| relative path, unknown `kind`, unknown `format_id`, no reader fits, invalid settings, reader `ValueError` | `E_BAD_PARAMS` |
| missing file, unknown `reimport_of`, `source_id` or clip `alignment_ids` | `E_NOT_FOUND` |
| no declared CRS and none in the settings, or no project CRS | `E_CRS_REQUIRED` |
| corridor clip in a project without alignments | `E_EMPTY` |
| no project open (`import.run`, `source.*`) | `E_NO_PROJECT` |
| reader bug, missing `gis` extra | `E_INTERNAL` |
| the request's job was cancelled (`job.cancel`, or its connection closed) | `E_CANCELLED` |
| a parse or a fetch of the request ran past its deadline | `E_DEADLINE` |

## Jobs and cancel

T-163 Part B. `project.open`, `import.landxml`, `import.inspect`, `import.run`, `import.coypu` and `import.kinematics`
are jobs (`JOB_METHODS` in `coypu_protocol.messages`).

- **The id.** A job request may carry `job_id`, a string the client makes: 1 to 64 characters of
  `A-Z a-z 0-9 _ . : -`. The server registers a cancel token under it, for the connection that sent it, from the
  request's arrival until its reply. A request sent without one is registered too, under an id no client can name, so
  that closing the connection still stops it. A second request of the same connection under an id still running is
  `E_BAD_PARAMS`.
- **Cancel.** `job.cancel {job_id}` is answered at once by the connection's read loop, never behind the request it
  cancels. Its result `cancelled` is false when no request of that connection runs under the id. Only the sending
  connection can cancel a request. The request then fails with `E_CANCELLED` and the key `job.cancelled`. A failure
  caused by a deadline is `E_DEADLINE` with the key `job.deadline`. Both carry the sentence and `args.method`. A
  request that is cancelled while it waits for its turn starts nothing.
- **What a cancel reaches.** The job's token is ambient for the request (`coypu_io_gis.jobs.job_scope`, a context
  variable that `asyncio.to_thread` carries into the worker threads). Every parse token
  (`jobs.default_token`, `run_parse`, `run_job`) is a child of it, and so is every fetch's wait (`fetch.fetch_token`,
  `pause`, `retry_call`, the Copernicus and Overpass sessions). A cancel therefore ends a parse in a child process
  within the job poll (50 ms) and a back-off wait at once. A deadline of one parse fails only that parse.
- **Closing.** A connection that closes cancels all its jobs. A session that ends cancels every job of the session.
  Their threads and child processes stop within 1 s.
- **Progress.** `job.progress {job_id, phase, done, total?}` goes to the sending connection only, at most 10 a second
  per job (`session.PROGRESS_INTERVAL_S`). A report that comes sooner is dropped. The phases are `reading`, then
  `sources` for an open (`done` of `total` sources) or `storing` for an import. A request without a `job_id` sends
  none.
- **The revision.** A job's reply carries `started_revision`, the document revision of the project when the request
  started (0 with no project) (ADR 0013 §5).
- **Nothing changes on a cancel.**
  - An import checks its token after the read and once more just before it stores the outcome. It records nothing,
    writes no history entry, and leaves memory and the working copy as they were.
  - A cancelled `import.run` removes the store copies it made.
  - `import.coypu` checks between its parts. A cancel inside its `commands.group` restores memory from the working
    copy, and records nothing.
  - `project.open` checks before and after each source, and once more before it replaces the session's project. A
    cancelled open discards its store and releases the lock it took. The previous project, or none, stays exactly as
    it was.
  - A source that misses its parse deadline, or fails, opens unavailable with its reason, and the open goes on.
- **The client.** The client recognises a cancel by `E_CANCELLED` (`Backend.is_cancelled`), never by its message.
  - **Import dialog.** Its Cancel, Escape or ✕ during an inspection or an import sends `job.cancel`, and the window
    shows "Stopping…" until the request ends. Then it closes. Hiding the window by code does not cancel.
  - **Open.** The open's modal shows its progress and a Cancel once the open has run for 0.5 s.
  - **Timeouts.** A request that times out locally sends `job.cancel` for its id.

## Synthetic terrain for tests

`backend/tests/fixtures/synthetic/terrain.py` is an analytic surface over the Kralupy KRAV82 area (EPSG:5514):
`surface(e, n)` plus `sample_irregular`, `sample_grid`, `split_sheets` and a plain-text test file format
(`write_synthetic`, `read_synthetic`). The format is test-only, and so is the `SyntheticXyzReader` in
`tests/test_import_framework.py`. Every later M3 test reuses them.
