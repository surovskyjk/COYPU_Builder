# T-259 — The land register on screen and on plan sheets: a WMS overlay with opacity, the Czech cadastral map, and parcels as vector data (backend, client)

**Milestone:** Phase 4, P4-9. **Depends on:** master after P4-8.
**ADRs:** 0009 (decision 7: hosts the user approved), 0019 (message keys), 0023 (drawings). Amend ADR 0009 with
the overlay rule (contract 2) and the WMS host entry.
**Estimate:** large, L, 8–11 h.

## Context

The app shows imagery from the ČÚZK orthophoto WMTS (`coypu_io_gis/imagery/cuzk_wmts.py`) and has no WMS
client and no cadastral data. Imagery composition gives each pixel to the first valid layer
(`coypu_kernel/imagery.py: compose_layers`), so a transparent overlay cannot be drawn over the orthophoto. Only
the terrain has an opacity slider.

ČÚZK publishes the cadastral map as open data (CC BY 4.0) through free network services, on
`services.cuzk.gov.cz`, a host already approved (T-154):

- the cadastral map WMS (WMS 1.3.0, EPSG:5514 among others, PNG, at most 4096 × 4096 px) with layers for parcel
  boundaries (drawn to 1:5000), parcel numbers (to 1:2000), buildings and other map elements;
- the INSPIRE Cadastral Parcels WMS and WFS (WFS 2.0.0, `cp:CadastralParcel`, GML 3.2, EPSG:5514 default, a BBOX
  filter, no paging).

The worker confirms the endpoint paths, the layer names and the scale limits from the live GetCapabilities once
(one request each, recorded in the report), and builds every test on a synthetic loopback service.

## Deliverables

- `backend/packages/io-gis/src/coypu_io_gis/imagery/`: new `wms.py` (a generic WMS layer and provider), shared
  HTTP client, breaker and slots moved out of `cuzk_wmts.py` without changing its behaviour; `__init__.py`
  registration; new provider `cuzk-cadastre-wms`.
- `backend/packages/io-gis/src/coypu_io_gis/providers/`: new `cuzk_parcels.py` (INSPIRE CP WFS → BASEMAP records);
  `sources/terms.py` licence and attribution strings.
- `backend/packages/kernel/src/coypu_kernel/imagery.py` and `coypu_io_gis/imagery/mesh_tiles.py` (overlay
  compositing).
- `backend/packages/server/src/coypu_server/` (source opacity in the source entry and the imagery fingerprint;
  `SourceUpdateParams.opacity` in `coypu_protocol`); `drawing_context.py` (plan background by sources; BASEMAP
  sources on plans).
- `backend/packages/drafting/src/coypu_drafting/views/plan.py` (options `base_map_sources`, `basemap_records`),
  the style layers `basemap.cadastre`, `basemap.parcels`, `basemap.parcel_numbers`, and a printed attribution.
- `client/addons/coypu_shell/ui/layers_panel/` (opacity slider per imagery source), the Add data / provider
  dialog's entry for the cadastre, and the basemap layer's parcel styling.
- Tests, a synthetic loopback WMS and WFS under `backend/tests/fixtures/synthetic/`, manual chapters (EN, CS),
  ADR 0009 amendment, this spec copied to `docs/tasks/task_259_cadastre_overlay.md`.

## Contract

1. **A generic WMS layer.** `WmsLayer(endpoint, layers, styles, crs="EPSG:5514", format="image/png",
   transparent=True, min_scale, max_scale)` issues one GetMap per tile window (WMS 1.3.0, axis order as the CRS
   defines; for EPSG:5514 the BBOX is easting, northing in the service's documented order: verify on the live
   service and pin it in a test), caches each answer under SHA-256 of the provider id and the URL (30-day age, as
   WMTS tiles), and keeps alpha. Requests go only to the provider's allow-listed host over HTTPS; at most 4 in
   flight; a 15 s deadline; a circuit breaker; at most 4096 px per side. GetCapabilities is parsed with defusedxml.
2. **Overlay compositing.** A source whose layer is an overlay (`overlay = True`) is left out of `compose_layers`'
   first-valid choice and alpha-blended over the composed tile in `compose_tile`, in the Layers order, scaled by
   its opacity (0–1, default 0.8). Opaque imagery keeps today's rule. A tile whose window lies outside the overlay
   layer's scale range is not requested: the layer reports `imagery.overlay_out_of_scale` once per view, with the
   scale at which it draws.
3. **The cadastre provider** `cuzk-cadastre-wms` (kind imagery, overlay): layers chosen in the provider dialog
   (parcel boundaries, parcel numbers, buildings; boundaries and numbers on by default), licence CC BY 4.0 and the
   attribution string ČÚZK gives for its viewing services, kept in `sources/terms.py`. Like the orthophoto, the
   project must be in EPSG:5514; another CRS is refused with a message naming the CRS.
4. **Parcels as vector data.** `cuzk-parcels-wfs` (kind basemap) fetches `cp:CadastralParcel` for the corridor's
   envelope (BBOX in EPSG:5514, split into windows of at most 1 km² so no answer is cut; a cap of 20 000 parcels
   reported, never silently cut), and stores BASEMAP records: parcel boundaries as polylines, the parcel number
   (the `label` or the national reference's last part) as a text at the parcel's label point. The basemap layer
   drapes them (height mode `drape`). A parcel crossing the corridor's footprint is listed in a new "Parcels"
   table of the checks report (ADR 0021) (parcel number, cadastral zone, area within the footprint, from the corridor's
   outline at the daylight points) and in the XLSX quantities export (ADR 0027).
5. **Opacity in the Layers panel.** Each imagery source row has an opacity slider (0–100 %), sent by
   `source.update` with `opacity`, stored in the project, part of the imagery fingerprint.
6. **Plan sheets.** A plan viewport's `base_map_sources: [source ids]` renders those imagery sources at print
   resolution (at most 4096 px per side per request, tiled; a deadline of 60 s per sheet; on failure the sheet
   renders without it and carries `drawing.basemap_unavailable`). `basemap_records: [source ids]` draws BASEMAP
   records (parcels, DXF survey maps) in their style layers. The attribution of every source shown is printed in
   the sheet's notes slot or, failing that, along the viewport's lower edge (`drawing.attribution` text role).
7. **Network.** The synthetic services start on loopback in-test; `backend/tests/network_guard.py` stays on.
   One test marked `network` (deselected by default) probes the live capabilities.

## Acceptance criteria

1. Against the synthetic WMS, a project in EPSG:5514 with the orthophoto and the cadastre shows both: the overlay
   blended over the orthophoto at 80 % (pixel test on a composed tile), the parcels' lines visible, and areas
   without lines showing the orthophoto unchanged.
2. Setting opacity to 0 shows the orthophoto alone; hiding the overlay recomposes the tiles (fingerprint test).
3. A view zoomed out past the layer's scale limit requests nothing and reports `imagery.overlay_out_of_scale`.
4. The WFS provider stores parcel boundaries and numbers from a synthetic GML 3.2 answer split across two windows,
   without duplicates; the checks report lists the parcels crossed with areas within 0.5 m² of the analytic
   value of the synthetic case.
5. A plan sheet with `base_map_sources` and `basemap_records` draws the cadastre and the parcels beneath the design
   in PDF, DXF and SVG, with the attribution printed; a failing service gives `drawing.basemap_unavailable` and
   a sheet that still renders.
6. A project not in EPSG:5514 is refused with the CRS named; no request leaves the allow-listed host (test with a
   capabilities document pointing elsewhere).
7. Client: the opacity slider changes the drape (gdUnit test through the mock backend); a capture of the
   synthetic scenario with the cadastre over the orthophoto (on screen 0).

## Verification

Targeted backend runs of io-gis, kernel imagery, server sources and drawing tests, the cross-cutting tests
(common.md); the client layers tests; one live probe of each capabilities document (recorded in the report, not a
test); a capture with `COYPU_CAPTURE_SCREEN=0`.

## As built (2026-12-22)

- **The WMS layer.** `imagery/wms.py` holds `WmsLayer`, the provider `cuzk-cadastre-wms` and the `.wms`
  descriptor reader. The HTTP client, the breaker and the slots shared with the orthophoto moved to
  `imagery/service_client.py`. The name `http_client.py` is ignored by a protected-name rule of `.gitignore`.
  - The probe of 2026-12-21 pinned the axis order: the live service draws a box given east first and nothing
    given north first.
  - Its PNG is a palette image with one clear index, so its alpha is 0 or 255.
  - The capabilities give 4096 px a side and the scale limits: boundaries and buildings to 1:5000, numbers to
    1:2000.
- **Compositing.** `compose_coverage` keeps the opaque rule and leaves overlays out; `blend_overlays` lays them
  on in the Layers order. Opacity is `ImportSettings.opacity`, None meaning the default (0.8 for an overlay, 1
  otherwise). It is set by `source.update` as a command and checked on `import.run`. It is part of the imagery
  fingerprint, and the summary gives `opacity` and `overlay`.
- **The parcels.** `providers/cuzk_parcels.py` asks the WFS in windows of the 1 km grid, keeps each parcel once
  by its `gml:id`, and refuses a fetch past 20 000 parcels, never cutting it.
  - Its records are closed polylines at z 0 in `parcels` and texts in `parcel_numbers`, height mode drape.
  - The zone is the code before the dash of the national reference.
- **The parcels crossed.** The "checks report" is `checks.issues.parcels` (`server/parcel_checks.py`) and the
  `parcels` section of `report.export` (CSV and XLSX).
  - The footprint is the union of the corridors' stretches between their daylight points, broken where a
    section is flagged, as the earthworks break.
  - A parcel's rings are one area by the even-odd rule.
- **Plans.** `base_map_sources` and `basemap_records` are comma-separated ids, as every list option of a
  viewport, since a viewport's options are scalars.
  - The image is drawn in `basemap.cadastre`; the records go in `basemap.parcels`, `basemap.parcel_numbers` or
    `basemap`.
  - The three layers follow `frame` and `title_block` in the neutral styles' order, before every model
    layer, so they lie beneath the design.
  - The text role is `attribution`: a role's name has no dot.
  - The base templates have no notes slot, so the attribution is printed at the viewport's lower right corner.
  - A missing image gives `drawing.basemap_unavailable` with no args, as the held base map's does: the
    message table pins one set of args per key.
  - The PDF keeps a PNG's alpha (`mask="auto"`) only for an image that has one.
- **The client.** The Layers panel's **Imagery opacity** slider sits under **Terrain opacity**. It shows while an
  imagery source row is selected, as a Tree cannot hold a slider, and sends one `source.update` once it rests
  for 0.3 s. The import dialog ticks the layers a report suggests, and names the cadastre's layers. The report
  dialog lists **Parcels**.
- **Test hook.** `COYPU_TEST_CADASTRE_SERVICE`, a bare http URL on the loopback host, points both providers at
  the synthetic cadastre. `tools/capture.ps1` sets it for a scenario that imports either provider, from
  `tools/write_cadastre_sample.py`.
