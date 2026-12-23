# ADR 0005 — `.coypub` SQLite document with an IFC 4.3 mapping layer

Status: accepted (2026-09-06)

## Decision

- The native project is one SQLite file (`.coypub`, WAL mode): `project` (metadata, CRS, base point,
  schema_version), `entity` (GUID-keyed, kind, parent, WBS, mode, JSON props), `blob` (typed numpy buffers),
  `alignment_geometry`, `lrs_anchor`, `layer`, `run`, `wbs`, `ifc_map`, `history` (undo journal).
- Plain `sqlite3` with a repository layer; migrations are explicit scripts keyed by `schema_version`.
- IFC 4.3 is a first-class import/export **mapping** (every entity declares its IFC class and property sets;
  GUIDs map to IFC GlobalIds via `ifcopenshell.guid.compress`), not the in-memory model.

## Alternatives rejected

- Native IFC (Bonsai-style): lossless by construction but slow for interactive edits and cannot hold GIS
  layers, playback runs or catalogue state.
- ZIP + JSON like COYPU's `.coypu`: whole-file rewrites; the Kralupy sample is already 9 MB of JSON.

## Addendum (2026-11-27, T-145): the first, partial schema

- **Whole-file saves.** M4 saves a whole file atomically: it writes a temporary file in rollback-journal
  mode, then replaces the target. WAL comes with Phase 2's incremental saves.
- **Five tables.** The partial schema is `project`, `entity` (with JSON `data`), `blob`, `source_dataset`
  and `source_file`. The dedicated `alignment_geometry`, `run`, `layer`, `history`, `wbs` and `ifc_map`
  tables arrive through migrations when their features do.
- **Embedded files.** Imported files are embedded as `source_file` rows, and re-read with the recorded
  settings on open (the user's decision, ROADMAP M4). Online sources store their query only.
- **A closed codec.** Domain values are stored by a codec with a closed type registry. A project file never
  names a class to import.

## Addendum (2026-12-23, T-302): an open never changes the ground under the volumes

- **The files the import read come first.** An open takes an online terrain from the provider's cache when it
  still holds every file with its recorded SHA-256, and then sends no request. Before, it asked the service
  first, whose new edition replaced both the terrain and the cached files.
- **Other heights are not the project's.** When the files must be fetched and their content differs, the source
  opens unavailable with that reason, and a save keeps its record as it was read. Only a re-import takes the new
  heights.
- **No earthworks on what is left.** While a shown terrain source is not available, a corridor is built on no
  ground and is `stale` with `stale_reason`, so the quantities, the checks and the exports take no volume from
  it. Hiding the source is the user's choice to work on the other terrain.
