# T-154 — Open-data context providers: ČÚZK ZABAGED, ČÚZK buildings and OpenStreetMap

**Milestone:** P1.M5 (context models). **Depends on:** T-150 Parts A and B (the readers, `classify`), T-151
Part A (the floors rule), and T-150 Part C (the import dialog's kinds).

**Parts:**
- **A:** the shared fetch layer and ČÚZK ZABAGED (vegetation and water).
- **B:** ČÚZK buildings, through the INSPIRE BU WFS, with floors.
- **C:** OpenStreetMap through Overpass, and the client: the endpoint setting and the ODbL notes.

## Context

The user decided on 2026-12-04 that ČÚZK and OpenStreetMap come together, behind one provider interface.
Each source keeps its own licence and attribution, and OSM's share-alike terms are stated where a project that
holds OSM-derived features is saved or exported. On 2026-12-06 the user chose how Builder reaches OSM: the
public Overpass server, used gently, with the server changeable in Settings.

The facts below were checked on 2026-12-06 against the providers' own documentation. They are what the
architect's research found; where marked *to confirm*, the worker confirms them with the one live probe
allowed below.

- **ZABAGED** (CC BY 4.0) comes through a WFS 2.0.0:
  - `https://ags.cuzk.gov.cz/arcgis/services/ZABAGED_POLOHOPIS/MapServer/WFSServer`;
  - 1 000 features per request, with `startIndex` paging;
  - CRS `urn:ogc:def:crs:EPSG::5514` only;
  - the GeoJSON output is `outputFormat=GEOJSON`;
  - the axis order is *to confirm*.

  Its ATOM files cover the whole country, so they do not suit a corridor.
- **Buildings with floors** (CC BY 4.0, derived from RÚIAN) come through the INSPIRE BU WFS:
  - `https://services.cuzk.gov.cz/wfs/inspire-bu-wfs.asp`, WFS 2.0.0, GML 3.2.1 only;
  - at most 30 000 features and 10 000 ha per query, and no paging;
  - the types `bu:Building` and `bu:BuildingPart`;
  - the floor count and the footprint geometry are *to confirm*.

  ZABAGED's building outlines carry no height and no floors.
- **Overpass** (ODbL 1.0):
  - **The default server:** `https://overpass-api.de/api/interpreter`, whose operator asks for gentle
    use.
  - **Limits:** a request waits up to 15 s for a slot. A rate refusal is HTTP 429, and too few resources is
    HTTP 504. `/api/status` shows the free slots.
  - **The output:** `[out:xml]` with `(._; >;); out body qt;` gives a complete OSM XML graph in one output,
    nodes first, then ways, then relations.
  - **The editing API** (`api.openstreetmap.org`) must not be used for this.

## Preconditions

- **The provider interface** (`io/sources/registry.py: SourceProvider`): `inspect(query)` and
  `fetch(query, cache_dir) -> list[Path]`. The files then go through the readers.
- **`io/providers/cache.py`:**
  - `ProviderCache`, with its byte cap, verify and record;
  - `provider_cache_dir`;
  - `ensure_outside_repository`.
- **The ČÚZK terrain provider and the Copernicus provider** show the session, User-Agent, timeout and offline
  test patterns. Reuse them; do not copy them a third time (F49): move the shared parts into one module.
- **From T-150:** the GeoJSON reader (with a legacy `crs` member), the OSM XML reader with multipolygon
  assembly, `classify` with the schemes `none` and `osm`, and the limits.

## Deliverables

| Path | Part | Action |
|---|---|---|
| `backend/src/coypu_builder/io/providers/fetch.py` | A | new: one polite HTTP session, the User-Agent, timeouts, retry and backoff, a byte cap per response; the copies in the ČÚZK and Copernicus providers move here (F49) |
| `backend/src/coypu_builder/io/providers/tiling.py` | A | new: splitting a clip region into request boxes, halving a box on demand |
| `backend/src/coypu_builder/io/providers/wfs.py` | A | new: WFS 2.0 GetFeature with BBOX, paging, the GeoJSON or GML output into the cache |
| `backend/src/coypu_builder/io/providers/cuzk_zabaged.py` | A | new: the ZABAGED provider, for vegetation and water |
| `backend/src/coypu_builder/domain/context.py` | A | the `zabaged` scheme table |
| `backend/src/coypu_builder/io/vector/inspire_bu.py` | B | new: the INSPIRE BU GML reader (buildings, with floors) |
| `backend/src/coypu_builder/io/providers/cuzk_buildings.py` | B | new: the buildings provider |
| `backend/src/coypu_builder/io/providers/osm_overpass.py` | C | new: the Overpass provider, with the tile merge |
| `backend/src/coypu_builder/protocol/messages.py` | A, C | the providers' query fields, if the existing query DTO lacks them |
| `client/...` (the import dialog, Settings, the save path) | C | the providers in the online list, the Overpass server setting, the ODbL notes |
| `backend/tests/test_provider_*.py`, `client/tests/...` | A–C | new; offline fakes only |
| `docs/protocol/ipc.md` | A, C | regenerated, if the protocol changes |

## Contract

### The shared fetch layer (Part A)

- **The HTTP session** (`fetch.py`; a file name never contains "http", see Part A outcome):
  - **Identification:** `User-Agent: COYPU-Builder/<version> (<provider> client)`. It carries no user
    name, account, URL, path or e-mail (amended after Part A).
  - **Timeouts:** connect 10 s, read 60 s.
  - **The byte cap:** a response is refused above its cap (default 64 MiB), counted while it streams.
  - **Retries:** HTTP 429 and 503 are retried after 10 s, 30 s, then 60 s (or the `Retry-After` value when
    it is shorter than 120 s). A fourth refusal fails the fetch with a message that names the server and
    the status.
  - **One request at a time** per provider. No parallel downloads.
- **Tiling** (`tiling.py`):
  - The clip region's bounding box is cut into square boxes of a provider-given edge.
  - Boxes that do not intersect the clip polygon are dropped.
  - `halve(box)` gives four boxes, for a server that refuses a box as too large.
- **A fetch is bounded:**
  - at most `MAX_REQUESTS_PER_FETCH = 400` requests and `MAX_FETCH_BYTES = 1 GiB` per fetch;
  - the inspect step reports the box count and an estimate before anything is downloaded.
- **Caching.** Each response is stored in the provider's cache, keyed by a SHA-256 of the provider, the
  request URL and the parameters. A fetch reuses a verified cached response and never repeats an identical
  request. Only a new import or an explicit re-import fetches again.
- **No network on the CI path.** Every test uses a fake session or a local HTTP server on 127.0.0.1.

### ZABAGED (Part A)

- **The provider:**
  - `cuzk-zabaged`, "ČÚZK ZABAGED", kinds `vegetation` and `water`;
  - licence `CC BY 4.0`, attribution "© ČÚZK, ZABAGED®, CC BY 4.0".
- **The type names per kind:**
  - **vegetation:**
    - `Lesní_půda_se_stromy`;
    - `Lesní_půda_se_stromy_kategorizovaná__plocha_`;
    - `Lesní_půda_s_křovinatým_porostem`;
    - `Významný_nebo_osamělý_strom__lesík`;
    - `Liniová_vegetace`.
  - **water:** `Vodní_plocha` and `Vodní_tok`.

  They are data in the module; confirm them against the live GetCapabilities in the probe.
- **The requests.**
  - The boxes are 4 km.
  - One GetFeature per type and box: `outputFormat=GEOJSON`, `srsName=urn:ogc:def:crs:EPSG::5514`,
    `count=1000`, with `startIndex` paging until a short page.
  - Each page is one cached file. The provider writes the WFS type name into each feature's properties as
    `zabaged_type`.
- **The settings.** The suggested settings fix the CRS to EPSG:5514 and the axis order the probe confirms.
  The GeoJSON reader then never guesses.
- **The scheme `zabaged`** (`domain/context.py`, in the same table form as `osm`):

| Kind | `zabaged_type` | Subclass | Notes |
|---|---|---|---|
| vegetation | `Lesní_půda_se_stromy` | `wood` | |
| vegetation | `Lesní_půda_se_stromy_kategorizovaná__plocha_` | `wood` | `VYSKA_K` gives a `height` attribute: the middle of its class (≤ 2.5 → 2, 2.5–8 → 5, 8–20 → 14, > 20 → 24 m). `DRUH_K` gives `leaf_type` |
| vegetation | `Lesní_půda_s_křovinatým_porostem` | `scrub` | |
| vegetation | `Významný_nebo_osamělý_strom__lesík` | `tree` | |
| vegetation | `Liniová_vegetace` | `tree_row` | for `TYPVEG = S`; `Z` (a hedge) also maps to `tree_row` |
| water | `Vodní_plocha` | from `TYP_VP`, else `water` | the value mapped to `lake`, `pond` or `reservoir` |
| water | `Vodní_tok` | `stream` | |

- **Duplicates.** A feature that appears in two boxes keeps one copy, matched by its `FID_ZBG`, which is also
  its key: `zabaged:<type>:<FID_ZBG>`.

### Buildings (Part B)

- **The provider:**
  - `cuzk-buildings`, "ČÚZK buildings (RÚIAN, INSPIRE)", kind `buildings`;
  - licence `CC BY 4.0`, attribution "© ČÚZK, RÚIAN, CC BY 4.0".
- **The requests.**
  - The boxes are 2 km (400 ha, far under the 10 000 ha limit).
  - One GetFeature per box for `bu:Building` and `bu:BuildingPart`, in EPSG:5514, as GML 3.2.1.
  - A response holding 30 000 features is taken as cut off: the box is halved and fetched again.
- **The reader** (`inspire_bu`): it reads a building's footprint (a `gml:Polygon` or `gml:MultiSurface`) and
  its floor count.
  - **Streaming:** defusedxml iterparse, streaming, with DTDs and entities forbidden. Files above 1 GiB are
    refused.
  - **The floor count:**
    - it comes from the attribute the probe confirms, and is stored as the `floors` attribute, so T-151's
      FLOORS rule applies;
    - a `BuildingPart` with its own geometry is its own feature;
    - a `Building` without geometry takes the union of its parts' footprints and the highest floor count.
  - **A building with only a point geometry** is skipped, with a warning count.
  - **Keys** are the `gml:id`s, deduplicated across boxes.

### OpenStreetMap (Part C)

- **The provider:**
  - `osm-overpass`, "OpenStreetMap (Overpass)", kinds `buildings`, `vegetation` and `water`;
  - licence `ODbL 1.0`, attribution "© OpenStreetMap contributors", with
    `https://www.openstreetmap.org/copyright`.
- **The server** is the query's `endpoint`. The client sends the Settings value, whose default is
  `https://overpass-api.de/api/interpreter`. Any `https` URL is accepted; `http` only for `127.0.0.1`
  (tests and self-hosting).
- **Being gentle:**
  - **The status.** Before the first request of a fetch, `/api/status` is read where the server has it; the
    fetch waits for a free slot, at most 60 s.
  - **The boxes** are 3 km, requested one at a time, with the shared retry and backoff.
  - **On 504** or an Overpass runtime or memory error in the response, the box is halved, at most twice.
- **The query** for one box and kind, using T-150's `osm` table:

  ```
  [out:xml][timeout:120][maxsize:268435456][bbox:S,W,N,E];
  ( <one nwr[...] clause per tag rule of T-150's osm table for the kind> );
  (._; >;);
  out body qt;
  ```

  The bbox is in WGS 84, from the box's corners through pyproj, widened to contain the box.
- **The merge.** The box responses are merged into one `.osm` file, with elements deduplicated by type and
  id. The merge is streaming, with the same defusedxml rules, and writes all nodes first, then ways, then
  relations: T-150's reader refuses repeated ids and needs each node before the ways that name it (T-150 B,
  fix round 2). That one file goes through the OSM XML reader, so no way is counted twice.

### The client (Part C)

- **The import dialog.** The online list shows the three providers, each with its licence and attribution,
  under the kinds they offer.
- **Settings** gains "OpenStreetMap server (Overpass)": the URL, a Reset button, and one line saying that the
  public server is shared and should be used gently.
- **The ODbL notes.**
  - When a project holds an `osm-overpass` source, Save and Save As say once per session, in the status
    bar: "This project holds OpenStreetMap data (ODbL 1.0): if you share it, that part stays under the
    ODbL."
  - The envelope export says the same when the envelope's project holds one.
  - The Inspector shows each source's licence and attribution (it already does).

## Invariants

- **No network on the CI path.** Every test runs offline, against fakes or a local server.
- **The one live probe.** The worker may run one, by hand, before its tests:
  - at most 5 requests per service;
  - a small box around the public Kralupy fixture's area;
  - with the User-Agent above.

  It reports what it confirmed (the axis order, the type names, the floor attribute) and commits no response.
- **The coordinate-token rule.** Every coordinate passes through the reader's `CrsTransform`.
- **Untrusted input.** Server responses are untrusted input, under the same caps and parsers as files.
- **No secrets.** No API key and no account. A keyed Overpass URL the user enters is stored in the user's
  settings file, never in the project file or in logs.
- **Privacy.** Committed fixtures are synthetic. No real ZABAGED, RÚIAN or OSM response is committed.

## Acceptance criteria

**Part A**
1. **The shared HTTP layer:**
   - the User-Agent is sent;
   - 429 is retried after the backoff (with a fake clock), then failed with the named status;
   - the byte cap stops a stream.

   The ČÚZK and Copernicus providers use it, and their tests still pass.
2. **Tiling.** A clip polygon along a 20 km line gives only the boxes that touch it. `halve` gives four
   boxes covering the original.
3. **WFS paging.** A local fake WFS with 2 500 features answers in three pages, all fetched. A second fetch
   hits the cache with no request.
4. **ZABAGED.**
   - A fake response per type imports as vegetation and water, with the subclasses of the table.
   - `VYSKA_K` gives the height attribute.
   - A feature duplicated across two boxes is imported once.
5. **Bounds.** A fetch that would exceed `MAX_REQUESTS_PER_FETCH` is refused at the inspect step, with the
   count.

**Part B**
1. A synthetic INSPIRE BU response, modelled on the schema with the attribute names the probe confirmed,
   gives footprints with `floors`, a building assembled from two parts, and a point-only building skipped.
2. A response with 30 000 features halves its box.
3. A DTD in a response is refused.
4. **End to end,** with T-151's FLOORS rule: a building of 4 floors gets 12 m and `floors`.

**Part C**
1. **The query** for each kind matches the `osm` table, and its bbox contains the box.
2. **Gentle use**, against a fake server: a 504 halves the box; a 429 backs off; status is read first.
3. **The merge.** Two boxes sharing a way and a multipolygon give one of each after the merge and the read.
4. **The client.**
   - The Overpass server setting persists and is sent with the query.
   - Saving a project with an OSM source shows the ODbL note once.
   - Tests use real input: click, type, save.
5. **Suites.** Both backend suites pass; the client suite runs isolated, with executed equal to declared and 0
   orphans.

## Out of scope

- **The re-import report and offline open from the stored features:** T-156.
- **The 3D display:** T-155.
- **OSM PBF and Geofabrik extracts.** A user can import a BBBike OSM XML or GeoPackage extract as a file
  (T-150).
- **ZABAGED's other classes,** such as roads or rail: not context objects in Phase 1.

## Verification

- **The backend,** from `backend/`:
  - `uv sync --extra gis --extra mcp`, then `uv run pytest -q -p no:cacheprovider`;
  - `uv sync --extra gis`, then the same suite;
  - re-sync with both extras;
  - ruff;
  - `gen_protocol_docs --check`;
  - `make_golden.py` with no change.
- **The client (Part C):** the full suite, with `LOCALAPPDATA` in scratch, `UV_CACHE_DIR` from
  `uv cache dir`, and `uv`'s folder on `PATH` (F73).

## Report back

- Deviations first, each with its reason.
- **What the live probe confirmed,** with the request count.
- The files changed.
- Each acceptance criterion with its test name.
- The test counts.
- **A mutation list,** each restored with a matching SHA-256 and with the test that fails:
  - the backoff;
  - the byte cap;
  - the paging stop;
  - the duplicate removal;
  - the box halving;
  - the scheme table;
  - the merge;
  - the ODbL note.

## Part A outcome and fix round 1 (architect, 2026-12-06)

The worker's report: 69 new tests, 1930 passed with both extras and 1842 with `gis` only, six of six
mutations killed. The live probe made 5 requests to `ags.cuzk.gov.cz` and confirmed:

- **Type names** carry the prefix `ZABAGED_POLOHOPIS:`. The provider sends the prefixed name; `zabaged_type`
  keeps the local name.
- **Axis order:** positions are (E, N) with negative values, the EPSG:5514 authority order. So
  `coordinate_order = "EN"` and no sign flip.
- **Attribute names** differ in case between types (`FID_ZBG`, `fid_zbg`). The provider upper-cases every
  name before writing.
- **`TYP_VP`** is `TYP_VP_K` (a code) plus `TYP_VP_P` (text). Lakes, ponds and reservoirs are matched on the
  text; the rest stays `water`. Only code 9 was observed.
- **`TYPVEG`** is `TYPVEG_K`; `S` is a tree row.
- **`VYSKA_K`** holds a height class, 1 to 4, not metres. The classes map to the middle of their ranges:
  1 → 2 m (inferred, not observed), 2 → 5 m, 3 → 14 m, 4 → 24 m. `DRUH_K`: `L` broadleaf, `J` conifer,
  `S` mixed.
- **Feature ids** are `zabaged:<type>:<FID_ZBG>`, de-duplicated per type across boxes.

Accepted deviations: `ProviderContext` gains `kind` and `attribute_scheme`, so the import uses the provider's
scheme; the ČÚZK ATOM and Copernicus clients moved onto the shared layer with their names, timeouts and
retry policies kept (F49); `test_terrain_providers` expects five providers.

Fix round 1 decisions, binding:

1. **No file name contains "http".** One of the privacy rules in `.gitignore` matches it on Windows, where
   git ignores case, and the privacy rules stay absolute. So `io/providers/http.py` becomes `fetch.py` and
   `tests/test_provider_http.py` becomes `test_provider_fetch.py`. No file is added with `-f`, and every
   delta path passes `git check-ignore`.
2. **The User-Agent** names the application and the provider, not the repository: the repository URL holds
   the owner's account name. `COYPU-Builder/<version> (<provider> client)`, as the ATOM, WMTS and
   Copernicus clients already send. A test asserts that it holds no `/` after the version, no `@` and no
   `github`. Adding a contact URL later is the user's decision.
3. **Paging is not confirmed.** In the probe, `startIndex=2` with `count=2` returned no features from a box
   that holds 3. Re-probe with at most 8 requests, one at a time and at least 2 s apart, in the same box:
   - `resultType=hits`;
   - `count=2` with `startIndex` 0, 1 and 2;
   - the same with `sortBy` on the id field.

   Keep paging only if the pages are disjoint and together give every feature. Otherwise drop paging: a
   box whose answer reaches `count` is halved, at most 3 times, and a box still full at the last level fails
   the import with a message naming the type and the box. Report what the probe showed and which design
   the code now uses.
