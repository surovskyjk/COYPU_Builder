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

## Part A review (Sonnet, 2026-12-06): FAIL, and the decisions for fix round 2

The review confirmed the design. Halving a full box is right: the server returns exactly the requested
1 000 features when there are more, paging has no stable sort, and features that straddle box edges are
de-duplicated. The gates are moved verbatim and none is wider. 39 of 49 mutations were killed. One live
request was made. The decisions below are binding.

1. **B1, the byte cap (blocker).** The WFS answer is read with `stream=False`, so the whole body, inflated
   from gzip, is in memory before the cap is checked. `busy_server_get` gains `stream`, and `wfs.fetch_page`
   passes `stream=True`. A test with a fake session asserts that `stream` is true and that a lowered cap
   stops the read.
2. **S1, `leaf_type`.** `DRUH_K` `J` gives `needleleaved`, the OSM value T-152 reads; `L` gives
   `broadleaved` and `S` gives `mixed`.
3. **S2, the kind at inspect.** For a provider, `import.inspect`'s `kind` is no longer ignored. It reaches
   `ProviderContext.kind`, and the request estimate and the budget check are for that kind.
   `InspectReport.kind` echoes it.
   - Without a kind, inspect estimates each kind separately. It refuses only when no kind fits, and its
     warning gives the request count of each.
   - Update the parameter's comment and regenerate the protocol docs.
   - Part C's import dialog lets the user choose between vegetation and water for this provider, and sends
     the kind.
4. **S3, empty types.** A type with no features writes no file, unless every type is empty. A routine
   import shows no hash-named warning.
5. **S4, refreshing.**
   - A cached page records when it was fetched.
   - A new import reuses pages younger than `PAGE_MAX_AGE_DAYS = 30`.
   - An explicit re-import (the runner's `previous`) fetches every page again and replaces it.
   - `ProviderContext` gains `refresh: bool`.
6. **S5, the grid bound.** `tiling.grid` counts `columns × rows` before it loops. Above
   `MAX_GRID_BOXES = 10_000`, it refuses with a message that names the limit. No plan that large could fit
   the request budget.
7. **S6, test gaps.** Each of the ten surviving mutations gets a killing test:
   - a real `requests` session does not follow redirects itself;
   - the timeout reaches `session.request`;
   - the byte cap and the byte budget on the WFS path;
   - `Retry-After` at exactly 120 s;
   - the inspect boundary at exactly 400;
   - the provider's request budget;
   - `přehrad`;
   - an import with default `ImportSettings()` that relies on the written `crs` member;
   - the provider's User-Agent on the wire.
8. **Smaller fixes.**
   - `Retry-After` is read only when it is ASCII decimal. It replaces the scheduled delay only within
     [2, 120) s; any other value keeps the schedule.
   - A page with `NaN` or `Infinity` is refused before it is cached.
   - One fetch at a time per provider: a module lock around the provider's fetch, since imports run in
     worker threads.
   - A response read has a total deadline, `READ_DEADLINE_S = 300`, as well as the 60 s read timeout.
   - The "still full" refusal adds its remedy: "import a narrower clip".
   - Boxes lie on a fixed lattice in EPSG:5514, at multiples of the box edge from 0, so similar clips share
     cached pages.
   - Water areas: `TYP_VP_K` 2 gives `pond` and 3 gives `lake`. The text rules stay as the fallback. A
     settling basin (`sedimentační nádrž`) is `water`, not `reservoir`.
   - The `providers/__init__.py` docstring is corrected.
   - `VYSKA_K` class 1 is now observed ("do 2,5 m"): its mapping to 2 m stands.

Out of this round: the WMTS client keeps its own URL check, so F49 is not finished for imagery. It moves to
the shared check in a later change.

## Part A fix round 2, re-review (Sonnet, 2026-12-07): PASS WITH FINDINGS, and the decisions for fix round 3

B1 is fixed and decisions 1 to 8 are met. The client's peak memory now stays at about 123 MiB for a 200 MiB
body and for a 600 MiB gzip bomb; before, it grew with the body to 1.2 GiB. All ten earlier survivors are
killed. Rounds 0 to 2 are committed. Round 3 fixes three small defects and pins what the mutations left
open.

1. **The read deadline stops a trickle.**
   - `read_capped` reads with `response.raw.read1(READ_CHUNK, decode_content=True)`, not `iter_content`, so
     the deadline is checked after every partial read.
   - Before, a body with a `Content-Length` that dripped one byte at a time blocked inside one 8 KiB yield,
     while holding the provider lock.
   - **The test.** A loopback server in a separate process drips one byte every 0.1 s. With
     `READ_DEADLINE_S` lowered to 1 s, both the `Content-Length` body and the chunked body are refused within
     2 s.
2. **`Retry-After`.** A value longer than 3 characters is `None` before `int()` is called, so 4 301 digits no
   longer raise.
3. **Non-finite numbers.**
   - A `parse_float` hook, or a check after parsing, refuses any non-finite coordinate or number: `1e999`
     as well as the `NaN` and `Infinity` tokens.
   - The refusal is an `HttpError`, raised before `write_atomic`, so a poisoned page is never cached.
4. **Freshness.**
   - A `fetched_at` without a time zone is read as UTC.
   - A `fetched_at` more than one day in the future is stale.
   - A date the code cannot parse is stale.
5. **A failed refresh keeps the old page.** Do not unlink before the request. `write_atomic` already replaces
   the page atomically, so a failed refresh leaves the previous page for the next attempt, and the import
   still fails with its error.
6. **Tests for the survivors:**
   - R4 and R5: pages at 29 and at 31 days;
   - K2: `import.inspect` with a provider and a kind, through the handler;
   - T8: the grid bound comes before any box is built (`clip=object()` with bounds over the limit);
   - L3: the Copernicus lock allows one fetch at a time;
   - R7: an `os.replace` that fails leaves no temp file and the old page intact.
7. **Comments.**
   - The `READ_CHUNK` comment no longer says it bounds gzip inflation. The streaming byte cap does that.
   - The `providers/__init__.py` docstring credits DMP 1G to T-151.
8. **Recorded, not changed:**
   - The features file is keyed by the boxes, not by their content. A refresh rewrites it in place, and two
     sources with the same clip share it. T-156's offline open must know this.
   - An import that waits for the provider lock holds a worker thread and a gate slot, with no status. That
     is accepted for Phase 1.

## Part A fix round 3, outcome (architect, 2026-12-07), and the decisions for fix round 4

Round 3 meets items 1 to 8, the 7 mutations are killed, and the full suite passes: 2 346 passed. The architect
checked the delta. It changes no allow-list, no scheme and not the User-Agent.

The round left three loose ends, all in the same area: a slow body read holds the provider lock. Round 4 closes
them.

1. **The deadline is checked per raw read, also for compressed bodies.**
   - `read1(decode_content=True)` loops inside urllib3 until it has decoded output. A gzip body that trickles
     in without yielding output therefore blocks inside one call, and the deadline is never checked.
   - **The fix:**
     - send `Accept-Encoding: gzip, deflate` explicitly;
     - read the raw bytes with `read1(READ_CHUNK, decode_content=False)`;
     - inflate them yourself with `zlib.decompressobj(wbits=47)`, which detects gzip or zlib;
     - pass `max_length`, so that one step never inflates past the remaining byte cap;
     - refuse any other `Content-Encoding` with an `HttpError` that names it.
   - The deadline is checked after every raw read, and the cap after every inflate step.
   - **Tests:**
     - a gzip body trickled one raw byte every 0.1 s is refused by the deadline within 2 s;
     - a gzip bomb is still refused at the cap, with peak memory as in round 2;
     - an unknown `Content-Encoding` is refused by name;
     - a normal gzip page and a normal identity page read back unchanged.
2. **Copernicus reads through the same function.**
   - Its own 64 KiB `iter_content` loop has no read deadline, so it can hold the provider lock on a trickle.
   - Its body goes through `read_capped`, or a shared helper, with the same deadline and byte cap.
   - **The test:** a trickled Copernicus tile is refused within 2 s, with the deadline lowered.
3. **The trickle tests must catch the old code.**
   - On this Windows loopback, the real-process chunked test passes with `iter_content` restored (M1).
   - Show that the in-process `Content-Length` test fails under M1. If it does not, make it fail: for example,
     a body shorter than `READ_CHUNK` that trickles, which `iter_content` waits on to the end.
   - Keep the real-process chunked test as an end-to-end check.
4. **Mutation-check the tests that were not:**
   - K2: `import.inspect` ignores the kind;
   - T8: the box limit is checked after the boxes are built;
   - L3: the Copernicus lock is removed.
   Report each as killed. If one survives, strengthen its test.
5. **Recorded, not changed:** the features file is keyed by the boxes (round 3, item 8).

## Part B launch notes (architect, 2026-12-07)

The binding spec is `docs/tasks/task_154_providers.md` in the main tree:
- the Context bullet on the INSPIRE BU WFS;
- the Contract section "Buildings (Part B)";
- the Invariants (the one live probe);
- the Part B acceptance criteria 1–4;
- the Report back section.

These notes add what Part A and T-151 B taught.

1. **Reuse, do not copy.**
   - INSPIRE BU is GML 3.2.1, the same GML as CityGML. The reader `io/vector/inspire_bu.py` reuses T-151 B's
     GML machinery from `citygml.py` and `packed.py`: the `srsName` forms and the axis order, `posList` and
     `pos`, the per-feature and total vertex budgets counted before expansion, the degenerate-ring rule, the
     cooperative deadline, and the streaming clear (`del parent[:]` when no building is open).
   - If a helper is private, make it shared with the smallest change, and name it in the report.
2. **The footprint limits are T-151 B's:** `MAX_FOOTPRINT_PARTS = 700`, and `MAX_TRIANGULATE_VERTICES = 3 000`
   closed coordinates. A building over either is skipped and counted, with the file named in the warning.
3. **Parsing goes through `parse_once` and `run_parse`,** as CityGML does. A response over 8 MiB is parsed in
   the child process (F75).
4. **The fetch goes through `fetch.py`:**
   - the session and the User-Agent;
   - `iter_capped` and `read_capped`, with the read deadline and the inflate cap;
   - the 429/503 backoff;
   - one request at a time;
   - the page cache with `write_atomic`.
   No module or file name contains "http": a privacy rule in `.gitignore` matches it.
5. **The host.** The provider allows exactly `https://services.cuzk.gov.cz` (`ALLOWED_SCHEMES = ("https",)` and
   `ALLOWED_HOSTS = ("services.cuzk.gov.cz",)`), checked with `fetch.check_url` before every request. That is
   a new allow-list entry: the report names it.
6. **The requests.**
   - The boxes are 2 km, on the `tiling.py` lattice.
   - One GetFeature per box for `bu:Building` and `bu:BuildingPart`, in EPSG:5514, as GML 3.2.1.
   - A response that holds 30 000 features is taken as cut off: the box is halved with `halve`, within
     `MAX_REQUESTS_PER_FETCH`.
   - Each response is one cached file.
7. **The one live probe,** run by hand before the tests:
   - at most 5 requests in all;
   - a small box, at most 500 m, around the public Kralupy fixture's area;
   - with the provider's User-Agent.
   - **Confirm:**
     - the floor-count element;
     - the footprint geometry's element and form;
     - how a `BuildingPart` refers to its `Building`;
     - the axis order;
     - whether the server sends gzip.
   - Write no response into the repository or the scratch tests. The synthetic fixtures are modelled on the
     schema with the confirmed names.
8. **Keys and duplicates.** The key is `cuzk-buildings:<gml:id>`, deduplicated across boxes.
9. **Inspect** reports the box count and the request estimate before any download, as ZABAGED's does.
10. **Tests:**
    - each Part B acceptance criterion;
    - the mutations in Report back: the box halving, the duplicate removal, the floors attribute, the parts
      union and the highest floor count, the point-only skip, the DTD refusal, and the host check;
    - a hostile response: a DTD; an entity; a 1e6-vertex `posList`; a building with 701 parts; a response
      that trickles in. Each is refused or skipped with a named reason.

## Part B round 0, decisions (architect, 2026-12-07)

1. **Parts replace their building (amends AC1).** A building with parts was drawn twice: each `bu:BuildingPart`
   with its own polygon, and also the union of those parts under the Building's key. The two shapes coincide, and
   the union at the highest floor count hides the lower parts inside one block. The rule is now:
   - A BuildingPart with its own footprint is a feature, keyed by its own `gml:id`, with its own floor count.
     A part with no floor count takes the floor count of the Building whose `parts` link names it (the highest,
     if several Buildings name it). The part's attributes carry `building`, the naming Building's `gml:id`, when
     one is known.
   - A Building is a feature only when none of the parts its links name was drawn from the same answer: with
     its own footprint, it is drawn as before. If one of its named parts was drawn, the Building is not drawn,
     whether or not it has a footprint of its own. The parts carry the stepped heights; the block hides nothing.
   - A Building with no footprint of its own and no drawn part is skipped and counted, as before.
   - The union path goes. AC1's "two-part building assembled from its parts with the highest floor count"
     becomes: "a building of two parts is drawn as its two parts, each at its own floor count; a part with none
     takes its building's; the building itself is not drawn".
   - Box edges: a Building that intersects a box is returned with the parts that intersect the same box, so
     each answer decides alone. The remaining edge is a Building whose own footprint reaches into a box that
     none of its parts reaches. That happens only when the parts do not tile the building. It is documented in
     the reader's docstring, not resolved across answers.

2. **One more probe, at most 3 requests.** Round 0 found 0 of 332 `parts` links naming a BuildingPart `gml:id`
   in the same answer. The cause was a flaw in the probe's own analysis (its keys were lowercased), not
   confirmed data. Rule 1 depends on the links resolving, so the fix round confirms them:
   - Host: `https://services.cuzk.gov.cz` only, with the provider's User-Agent and generic parameters.
   - Requests: at most 3, sequential, each a box of 500 m or less. Use the same area as before, or the centre
     of the same town, where buildings with parts are likelier.
   - Report counts only:
     - Buildings with links, and links that resolve to a BuildingPart `gml:id` in the same answer;
     - the exact form of the link (which query key or fragment carries the id, and how it maps to `gml:id`),
       described generically, with no copied identifiers;
     - Buildings with a polygon, and point-only ones;
     - features with a non-nil `numberOfFloorsAboveGround`.
   - If the observed form differs from what the reader parses, adapt the reader to it. Cover the form with a
     synthetic fixture that has invented ids.
   - No answer body goes into the repo or the report. Delete the scratch copies when the round ends.

3. **Floors are mostly nil.** Every sampled building of round 0 had no floor count. That is a property of the
   data, not a defect. The height chain (T-151) then falls back to DMP 1G − DMR 5G, then to 9 m. The provider's
   description and the task notes say so. ČÚZK's value here is its footprints.

4. **One dedup mechanism.** `_fetch` keeps a building seen in two boxes once, first seen wins, through one
   mechanism, documented. The redundant `if key not in features` guard and the dict keying are not both kept,
   so that the duplicate-removal mutation (M2) targets that one line.

5. **Docstrings reflowed.** The module docstrings of `cuzk_buildings.py` and `inspire_bu.py`, and some
   comments in other new or changed files, were wrapped mid-sentence: a line of 100 or more characters, then a
   line of one to three words, then the next line. Reflow them to the 110-character limit. Check every file of
   the round.

## Part B review (Sonnet, 2026-12-07): FAIL, and the decisions for fix round 1

The review found the acceptance criteria met and the host gate sound on every request. The `gml.py` refactor
is identical to the originals, ZABAGED is unchanged, and the full suite is green (2 460 passed).

It fails on one blocker: **an answer the reader would refuse is cached** (B1). It also found seven should-fix
issues. Of the reviewer's 36 mutations, 22 survive; 2 of those are equivalent.

Fix round 1 carries:
- the round-0 decisions (`t154b_r0_decisions.md`), amended below;
- these findings.

### The round-0 decisions, amended

1. **Parts replace their building.**
   - **The remainder.**
     - When a Building's named parts are drawn, the Building is drawn as its own footprint minus the union of
       those parts, if the remainder is over 1 m² and over 5 % of the footprint. Otherwise it is not drawn.
     - So a building with one annex keeps its main body, and a building tiled by parts disappears behind
       them.
     - The difference runs on footprints already within the T-151 B limits, and is guarded like `_shape`: a
       GEOS failure skips the remainder and counts it.
   - **The attribute is `building_id`,** not `building`. `building` is the OSM tag that the `osm` scheme reads
     as the subclass.
   - **Not skipped.** A Building that its drawn parts represent is not counted as skipped, whether it is
     point-only or has a footprint. One line in the messages counts "N buildings drawn as their parts".
   - **Resolve at the end of the answer.**
     - A Building can come before or after its parts. Test both orders.
     - The reader keeps the links of every Building and the set of drawn part keys.
     - `_Pending`, `_Shape.polygons` and the union path go.
   - **Box edges.** A building drawn whole in one answer and by its parts in another stays a documented edge,
     for buildings whose parts do not tile them. It is not resolved across answers in this round. The probe
     (item 2) tells whether the edge matters.
   - **Tests:**
     - a part takes its Building's floors;
     - the highest floor count wins when two Buildings name one part;
     - a Building whose only named part was skipped as degenerate is drawn whole;
     - a link to an absent part leaves the Building drawn whole;
     - a Building with one annex part keeps its remainder.
2. **The probe, at most 3 requests**, to `https://services.cuzk.gov.cz`, with the provider's User-Agent and
   generic parameters, sequential:
   1. **A dense box of 500 m or less, with no `count`.** Confirm:
      - that the links resolve, and their exact form;
      - whether `posList` carries `srsDimension`;
      - whether a footprint is `gml:Polygon`, or `gml:Surface` with `gml:PolygonPatch`;
      - whether the parts tile their Buildings.
   2. **A box of 500 m or less over open land or water.** Show what an empty answer looks like, and whether
      it names a CRS.
   3. **A dense box with `count=1`.** Do `numberMatched` and `numberReturned` show the cut-off? If they do, use
      them as the "full" test, with the feature count as the fallback.

   Report counts and forms only, with no copied identifiers. Keep no answer body, and delete the scratch copies.
   If a footprint can be a `gml:Surface` of `PolygonPatch`es, read it.
3. **Floors are mostly nil.**
   - `DESCRIPTION` no longer promises storey counts.
   - Inspect adds one line: where the data has no floor count, the height comes from DMP 1G − DMR 5G, else 9 m.
4. **First seen wins, in one line.**
   - Use `if key in features: continue`, or `setdefault`.
   - The test: two answers carry the same id with different floors, and the first answer's floors are kept.
5. **Docstrings reflowed.** Every place the review lists (N-a):
   - `cuzk_buildings.py`, `inspire_bu.py`, `providers/__init__.py`, `wfs.py` and `gml.py`;
   - `citygml.py`'s module docstring, `_measured_height` and `parse_file`.

### The findings

6. **B1, a refused answer is cached.** The staging hook runs the reader's full parse, through
   `jobs.run_parse(PARSE_TARGET, tmp, MAX_INSPIRE_BYTES)`, before `os.replace`. The hook:
   - refuses a root that is not a `wfs:FeatureCollection`;
     - for an `ows:ExceptionReport`, the error names the server and the report's `exceptionCode`, cut to 80
       characters;
   - applies the CRS and axis rule (item 7);
   - keeps the `ParsedFile`, so the provider merges what was already parsed: each answer is parsed once per
     fetch, the cached ones included.

   `count_file` goes if nothing else uses it. A cached file that the parse refuses is fetched again. Fix the
   `wfs.py` docstring so it says what the code does.

   **Tests:**
   - an ExceptionReport, a DTD, a depth bomb and a vertex bomb each leave no `.gml` in the cache;
   - after the server recovers, the next import succeeds with one request per box;
   - the mutation "`os.replace` before the parse" is killed.
7. **S1, an empty box.** The CRS rule applies only to an answer that has features. An empty answer with no
   `srsName` is accepted. The probe's empty box confirms the form.
8. **S2, the vertex budget before expansion** (in `gml.py`, so CityGML gains it too).
   - Before `numbers()` runs, bound the value count by the text length.
   - Where the bound could pass the limit, count the tokens with `re.finditer(r"\S+", text)`, and refuse as soon
     as the limit is passed.
   - **The test:** a 1e6-vertex `posList` is refused, with the time and the peak memory reported.
9. **S3, the dimension.** A `posList` with no `srsDimension` takes the nearest one declared on its ancestors
   within the feature. With none, it takes the reader's default: 2 for INSPIRE BU, 3 for CityGML (unchanged).
   Add a fixture without the attribute: the pentagon of the review.
10. **S4, the gate and the request through the provider.**
    - **The redirect test:** lower `FULL_AT` to 2, and answer the quarters with a redirect to another host.
      The redirect is refused.
    - **The request parameters,** asserted on `requests[0]`:
      - `typeNames=bu:Building,bu:BuildingPart`;
      - `srsName`;
      - `BBOX` with its CRS;
      - `count=30000`;
      - no `outputFormat`.
11. **S5, a floor count of 5 000 digits.**
    - `domain/buildings.py: parse_count` returns None for a string over 16 characters, before `int()`. That
      covers every source, not only INSPIRE.
    - Pin the floor rule with a table test: "4", "4.0" and "4,0" give 4; "3.5", "-3", "0", "201" and "1e2"
      give None; "200" gives 200; 5 000 digits give None.
12. **S6, the `gml:id` length.**
    - `gml.id_of` treats an id over 256 characters as unusable. The feature is skipped and counted under its
      own reason.
    - This applies to CityGML as well.
13. **S7, the survivors.** Add a killing test for each:
    - N4a and N4b, the `run_parse` cap: superseded by item 6, so test the parse's cap;
    - N5, the CRS rule on a non-first answer;
    - N7, the floors (item 11);
    - N12, first seen wins (item 4);
    - N13 and N14, the own-footprint limits;
    - N19, a refused cached file is fetched again;
    - N20, the byte cap in `fetch_file`;
    - N22, the bytes charged to the budget;
    - N23, `refresh`;
    - N36, the request budget;
    - N24, the `crs` member of the written GeoJSON.

    `fetch_file`, `_stage` and `leaves` each get a direct test.
14. **The nits:**
    - **N-b:** covered by item 6.
    - **N-c:** repeated `gml:id`s give one counted message, not one per id.
    - **N-d:**
      - The reader's messages name no cache file and no path.
      - The launch note's "the file named in the warning" applies to a user's own file import, where the
        runner already names the source.
    - **N-e:**
      - An answer over the byte cap halves its box, as a 413 does, within `MAX_SPLITS`.
      - A box still over the cap at the last level fails, naming the box.
    - **N-f:** the shared rule admits the host and its subdomains, by design (Part A; `cuzk_atom` relies on
      it). Correct the comments "this host only" in `cuzk_buildings.py` and `cuzk_zabaged.py` to say "this host
      and its subdomains". The behaviour is unchanged.
    - **N-g:** the provider counts the distinct features as each answer is parsed. It fails as soon as the count
      passes `MAX_FEATURES`, naming the limit and asking for a narrower clip.
15. **Shared files.** T-154 C runs in parallel and changes `fetch.py`'s messages: every URL in them goes through
    one function.
    - Keep your `fetch.py` edits to what item 14 (N-e) needs, in small hunks.
    - Do not reword its messages.

## Part B fix round 1, re-review (Sonnet, 2026-12-07): PASS WITH FINDINGS, and the decisions for fix round 2

**What the round fixed:**
- **B1 is fixed:** a refused answer leaves no cached file, and a cached file that the parse refuses is fetched
  again.
- **The live probe** (3 requests, one run) confirmed three things:
  - footprints are `gml:Polygon`s with no `srsDimension` on the `posList`;
  - BuildingParts are point-only, so the parts rule is inactive on real data;
  - an empty box names no CRS.
- **The suites:** the gis-only suite passes with 2 433, and the suite with both extras with 2 521.
- **Mutations:** 36 of the reviewer's 43 are killed.

**Accepted** (both changes outside the round's list):
- halving on `BodyTooLong`, for ZABAGED pages too;
- the 16-character guard in `parse_count`.

**Fix round 2 carries:**

1. **The root check belongs to the provider.**
   - `inspire_bu.parse_file` serves the user's own file imports too, so it checks no root. An INSPIRE download
     rooted at `base:SpatialDataSet` must import.
   - A new job target, `inspire_bu.parse_answer`, does the root check (a `wfs:FeatureCollection` only; an
     `ows:ExceptionReport` is refused with its code), then calls `parse_file`. The provider's staging hook uses
     `parse_answer`.
   - **Tests:**
     - a `base:SpatialDataSet` file imports through the reader;
     - the provider still refuses an ExceptionReport;
     - the `exceptionCode` is cut to 80 characters (F14).
2. **Skip counts are totals.**
   - The reader puts each skip count into `ParsedFile.counts`, under the key `skipped: <reason>`, and builds its
     messages from them.
   - The provider sums the counts across answers, and writes one line per reason with the total.
   - **The test:** four boxes holding 1, 2, 3 and 4 point-only parts give one line, "10 feature(s) skipped: …".
3. **Tests that cannot fail today:**
   - **F19:** the remainder test gets two parts, and the remainder subtracts both.
   - **F17:** assert that a Building its drawn parts represent produces no "skipped" message at all.
   - **F34:** `DESCRIPTION` no longer contains the height sentence; the inspect line alone says it. Assert the
     inspect line exactly, and that the sentence appears once.
4. **A refused over-cap body is charged.** The bytes read before the cap refused the body are charged to the
   fetch budget before the box is halved.
   - **The test:** a small `max_bytes` stops a fetch whose answers are all over the cap, with the budget's
     error.
5. **`MAX_FEATURES` early (N-g).**
   - The provider counts the distinct features as each answer is parsed in the staging hook.
   - It stops before the next request once the count passes the limit.
   - **The test:** the refusal comes before the remaining boxes are requested, so assert the request count.
6. **Untested rules:**
   - **F11:** the CityGML id limit, with its message.
   - **F29:** keep one link cap, not two, so the shadowed one goes.
   - **The ids:** move the 256-character check into one helper in `gml.py`, which both readers call.
7. **`finish()`:**
   - cache the union of a set of parts, keyed by the frozen set of part keys;
   - call `jobs.check_deadline` in the Building loop.
   - **The test:** 60 Buildings naming the same 700 parts finish in under 5 s.
8. **Stale text:**
   - `wfs.py:40`, `:245` and `:291` say a box halves on a 413 or on a body over the byte cap.
   - Add a ZABAGED test of the byte-cap halving.
9. **Test prose:** reflow the wrapped lines at `tests/test_provider_buildings.py:3`, `:33`, `:77-79` and
   `:489-491`, and at `tests/test_buildings_height.py:2`.
10. **Messages name no cache file (N-d).**
    - `jobs.run_parse` and `jobs.check_deadline` take an optional `label`, which defaults to the file name.
    - The provider passes the box, as `_box_text` writes it.
    - **The test:** a provider answer refused for its size, or for its deadline, names the box, not a hash or a
      `~….part` name.
11. **The message for a Building whose parts were skipped:** "building has no footprint, and none of the parts
    its links name was drawn".
12. **Shared files.** T-154 C changes `fetch.py` and `runner.py` in parallel. Keep your edits there small. This
    round needs none in `fetch.py`.

## Part C launch notes (architect, 2026-12-07)

The binding spec is `docs/tasks/task_154_providers.md` :
- the Context bullet on Overpass;
- the Contract sections "OpenStreetMap (Part C)" and "The client (Part C)";
- the Invariants;
- the Part C acceptance criteria 1–5;
- Report back;
- the Part A decisions that name Part C (the import dialog's kind choice for ZABAGED).

These notes add what Parts A and B taught. They are binding too.

### 1. The endpoint, a privacy rule

A user may enter a keyed Overpass URL, with the key in its path or its query.

- **Not stored.** The query's `endpoint` never reaches the stored query, the dataset record or the project
  file. `normalise_query` drops it. The client sends it with every import, and T-156 will send it with every
  re-import.
- **Not shown.** No message, warning, error, log line or stderr line names more of the server than its scheme
  and host (`https://overpass-api.de`). Never its path, never its query.
- **Not in the cache key.** The key of an answer is the provider id plus the Overpass query text (the box and
  the kind). The cache's file names and records hold no part of the endpoint.
- **Not in `fetch.py`'s errors.**
  - The shared errors name the URL today: for example `f"{url}: more than {MAX_REDIRECTS} redirects"`, the
    `HttpError` texts, and the deadline and cap messages.
  - Route every URL that `fetch.py` puts into a message through one function. A provider can set that function;
    the Overpass provider shows the scheme and host only.
  - A re-raise in the provider is not enough: the original exception with the full URL stays reachable as
    `__cause__` or `__context__`.
  - The ČÚZK and Copernicus messages stay as they are. Their URLs carry no secret.
  - Check what the server layer and the job runner write about a failed import. Neither may print the URL.
- **The test.** Import through a loopback endpoint that carries a marker (`?key=<marker>`), then save the
  project. The marker must appear in no saved file, dataset record, cache file name or cache record, reply
  message or stderr line.
- **The client** stores the setting in the user's settings file only, never in the project file. It never
  prints it.

### 2. The endpoint, the gate

- **Allowed:**
  - `https` with any host;
  - `http` only with the host exactly `127.0.0.1`, any port.
- **Refused:**
  - userinfo (`user:pass@`);
  - a fragment;
  - a URL over 2 048 characters;
  - any other scheme.
- **Where it is checked:** in the backend, before every request, the status read included. The client checks
  the same rule on entry, so the message comes at once. The backend stays the authority.
- **The status URL** is the endpoint with a final path segment `interpreter` replaced by `status`. If the path
  does not end in `interpreter`, the status read is skipped.
- **Redirects.** State what `fetch.py` does with a redirect. A redirect must never reach a host the gate would
  refuse.
- **This is a new allow-list rule:** "any https host, loopback http" for this one provider. Name it in your
  report as an allow-list change.

### 3. Being gentle

- **The status read.** Before the first request of a fetch:
  - read the status with a 64 KiB cap;
  - parse its free-slot and "available after … in N seconds" lines;
  - wait for a slot, at most 60 s in all, on the injectable clock.

  If the status cannot be read or parsed, go on without waiting.
- **One request at a time** in the process: a module lock, as the buildings provider has.
- **The boxes** are 3 km on the `tiling.py` lattice, requested one at a time.
- **The query** is sent as a POST of the form field `data`. If `fetch.py` has no POST, add the smallest one
  there; do not copy the session code.
- **On a 504, or an Overpass error remark** in a 200 answer (a runtime error, out of memory, a timeout):
  - the box is halved, at most twice, so one box becomes at most 16;
  - a box that still fails fails the fetch, naming the box and asking for a narrower clip or a later retry.
- **An answer with an error remark is never cached.** It may hold partial output.
- **A 429** goes through the shared backoff.
- **Inspect** estimates the requests (the boxes, plus one status read) before any download, and refuses an
  estimate above `MAX_REQUESTS_PER_FETCH`, with the count.
- **The User-Agent** is the shared one, unchanged.

### 4. The query

- **The tag clauses** come only from T-150's `osm` table for the kind: no user text enters the query. Escape
  `"` and `\` in the values anyway.
- **The bbox:**
  - the box's edges densified (8 points per edge);
  - transformed to WGS 84 with `always_xy`;
  - widened by 1e-6°;
  - written with 7 decimals.

  The bbox contains the box: test it.

### 5. The merge

- **Read each box answer** with defusedxml, DTDs and entities forbidden, and check it before it is cached.
- **The merged file** is written in three streaming passes over the cached answers: nodes, then ways, then
  relations.
  - Deduplicate by type and id; the first seen wins.
  - Bound the element count and the merged size by the OSM XML reader's own limits. Over a limit, the fetch
    fails and asks for a narrower clip.
  - Write it atomically into the cache. Its `<osm>` root names no server.
- **The read.** The merged file goes through T-150's OSM XML reader on the runner's normal path. State whether
  a large file is parsed in the child process (F75).

### 6. The licence

- Licence `ODbL 1.0`.
- Attribution "© OpenStreetMap contributors", with `https://www.openstreetmap.org/copyright`.

### 7. The client

- **The import dialog's online list:**
  - the three providers, each with its licence and attribution, under the kinds they offer;
  - ZABAGED lets the user choose vegetation or water.
- **Settings** gains "OpenStreetMap server (Overpass)":
  - the URL field;
  - Reset;
  - the one line about gentle use;
  - the gate's message when an entry is refused.

  If the client has no Settings dialog yet, add the smallest one, reachable from the menu, and report it as a
  deviation.
- **The ODbL notes:**
  - Save and Save As show the note once per session when the project holds an `osm-overpass` source.
  - An envelope export shows it once per session when the envelope's project holds one.
- **Tests** drive real input: click, type, save.

### 8. The one live probe

- **At most 5 requests,** all to `https://overpass-api.de`, sequential, with the provider's User-Agent:
  - one status read;
  - at most 3 queries, one per kind, each a box of 500 m or less around the public Kralupy fixture's area.
- **Confirm:**
  - the status text's form;
  - the output order: nodes, ways, relations;
  - whether the server sends gzip;
  - the form of a remark, if one appears.
- **Never** provoke an error or a timeout on the public server.
- **Keep nothing:**
  - no answer goes into the repo or into a test fixture;
  - report counts and forms only;
  - delete your scratch copies at the end.

### 9. The rest

- **File names.** No module or file name contains "http", because a privacy rule in `.gitignore` matches it.
  Run `git check-ignore -v` on every new path.
- **MCP.** Add no MCP tool. The MCP surface has no source import; keep it so.
- **F80.** A reviewer runs windowed GPU captures in this session, and `tools\capture.ps1` force-kills every
  backend process started during its run.
  - Before each full suite, check with `Get-CimInstance Win32_Process` that no `capture.ps1` and no windowed
    Godot run is active. If one is, wait.
  - If a test that spawns a backend process fails, rerun it alone before you call it a failure.
- **Mutations.** The spec's list, adapted:
  - the backoff;
  - the byte cap;
  - the halving stop at two levels;
  - the merge's duplicate removal;
  - the box halving;
  - the query's use of the `osm` table;
  - the merge order;
  - the ODbL note.

  Add four:
  - the endpoint kept in the stored query;
  - the loopback-only `http` rule;
  - an error-remark answer cached;
  - the status wait cap.

  Each one is applied by script, restored, and checked by SHA-256.

## Part B fix round 2, re-review (Sonnet, 2026-12-07): PASS WITH FINDINGS, and the decisions for fix round 3

Decisions 1–12 are met in code, with no blocker and no breach of an invariant. 2 534 tests passed with both extras,
and 24 of the reviewer's 30 mutants were killed. Round 3 is small.

1. **The box label through the provider (R21).** Add a provider-level test: an import with
   `jobs.PARSE_DEADLINE_S = -1` gives a message that holds the box text and no `.part` cache-file name.
2. **Tests for the three rules that can break undetected.**
   - **R5 and R5b:** spy on `inspire_bu.jobs.check_deadline` so it records the label and raises on its second
     call. On a one-Building answer, `parse_file(path, LABEL)` gives `calls == [LABEL, LABEL]`. The second call
     is the one in `finish()`.
   - **R4:** with `_EVENTS_PER_DEADLINE_CHECK = 1`, every call carries the label.
   - **R7:** two Buildings name different part sets of equal size, and each remainder is its own.
3. **The union cache is bounded (F3).**
   - Keep at most 8 unions, least recently used evicted first. Also keep at most 2 000 000 vertices across the
     cached unions: evict until the new one fits, and do not cache a union that alone exceeds the cap.
   - Test: 30 Buildings that name 30 different part sets never hold more than 8 unions. Count the unions held
     at each step through a test seam. The 60 × 700 test still makes exactly one union.
   - Report the reviewer's probe (30 distinct sets of 700 parts) for peak memory, before and after.
4. **The timing test (F4).**
   - Lay the 700 parts edge to edge, so no remainder is emitted.
   - Keep the bound at 10 s, and report the time.
   - The call count still carries the proof.
5. **Every counted line is summed (F5).** Carry these in `ParsedFile.counts` and sum them across answers, as
   decision 2 did for the skip reasons, with one line each:
   - "building(s) drawn as their parts, not whole";
   - "ring(s) are degenerate and were skipped";
   - "polygon(s) with a malformed number".

   Test: the four boxes with 1, 2, 3 and 4 of each give one line per kind.
6. **The head read's DTD (R1).** A `parse_answer` test with `<!DOCTYPE osm []><osm/>` gives the DTD refusal.
7. **Text.**
   - `inspire_bu.py`'s module docstring says the root check is in `parse_answer`.
   - Reflow the `leaves` docstring in `wfs.py`.
8. **The cached branch of MAX_FEATURES.** Add the reviewer's probe as a test:
   - import once, so all answers are cached;
   - lower `MAX_FEATURES`;
   - import again: the refusal comes, and the request count does not grow.

   `HttpError` stays; no subclass.
9. **`wfs._box_text` becomes `box_text`,** since the provider and the tests use it.
10. **An oversize remainder skips its Building (note 10).** A Building whose remainder exceeds
    `MAX_FEATURE_VERTICES` is skipped, with the reason "building's remainder beyond its parts has more than
    <limit> vertices". The rest of the answer is still read. Test it with the reviewer's case of 700 holes of 200
    vertices.
11. **Suites:**
    - both backend suites;
    - ruff;
    - `gen_protocol_docs --check`;
    - `make_golden` with no change.

    Run the mutations of items 1, 2, 3, 6 and 10, each restored with a matching SHA-256.

### Fix round 3: outcome (architect, 2026-12-07)

All eleven items are met, each with a test, and every listed mutation is killed. The architect accepted the round
on reading the diff, without another review.
- **The union cache** is a least-recently-used map of at most 8 unions and 2 000 000 vertices. A union over the
  cap is used once and never held.
- **The 60 × 700 test** lays the parts edge to edge and runs in 2.85 s, against a bound of 10 s.
- **Every counted line is summed** across answers, one line each.
- **An oversize remainder** skips its Building, with its reason, and the rest of the answer is read.
- **Counts:** 2 545 passed with both extras, 2 457 with gis only. Ruff, the protocol docs and the golden files
  are clean.

**Part B is done** and merged into main after T-151 B's pickle-free reply, with `io/jobs.py` joined by hand: Part B
adds the `label` argument, and T-151 B fix round 3 replaces the reply format.

## Part C review (Sonnet, 2026-12-07): FAIL, and the decisions for fix round 1

What holds:
- **The provider.** The queries per kind match the `osm` table, and the boxes contain their area (0 failures in
  600 lattice boxes). 504 halving, 429 backoff and the status read work.
- **Data handling.** The merge, the licence and the attribution are right.
- **The endpoint gate** holds on every request, redirect hops and the status read included.
- **Privacy.** The endpoint is in no reply, project, cache file or stored query.
- **Suites.** The full backend suite passes, and the client suite passes in a scratch layout.
- **Mutants:** 31 of 38 killed.

The blocker is in the client. The kind a user picks for an online source is dropped at Inspect, so choosing Water
imports buildings.

1. **The kind travels (blocker).**
   - For a provider, `_inspect_params` sends `kind`, and the dialog never overwrites the user's `_kind` from the
     inspect reply.
   - This applies to every provider with a kind choice, ZABAGED included.
   - **Tests:**
     - a unit test whose fake inspect answers `buildings` while the user chose `water` asserts `kind: water` in
       both the inspect and the run parameters (this kills C16);
     - an integration test against the real backend picks OpenStreetMap, chooses Water by real input, and
       inspects. Inspect makes no request, so no network is needed. The reply and the Settings step say Water.
2. **The Settings refusal is visible (F2).**
   - The refusal label sits directly under the address field.
   - When a refusal appears, the form calls `ensure_control_visible` on the field.
   - **Test:** real input types an `http` address to another host and presses Enter. The refusal is inside the
     scroll container's visible rect at 1280×680 and at 1600×900.
3. **The ODbL note is shown whole, once per session (F3, F4).**
   - The first save, save-as or export in a session whose project holds OpenStreetMap features opens the
     shell's message dialog, titled "OpenStreetMap data", with `Session.ODBL_NOTE` in full.
   - The status line stays "Saved <name>" or "Exported <name>", with no note in it. That also removes the stale
     line of F4.
   - **Tests:**
     - the dialog opens on the first save and on the first export, not on the second;
     - the status line equals `SAVED_TEXT % name`;
     - an edit after a save clears the status line.
4. **`parse_status` is bounded (F5).**
   - Read at most 4 KiB of the status body.
   - Parse it line by line, ignoring any line over 200 characters.
   - Match numbers with at most 9 digits.
   - Keep the whole parse inside the guarded block, so an unreadable status means "status unreadable, go on",
     never a failed fetch.
   - **Tests:**
     - a 64 KiB digit run parses in under 50 ms and does not fail the fetch;
     - a 4 301-digit number does not raise.
5. **No URL detail reaches a log (F6).**
   - `fetch.py` installs, once, a filter on the `urllib3` logger. Every record keeps at most the scheme and host
     of any URL in its message and arguments; the path, query, userinfo and fragment are dropped.
   - The filter's tests come from the reviewer's two cases:
     - a reply with a malformed header (the WARNING);
     - DEBUG logging.
   - With a marker in the endpoint's query, `caplog` and `capfd` hold no marker, and the scheme and host are
     still there.
   - **Security note for the commit:** `fetch.py` changes logging for every provider.
6. **Memory is bounded per element (F7).**
   - `has_error_remark` and `merge_answers` stream with `iterparse` and clear each element after use.
   - **Caps per element, applied while streaming:** at most 2 000 `nd` per way and 32 000 members per relation
     (OpenStreetMap's own limits), and at most 1 000 tags per element.
   - An element over a cap fails the fetch, naming the box and the cap.
   - **Test:** the reviewer's hostile cases are refused, with a peak memory under 4 times the answer's size.
     Measure it with `tracemalloc` and report the numbers.
7. **Tests for the survivors (F8 and the table).** Each must fail on its mutant.
   - **B1:** a status read that redirects to `http://127.0.0.2` is refused.
   - **B2:** `http://127.0.0.1.evil.example` is refused.
   - **B11:** an answer older than `PAGE_MAX_AGE_DAYS` is fetched again.
   - **B12:** the status read is charged to the request budget.
   - **B19:** a contract test that `ANSWER_CAP_BYTES` is 256 MiB.
   - B15 is equivalent over the Czech extent. It needs no test.
8. **Real input in the client tests (F9).** Rewrite `test_overpass_client.gd` to drive the UI by `InputEvent`s,
   as other tests in the repository do: clicks, typing, Enter, Esc and a focus loss. Add the kind flow of item 1.
9. **Docs (F10).**
   - The providers' docstring says "seven".
   - The architect updates ADR 0009 section 7 with the endpoint rule. The worker does not edit the ADR.
10. **The Settings hint (F11).** Under the field: "Kept in this computer's settings, never in a project. A key in
    the address is stored as typed."
11. **Nits, all in this round:**
    - **The remark check.** `has_error_remark` matches only "runtime error:". A "runtime remark:" is not an
      error.
    - **The Inspect page** does not show the vector-file note ("A vector file does not say what it holds…") for
      an online source.
    - **Freshness.** One shared freshness helper in `fetch.py`, used by `wfs` and `osm_overpass`. Delete the
      duplicate `_fresh`.
    - **Docstrings.** Revert the unrelated docstring reflows in `fetch.py` and `providers/__init__.py`.
    - **Non-finite numbers.** `bbox_of` refuses non-finite input with a ValueError.
    - **The failed fetch.** A failed fetch from `osm-overpass` adds, in the client's banner: "Check the server
      in Settings, under OpenStreetMap server."
    - **Accepted as they are:** the cramped online list at 1280×680, and Esc keeping a valid typed address.
12. **A gentle live probe** of at most 3 requests to the default server, `overpass-api.de`.
    - The requests are one status read and one buildings query over a box of about 300 m in a public place,
      with the app's User-Agent.
    - It confirms the status text form, whether the answer is compressed, and that the parse reads it.
    - Keep only the shapes in your report. No answer goes into the repository or a test fixture.
    - If the server answers 429 or 504, stop and report.
13. **Suites:**
    - both backend suites;
    - ruff;
    - `gen_protocol_docs --check`;
    - `make_golden` with no change;
    - the full client suite, isolated, with executed equal to declared and 0 orphans.

## Part C fix round 1, re-review (Sonnet, 2026-12-07): FAIL, and the decisions for fix round 2

Round 0's blocker (the kind choice) is met, and so are 9 of its 10 should-fix items. The new blocker is a
defect the round introduced: the ODbL note dialog opens at 560 × 1 px, so its text and its OK button cannot be
seen. The same defect affects the existing failure dialog (T-145).

The windowed capture used real input against a loopback fake server, and it shows the rest working:
- the kind is sent and kept;
- the refusal under the Overpass field is in view at 1280 × 680 and 1600 × 900;
- the stale "Saved" line clears after an edit;
- the endpoint never reaches a log, stderr, the manifest or the saved project.

Full client suite: 1270 of 1270, 0 orphans. The reviewer killed 28 of 34 mutants.

1. **The dialogs fit their text (blocker).**
   - **The helper.** One helper in `project_files.gd` shows both `show_failure` and `show_odbl_notice`:
     - `popup_centered(Vector2i(FAILURE_WIDTH_PX, 0))`;
     - then wait 3 process frames;
     - then set `size = Vector2i(FAILURE_WIDTH_PX, int(dialog.get_contents_minimum_size().y))` and call
       `move_to_center()`.
   - The reviewer verified this in the real renderer: the ODbL note becomes 560 × 109 with its text and OK,
     and a 400-character failure sentence becomes 560 × 201.
   - A fixed height is refused: it cannot fit a long failure sentence.
   - **Test:**
     - for both dialogs, after 3 frames, `size.y >= get_contents_minimum_size().y` and `size.y >= 60`, with a
       400-character sentence for the failure dialog;
     - report whether the as-shipped code fails this test headless. If it does not, say so: the reviewer's
       windowed capture is then the check.
   - **Replace the assertion** `size.y < 400` in `test_file_workflow.gd`, which a 1 px dialog satisfies.
2. **Every element is capped, whatever its name.**
   - In `osm_overpass.py`'s scan, refuse any element that starts at depth 4 or deeper. In OSM XML, `tag`, `nd`
     and `member` are leaves.
   - Count every depth-3 child per owner against one cap, `MAX_RELATION_MEMBERS` (32 000), whatever its name.
     This is in addition to the named caps (2 000 `nd` in a way, 1 000 tags).
   - The counts reset per owner.
   - **Tests:**
     - `node`/`nd`, `way`/`member`, `way`/`x` and `tag`/`y` are refused, each before reading the rest of the
       answer;
     - a reset test: two ways, each just under the cap, pass. This kills M10.
   - **Report** the peak working set of the reviewer's 10 000 000-child `node`/`nd` answer, before and after:
     3 079 MiB before. Measure it on your own scratch copy with a bounded run, and stop it if it passes
     1 GiB.
3. **The Overpass field keeps editing after Enter.**
   - Set `_overpass_field.keep_editing_on_text_submit = true`. The reviewer verified it: a second Enter
     re-submits and scrolls the refusal into view, and typing after a refusal works.
   - **Test by real keys** (`push_input`): a refused address, Enter, retype a good loopback address, Enter.
     The address is accepted and the refusal clears.
4. **The earliest slot wins.**
   - `parse_status` takes the smallest "Slot available after" time: `after = value if after is None else
     min(after, value)`.
   - **Test:** two lines, in both orders.
5. **The 502 retry, for Overpass only.**
   - The Overpass call passes its own busy statuses, `(429, 502, 503)`. The shared `SERVER_BUSY_STATUSES`
     stays `(429, 503)`, so WFS and ČÚZK do not change.
   - It keeps the shared schedule (10, 30, 60 s; the fourth refusal fails).
   - It honours `Retry-After`.
   - Every retry is counted against the request budget, and the endpoint gate runs on every hop.
   - A 502 never halves the box. Halving stays for 504.
   - After the schedule, the failure names the status: "HTTP 502 from the Overpass server: try later, or
     choose another server in Settings."
   - **Tests:**
     - 502, 502, 200 succeeds, with sleeps of 10 and 30 recorded;
     - four 502s fail with "502" in the message;
     - `check_endpoint` is called on each retry;
     - a 502 on the WFS provider is still not retried.
6. **The surviving mutants get killing tests:**
   - **B11:** the freshness rule without patching the constant (a fake clock);
   - **M13:** a status body over 4 KiB;
   - **M20:** the box is named in the cap failure;
   - **N3:** inspect sends the clip;
   - **N11:** the OSM hint on a settings-page failure;
   - **Real input:**
     - the live kind test picks the kind by real input (a click on the drop-down, then keys), where the
       headless popup takes it. If it does not, say so and keep `select` with a comment;
     - the ODbL dialog's OK is pressed by a mouse click in one test;
     - Escape closes it in another.
7. **The hint's full stop (nit).** Join the error and the OSM hint with ". " when the error has no final
   punctuation, and with " " when it has.
8. **The ODbL note once per session (nit).** `Session.odbl_note_due` claims the note before it awaits, so two
   overlapping calls cannot both return true. Test it with two calls started together.
9. **Accepted as they are, not changed:**
   - the Overpass block below the fold of Settings;
   - the online-source list without the licence lines;
   - the hint on errors that are not about the server.
10. **ADR 0009 section 7** is the architect's: it gains the endpoint rule (any https host; http only to
    exactly `127.0.0.1`; no userinfo or fragment; at most 2 048 characters; never stored or logged beyond
    scheme and host).

## Part C fix round 2, re-review (Sonnet, 2026-12-08): PASS WITH FINDINGS, and the decisions for fix round 3

The blocker is fixed, and the fix is confirmed in the real renderer at 1280 × 680 with real input.
- **The dialogs:** the ODbL note is 560 × 109 with its text and a working OK, shown once per session. The
  failure dialogs fit their sentences (132, 155 and 201 px high).
- **Decision items 1–8** are met.
- **The caps:** the 10 million-child answers are refused in under 0.4 s at about 90 MiB.
- **A 502** is waited out on the shared schedule, Overpass only, and never halves the box.
- **Privacy:** no trace of a keyed address anywhere.
- **Counts:** full client suite 1 278 of 1 278; backend 2 550 passed with both extras.

Fix round 3 is small.

1. **Attributes and long runs are capped (F1).** One element with a million attribute names costs 343 MiB, and
   a full answer would cost several GiB.
   - **In `stage()`**, refuse an answer in which more than `MAX_MARKUP_RUN_BYTES` = 65 536 bytes pass without a
     `<`. Count the run across chunk boundaries. No legitimate tag or text in an Overpass answer comes near
     it. The refusal names the box.
   - **In the scan**, refuse an element with more than `MAX_ELEMENT_ATTRIBUTES` = 100 attributes.
   - **Tests:**
     - a run of exactly 65 536 bytes passes, and 65 537 is refused;
     - a one-million-attribute element is refused while staging, before any parse;
     - a 64 MiB `remark` is refused;
     - an element with 101 short attributes is refused in the scan;
     - a normal answer passes.
   - **Report** the peak working set of the reviewer's 2 million-attribute probe, before and after: 622 MiB
     before. Use a bounded scratch run and stop it above 1 GiB.
2. **The fit coroutine survives a freed host (F2).** Add the reviewer's guards to `_show_fitted`, verified in
   its scratch copy:
   - after each frame wait: `if not is_instance_valid(_host) or not _host.is_inside_tree(): return`;
   - before sizing: `if not is_instance_valid(_host) or not is_instance_valid(dialog) or not dialog.visible:
     return`.
   - **Test:** the host leaves the tree during the fit, with no error and 0 orphans.
3. **The all-children cap leaves room for tags (N1).**
   - The cap is `MAX_RELATION_MEMBERS + MAX_ELEMENT_TAGS`, so a relation at OpenStreetMap's own limit of
     32 000 members still passes with its tags.
   - **Tests:** exact-boundary tests (at the cap passes, one over is refused) for the all-children cap and for
     each named cap.
4. **No double hint (N2).** Skip the server hint when the message already names Settings.
5. **The displaced assertion (N3).** Put the `Session.ODBL_NOTE` assertion back at the end of
   `test_an_osm_source_makes_the_note_due_once_per_session`, and give the overlap test its own.
6. **A time bound for the scan and the merge (N4).**
   - Both check the parse deadline every 10 000 events, through `jobs.check_deadline` with the box label. This
     is the rule of T-154 B's INSPIRE reader.
   - The scan and the merge of one box together have `PARSE_DEADLINE_S`.
   - **Test:** with the deadline in the past, the refusal names the box and no cache-file name, for the scan
     and for the merge.
7. **No 1-pixel flash (N5).** Pop the dialog up at 560 × 120, then fit it to its content. The fit tests still
   apply. The 400-character case must still reach 201 px.
8. **Retry-After on a 502 at the Overpass level (N6).** One test: a 502 with `Retry-After: 5` sleeps 5 s.
9. **Recorded for the roadmap, not changed here:**
   - the uninterruptible backoff sleeps, and Cancel closing the dialog while the backend job continues
     (pre-existing);
   - the wall-clock test `test_the_worst_shapes_at_the_footprint_limits_union_in_under_a_quarter_second`,
     which flakes under load.

### Part C fix round 3 and the merge (architect, 2026-12-08)

- **Fix round 3 is accepted without a fourth review.** Every item is pinned by a test, and the worker's
  mutants are all killed: the caps off by one, the deadline checks removed, the freed-host guards removed,
  and the Settings hint skip removed.
  - The 2 million-attribute answer is refused while it streams in. It peaks at 76 MiB, against 593 MiB before.
- **Accepted deviations:**
  - the dialog pops up with `popup_centered_clamped`, so a window smaller than the dialog gives no negative
    position;
  - the scan reads each box answer under its own `PARSE_DEADLINE_S`, and the merge reads all boxes under one;
  - the all-children cap is named `MAX_OWNER_CHILDREN` (33 000).
- **The merge onto main** came after T-154 B, which had changed the same files:
  - `providers/__init__.py` kept main's docstring wrap;
  - `wfs.py` dropped its `_fresh` for the identical `fetch.fresh` and kept T-154 B's `_read_body`.
- **A test fixed in the merge:** T-155 B's `test_the_vegetation_settings_sit_below_the_kind_row_of_the_settings_form`
  looked up the first node named `Kind` in the dialog. That is now Part C's provider kind row on the source
  page, so the test looks it up inside the settings form.
- **Verified on the merged tree:**
  - the backend gate: ruff, format, protocol docs, 2 735 tests passed with both extras, the goldens unchanged;
  - the full isolated client suite: 1 322 test cases, with the one fixed test, and its file 114 of 114 on the
    re-run.
