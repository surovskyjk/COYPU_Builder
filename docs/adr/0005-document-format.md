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
