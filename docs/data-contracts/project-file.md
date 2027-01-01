# The project file (`.coypub`)

Status: schema version 3 (T-312, ADR 0032: linked files, see [references.md](references.md)), on top of schema
version 2 (T-166, Parts A and B2; ADR 0014) and version 1 of Parts A1 and A2 of T-145 (the backend half of save and
open). An older file is migrated on open and written as schema 3 by its next save. Part B2 gave a source's objects and the bytes of its files tables of their own (`source_object`,
`file_body`) and names every array by its content. ADR 0005 defines the document format and its 2026-11-27
addendum; this page is the contract the code follows.

## Scope

- **Stored:** the project row, alignments with their warnings and idealised flag, kinematics runs with their
  source and trainset, trainsets, the stops, the `source_dataset` record of every source, and the bytes of every
  file a file source imported, with the companion files its reader read beside them (`source_file` names them,
  `file_body` holds the bytes), and the bodies of a snapshot provider source (T-156 A2; see below).
- **Not stored:** the provider data of an online source that is not a snapshot. Its record keeps only its query,
  and it is fetched again from the provider cache, or from the provider, when the file is opened.
- **Not stored:** client state (camera, playback time, selected tab), autosave. The undo history is stored from
  schema 2 on, in the `history` table below.

## Schema, version 3

One file is one SQLite database. Nothing else in it is read. The tables and columns of schema 1 keep their meaning;
schema 2 adds the columns and tables below (ADR 0014 §§4–5), and schema 3 the storage of a source's files.

| Table | Columns | Holds |
|---|---|---|
| `project` | one row: `id` TEXT, `name` TEXT, `schema_version` INTEGER, `app` TEXT (`"coypu-builder"`), `tool_version` TEXT, `crs` TEXT NULL, `base_point` TEXT NULL (JSON), `created_at` TEXT, `saved_at` TEXT, `revision` INTEGER (default 0), `history_cursor` INTEGER (default 0) | the project; the two counters are the document revision (raised by each completed command, undo, redo and untracked change) and the history cursor (the `seq` of the last applied entry, 0 when none is applied). A save writes both as they stand |
| `entity` | `id` TEXT PK, `kind` TEXT, `parent` TEXT NULL, `data` TEXT (JSON), `variant_id` TEXT NULL, `lineage` TEXT NULL, `status` TEXT NULL (`existing`, `new`, `modified`, `to_be_removed`; a CHECK), `stage_id` TEXT NULL, `layer` TEXT NULL, `wbs_id` TEXT NULL, `provenance` TEXT NULL, `props` TEXT NULL | `alignment`, `run`, `trainset`, `stops`, `context_override`. The new columns are null for every context row, and every schema-1 row is context |
| `variant` | `id` TEXT PK, `name` TEXT, `preferred` INTEGER (0 or 1; at most one row is 1, by a unique partial index), `parent_id` TEXT NULL, `created` TEXT, `note` TEXT | the variants. Exactly one is preferred. A project with none of its own holds the Base variant alone |
| `history` | `seq` INTEGER PK, `command`, `params`, `label`, `time`, `origin`, `variant_id` NULL, `change_set`, `revision` | the undo journal (ADR 0013). `seq` runs 1, 2, ... without gaps; an entry is applied when its `seq` is at or below the project's `history_cursor`. `origin` is `"mcp"` for a request from the MCP connection and `"app"` otherwise. `variant_id` is the variant active when the entry was made (T-231 B; null in an entry written before it). `change_set` is the JSON below, or the untracked marker (see "Change set") |
| `stage` | `id` TEXT PK, `name`, `"order"` INTEGER, `planned_start` NULL, `planned_end` NULL, `note` | construction stages (ADR 0014 §4). Created empty |
| `wbs` | `id` TEXT PK, `parent_id` NULL, `code`, `name` | work breakdown structure. Created empty |
| `ifc_map` | `entity_id` TEXT PK, `ifc_class`, `predefined_type` NULL, `global_id`, `exported_at` NULL | IFC identities of entities across exports. Created empty |
| `definition` | `sha256` TEXT PK, `kind`, `name`, `version` NULL, `media_type`, `text` | embedded catalogues, rule packs, price lists and templates (ADR 0014 §4). Created empty |
| `blob` | `id` TEXT PK, `dtype` TEXT, `shape` TEXT (JSON), `data` BLOB | arrays referenced from `entity.data` and `source_dataset.data`, the nested objects an entity row stores apart (see "Codec"), and the parse products a source's reading names (uint8 arrays, T-181). A schema-2 writer names each by its content: `arr:<sha256>` |
| `source_dataset` | `id` TEXT PK, `data` TEXT (JSON) | a source's header: its record without its objects, with its settings, report and flags |
| `source_object` | `source_id` TEXT, `key` TEXT, `guid` TEXT, `data` TEXT (JSON, an `ObjectRecord`), PK (`source_id`, `key`) | one row per object of a source, in the record's order (by `rowid`). Added by T-166 B2 |
| `source_file` | `source_id` TEXT, `ordinal` INTEGER, `name` TEXT, `sha256` TEXT, `size` INTEGER, `companion_of` INTEGER NULL, `body` TEXT NULL, `storage` TEXT (`embedded` or `linked`; a CHECK), `root` TEXT NULL, `path` TEXT NULL, PK (`source_id`, `ordinal`) | each file a file source imported, and each companion its reader read beside it. `sha256` is the digest the import recorded; `body` is the key of its bytes in `file_body`. A linked file has no `body`, and its `root` and `path` are its link, or null when only the computer that linked it knows the place (T-312). The files of one source are all embedded or all linked |
| `file_body` | `sha256` TEXT PK, `size` INTEGER, `data` BLOB | the bytes of the embedded files, once per content. The key is the SHA-256 of the bytes stored, computed as they are written, so it is the row's `sha256` except for a snapshot body kept as it was read (see "Snapshot bodies"). Added by T-166 B2 |

**Migration from schema 1** (`coypu_document/migrations.py`, step 1 to 2). It runs on the copy the reader makes, never
on the file: it adds the `entity` and `project` columns above, creates the new tables, and inserts the Base variant:
`name` `Base`, `preferred` 1, `parent_id` NULL, `created` the project's `created_at`, `note` empty. Its `id` is
derived from the project id (UUID version 5), so reopening gives the same id. A row of a kind in
`migrations.DESIGN_KINDS_AT_2` (the design kinds the step knows, frozen with it) gets the Base variant, `lineage`
equal to its own `id`, and `status` `existing`. A Phase 1 file holds no row of such a kind (the first,
`alignment_design`, came with T-173), so every migrated row is context. Each source's objects move out of its record
into `source_object`, in their order, and the record keeps an empty `objects` list. Each file's bytes move into
`file_body` under the SHA-256 of those bytes, hashed in chunks (a recorded digest is not trusted as a key), and
`source_file` is rebuilt without its `data` column, with the `body` key. The schema-2 file's
`project.schema_version` is then 2.

**Migration from schema 2** (step 2 to 3, T-312). `source_file` is rebuilt with `body` nullable and the columns
`storage`, `root` and `path`. Every row keeps its values and gets the storage `embedded`, so nothing is lost and no
byte is read. `source_dataset.data` may now hold `info`, the container fields of a source; a source without any has
no such key. A file row in the change sets of a schema-2 history has no `storage` and is read as embedded.

**Compatibility.** A build that reads schema 1 refuses a schema-2 file with the "made by a newer COYPU Builder"
refusal below, because its check is `version > 1`, and one that reads schema 2 refuses a schema-3 file the same way.
Each file of schema 1 or 2 is readable by this build.

Rows of each kind in `entity`:

- **`alignment`:** `id` is the alignment id. `data` is `{"alignment": <Alignment>, "warnings": [...],
  "profile_idealised": bool}`, plus `"ifc_global_id": text` for an alignment imported from an IFC file (T-223 B):
  the GlobalId of its `IfcAlignment`, which a re-import matches, and `"chainage_breaks": [{"station", "back",
  "ahead"}, ...]` for one whose LandXML file has station equations (T-309). Other rows have no such keys, so their
  bytes are unchanged. An alignment saved before T-309 has none: import its file again to read them.
- **`run`:** `id` is the run id, `parent` its alignment id or NULL. `data` is `{"run": <KinematicsRun>,
  "source": "coypu" | "csv", "trainset_id": id | null}`.
- **`trainset`:** `id` is the trainset id. `data` is the encoded `Trainset`.
- **`stops`:** one row with `id` `"stops"`. `data` is the list of `Stop`.
- **`context_override`** (T-156): `id` is the GUID of a context object (a building, vegetation or water feature)
  and `parent` its source id. `data` is `{"hidden": bool, "height_m": number | null, "note": string}`. An
  override whose three fields are at their defaults is not written. A row read from a file with those values is
  skipped without a warning.
- **`engine_sources`** (T-170 B2c): at most one row, with `id` `"engine_sources"`: COYPU's own inputs the imports
  kept for `kinematics.compute` (`coypu_document/engine_sources.py`). `data` is `{"codec": 1, "texts": {<alignment
  id>: {"text": {"$blob": "arr:<sha256>"}, "index": int, "alignment": <sha256 hex>}}, "unkept": {<alignment id>:
  <reason>}, "inputs": {"$blob": "arr:<sha256>"} | null}`. Each text is the bytes the import read, as a `|u1`
  blob; `index` is the alignment's place among the file's alignments, and `alignment` the SHA-256 of the
  alignment's encoding as the import made it, its name left blank, so the text is used while the alignment's
  geometry is unedited, after a rename too. `unkept` names why an imported alignment has no text:
  `several_alignments`, `optimised`, `too_large` (over the 512 MiB of one stored product), `over_budget` (the
  project's texts over 2 GiB in all) or `other_unit` (the file is not in metres, which COYPU reads every file in). `inputs` is a `|u1` blob of
  the JSON `{"settings": <the archive's settingsData> | null, "stop_rows": [[km, dwell s, name], ...] | null,
  "stops": [<Stop>] | null, "vehicles": {<trainset id>: <the vehicle's raw rows>}}`. The import that keeps them
  records the row in its own history entry, so its undo drops them. A file without the row (saved before
  T-170 B2c) opens unchanged: its imported alignments compute from Builder's own LandXML, with the
  `kinematics.source_text_fallback` warning, reason `saved_before`. A row this version cannot read (another
  `codec`, a field of the wrong type) opens as kept nothing, with the reason `damaged`; it never refuses the file.

`source_dataset` rows: `data` is `{"dataset": <SourceDataset>, "warnings": [...], "resolution_m": number |
null, "clip": <ClipRegion> | null, "shown": bool, "fetched_at": string | null}`. The clip is the one the import used, which is also
`dataset.settings.clip`. A reader refuses the row if the two differ, and refuses a `ProviderOrigin` whose
provider id is not usable as a cache folder name. Registration accepts only provider ids of the form `[a-z0-9-]{1,64}`;
the reader checks the cache folder name only, so it stays lenient about ids a build would not register. `shown` is `false` while the user hides the source (T-157);
a row without the key, written before T-157, reads as `true`, and a `shown` that is not a JSON boolean refuses
the file as damaged.
A `resolution_m` or `transformation_accuracy_m` that is NaN or ±Infinity reads as null, with one warning,
`the <field> of '<name>' is not kept: it is not a finite number`, and the file still opens (round 5b: the number is
derived, and a time is advisory the same way). The writer writes null for a non-finite value of either, and a save
never fails for it. On open, a source that reads again takes the re-read `transformation_accuracy_m`; its `resolution_m` keeps a
finite stored value and takes the re-read one only when none is stored. A source that does not read keeps both
stored values, as the file holds them.

`source_dataset.data.changes` (T-156) is the source's last change report, or null. It is
`{"added": [...], "changed": [...], "removed": [...], "added_count", "changed_count", "removed_count",
"unchanged_count", "orphaned_count", "orphaned_overrides": [...], "truncated": bool}`. Each listed object is
`{"key", "id", "subclass", "anchor"}`, and `subclass` and `anchor` are null for an object found removed on open. The import keeps an anchor only when its
three numbers are finite and within 10^8 m, and the writer applies the same rule: any other anchor is written as
null, and its object is kept, so the file reopens.
Each list holds at most 2 000 entries, the counts are whole numbers and count every entry, and `truncated` is
true when any list is cut. A row without the key, written before T-156, reads as null.

`source_dataset.data.fetched_at` (T-156 A2) is the newest response time of a provider source's recorded
responses (the cache entries its fetch read; the file the import derives from them does not stand for a
response), UTC, ISO 8601 to the second with `+00:00` (for example `2026-12-09T10:00:00+00:00`), ASCII digits
only, parsed by `fromisoformat`, at most one day ahead of the clock, or null. A value of any other form
reads as null, with one warning naming the source, and the file still opens (a fetch time is advisory). This holds
for any value that is not text, a NaN or Infinity token included. An integer too large for a float in
`resolution_m` or `transformation_accuracy_m` reads as null, as a non-finite number does. The advisory warnings of one
open are bounded: 20 lines per reason, then one summary line. A writer
keeps only a time this check accepts: any other time, from the provider cache index or a fetch, is saved as null.
A row without the key reads as null.

**Snapshot bodies (T-156 A2).** A snapshot provider (`SourceProvider.snapshot`: `cuzk-zabaged`,
`cuzk-buildings`, `osm-overpass`) keeps exactly the bodies it recorded, one `source_file` row per recorded
SHA-256 in the order the provider read them. Each row is named `body<N><suffix>` (N from 1, the suffix a
closed lower-case ASCII extension), has no companion, and its `sha256` is the recorded digest. The reader of
a snapshot is the provider's own reader (`provider.format_id`), never the format the file names; a mismatch
makes the source unavailable with `the project file names another reader for this source`. A duplicate
object key within or across bodies makes the body that repeats it unreadable.

The bodies enter the working copy when the import is recorded (T-166 B2): the import takes them from the
provider cache it has just filled, each verified against its digest, so a save copies the working copy and never
reads the cache. If the cache no longer holds them all, the source is recorded without bodies and opens as a
legacy snapshot (below). Bodies whose sizes are over the source cap refuse the import with
`could not import '<source>': its data in the download cache is larger than a source may hold`. A source that is
unavailable is saved as it was read: its records, origin and any bodies are kept byte for byte, a body that does
not match its digest included, and the save gives one warning naming it. Such a body is keyed in `file_body` by
the SHA-256 of its own bytes, and its `source_file.sha256` keeps the recorded digest. A re-import whose digests are
unchanged keeps the earlier embedded bodies; otherwise it replaces them with the fresh fetch. On open, a snapshot with recorded digests and no embedded rows (saved before A2) resolves its
bodies from the provider cache by digest, all verified, with no request; the project is then marked changed
and the source warns that its data is kept from the next save (the next save clears that warning, and the
source takes the newest fetch time of the cache copies it adopted). If the cache lacks them, the source is
unavailable with `saved before its data was kept in the project; re-import it to fetch and keep its data`.
The digest list of such a source is bounded: a file whose origin lists more than 1 000 digests is refused as
damaged (the count is taken once the row is decoded, before any digest is used). The sizes of the listed cached
bodies, repeats included and summed from the cache index, must not exceed the 4 GiB source cap, else the
source is unavailable with `its data in the download cache is larger than a source may hold` and nothing is
copied. Each distinct digest is verified once per open, however often it repeats, and read from the cache in
place; the working copy keeps each distinct body once, by its key, and
each distinct body is inspected and parsed once per import: a repeat that holds objects is refused with the
duplicate-key reason of its position, and a repeat with no objects is accepted.
An unknown provider id opens unavailable with `made by a newer version: the provider '<id>' is unknown` when
it is lower-case ASCII letters, digits and hyphens of at most 64 characters, and with
`made by a newer version: an unknown provider` otherwise; it is not treated as a snapshot. On open a snapshot
is otherwise read without any request. A body whose stored bytes do not match its row's SHA-256 makes only
its source unavailable, with the reason
`embedded body <N> (<kind>) does not match its SHA-256`; the file still opens.

**The stored reading (T-181, F90).** `source_dataset.data.reading` is optional. When present it is

    {"reader": "<format_id>", "reading_version": "<runner>.<reader>", "files": ["<sha256>", ...],
     "options": {...}, "codec": 1, "products": [{"key": "<type>/<n>", "blob": "arr:<sha256>", "type": "<type>"}]}

- `reader` is the format id of the reader that parsed the source, and `reading_version` joins the runner's
  `READING_VERSION` (the transform, clip, classification and limits it applies to what a reader yields) and the
  reader's own `READING_VERSION` class attribute. A reader without one (a plugin's) keeps no reading.
- `files` are the SHA-256 of the source's stored files in their `source_file` order: a file source's input files and
  companions, or a snapshot's recorded bodies.
- `options` is the JSON of the import options that affect the parse: the kind, the settings a reader reads (all of
  `ImportSettings` but `surface_model`, `height_attribute`, `floors_attribute`, `near_band_m` and
  `tree_spacing_m`, which describe the data or how it is shown; the DXF reader reads `height_attribute` and leaves
  the base map's `height_mode`, `flat_height_m` and `hidden_layers` out, T-200), the project CRS, the SHA-256 of
  the WKB of the clip polygon the read used (so a moved alignment changes a corridor clip), the attribute scheme,
  the provider id and PROJ's version. It is compared as canonical JSON (sorted keys, no spaces).
- `codec` is the payload codec's version (`coypu_io_gis/sources/payload_codec.py`).
- `products` lists the source's parse products in order. Each `blob` names a `blob` row with `dtype` `|u1`, `shape`
  `[<length>]` and the product's bytes, named by its content (`arr:` and the SHA-256 of the bytes), as every array
  is. `type` is one of `terrain-points`, `terrain-grid`, `terrain-tin`, `imagery-raster`, `context-features`,
  `basemap-items` (a DXF base map's layers, lines, points and texts, T-200) and `context-products` (an IFC model's
  products, T-246).

A product is `COYPUPR1` (8 bytes), a flag byte (0 raw, 1 zlib), the raw length (8 bytes, little-endian), then the
raw form, compressed when the flag says so: a header length (4 bytes, little-endian), the header (msgpack of a
fixed msgspec Struct that lists each array's dtype and shape), then the arrays, little-endian and C-order, end to
end. A terrain or imagery product holds whole payloads; context features are held in columns (geometry codes,
coordinates, parts and polygons with their start offsets, anchors), at most 50 000 features or 64 MiB of arrays in
one product, so an open can stop between products. Base-map records are held in columns too (type, layer, colour,
text, numbers, and the vertices with their start offsets), and each is built through its own constructor.
IFC model products are held in columns as well (T-246): the object key, the GlobalId when it differs, the class,
the name, the containers and the material key of the class family, then the float64 world vertices and the int32
triangles with their start offsets, and the anchors. Each product is built through `ContextProduct`'s
constructor, and a stored family that is not the one its class takes now refuses the product, so a reading made
under another family table is read again. The codec never uses pickle, marshal or eval. Decoding refuses a
product before any array is made when: its raw length is over 1 GiB or over what zlib can give from its data; a
dtype is not the one its field takes, from the fixed set `<f8`, `<i4`, `<i8`, `|u1`, `|b1` (an object dtype is never
read); a shape has the wrong rank or a negative or non-integer size; or the arrays do not fill the bytes after the
header exactly. A terrain or imagery payload whose arrays pass is then built through its own constructor, so its own
checks run. Context features are checked against their constructor's rules for all features of a product at once
(coordinates, parts, polygons, anchor, attribute count), then built without the per-feature check.
Products are written with zlib level 1 (see the trade-off below).

An import writes the reading with its products in the same commit as the source's rows: the products are blob
images beside the source's header, written once by content, and the change set names them by id only. A re-import
writes a new reading and new products; its undo restores the earlier reading row, and the earlier products are
still in the working copy, byte for byte, because the redo entry and the restored row name them. Save's sweep keeps a
product while a row or a change set names it, exactly as an array: after an undone import and a new command that
drops the redo entry, the next save drops its products. The sweep reads every `|u1` blob a row names to look for
nested names, so it also reads the products of the sources present; the 50 MB measurement below gives its cost.
A file's open does not read the product blobs while it decodes the entities: they are read with the source's row.

On open, a source that embeds its data (a file source with its files, or a snapshot with its bodies) whose reading
matches the current reader, its `reading_version`, the stored files' SHA-256, the options and the codec takes its
payloads from the products, keyed by its recorded object keys, and parses nothing. Its stored `resolution_m` and
`transformation_accuracy_m` are kept as stored. Every product must be held, be the bytes its id names, decode, and
together hold each recorded object once and nothing else. Otherwise the source is read again, as before T-181, and
the open raises `'<name>' was read again: <reason>`, the reason one of: `the project file keeps no stored reading of
it`, `its stored reading is of a form this version does not read` (an unknown codec), `its reader changed`, `its
reading version changed`, `its files changed`, `its import options changed`, `its stored reading is damaged` (a
product that fails a check). The warning is raised on each such open and never saved; a failed product never fails
the open. The re-read makes a new reading, which the working copy takes at once and the next save keeps. A key that
is not a JSON object reads as no reading. The open checks its cancel token before each source and between products.

A source whose products would be over 4 times its files' size, or over 2 GiB, or a single product over 512 MiB,
keeps no reading, and its import warns `the reading of '<name>' is not kept in the project file, so it is read again
on each open: its parse would take more than 4 times the size of its files, or more than 2 GiB`. A payload the
project file cannot keep (an attribute value of another type) gives the reason `it holds a value the project file
cannot keep`. Such a source is read on every open; the import's warning is saved with it, and the open adds no
second sentence. A provider source that is not a snapshot keeps no reading: its open asks the provider.

**zlib level.** Measured on the 50 MB Overpass snapshot of `tests/test_open_without_reparse.py` (`-m slow`,
118 202 buildings in three products): level 0 (no compression) stores 22.2 MB, encodes in 1.1 s and decodes in
2.2 s; level 1 stores 7.2 MB, encodes in 1.5 s and decodes in 2.3 s; level 6 stores 7.1 MB, encodes in 2.3 s and
decodes in 2.2 s. The decode is spent building the features, not inflating, so every level opens alike. Level 1
keeps a third of the raw size for 0.4 s more per import; level 6 saves 1 % more for another 0.8 s. Products are
written at level 1.

`source_file` rows: one per embedded file, and `ordinal` numbers them from 0 within the source. **Input rows come
first** (`companion_of` NULL), in the order of the source's `FileOrigin.paths`. Then come the companions, each with
`companion_of` set to the ordinal of the input it sits beside. A companion's `name` is its own file name. Its stored
extension is what follows the input's stem, so GDAL finds it beside the copy. A file made before `companion_of`
existed has no companions, and its reader treats the column as NULL. The bytes are the `file_body` row its `body`
names; two rows of the same bytes share one body. A body is streamed in and out in chunks, never read whole.

Unknown tables and columns are ignored on read, so later schemas can add them. The file is written in
rollback-journal mode (`journal_mode=DELETE`). The working copy beside an open project is in WAL mode (ADR 0014 §2):
its commits append to the log rather than rewrite the database. A save switches the temporary copy it publishes back
to the rollback journal before the rename, so a published file never has a `-wal` or `-shm` companion.

## Design rows, variants, status, stages and property sets (T-167)

ADR 0014 §5 and §6, decisions D17 and D51 to D53. The rules below are what the file holds and what the commands keep.

- **Design rows.** A design row is an `entity` row whose `variant_id` is not null. It belongs to one variant, and
  its copies in other variants share its `lineage`. A context row holds null in `variant_id`, `lineage` and `status`,
  and no command changes that. The reader refuses a design row with no lineage, or with a `status` outside
  `existing`, `new`, `modified` and `to_be_removed`, or with `data` or `props` text that is not JSON.
- **The registry.** The design tables register through `coypu_document/design_tables.py`: each table gives its
  entity kinds, how one row is copied into another variant, and how one variant's rows are listed. The built-in
  registration holds the entity rows of the kinds in `migrations.DESIGN_KINDS`. A variant holding a row that no
  registered table lists is refused by every variant command, so no row is missed.
- **Copy on create.** `variant.create` copies every design row of the parent variant into the new one: new ids
  (derived from the new variant and the source id), the same `lineage`, and the same status, stage, layer, WBS,
  provenance and props. Context is never copied.
- **Names and notes.** A variant name is 1 to 80 characters after trimming, unique per project after trimming and
  casefolding. A variant note is at most 500 characters. A stage name is 1 to 120 characters.
- **The preferred variant.** Exactly one variant is preferred. `variant.set_preferred` clears the old preferred flag
  and sets the new one in one entry; the unique partial index on `preferred` is checked after both rows are applied.
- **Delete.** `variant.delete` removes the variant and all its design rows in one entry. It refuses the preferred
  variant and the last variant. Its child variants move up to its parent, so no `parent_id` names a deleted row.
- **The active variant** is session state. It is not saved: a reopened project starts on the preferred variant.
- **Status (D51).** `entity.set_status` takes `existing`, `new`, `modified` or `to_be_removed` for design rows only.
  The first edit of an `existing` object sets `modified` in the same change set (`design_tables.status_after_edit`).
- **Stages (D52).** `stage.order` runs from 0. A planned date is `YYYY-MM-DD`, and the end is not before the start.
  `stage.reorder` takes every stage exactly once. `stage.delete` is refused while design rows refer to the stage,
  unless `reassign_to` names another stage or is null (the rows become unstaged). The whole delete is one entry.
- **Property sets (D53, `coypu_document/props.py`).** Every design kind has the sets `classification` (`code`,
  `system`), `material`, `manufacturer` and `product_type` (each with `name`), and `user`. A kind may declare more
  sets. A value is text of at most 500 characters, a finite number or a boolean. The `user` set holds at most 200
  keys, each matching `^[A-Za-z][A-Za-z0-9_.-]{0,63}$`. The stored `props` text is canonical JSON: sorted keys, no
  NaN, no spaces. A refusal names the key and the rule.
- **Change sets.** The groups `variant:<id>` and `stage:<id>` hold the `variant` and `stage` rows. Undo and redo
  delete every touched group before they insert any image, so the preferred flag can swap in one step.

## Alignment designs (T-173; ADR 0015)

An alignment design is a design row: an `entity` row of kind `alignment_design` with a `variant_id`. It adds no table
and no schema version. The kind is in `migrations.DESIGN_KINDS`, so the built-in design table copies, lists, compares
and deletes it with the variant commands, and `entity.set_status`, `entity.set_stage` and `entity.set_props` take it.

- **`data`** is `{"derivation": <report> | null, "design": <design>}`, canonical: keys sorted, no spaces, non-ASCII
  kept, no NaN or Infinity, every float as its shortest round-trip text, the locks of a PI as a sorted list.
  `derivation` is the derivation report of a derived design, null for a design made in the app. `design` holds the
  design without its id: the row's `id` is the design's id. A VPI that the derivation of a parallel track set holds
  `"derived": true` (T-309); others have no such key. So a copy in another variant holds the identical `data`,
  and `variant.compare` reports it `same` until one of them is edited, then `changed` in `data`.
- **`provenance`** is `{"derived_from": "<alignment id>"}` for a design derived from an imported alignment, which the
  file must hold, and null for a design made in the app.
- **`parent`** is null. `status` follows D51: a derived design is `existing`, a new one `new`, and an edit applies
  `design_tables.status_after_edit` in the same change set, so the first edit of an `existing` design makes it
  `modified`. A design is made in the session's active variant.
- **The content key** of a design is the SHA-256 of the `design` member of its `data`, cant included. The session
  caches a design's evaluation under it, and a `run` attached to a design records it as `data.attached_key`; a run
  whose key differs from its design's is stale. A `run`'s `parent` may name an alignment design.
- Deleting a design, or the variant that holds it, detaches its runs (`parent` and `attached_key` become null) in
  the same change set.

The reader refuses a file whose alignment design row does not decode to a design, or names a source alignment the
file does not hold.

## Change set (the `history.change_set` column)

A `change_set` is a JSON object with sorted keys. Each key names one row group the entry changed, as
`"<group>:<id>"`: `entity:<id>` for an entity row, `source:<id>` for one source's header row, `source_objects:<id>`
for its object rows, `source_files:<id>` for its file rows, and `project:` for the project's `crs` and
`base_point`. A design row is an `entity` group. `variant:<id>` and `stage:<id>` name one `variant` or `stage` row.
Each value is `{"before": [...], "after": [...]}`: the images of the group's rows before and after the change. An
image is `[table, [column, ...], [value, ...]]`, and a `bytes` value is written as `{"b": "<base64>"}`. Undo writes
the before-images back, redo the after-images, and a step deletes the rows of every group before it inserts any, so
a unique index across groups (the one preferred variant) holds. A group whose rows did not change
is left out, so a change that changed nothing writes no entry.

A change set never holds an array or a file body (ADR 0013 §1, T-166 B2): a row names an array, or a nested object
stored apart, by its `arr:<sha256>` id, and a file row names its body by its key. The commit writes the blobs and
bodies an after-image names beside the change, each once; undo and redo write none. Save's sweep (below) keeps
every blob and body that a row or a change set names, so an undone import's redo finds its bytes after a save and
a reopen. A linked file's bytes are the exception (T-312): a save leaves them out while the link holds the
recorded content, and an undo that needs them takes them from the link or is refused.

Imports and source removals are commands from T-166 B2: each is one entry (a COYPU import of several parts is one
entry, `commands.group`). An entry from an earlier build has the marker `{"untracked": "<method>"}` instead. It is
shown in the list, and it cannot be undone or redone. A listing (`history.list`) reads only `seq`, `label`, `time`,
`origin` and `applied`, never the change set. The journal keeps no local path and no provider query of an import's
parameters.

## Imported files: the working store (`coypu_document/store.py`)

- **Location.** Each project that imports a file keeps its working copies in
  `<cache root>/projects/<store id>/files/<group>/data<ext>`. The cache root is the folder beside the providers'
  folder (`providers_cache_root().parent`), so it is never in the user's data folder or the repository. The
  store id is a random id the backend generates (`uuid4().hex`), so two backends that open one project never
  share a store. Nothing read from a file is ever part of a path.
- **Groups.** `<group>` is the SHA-256 over each member's hash and its stored extension, in order. A file imported
  twice is stored once. The same bytes under two extensions (`.tif` and `.tiff`, or a companion as `.jgw` and as
  `.wld`) are two groups, so each keeps its own name. An input is stored as `data` plus its own extension,
  lower-cased. A companion is stored as `data` plus what follows the input's stem in its name (`.jgw`,
  `.tif.ovr`).
- **Extensions.** An input's extension must be on `ALLOWED_SUFFIXES`, or among the suffixes its registered reader
  declares. A file of any other type is refused on import, and a crafted file that names one is refused on open. A
  companion's stored extension must come from `COMPANION_SUFFIXES`, the table for its input's extension. Within a
  group no two files may share a stored extension, ignoring case. A file that breaks these rules is refused as
  damage before any byte is extracted. A source whose reader is not installed, with an input off the allow-list,
  is refused on open.
- **What a reader sees.** A reader keys each object by the name of the file it reads, so it is given a folder of
  its own for each input, holding the working copies under the names the source records, with the companions
  beside them. The folders are made under the store's `read` folder, on the store's volume. The copies are linked
  where the system allows and copied otherwise, and a copy never replaces an existing file. The folders are deleted
  when the read ends. A name read from a project file must be one component: no separator, no drive, not hidden,
  not empty, printable, not a Windows device name (`CON`, `NUL`, `COM1` and the like, with or without an
  extension), and not ending in a dot or a space. A name that fails is refused as `a file name is not usable`. A
  name from a file is the only part of its content that becomes part of a path, and only inside the store.
- **Companions.** A raster reader declares its companions with `companions(path)`, and `runner.companions_beside`
  gives them: the files GDAL itself lists for the dataset (`rasterio` `dataset.files`, which is `GDALGetFileList`),
  less the input, read when the input is opened (third review item 1). No folder is listed. Staging checks each
  listed file: it must sit in the input's folder, begin with the input's stem (ignoring case), and have a stored
  type in `COMPANION_SUFFIXES`. A listed file that fails any of these refuses the import with `'<file>' beside
  '<name>' changes how it is read, and a project file cannot hold it`, so a file GDAL reads is never left out
  silently.
  Which siblings GDAL lists, with valid content, in the build the guard test ran on (a GeoTIFF with no
  georeference of its own, so its world file is read):
  - `.tif`: `.tfw`, `.tifw`, `.wld`, `.tab`, `.tif.aux.xml`, `.tif.ovr`, `.tif.msk`;
  - `.tiff`: `.tfw`, `.tiffw`, `.wld`, `.tab`, `.tiff.aux.xml`, `.tiff.ovr`, `.tiff.msk` (not `.tifw`);
  - `.jpg`: `.jgw`, `.jpgw`, `.wld`, `.tab`, `.jpg.aux.xml`, `.jpg.ovr` (a JPEG wrote no `.msk` in the probe);
  - `.jpeg`: `.jgw`, `.jpegw`, `.wld`, `.tab`, `.jpeg.aux.xml`, `.jpeg.ovr`;
  - `.png`: `.pgw`, `.pngw`, `.wld`, `.png.aux.xml`, `.png.ovr`, `.png.msk`.
  No `.prj` is listed, and no `.aux` made of the synthetic bytes was read: a real `.aux` was not produced in the
  probe, so the table keeps `<stem>.aux` and `<name>.aux` as the spec asks, and the guard test lists what GDAL reads.
  A GDAL upgrade that reads a new sibling fails the guard test (`test_every_sibling_gdal_lists_for_a_format_is_on_the_table`).
  The companions each input extension may carry (`COMPANION_SUFFIXES`) are the world files, `<stem>.tab`,
  `<stem>.aux`, `<name>.aux`, `<name>.aux.xml`, `<name>.ovr` and `<name>.msk`; `.tiffw` belongs to `.tiff` only.
  `.prj` is not read, and is not a companion. The same names are on the allow-list. A reader without `companions`
  has none. A raster's content hash, of an image or a terrain grid, covers every companion its reader declares.
- **On import.** The inputs and their companions are copied before any reader runs, streamed and hashed as they
  are copied, so the bytes the reader reads are the bytes stored. The import reads the copies. A copy that fails
  (for example, the disk is full) fails the import with `E_BAD_PARAMS`, and the group folders the import made are
  removed. A group that already existed is kept, because another source uses it.
- **On record.** When an import is recorded, each body is streamed from its working copy into `file_body`
  (T-166 B2). Each copy's size and SHA-256 must still be the recorded ones, or nothing is recorded. The file's
  `FileOrigin.paths` keep each file's name only, never its folder (the privacy rule below).
- **On open.** The rows are extracted into a new store, one group per input, streamed and checked against their
  recorded size and SHA-256. A new store is deleted when the open is refused at any step. The replaced project's
  store is deleted only after the new project has replaced it.
- **Rasters are read by their own driver.** A raster input is opened with the GDAL driver its extension
  names: `GTiff` for `.tif` and `.tiff`, `JPEG` for `.jpg` and `.jpeg`, `PNG` for `.png`
  (`runner.RASTER_DRIVERS`). With no driver GDAL picks one by content, so a stored file of another format,
  such as a VRT that names other rasters, or a GeoTIFF under a `.png` name, would be read as that format.
  A file the driver refuses is refused on import with the reader's `'<name>' is not a readable raster`
  (or `image`) sentence, and opens unavailable. On open, GDAL's list for each working copy must hold only
  the files the store holds beside it. Anything else opens the source unavailable, with `'<name>' lists a
  file beside it that the project does not hold`, which names no path (fourth review, V1).
- **Migrations.** A file that needs a migration is copied, with the SQLite backup API, to a temporary file in the
  store (or in the system's temporary folder with no store), and the chain runs on that copy. The copy is deleted
  when the read ends, whether it worked or not. The file on disk is never changed.
- **Clean-up.** A store holds a `marker` file and a `lock` file. A backend holds an exclusive OS lock on `lock` for as
  long as it holds the store: `msvcrt.locking` on Windows, `fcntl.flock` elsewhere (third review item 3). The OS
  releases it when the process ends, even after a crash. Unsaved work of the app in such a store is moved to the
  recovery folder first (ADR 0014 §6, T-326). Start-up deletes a store only when its lock can be taken,
  whatever its marker says, and a suspended or hibernated backend's store is never taken. A store made less than
  60 seconds ago is kept by start-up and by the sweep, since its backend may not have taken its lock yet (fourth
  review, V3). When the lock cannot be
  tried at all (a file system without locks), the store counts as live unless its marker is more than seven days old;
  the marker and its hourly touch stay for that case only. `discard` releases and closes the lock before it renames.
  A keeper thread touches the markers of the stores this process holds once an hour, and at the same tick deletes the
  `.trash-*` folders of those stores and each `closed` store whose lock can now be taken. The keeper ends when
  `stop_keeper()` is called. `keep_stores_fresh()` starts a keeper again after a stop, so a second `serve()`
  in one process has one (fourth review, V4).
  Deleting is a rename on the calling thread, then a deletion on the one deletion worker, which runs its queue in
  order (re-review item 2; third review item 4). A store that is no longer used (`project.new`, `project.open`, the end
  of a connection) is renamed to `<stores root>/.trash-<uuid>` before the request answers, and only that folder is
  deleted in the background. A store a program still has open (Windows) cannot be renamed; it gets a `closed` marker
  instead. After an import, each group that no source uses is renamed to `<store>/.trash-<uuid>` before the import
  answers. So a re-import of the same bytes makes a new group, and never reuses one being deleted. Nothing is pruned
  while another import of the same project runs. A group is reused only when each of its files is there at the
  recorded size; a group with a file missing or short is replaced. Closing the server waits for nothing. Once the
  server has closed (`wait_closed()` has returned, so each session's store is released and its deletion queued),
  `shutdown_store_work()` stops the keeper and waits at most 2 s for the queued deletions (fourth review, V2).
  Touches and sweeps never recreate a store folder that is gone. None of this ever fails a request.
- **Size caps.** A source holds at most 1,000 files (companions included), at most 4 GiB of embedded bytes in all,
  and no file over 1,000,000,000 bytes (SQLite's blob limit). An import of a source over a cap succeeds with the
  warning `'<name>' is larger than a project file can hold (<limit>), so the project cannot be saved with it`. A
  save with such a source is refused before anything is written. A file holds at most 256 sources: a save of 257
  is refused with `could not save: a project file holds at most 256 sources`, before anything is written, and on
  open the counts and sizes are checked with `COUNT` and `SUM` before any row's metadata is read, so a file with
  more than 256 sources is refused too.
- **Renames.** Moving a group's folder into place is retried three times over about one second when another
  program holds it. After that the import fails with `could not copy into the project's working store: the folder
  is in use by another program`.
- **Names in messages.** A name or `format_id` read from a project file is shown in a message at most 80
  characters long, with the non-printable characters removed (re-review item 5). A `format_id` over 80 characters,
  or with a non-printable character, refuses the file as damage (third review item 2). A reason given on open is
  printable and at most 300 characters. An alias path longer than 259 characters on Windows refuses the import,
  with `'<name>' has too long a name for the project's working store`. An import refuses a file name that
  cannot be held, with `'<name>' cannot be held in a project file: <reason>`, where the reason is `a hidden name`,
  `a device name`, `a name ending in a dot or a space`, or `a name a file cannot have`. `import.inspect` applies the
  same type check as `import.run`, with `'<name>' cannot be held in a project file: rename it to end in one of
  <the reader's suffixes>`.

## Codec (`coypu_document/codec.py`)

- `encode(value, *, split=False) -> (json_obj, blobs)` and `decode(cls, json_obj, blobs) -> value`.
- **Fields.** Every `init` field of a registered dataclass is stored. Construction goes through the
  constructor, so `__post_init__` checks run on read too.
- **Scalars.** `float`, `int`, `str`, `bool` and `None` are JSON values. A float round-trips exactly.
- **Enumerations** are stored by value. Their class comes from the field's hint.
- **Tuples** are lists. A `dict[str, …]` is an object.
- **Numpy arrays** become `{"$blob": id}`. The blob row holds the dtype and shape. Stored arrays are
  little-endian and C-order. The dtypes the file may hold are `<f8`, `<f4`, `<i8`, `<i4`, `|u1` and `|b1`. The id
  is `arr:` and the SHA-256 of the dtype, the shape and the bytes, so equal arrays are one blob (T-166 B2).
- **Nested objects stored apart** (T-166 B2). With `split=True` (the alignment, run and trainset rows), a nested
  object whose compact JSON is longer than 512 bytes (`SPLIT_BYTES`) becomes `{"$doc": id}`: its JSON, as UTF-8,
  is a `|u1` blob with the same kind of id, and may itself hold `$blob` and `$doc` references. A rename then
  changes a short row, and its change set names the geometry without carrying it. A reader resolves `$doc` before
  anything else; a reference to a blob the file does not hold is damage.
- **Objects** carry a tag: `{"$type": "<name>", …}`. The name is looked up in the closed `REGISTRY`.
- **Closed registry.** `REGISTRY` lists the classes a file may hold: `Alignment`, `HorizontalAlignment`,
  `Line`, `CircularArc`, `Clothoid`, `BlossCurve`, `CubicParabola`, `VerticalAlignment`, `VerticalCurve`,
  `CantProfile`, `KinematicsRun`, `Stop`, `Trainset`, `CarSpec`, `SourceDataset`, `ImportSettings`,
  `CorridorClip`, `BBoxClip`, `FileOrigin`, `ProviderOrigin`, `ObjectRecord`. No class or module name is ever
  read from a file and imported. The encoder refuses any other class, so a subclass of a registered class
  cannot be saved.
- **Protocol-typed fields.** `HorizontalAlignment.segments` is typed as the `HorizontalSegment` protocol. Its
  allowed members are `Line`, `CircularArc`, `Clothoid`, `BlossCurve` and `CubicParabola`. Tests check that
  every dataclass in `domain/geometry/` that implements the protocol is one of these.
- **Coverage.** A test walks the type hints of `Alignment`, `KinematicsRun`, `Trainset`, `Stop` and
  `SourceDataset` and fails on any type that is not a scalar, a container, an enumeration, a numpy array, a
  protocol with registered members, or a registered dataclass.

## Non-finite values

- **NaN is refused wherever it is stored:** in a JSON row, in the base point, and in a float array. The one
  exception is the optional numbers `resolution_m` and `transformation_accuracy_m` of a source row, which read as
  null (see the source row rule above).
- **±Infinity is refused in the project row** (the base point). Elsewhere it is a domain value, the encoder
  writes it, and the reader accepts it.

## Writing (save)

- **Version.** A save writes schema 3 whole. The file it writes holds the Base variant (or the project's
  variants), the two counters and every table. The working copy is written by each commit as it happens (T-166
  B1), so a save publishes it rather than rebuilding the journal from memory.
- **Sweep and copy** (T-166 B2). A save first deletes from the working copy each blob and file body that no row,
  no change set and no file row names (a blob stored apart is kept when a kept blob names it). It then copies the
  working copy with SQLite's backup API: nothing is re-encoded and no row is rewritten, so the cost does not grow
  with the history or with the source bodies.
- **Linked files** (T-312). The bodies that a linked file holds, with the recorded content at that moment, are left
  out of the copy that becomes the file, also when a change set names them. Free pages of 1 MiB or more are then given
  back. A save that left no bytes to a link gives them back when they are also a quarter of the file. A save to another folder writes the links anew. The working copy follows once the file is
  in place, so a failed save has changed neither.
- **Target.** `project.save` takes an absolute path that ends in `.coypub` (any case). Its folder must exist,
  and the path must not be a folder or lie inside the repository. A save with no path goes to the project's
  own file, and gets the same folder, file and repository checks on that stored path, apart from the suffix
  rule. A folder that has since vanished is "no such folder", not an internal error.
- **Snapshot.** The working copy is copied off the event loop.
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
- **Size.** A source over the caps (see "Size caps" under the working store) fails the save with `E_BAD_PARAMS`,
  `could not save: '<name>' is larger than a project file can hold (<limit>)`. Nothing is written.
- **Changed copies.** A working copy whose bytes or size changed since its import is refused when the import is
  recorded (T-166 B2), naming the file; a save copies only bytes the working copy already holds.

## Reading (open)

- **Connections.** Every connection the reader uses is set to `trusted_schema=OFF`, and to SQLite's defensive
  mode where the interpreter offers it (Python 3.12 and later). The file is opened read-only (`mode=ro`), and no
  extension is loaded.
- **Checks, in order.** Before anything is decoded:
  1. the file must be SQLite;
  2. `PRAGMA quick_check` must return `ok`; a failure quotes only its first line;
  3. the file must have a `project` table, or it is "not a COYPU Builder project file";
  4. the tables `entity`, `blob`, `source_dataset` and `source_file` must exist too, and for a schema 2 or later
     file also `variant`, `history`, `stage`, `wbs`, `ifc_map` and `definition`, and the `project` columns
     `revision` and `history_cursor`;
  5. `project` must hold one row whose `app` is `coypu-builder`;
  6. `schema_version` must be an integer of at least 1 and no newer than this version reads.
- **Migrations.** A file of the current schema is decoded from the file itself. Only a file that needs a
  migration (`version < CURRENT_SCHEMA_VERSION`) is copied to a temporary file (see "Imported files"), and the
  migration chain (`coypu_document/migrations.py`, `MIGRATIONS[v]` from version `v` to `v + 1`) runs on the copy.
  The file on disk changes only when the user saves.
- **Files.** A source's `source_file` rows must be its origin's files, in its order (see "Sources").
  Each input's name and SHA-256 must match its `FileOrigin`. Each input's type must be on the allow-list or
  declared by its reader. Each companion must sit beside its input, come from `COMPANION_SUFFIXES`, and differ from
  the other companions of its input, ignoring case. The counts and sizes are checked first, with `COUNT` and `SUM`
  (see "Size caps"). All these checks run before any byte is extracted. Then each file is streamed into the store
  and checked against its recorded size and SHA-256, while the bytes are written.
- **Decode.** Every row is decoded and checked. A run's alignment and trainset must exist in the file. Any
  failure while decoding a row refuses the whole file: nothing is partly loaded. The reason is always a plain
  sentence, never the row's content. A type tag outside the registry is the one value quoted.
- **Context overrides (T-156).** The `context_override` rows are read by one pass over the entity table, with
  `kind` as the only filter, so no other entity row is read by it. At most `MAX_OVERRIDE_ROWS` (100 000) rows
  are read. A row's `id` and `parent` are read up to `OVERRIDE_ID_BYTES` (256) bytes, and its `data` up to
  `MAX_OVERRIDE_ROW_BYTES` (2 048) bytes, so a longer column is not read past its bound. Each column is strict
  UTF-8. A row that is refused gives one warning, `a context override of object '<id>' is dropped: <reason>`,
  where `<id>` is the object id shown at most 80 printable characters (a row whose id is not valid text shows the
  replacement text, and a non-printable id shows `(not printable)`). The reasons are:
  - `the row is not a valid override`, when a column is not text;
  - `the row is not valid text`, when a column is not strict UTF-8;
  - `its object id is too large`, `its source id is too large` and `its data is too large`, when a column is
    longer than its bound;
  - `its data nests too deeply` and `its data is not valid JSON`;
  - `a number is not finite`, for a NaN token;
  - `its fields are not the override's fields`;
  - `its source is not in the project`, and `its source is not a context source`;
  - `only a building takes a height`;
  - `its note holds a control, line or bidirectional control character`;
  - `a value is out of range`, including an infinite value (`Infinity`, `-Infinity`, `1e999`);
  - `not valid`, when a check raises an error the reader did not expect.

  A row whose fields are all at their defaults is skipped without a warning. A row that names an object the source
  does not hold gives `a context override of object '<id>' names no object of '<name>' and is dropped` when the
  file opens, and the file's other rows are unaffected. A damaged row never fails the open. The warnings are
  bounded: each reason gets `WARNINGS_PER_REASON` (20) lines, then one line
  `and N more context overrides are dropped: <reason>` counts the rest. A file that holds more than
  `MAX_OVERRIDE_ROWS` rows gives one line, `the file holds more than 100000 context overrides; the rest are
  dropped`, and its rows past the cap are not read.
- **Stored change report (T-156).** A report that fails its checks is dropped, with the warning `the change report
  of '<name>' is dropped: <reason>`, and its source keeps no last report. The checks are: a list longer than
  `MAX_REPORTED_CHANGES` (2 000) entries; a count that is not a whole number from 0 to `REPORT_COUNT_MAX` (10^9);
  an anchor that is not three finite numbers, or has a coordinate of more than `ANCHOR_MAX_M` (10^8 m) in
  magnitude, so that its float32 wire value stays finite; an id, key or subclass that is not text. A NaN token
  anywhere in the file refuses the whole file, as the reader does for every row.
- **Shapes.** A blob's shape is a list of non-negative integers, never booleans. Its byte count is computed
  with Python integers before anything is reshaped, so a shape cannot overflow or wrap.
- **Replacement.** The new project is built completely and replaces the session's project only then. A refused
  file leaves the session as it was.
- **Ids.** Alignment, run, trainset and source ids are the recorded ones.

## The project lock (T-166 Part A, ADR 0014 §3, D33)

- **The record.** Opening a file for editing, or saving to a file the project does not yet hold, writes
  `<name>.lock` beside it: JSON with `pid`, `host`, `user`, `time` (UTC, microseconds) and `app_version`. The record
  is written to a temporary name and then linked to the lock name, so a reader that finds the lock finds it whole.
  A file system without hard links gets an exclusive create and then the write, so for a moment the new lock is
  empty: an unreadable lock written in the last two seconds is live, with no holder named (see below). The lock lives
  beside the user's file, so it is never inside the repository.
- **Guard.** Every change to the lock's name (creating it, removing a stale one) is made under a guard file
  `<name>.lock.guard`, created the same way and held for a few milliseconds, so no other process can take the name in
  between. A guard whose process has stopped, or that is older than ten seconds, is removed.
- **Read-only.** A live lock held by another process makes the open read-only: `project.open` reports `read_only`
  true and `holder` (the five fields), and warns `'<name>' is open read-only: <holder> holds its lock. Changes are
  refused; reopen the file to edit it once that process has closed it. If that process is gone, delete the lock file
  '<name>.lock' by hand.` The time is local, to the minute. Every change is then refused with `E_READ_ONLY`, except
  `session.hello`, `project.new` and `project.open`; a Save As to another path is allowed, and the session then edits
  that file and holds its lock.
- **Unwritable folder.** When the folder takes no lock file (a permission, or a read-only medium), the project opens
  read-only with no holder: `This folder cannot be written, so '<name>' is open read-only.`
- **Open for reading.** `project.open` with `read_only` true takes no lock, is clean, and warns
  `'<name>' was opened for reading`. The assistant's (MCP) opens are of this kind, so they never block the app,
  and so is a start of the app with `--read-only` (T-343, [launcher.md](launcher.md)).
- **Order of an open.** The lock is taken before the file is read, so an editable project holds what the file holds.
  A read that fails releases the lock the open took.
- **Live or stale.** A lock is live when its host is another host, or when its process runs on this host
  (`discovery.pid_alive`). Hosts are compared by their first name label, without case. A lock of a process that has
  stopped on this host is stale: it is taken over. If it was another user's, the open or save gives the warning
  `'<name>': its lock was left by <holder>, which has stopped; the lock is taken over`. An unreadable lock written in the last two seconds is live, with no holder
  named, and the file opens read-only; an older unreadable lock is taken over the same way.
- **Release.** The project's lock is removed when the project is replaced or closed, when a save moves it to
  another file, and when the process exits normally (`atexit`). The app closes the project (`project.close`) before it
  ends its backend, which on Windows is by force (T-326). A killed process leaves its lock behind, and the
  next opener takes it over. A release removes only the record it wrote: a record that another process put there is
  left alone.
- **One process, one editor.** A second open of the same file in the same process is read-only too, because the
  record names the same process as live. Reopening the file the session already edits releases its lock first, so
  that open is editable.
- **Save to another file.** A save to a path whose lock a live process holds is refused with `E_BAD_PARAMS`, and
  nothing is written. A save to the project's own file, while the project is read-only, is refused with
  `E_READ_ONLY`; a Save As to another path is not (see above).

## A file replaced on disk (T-342)

The lock keeps other Builders away, not other programs. A session keeps a stamp of its file: the size, the time, the
file id and the SHA-256, taken before an open reads the file, and of the finished temporary file at a save.

- **The look.** When size, time and file id are those of the stamp, the file is the same and is not read. Otherwise its
  content is hashed, and the same content is still the same file. A missing file is no other file.
- **A save** to the project's own file looks when it starts and right before each attempt of the rename. Another content
  refuses it with `E_FILE_REPLACED` (key `project.file_replaced`, values `name` and `found`, the SHA-256 of that
  content); nothing is written, and the project stays unsaved. A missing file is written again.
- **Overwriting.** `overwrite` with the value of `found` replaces that content and no other: a file that was replaced once
  more is refused with its own `found`.
- **`project.file_state`** answers the same question without a save. The app asks it when its window gets the focus back.

A program that replaces the file while it is open therefore loses nothing by itself: the user is asked. It is still better
to wait until the lock is gone.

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
| open: schema newer than this version | `'<name>' was made by a newer COYPU Builder (schema <n>, this version reads up to 3)` |
| open: a schema-2 table or project column missing | `'<name>' is damaged: table '<table>' is missing`, or `'<name>' is damaged: column 'project.<column>' is missing` |
| open: no variant preferred, or more than one (`variant`) | `'<name>' is damaged in table 'variant': exactly one variant must be preferred` |
| save: a document with no preferred variant | `could not save: exactly one variant must be preferred` (nothing is written) |
| change in a read-only project (any mutating method but `session.hello`, `project.new`, `project.open`; a Save As to another path excepted) | `E_READ_ONLY`, `'<name>' is open read-only: <why>, so '<method>' is refused`, where `<why>` is `<holder> holds its lock`, `its lock is being written by another process`, `this folder cannot be written`, or `it was opened for reading` |
| save to the project's own file, which another program replaced | `E_FILE_REPLACED`, `'<name>' was replaced on disk while it was open, so nothing was saved; save under another name, or overwrite the new file` (nothing is written) |
| save to a file another live process is editing | `E_BAD_PARAMS`, `could not save '<name>': it is open for editing by <holder>` (nothing is written) |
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
| open: a migration step fails, or the schema has no step | `could not upgrade '<name>' to this version (step <n>): <reason>. The file was not changed.` |
| open: a source's file rows do not match its origin (name, SHA-256 or count) | `'<name>' is damaged in table 'source_file': the files do not match the source's origin` |
| open: a row's SHA-256 does not match the bytes stored | `'<name>' is damaged in table 'source_file': the stored bytes of file <n> do not match its SHA-256` |
| open: a blob whose size differs from its row | `'<name>' is damaged in table 'source_file': file <n> is not the size its row records` |
| open: a companion not beside its input, or of a type the project does not read | `'<name>' is damaged in table 'source_file': a companion file does not sit beside its input file, or has a type the project does not read` |
| open: an input of a type the project does not read | `'<name>' is damaged in table 'source_file': a file has a type the project does not read` |
| open: a file name that is not one component | `'<name>' is damaged in table 'source_file': a file name is not usable` |
| open: more than 1,000 files in a source | `'<name>' is damaged in table 'source_file': a source holds more than 1000 files; refused` |
| open: more than 4 GiB of files in a source | `'<name>' is damaged in table 'source_file': a source holds more than 4 GiB of embedded bytes; refused` |
| open: more than 256 sources in a file | `'<name>' is damaged in table 'source_dataset': a project file holds at most 256 sources` |
| open: an input of a type off the allow-list, whose reader is not installed | `'<name>' needs the reader '<format_id>', which is not installed` (the source's name) |
| open: an input of a type off the allow-list and the reader's list | `'<name>' is damaged in table 'source_file': a file has a type the project does not read` |
| open: two files beside one input of the same type | `'<name>' is damaged in table 'source_file': two files beside an input file have the same type` |
| open: a snapshot's rows that are not its recorded bodies (count, order, digest or companion) | `'<name>' is damaged in table 'source_file': the bodies do not match the source's origin` |
| open: a fetch time this build does not accept (not text, not ISO 8601 UTC, naive, or more than a day ahead of the clock) | a warning, not a refusal: `the fetch time of '<name>' is not kept: it is not a time this build accepts`; the time reads as null |
| open: files of a source the file does not hold | `'<name>' is damaged in table 'source_file': a file belongs to a source the file does not hold` |
| open: a link that is not usable, or a linked file with a body | `'<name>' is damaged in table 'source_file': ...`, naming the row |
| open: file rows out of order, or a row not valid | `'<name>' is damaged in table 'source_file': the file rows are out of order` / `a file row is not valid` |
| save: a source over the caps (1,000 files, 4 GiB, or a file over 1,000,000,000 bytes) | `E_BAD_PARAMS`, `could not save: '<name>' is larger than a project file can hold (<limit>)`; nothing is written |
| save: more than 256 sources in the project | `E_BAD_PARAMS`, `could not save: a project file holds at most 256 sources`; nothing is written |
| record: a source listing more than 1,000 digests, or a source stored under another id | `E_INTERNAL`, `could not record the change: '<name>' lists more than 1000 digests` / `could not record the change: '<name>' is not stored under its own id`; nothing is recorded (T-166 B2: refused when the change is written, not at the save) |
| save: a non-finite `resolution_m` or `transformation_accuracy_m` | no error: the value is written as null |
| record: a lone surrogate in a name, key, note or file name | `E_INTERNAL`, `could not record the change: <field> holds a character the file cannot store` (the field, for example `a source's name`); nothing is recorded, and the project stays open (T-166 B2) |
| record: a working copy that changed since its import | `E_INTERNAL`, `could not record the change: '<name>' changed in the working store since it was imported, so it was not written` |
| import: a snapshot whose cached bodies are over the source cap | `E_BAD_PARAMS`, `could not import '<source>': its data in the download cache is larger than a source may hold` |
| open: a file row whose body the file does not hold | `'<name>' is damaged in table 'file_body': file <n> has no body in the file` |
| import: a copy that fails (for example, a full disk) | `E_BAD_PARAMS`, `could not copy '<name>' into the project's working store: <reason>` |
| import: an input whose extension is neither on the allow-list nor declared by its reader | `E_BAD_PARAMS`, `'<name>' is a type of file the project cannot hold, so it cannot be imported` |
| import: two files beside one input of the same type | `E_BAD_PARAMS`, `two files beside '<name>' have the same type, so they cannot be imported` |
| import: the group folder is held by another program | `E_BAD_PARAMS`, `could not copy into the project's working store: the folder is in use by another program` |
| import: a source over the caps | a warning, not a refusal: `'<name>' is larger than a project file can hold (<limit>), so the project cannot be saved with it` |
| import: a file GDAL lists beside an input that the table does not hold, or outside its folder | `E_BAD_PARAMS`, `'<file>' beside '<name>' changes how it is read, and a project file cannot hold it` |
| `context.override` for an object with no override, when the project already holds `MAX_OVERRIDE_ROWS` (100 000) | `E_BAD_PARAMS`, `the project holds 100000 context overrides, the most it keeps; clear one first`; nothing changes (T-156) |
| import: a file the raster driver refuses (for example, a VRT under a `.tif` name, or a GeoTIFF under a `.png` name) | `E_BAD_PARAMS`, `'<name>' is not a readable raster: <the library's reason>` (`image` for an image) |
| open: a working copy whose GDAL list holds a file the store does not hold beside it | a warning, the source unavailable: `'<name>' is not available: '<name>' lists a file beside it that the project does not hold` |
| import: an alias path over 259 characters on Windows | `E_BAD_PARAMS`, `'<name>' has too long a name for the project's working store` |
| open: a reader name over 80 characters or not printable | `'<name>' is damaged in table 'source_dataset': a reader name is not usable` |
| import: a file name that cannot be held (hidden, a device name, ending in a dot or a space) | `E_BAD_PARAMS`, `'<name>' cannot be held in a project file: <reason>` |
| inspect: a file whose type the project cannot hold | `E_BAD_PARAMS`, `'<name>' cannot be held in a project file: rename it to end in one of <the reader's suffixes>` |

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

## Sources

- **Edits.** A user may rename a source, and change a file source's attribution, licence and surface-model
  flag, and hide or show it (T-157). Each edit is saved and restored on open, as is a removed source (it has no
  rows). A provider source keeps the attribution, licence and surface-model flag its provider gives.
- **A file source** is saved with its `source_dataset` record and its `source_file` rows. On open, its files are
  extracted into the new store. When its stored reading matches (T-181, above), its payloads load from its
  products with no parse. Otherwise the reader runs again on the copies with the recorded settings, clip and
  licence, reconciled against the recorded objects. Matched keys keep their GUIDs, the dataset keeps its id,
  its `imported_at` and `tool_version` stay as recorded, and its `licence` and `attribution` are the recorded
  ones. The origin's paths are the file names, not the folders the session had.
- **A provider source** is saved with its record only, which holds its query. On open, the provider re-runs the
  query through the provider cache, and downloads again when the cache is missing. The re-run reconciles on the
  recorded objects, as a file source does.
- **A source that cannot be re-read** opens unavailable, with its record and payloads empty: a provider that
  cannot be reached, a reader that fails (for example, the `rasterio` extra is missing), or a clip naming an
  alignment the file does not hold. Its warning is `'<name>' is not available: <reason>`. The reason is the
  plain sentence the failure gave. An OS error gives its error text, and every working copy's path in the text is
  replaced by the name its file was imported with, so no folder of the user's machine reaches a warning (review
  decision 9). Such a source is listed by
  `source.list` with `available: false`, is left out of the terrain stack and the imagery stack, and is kept on
  the next save together with its files.
- **A source with no `source_file` rows** (a file from before Part A2) opens unavailable with the warning
  `'<name>': its files are not in this project file`. It is a warning, not a refusal.
- **Warnings.** A source's saved warnings are those of its import. The warnings an open raises (the stopgap
  above, "is not available", "the reader now reads N objects differently than when it was imported", "was read
  again" (T-181), and any
  warning the re-read gives) are never saved. Each open raises them again, and a warning the import already
  recorded is not repeated. `project.open` returns every warning the open raised, once.
- **Names.** A source's name is saved as shown in the Data sources list. Its default name is the file's stem, or,
  for several files from one folder, that folder's name (for example `DMR5G`). The user can change it, and a name
  that is visible to the user is not a hidden path (review decision 5).
- **Offline opening (F58).** A provider source is re-run when the file is opened. A file opened without the provider
  reachable therefore opens with that source unavailable, and it is restored by a later open with the provider
  reachable. Recorded as F58; not changed here.
- **Coverage.** A source's clip footprint is rebuilt from the file's alignments on open, so a corridor clip
  covers the same ground after a reopen.
- **Re-read differs.** When the re-read yields objects that are added, changed or removed, the source opens with
  them and the warning `'<name>': the reader now reads N objects differently than when it was imported`.
- **Context files re-read differently (T-156).** A context source (buildings, vegetation, water) whose re-read
  changes objects raises instead `'<name>' was read differently by this version: N added, N changed, N removed.
  See its changes in the Layers panel.` Its change report is stored and the project opens unsaved. An override on
  an object that is gone is dropped, and the report lists it as orphaned. Terrain, imagery and provider sources keep
  the warning above.

## Privacy

A project file is shared, so it names no folder on the user's machine. That covers `FileOrigin.paths` (names only),
`source_file.name`, every saved warning and any setting holding a path. The session keeps the full paths.
The privacy test imports from a folder with a distinctive name, saves, and checks that the file's bytes, as UTF-8
and as UTF-16-LE, contain neither that folder's name, nor the temporary folder, nor the working store's folder.
A reason given on open names each working copy by the file's recorded name, so neither the store's folder nor a
copy's path appears in a warning, a refusal or a save error. The copy's path is replaced in each form a message can
take: as written, with doubled backslashes (the form `OSError.__str__` gives), with forward slashes, in any letter
case, and as its resolved form. The store's folder is replaced the same way. The import's reader failure, and the
open's refusal, are scrubbed the same way (re-review item 4).

## Test seams

- `coypub._insert` is a test seam: the atomic-save test replaces it to fail part way through a write. It is not
  part of the contract.
- `store.stores_root` is replaced by the test suite's autouse fixture, so no test writes to the user's cache.
- `store._remove_tree` is the one deletion a test holds or fails; `store.CHUNK` is set small where a test streams
  many chunks; the caps (`store.MAX_FILES_PER_SOURCE`, `MAX_SOURCE_BYTES`, `MAX_EMBEDDED_BYTES`) are patched only
  by tests that cannot wait for the real sizes.

## Security

- Nothing in a file is executed or imported. Type tags come from the closed registry, and no stored string is
  used as a path, except a linked file's link after the checks in [references.md](references.md).
- Blobs are restricted to the closed dtype set, their shapes are checked in Python integers, and their byte
  counts must match.
- Opening a file never modifies it.
- A file's embedded bytes are checked against their SHA-256 on open and on save, and the caps above bound how much
  a crafted file can make the reader store.
- A file import copies its inputs into the store, and reads only the copies.
