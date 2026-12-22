# ADR 0009 — Context data import: explicit settings, stable identity, provenance

Status: accepted (2026-10-06)

## Context

Phase 1 M3 brings terrain and imagery; M5 brings buildings, vegetation and water bodies. Each arrives either
from a file the user supplies (a ČÚZK DMR 5G point cloud, a GeoTIFF, a LandXML surface, a building dataset)
or from a generic open-data provider that is low resolution but fast and available everywhere.

Files are often silent or wrong about their coordinate system. The first real sample, DMR 5G sheet KRAV82
(LAS 1.4, LASzip), carries no CRS record at all; its values are S-JTSK / Krovak East North only by inference
from their range. Imported objects must also stay traceable through their lifecycle: re-import of an updated
source, save and reopen, and IFC export in Phase 3.

## Decision

1. **Import is two steps: inspect, then import.** `inspect` reads a source cheaply and reports its format,
   declared CRS (or that none is declared), extent, counts and a proposed `ImportSettings`. The user confirms
   or overrides the settings, and `import` runs with exactly those. A source with no declared CRS and no
   user-supplied one is refused with a clear error, never guessed. An override of a declared CRS is recorded
   and reported.
2. **`ImportSettings` are explicit and stored with the result:** horizontal CRS (EPSG code or WKT), vertical
   CRS or datum, coordinate order and sign convention (the Křovák conventions of `io/landxml/dialects.py`
   apply to every format), linear unit, clip region (a corridor buffer in metres or a bounding box), point
   class filter for point clouds, display resolution and nodata handling. Reprojection to the project CRS goes
   through `domain/crs.py`; the transformation pyproj actually used, and its stated accuracy, are recorded. A
   confirmed `nodata` of a floating-point raster is recorded as cast to the raster's sample type (F51), the one
   allowed difference from running with exactly the confirmed settings.
3. **Identity.** Every imported object receives an `EntityId` (uuid4, as in ADR 0005 and
   `docs/data-contracts/entity-model.md`) at its first import. Every object belongs to a `SourceDataset`
   record, which has its own `EntityId` and holds the kind (terrain, imagery, buildings, vegetation, water),
   the origin (file path and content hash, or provider id and query), licence and attribution, the
   `ImportSettings`, the transformation used, the import time and the tool version. Each object stores its
   native source key: an OSM element id, a RÚIAN code, a file plus feature index, or a tile id.
4. **Re-import keeps GUIDs.** Re-importing a `SourceDataset` matches objects on their native key. Matched
   objects keep their GUID; unmatched ones are added or removed, and the import report lists added, changed and
   removed objects. GUIDs are never derived from source keys, because two projects or two design variants
   importing the same object must not collide when federated as IFC.
5. **Terrain has an analysis surface and a display surface.** The backend keeps the source surface as the
   truth for every ground query (sampling, cut/fill, draping): a TIN over the original points for point
   sources (DMR 5G, LandXML surfaces) and the native grid for raster sources, clipped to the corridor buffer.
   The client renders regular heightfield tiles with an LOD pyramid derived from it. Display tiles are never
   used for analysis.
6. **Sources layer by precedence.** Detailed user files take precedence over generic providers where both
   cover the ground, and the boundary between them is kept so the client can show which source applies where.
7. **Providers are interchangeable with files.** Generic open-data providers sit behind the same interface as
   file readers, fetch through the disk cache, are bounded to the corridor buffer and are never on the CI
   path. CI uses synthetic sources generated in code. Each provider's licence is verified in its task spec
   before it ships. Each provider also declares an https-only host allow-list. A URL taken from fetched
   content (a feed, a capabilities document) and every redirect hop must pass it before any request is sent,
   because fetched content is untrusted input that names further downloads. Network XML is parsed with
   `defusedxml`. T-139's ČÚZK client is the first provider to follow these rules.
8. **Source data stays outside the repository.** The project stores the `SourceDataset` record and a
   reference to the source, never the source data itself.
9. **Attribution is visible.** The client shows the attribution of every source contributing to the view.

## Consequences

- Import gains a confirmation step, but nothing lands in the wrong place silently.
- Persistence gains a `source_dataset` table in M4 (T-145). M5 brings ADR 0005's `entity` and `blob` tables
  forward for context features only; the track entity set still settles in Phase 2.
- Point clouds add `laspy` with a LAZ backend to the `gis` extra (ADR 0008). These readers, and M5's vector
  readers, are imported lazily inside their `io/` modules, like every other heavy optional dependency.
- Phase 3's IFC export carries these GUIDs as `GlobalId`s, so context objects keep one identity from import
  to export.

## Addendum (2026-11-26, T-137 C, F57): surface models are display terrain

Decision 5 holds, but its analysis surface is not one stack for every query.

- **The flag.** A terrain source can be a *surface model*: heights of treetops, rooftops and water surfaces,
  for example Copernicus GLO-30. It is marked by `ImportSettings.surface_model`, and a provider whose data is
  a surface model forces the flag.
- **Display.** Surface models take part in display, draping and the source map as before, under decision 6's
  precedence.
- **Earthworks.** Ground queries for earthworks use bare ground only: `TerrainStack.heights_and_source(...,
  bare_ground=True)`. A station that only a surface model covers has no ground for cut and fill, and is marked
  as such: `alignment.ground_profile` flags 1 + 8.

## Addendum (2026-12-03, T-157): hidden sources, and what a user may edit

Decisions 6 and 9 hold. The Layers and Inspector panels (T-142, T-143) need two more rules.

- **A hidden source is out of every result, not only out of the picture.** A source keeps a `shown` flag,
  saved in the project file and true by default. A hidden terrain source takes no part in the display tiles,
  the source map, the seam warnings or any ground query (`alignment.ground_profile`, earthworks). The sources
  below it answer instead, under decision 6's precedence. A hidden imagery source takes no part in draping.
  So what the 3D view shows and what the Profile tab measures always come from the same sources. Under
  decision 9, a hidden source contributes nothing to the view, so `imagery.tiles` lists no attribution or
  notice for it. Hiding a source changes the project, so it marks the project unsaved, and a re-import keeps
  the flag. It is never a reason to drop the source's data.
- **A user may edit a source's name, a file source's attribution and licence, and a terrain file source's
  surface-model flag.** For a source fetched from a provider, those three come from the provider: its licence terms set the
  attribution and licence, and its data decides whether it is a surface model. The backend refuses to change
  them, and `source.list` names them in each summary's `read_only`. Nothing geometric is editable: not the
  settings an import used, not the CRS, not the clip.
- **Edits are metadata unless they change what is measured.** A new name, attribution or licence gives no
  new terrain or imagery revision, so nothing is rebuilt or streamed again. Hiding, showing or removing a
  terrain source, or changing its surface-model flag, gives a new terrain revision and with it a new
  imagery revision. Hiding, showing or removing an imagery source gives a new imagery revision only.

## Addendum (2026-12-07, T-154 C): a provider whose server the user chooses

Decision 7 gives each provider a fixed https-only host allow-list. The OpenStreetMap provider cannot have one:
the user may point it at any Overpass server (the user, 2026-12-06), and the public default is
`https://overpass-api.de/api/interpreter`. For that provider, the allow-list becomes a rule on the address.

- **The address rule.** Any https host is accepted. Plain http is accepted only for exactly `127.0.0.1`, a
  server on the user's own machine.
  - The address has no user information and no fragment, and is at most 2 048 characters long.
  - The rule is checked before every request and on every redirect hop. A redirect to another host must
    pass the same rule.
- **The address is a secret.** A server's address may carry a key, so:
  - it is kept in the user's settings on this computer, never in a project file, a source's saved query, a
    report, a cache index or a log;
  - messages and logs name it by scheme and host only;
  - the HTTP library's own debug logging is filtered so it cannot print the full address.
- **Being gentle with a public server.**
  - The provider asks the server's status before it queries.
  - It waits for a free slot, and retries 429, 502 and 503 on the shared schedule, honouring `Retry-After`.
  - It counts every request against the import's request budget.
- **Bounded reading.** The answers are untrusted XML: they are read with `defusedxml`, under the shared byte
  cap, with every element and every child counted against a cap.
- **The other providers keep their fixed allow-lists.**

## Addendum (2026-12-21, T-259): overlay imagery, and the cadastre's hosts

Decision 6 picks one imagery source per pixel: the finest first, then the newest. A map service that draws lines
on a transparent background, such as the ČÚZK cadastral map, would hide the orthophoto under it by that rule.
Such a source is an **overlay**.

- **The overlay rule.**
  - An overlay takes no part in the choice of decision 6. The opaque imagery is composed first, by that rule.
  - The overlays are then laid over it in the order the Layers panel lists them, the last on top.
  - Each pixel's weight is the overlay's alpha times its opacity. The opacity runs from 0 to 1; an overlay's
    default is 0.8 and other imagery's 1.
  - An overlay of opacity 0 is not drawn and sends no request. An overlay outside its scale range is not
    requested either, and says once per view at which scale it draws.
- **Opacity is a source setting.** It is stored with the source's settings in the project and changed with
  `source.update`, so the change is a command that undo reverses. It is part of the imagery fingerprint, so a
  changed opacity gives a new imagery revision, as hiding a source does.
- **The cadastre's hosts.**
  - The cadastral map WMS asks only `https://services.cuzk.gov.cz`, by its exact host and port 443.
  - The parcels WFS asks `services.cuzk.gov.cz` and its subdomains over https.
  - The GetMap address comes from the service's capabilities, so it is fetched content. It must pass the same
    allow-list before any GetMap is sent, and a descriptor that names another host is refused when it is read.
  - The capabilities are parsed with `defusedxml`, as decision 7 requires.
- **One CRS.** Both cadastre providers serve EPSG:5514 only. A project in another CRS is refused before any
  request, and the refusal names both systems.
