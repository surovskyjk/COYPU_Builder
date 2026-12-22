"""T-259: the WMS overlay with its opacity, the ČÚZK cadastral map, the parcels as base-map records, and
both on plan sheets.

Every service is the synthetic cadastre on the loopback host (`fixtures/synthetic/cadastre_service.py`); the
network guard stays on, and only the `network`-marked probe reaches the live capabilities. The imagery tile of
the pixel tests is level 0, ix -1459, iy -2002 (E -747008 to -746496, N -1025024 to -1024512), as in
`test_imagery.py`. Pixel comparisons are made against a second run of the same tile without the overlay.
"""

from __future__ import annotations

import dataclasses
import io
import math
import re
import zipfile
from pathlib import Path as FsPath
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
import requests
from PIL import Image

from coypu_document import locations, migrations
from coypu_drafting.compose import compose_sheet
from coypu_drafting.model import Image as DrawingImage
from coypu_drafting.model import Path as DrawingPath
from coypu_drafting.model import Text
from coypu_io_drawings.fonts import load_font_metrics
from coypu_io_gis import config
from coypu_io_gis.imagery import layer_for_payload, register_imagery_readers, wms
from coypu_io_gis.imagery.mesh_tiles import IMAGE_SIZE, compose_tile
from coypu_io_gis.providers import cuzk_parcels, register_builtin_providers
from coypu_io_gis.sources import registry
from coypu_io_gis.sources.runner import run_provider_import
from coypu_io_gis.terrain import register_builtin_readers
from coypu_io_gis.vector import register_vector_readers
from coypu_io_mesh.terrain_tiles import tile_bounds
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.imagery import ImageryRaster, RasterLayer, blend_overlays, compose_coverage, mix
from coypu_kernel.messages import MessageError
from coypu_kernel.terrain import TerrainGrid
from coypu_kernel.terrain_surface import GridSurface, TerrainStack
from coypu_model.basemap import BaseMapPolyline, BaseMapText
from coypu_model.sources import ImportSettings, SourceKind
from coypu_server import handlers, parcel_checks
from coypu_server.drawing_context import prepare
from coypu_server.placement_scene import alignment_of
from fixtures.synthetic import cadastre_service
from fixtures.synthetic.cadastre_service import CELL_E, LINE_COLOUR, Parcel
from fixtures.synthetic.project_wire import KRALUPY_COYPU
from test_document_edits import Wire
from test_drawing_plan_kralupy import _stations_box, _write_terrain

KROVAK = ProjectCRS("EPSG:5514")
UTM = ProjectCRS("EPSG:32633")
TILE_IX, TILE_IY = -1459, -2002
LEVEL0 = tile_bounds(0, TILE_IX, TILE_IY)
SETTINGS = ImportSettings(horizontal_crs="EPSG:5514")
CLIP = (LEVEL0[0] - 100.0, LEVEL0[1] - 100.0, LEVEL0[2] + 100.0, LEVEL0[3] + 100.0)


def _query(box: tuple[float, float, float, float]) -> dict[str, Any]:
    min_e, min_n, max_e, max_n = box
    return {"clip": {"type": "bbox", "min_e": min_e, "min_n": min_n, "max_e": max_e, "max_n": max_n}}


# --- fixtures -----------------------------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    """Fresh registries with the built-in readers and providers, a private provider cache, closed breakers,
    and no waiting."""
    monkeypatch.setattr(registry, "_READERS", {})
    monkeypatch.setattr(registry, "_PROVIDERS", {})
    monkeypatch.setattr(registry, "_PLUGIN_REPORT", None)
    monkeypatch.setattr(registry, "entry_points", lambda group: [])
    monkeypatch.setattr(config, "config_path", lambda: tmp_path / "user-config" / "config.toml")
    register_builtin_readers()
    register_imagery_readers()
    register_vector_readers()
    register_builtin_providers()
    monkeypatch.setattr("coypu_document.locations.providers_cache_root", lambda: tmp_path / "provider-cache")
    monkeypatch.setattr(wms, "_sleep", lambda seconds, token=None: None)
    monkeypatch.setattr(wms, "_BREAKERS", {})
    monkeypatch.setattr(cuzk_parcels, "_sleep", lambda seconds, token=None: None)


@pytest.fixture
def cadastre(monkeypatch):
    """The synthetic cadastre, which the two providers are pointed at. The allow-lists stay on; they only
    gain the loopback host and its port."""
    with cadastre_service.synthetic_cadastre_service() as state:
        port = int(state.url.rsplit(":", 1)[1])
        monkeypatch.setattr(wms, "ALLOWED_SCHEMES", ("http", "https"))
        monkeypatch.setattr(wms, "ALLOWED_HOSTS", ("127.0.0.1",))
        monkeypatch.setattr(wms, "ALLOWED_PORTS", (None, port))
        monkeypatch.setattr(
            wms,
            "CADASTRE_CAPABILITIES_URL",
            f"{state.url}/wms?SERVICE=WMS&REQUEST=GetCapabilities&VERSION=1.3.0",
        )
        monkeypatch.setattr(cuzk_parcels, "ENDPOINT", f"{state.url}/wfs")
        monkeypatch.setattr(cuzk_parcels, "ALLOWED_SCHEMES", ("http", "https"))
        monkeypatch.setattr(cuzk_parcels, "ALLOWED_HOSTS", ("127.0.0.1",))
        yield state


@pytest.fixture
def requests_sent(monkeypatch):
    """Every URL a requests.Session is asked for."""
    sent: list[str] = []
    original = requests.Session.request

    def spy(self, method, url, **kwargs):
        sent.append(url)
        return original(self, method, url, **kwargs)

    monkeypatch.setattr(requests.Session, "request", spy)
    return sent


def _import_cadastre(box=CLIP, *, project: ProjectCRS = KROVAK, layers: tuple[str, ...] | None = None):
    settings = SETTINGS if layers is None else ImportSettings(horizontal_crs="EPSG:5514", layers=layers)
    return run_provider_import("cuzk-cadastre-wms", _query(box), SourceKind.IMAGERY, settings, project, {})


def _overlay(outcome, source_id: str = "cadastre") -> wms.WmsLayer:
    (source,) = outcome.payloads.values()
    assert isinstance(source, wms.WmsSource)
    layer = layer_for_payload(source_id, source)
    assert isinstance(layer, wms.WmsLayer)
    return layer


def _ortho() -> RasterLayer:
    """A 1 m orthophoto over the test tile and its border: a colour that changes across the tile, so a pixel
    test cannot pass on one flat colour."""
    size = 712
    e = np.arange(size)
    n = np.arange(size)
    ee, nn = np.meshgrid(e, n)
    rgb = np.stack([(ee * 7) % 200 + 20, (nn * 5) % 180 + 40, ((ee + nn) * 3) % 160 + 60], axis=-1).astype(
        np.uint8
    )
    raster = ImageryRaster(
        origin_e=LEVEL0[0] - 100.0,
        origin_n=LEVEL0[3] + 100.0,
        cell_e=1.0,
        cell_n=1.0,
        rgb=rgb,
        valid=np.ones((size, size), dtype=bool),
        native_resolution_m=1.0,
    )
    return RasterLayer("ortho", raster)


# --- the WMS layer: the axis order, the capabilities, the import --------------------------------------------


def test_getmap_asks_wms_1_3_0_in_epsg_5514_with_the_east_first():
    layer = wms.WmsSublayer("parcel_boundaries", "hranice_parcel", "Parcel boundaries", 0.0, 5000.0)
    source = wms.WmsSource("p", "label", "https://services.cuzk.gov.cz/wms/local-km-wms.asp?", (layer,), CLIP)
    url = wms.getmap_url(source, [layer], (-752200.0, -1032200.0, -752000.0, -1032000.0), 512, 256)
    assert url.startswith("https://services.cuzk.gov.cz/wms/local-km-wms.asp?SERVICE=WMS&VERSION=1.3.0&")
    assert "REQUEST=GetMap" in url and "CRS=EPSG:5514" in url and "FORMAT=image/png&" in url
    # the probe of 2026-12-21: the live service draws this box east first, and nothing with the north first
    assert "BBOX=-752200.000,-1032200.000,-752000.000,-1032000.000" in url
    assert "WIDTH=512&HEIGHT=256" in url and "TRANSPARENT=TRUE" in url and "LAYERS=hranice_parcel" in url


def test_the_capabilities_give_the_endpoint_the_largest_side_and_each_layers_scale(cadastre):
    caps = wms.parse_capabilities(cadastre_service.capabilities(cadastre))
    assert caps.endpoint == f"{cadastre.url}/wms?"
    assert caps.max_side == 4096 and "image/png" in caps.formats
    layers = {item["key"]: item for item in wms.descriptor_layers(caps, wms.CADASTRE_LAYERS)}
    assert layers["parcel_boundaries"]["max_scale"] == 5000.0 and layers["parcel_boundaries"]["default"]
    assert layers["parcel_numbers"]["max_scale"] == 2000.0 and layers["parcel_numbers"]["default"]
    assert not layers["buildings"]["default"]


def test_the_test_hook_takes_only_a_bare_loopback_http_address(monkeypatch):
    for name in ("ALLOWED_SCHEMES", "ALLOWED_HOSTS", "ALLOWED_PORTS", "CADASTRE_CAPABILITIES_URL"):
        monkeypatch.setattr(wms, name, getattr(wms, name))
    for name in ("ENDPOINT", "ALLOWED_SCHEMES", "ALLOWED_HOSTS"):
        monkeypatch.setattr(cuzk_parcels, name, getattr(cuzk_parcels, name))
    for bad in (
        "https://127.0.0.1:8123",
        "http://maps.example.invalid:8123",
        "http://127.0.0.1:8123/wms",
        "http://user@127.0.0.1:8123",
        "http://127.0.0.1:8123?x=1",
    ):
        for module in (wms, cuzk_parcels):
            with pytest.raises(ValueError):
                module.use_test_service(bad)
    wms.use_test_service("")
    cuzk_parcels.use_test_service(None)
    assert wms.ALLOWED_HOSTS == ("services.cuzk.gov.cz",) and wms.ALLOWED_SCHEMES == ("https",)
    assert cuzk_parcels.ALLOWED_HOSTS == ("services.cuzk.gov.cz",)
    wms.use_test_service("http://127.0.0.1:8123")
    cuzk_parcels.use_test_service("http://127.0.0.1:8123")
    assert wms.CADASTRE_CAPABILITIES_URL.startswith(
        "http://127.0.0.1:8123/wms?SERVICE=WMS&REQUEST=GetCapabilities"
    )
    assert cuzk_parcels.ENDPOINT == "http://127.0.0.1:8123/wfs"
    assert wms.check_url("http://127.0.0.1:8123/wms?") and wms.check_url(
        "https://services.cuzk.gov.cz/wms/x.asp?"
    )
    with pytest.raises(ValueError):
        wms.check_url("http://127.0.0.1:9999/wms?")  # another port of the loopback host is not the service


def test_capabilities_with_a_dtd_are_refused():
    with pytest.raises(MessageError) as refused:
        wms.parse_capabilities(b"<!DOCTYPE x [<!ENTITY a 'b'>]><WMS_Capabilities/>")
    assert refused.value.key == "wms.capabilities_unreadable"


def test_the_cadastre_import_reads_only_the_capabilities_and_chooses_boundaries_and_numbers(cadastre):
    outcome = _import_cadastre()
    (source,) = outcome.payloads.values()
    assert isinstance(source, wms.WmsSource)
    assert [layer.key for layer in source.layers] == ["parcel_boundaries", "parcel_numbers"]
    assert source.endpoint == f"{cadastre.url}/wms?"
    assert [seen.query.get("REQUEST") for seen in cadastre.log] == ["GetCapabilities"]
    assert outcome.dataset.licence == "CC BY 4.0"
    assert "ČÚZK" in outcome.dataset.attribution
    chosen = _import_cadastre(layers=("buildings",))
    (only,) = chosen.payloads.values()
    assert [layer.name for layer in only.layers] == ["POL_BUDOV"]


def test_a_project_not_in_epsg_5514_is_refused_with_the_crs_named_and_nothing_is_requested(
    cadastre, requests_sent
):
    with pytest.raises(ValueError) as refused:
        run_provider_import(
            "cuzk-cadastre-wms",
            _query((500000.0, 5550000.0, 500500.0, 5550500.0)),
            SourceKind.IMAGERY,
            ImportSettings(horizontal_crs="EPSG:32633"),
            UTM,
            {},
        )
    assert "EPSG:5514" in str(refused.value) and UTM.name in str(refused.value)
    assert requests_sent == [] and cadastre.log == []


def test_capabilities_that_name_another_host_are_refused_before_any_getmap(cadastre, requests_sent):
    cadastre.getmap_endpoint = "https://maps.example.invalid/wms?"
    with pytest.raises(ValueError) as refused:
        _import_cadastre()
    assert "maps.example.invalid" in str(refused.value)
    assert all(url.startswith(cadastre.url) for url in requests_sent)
    assert [seen.query.get("REQUEST") for seen in cadastre.log] == ["GetCapabilities"]
    # the capabilities themselves are refused, before a descriptor is written
    with pytest.raises(ValueError):
        wms.parse_capabilities(cadastre_service.capabilities(cadastre))
    assert not list((FsPath(locations.providers_cache_root()) / "cuzk-cadastre-wms").rglob("*.wms"))


def test_a_descriptor_whose_endpoint_is_not_allowed_is_refused(tmp_path, cadastre):
    payload = {
        "format": wms.DESCRIPTOR_FORMAT,
        "version": wms.DESCRIPTOR_VERSION,
        "provider_id": "cuzk-cadastre-wms",
        "label": "x",
        "endpoint": "https://maps.example.invalid/wms?",
        "crs": "EPSG:5514",
        "image_format": "image/png",
        "max_side": 4096,
        "clip": list(CLIP),
        "layers": [
            {
                "key": "parcel_boundaries",
                "name": "hranice_parcel",
                "title": "t",
                "min_scale": 0.0,
                "max_scale": 5000.0,
                "default": True,
            }
        ],
    }
    wms.write_descriptor(tmp_path, payload)
    with pytest.raises(ValueError) as refused:
        wms.read_descriptor(tmp_path / "cuzk-cadastre-wms.wms")
    assert "host" in str(refused.value)


# --- acceptance 1 to 3: the blend, the opacity, the scale range ---------------------------------------------


def _line_pixels(layer: wms.WmsLayer) -> np.ndarray:
    _rgb, alpha = layer.render_rgba(LEVEL0, IMAGE_SIZE)
    return alpha == 255


def test_the_overlay_is_blended_at_eighty_percent_and_the_orthophoto_is_unchanged_elsewhere(cadastre):
    overlay = _overlay(_import_cadastre())
    ortho = _ortho()
    base_rgb, base_valid, _coverage, _winners = compose_coverage([ortho], LEVEL0, IMAGE_SIZE)
    rgb, valid, _coverage, _winners = compose_coverage([ortho, overlay], LEVEL0, IMAGE_SIZE)
    assert np.array_equal(rgb, base_rgb) and np.array_equal(valid, base_valid)  # an overlay is never chosen
    blended, blended_valid, drawn = blend_overlays(base_rgb, base_valid, [ortho, overlay], LEVEL0, IMAGE_SIZE)
    lines = _line_pixels(overlay)
    assert drawn == ("cadastre",)
    assert lines.sum() > 1000  # every 60 m in E and 40 m in N, 3 px wide
    line = np.broadcast_to(np.array(LINE_COLOUR, dtype=np.uint8), base_rgb.shape)
    expected = mix(base_rgb, line, np.full(lines.shape, 0.8))
    assert np.array_equal(blended[lines], expected[lines])
    clear = _overlay_alpha(overlay) == 0
    assert clear.sum() > 100_000 and np.array_equal(blended[clear], base_rgb[clear])
    assert np.array_equal(blended_valid, base_valid)
    # one line pixel by hand: 0.2 of the orthophoto and 0.8 of the line colour, rounded half up
    row, col = map(int, np.argwhere(lines)[0])
    assert tuple(blended[row, col]) == tuple(
        int(math.floor(0.2 * float(base_rgb[row, col, k]) + 0.8 * LINE_COLOUR[k] + 0.5)) for k in range(3)
    )


def _overlay_alpha(layer: wms.WmsLayer) -> np.ndarray:
    return layer.render_rgba(LEVEL0, IMAGE_SIZE)[1]


def _flat_terrain() -> TerrainStack:
    size = 800
    heights = np.full((size, size), 150.0)
    grid = TerrainGrid(LEVEL0[0] - 140.0, LEVEL0[3] + 140.0, 1.0, 1.0, heights)
    return TerrainStack((GridSurface(grid),), ("terrain",))


def test_a_composed_tile_shows_the_lines_over_the_orthophoto_against_a_second_run_without_them(cadastre):
    overlay = _overlay(_import_cadastre())
    ortho = _ortho()
    stack = _flat_terrain()
    base = compose_tile([ortho], stack, (140.0, 160.0), 0, TILE_IX, TILE_IY)
    tile = compose_tile([ortho, overlay], stack, (140.0, 160.0), 0, TILE_IX, TILE_IY)
    assert tile.source_ids == ("ortho", "cadastre") and base.source_ids == ("ortho",)
    base_px = np.asarray(Image.open(io.BytesIO(base.jpeg)).convert("RGB")).astype(int)
    tile_px = np.asarray(Image.open(io.BytesIO(tile.jpeg)).convert("RGB")).astype(int)
    alpha = _overlay_alpha(overlay)
    far = np.ones_like(alpha, dtype=bool)
    for shift in range(-6, 7):  # a JPEG's 8 x 8 blocks blur a line into its neighbours
        far &= np.roll(alpha, shift, axis=0) == 0
        far &= np.roll(alpha, shift, axis=1) == 0
    assert far.sum() > 100_000
    assert np.abs(tile_px[far] - base_px[far]).mean() < 2.0  # unchanged away from the lines
    lines = alpha == 255
    expected = 0.2 * base_px[lines] + 0.8 * np.array(LINE_COLOUR)
    # on the lines the tile is the blend, far nearer it than the orthophoto (JPEG blurs a 3 px line)
    assert np.abs(tile_px[lines] - expected).mean() * 3.0 < np.abs(base_px[lines] - expected).mean()


def test_opacity_zero_shows_the_orthophoto_alone_and_sends_no_getmap(cadastre):
    overlay = _overlay(_import_cadastre())
    overlay.opacity = 0.0
    ortho = _ortho()
    base_rgb, base_valid, _coverage, _winners = compose_coverage([ortho], LEVEL0, IMAGE_SIZE)
    blended, _valid, drawn = blend_overlays(base_rgb, base_valid, [ortho, overlay], LEVEL0, IMAGE_SIZE)
    assert drawn == () and np.array_equal(blended, base_rgb)
    assert cadastre.requests("GetMap") == []
    overlay.opacity = 1.0
    full, _valid, _drawn = blend_overlays(base_rgb, base_valid, [ortho, overlay], LEVEL0, IMAGE_SIZE)
    lines = _line_pixels(overlay)
    assert np.array_equal(full[lines], np.broadcast_to(np.array(LINE_COLOUR, np.uint8), full.shape)[lines])


def test_zoomed_out_past_the_scale_limit_no_request_is_sent_and_the_warning_names_the_scale_once(cadastre):
    overlay = _overlay(_import_cadastre())
    for _ in range(2):
        rgb, alpha = overlay.render_rgba(tile_bounds(1, TILE_IX // 2, TILE_IY // 2), IMAGE_SIZE)  # 2 m pixels
        assert not alpha.any()
    assert cadastre.requests("GetMap") == []
    refs = [ref for ref in overlay.warning_refs() if ref.key == "imagery.overlay_out_of_scale"]
    assert len(refs) == 1 and refs[0].args["scale"] == 5000
    assert "1:5000" in refs[0].message


def test_only_the_layers_in_their_scale_range_are_asked(cadastre):
    overlay = _overlay(_import_cadastre())
    overlay.render_rgba(LEVEL0, IMAGE_SIZE)  # 1 m pixels: 1:3571, past the numbers' 1:2000
    finer = (LEVEL0[0], LEVEL0[3] - 256.0, LEVEL0[0] + 256.0, LEVEL0[3])  # 0.5 m pixels: 1:1786
    overlay.render_rgba(finer, IMAGE_SIZE)
    asked = [seen.query["LAYERS"] for seen in cadastre.requests("GetMap")]
    assert asked == ["hranice_parcel", "hranice_parcel,parcelni_cisla"]


def test_a_window_over_4096_pixels_is_asked_in_parts_and_an_answer_is_cached(cadastre):
    overlay = _overlay(_import_cadastre((LEVEL0[0], LEVEL0[1], LEVEL0[0] + 2000.0, LEVEL0[1] + 500.0)))
    box = (LEVEL0[0], LEVEL0[1], LEVEL0[0] + 2000.0, LEVEL0[1] + 400.0)
    drawn = overlay.render_window(box, 5000, 1000)
    assert drawn.missing == 0 and drawn.alpha.any()
    sizes = [(int(seen.query["WIDTH"]), int(seen.query["HEIGHT"])) for seen in cadastre.requests("GetMap")]
    assert len(sizes) == 2 and all(max(size) <= 4096 for size in sizes) and sum(w for w, _h in sizes) == 5000
    overlay.render_window(box, 5000, 1000)
    assert len(cadastre.requests("GetMap")) == 2  # the second render reads the provider cache


def test_a_failed_getmap_leaves_the_tile_without_the_overlay_and_reports_it(cadastre):
    overlay = _overlay(_import_cadastre())
    cadastre.getmap_status = 500
    drawn = overlay.render_window(LEVEL0, IMAGE_SIZE, IMAGE_SIZE)
    assert drawn.missing == 1 and not drawn.alpha.any()
    assert any(ref.key == "wms.request_failed" for ref in overlay.warning_refs())


# --- acceptance 2 over the wire: the opacity is stored, refused out of range, and in the fingerprint --------


async def _imagery_wire(tmp_path, cadastre) -> tuple[Wire, str, str]:
    import rasterio
    from affine import Affine

    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    terrain = tmp_path / "terrain.tif"
    with rasterio.open(
        terrain,
        "w",
        driver="GTiff",
        height=300,
        width=300,
        count=1,
        dtype="float64",
        crs="EPSG:5514",
        transform=Affine(2.0, 0.0, LEVEL0[0] - 44.0, 0.0, -2.0, LEVEL0[3] + 44.0),
    ) as ds:
        ds.write(np.full((300, 300), 150.0), 1)
    ortho = tmp_path / "ortho.tif"
    raster = _ortho().raster
    with rasterio.open(
        ortho,
        "w",
        driver="GTiff",
        height=712,
        width=712,
        count=3,
        dtype="uint8",
        crs="EPSG:5514",
        transform=Affine(1.0, 0.0, raster.origin_e, 0.0, -1.0, raster.origin_n),
    ) as ds:
        ds.write(np.moveaxis(raster.rgb, -1, 0))
    settings = {"horizontal_crs": "EPSG:5514"}
    await wire.ok("import.run", {"path": str(terrain), "kind": "terrain", "settings": settings})
    ortho_id = (await wire.ok("import.run", {"path": str(ortho), "kind": "imagery", "settings": settings}))[
        "source_id"
    ]
    cadastre_id = (
        await wire.ok(
            "import.run",
            {"provider": "cuzk-cadastre-wms", "query": _query(CLIP), "kind": "imagery", "settings": settings},
        )
    )["source_id"]
    return wire, ortho_id, cadastre_id


async def _revision(wire: Wire) -> int:
    return (await wire.ok("imagery.tiles", {"level": 0}))["revision"]


async def test_the_opacity_is_stored_refused_out_of_range_and_changes_the_imagery_revision(
    tmp_path, cadastre
):
    wire, ortho_id, cadastre_id = await _imagery_wire(tmp_path, cadastre)
    summaries = {item["id"]: item for item in (await wire.ok("source.list"))["sources"]}
    assert summaries[cadastre_id]["overlay"] is True and summaries[cadastre_id]["opacity"] == 0.8
    assert summaries[ortho_id]["overlay"] is False and summaries[ortho_id]["opacity"] == 1.0
    first = await _revision(wire)
    assert first == await _revision(wire)
    updated = await wire.ok("source.update", {"source_id": cadastre_id, "opacity": 0.5})
    assert updated["opacity"] == 0.5
    second = await _revision(wire)
    assert second != first
    assert wire.project.sources[cadastre_id].dataset.settings.opacity == 0.5
    for bad in (1.5, -0.1):
        reply, _blobs, _events = await wire.call("source.update", {"source_id": cadastre_id, "opacity": bad})
        assert (reply.type, reply.error.code, reply.error.key) == (
            "err",
            "E_BAD_PARAMS",
            "source.opacity_range",
        )
    terrain_id = next(
        source_id
        for source_id, entry in wire.project.sources.items()
        if entry.dataset.kind == SourceKind.TERRAIN
    )
    reply, _blobs, _events = await wire.call("source.update", {"source_id": terrain_id, "opacity": 0.5})
    assert (reply.type, reply.error.key) == ("err", "source.opacity_not_imagery")
    assert await _revision(wire) == second  # a refusal changes nothing
    await wire.ok("source.update", {"source_id": cadastre_id, "shown": False})
    assert await _revision(wire) not in (first, second)  # hiding the overlay recomposes
    await wire.ok("history.undo", {})
    assert wire.project.sources[cadastre_id].shown is True
    target = tmp_path / "opacity.coypub"
    await wire.ok("project.save", {"path": str(target)})
    await wire.ok("project.new", {})
    await wire.ok("project.open", {"path": str(target)})
    reopened = {item["id"]: item for item in (await wire.ok("source.list"))["sources"]}
    assert reopened[cadastre_id]["opacity"] == 0.5 and reopened[cadastre_id]["overlay"] is True
    assert reopened[ortho_id]["opacity"] == 1.0


async def test_an_import_with_an_opacity_out_of_range_is_refused(tmp_path, cadastre):
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    reply, _blobs, _events = await wire.call(
        "import.run",
        {
            "provider": "cuzk-cadastre-wms",
            "query": _query(CLIP),
            "kind": "imagery",
            "settings": {"horizontal_crs": "EPSG:5514", "opacity": 2.0},
        },
    )
    assert (reply.type, reply.error.key) == ("err", "source.opacity_range")
    assert cadastre.log == []


async def test_the_opacity_is_part_of_the_imagery_fingerprint_whatever_path_changes_it(tmp_path, cadastre):
    """The fingerprint alone, with no command to invalidate the cache: a project whose stored opacity differs
    (a reopened file, a replaced record) composes again."""
    wire, _ortho_id, cadastre_id = await _imagery_wire(tmp_path, cadastre)
    project = wire.project
    first = project.imagery_cache()
    assert project.imagery_cache() is first
    entry = project.sources[cadastre_id]
    entry.dataset = dataclasses.replace(
        entry.dataset, settings=dataclasses.replace(entry.dataset.settings, opacity=0.3)
    )
    second = project.imagery_cache()
    assert second is not first and second.revision != first.revision


async def test_an_overlay_at_opacity_zero_draws_the_orthophoto_tile_alone(tmp_path, cadastre):
    wire, _ortho_id, cadastre_id = await _imagery_wire(tmp_path, cadastre)
    await wire.ok("source.update", {"source_id": cadastre_id, "opacity": 0.0})
    revision = await _revision(wire)
    shown_tile, shown_blobs, _events = await wire.call(
        "imagery.tile", {"level": 0, "ix": TILE_IX, "iy": TILE_IY, "revision": revision}
    )
    assert shown_tile.type == "res", shown_tile.error
    assert cadastre_id not in shown_tile.result["source_ids"]
    await wire.ok("source.update", {"source_id": cadastre_id, "shown": False})
    hidden = await _revision(wire)
    hidden_tile, hidden_blobs, _events = await wire.call(
        "imagery.tile", {"level": 0, "ix": TILE_IX, "iy": TILE_IY, "revision": hidden}
    )
    assert bytes(shown_blobs["image"]) == bytes(hidden_blobs["image"])  # opacity 0 is the orthophoto alone


# --- acceptance 4: the parcels, split across two windows, and the checks report's areas ---------------------


def _import_parcels(box, project: ProjectCRS = KROVAK):
    settings = ImportSettings(horizontal_crs="EPSG:5514")
    return run_provider_import("cuzk-parcels-wfs", _query(box), SourceKind.BASEMAP, settings, project, {})


def test_parcels_split_across_two_windows_are_stored_once_with_their_boundaries_and_numbers(cadastre):
    box = (-746300.0, -1024900.0, -745700.0, -1024700.0)  # across E -746000: two windows of the 1 km grid
    outcome = _import_parcels(box)
    asked = cadastre.requests("GetFeature")
    assert len(asked) == 2
    seen_ids: set[str] = set()
    answers = [
        cadastre.parcels_in(tuple(float(v) for v in seen.query["BBOX"].split(",")[:4])) for seen in asked
    ]
    both = {parcel.gml_id for parcel in answers[0]} & {parcel.gml_id for parcel in answers[1]}
    assert both  # whole parcels: the column the windows' edge cuts comes in both answers
    for answer in answers:
        seen_ids.update(parcel.gml_id for parcel in answer)
    keys = [record.key for record in outcome.dataset.objects]
    assert len(keys) == len(set(keys))
    lines = [p for p in outcome.payloads.values() if isinstance(p, BaseMapPolyline)]
    texts = [p for p in outcome.payloads.values() if isinstance(p, BaseMapText)]
    assert len(lines) == len(seen_ids) and len(texts) == len(seen_ids)
    labels = {cadastre_service.grid_parcel(*_cell(parcel_id)).label for parcel_id in seen_ids}
    assert {text.text for text in texts} == labels
    assert all(line.layer == "parcels" and np.all(line.points[:, 2] == 0.0) for line in lines)
    assert all(text.layer == "parcel_numbers" for text in texts)
    assert all(np.array_equal(line.points[0], line.points[-1]) for line in lines)  # closed rings
    assert outcome.dataset.settings.height_mode in (None, "drape")


def _cell(gml_id: str) -> tuple[int, int]:
    _prefix, i, j = gml_id.split(".")
    return int(i), int(j)


def test_more_parcels_than_the_cap_refuse_the_fetch_with_the_count(cadastre, monkeypatch):
    monkeypatch.setattr(cuzk_parcels, "MAX_PARCELS", 5)
    with pytest.raises(OSError) as refused:
        _import_parcels((-747030.0, -1025000.0, -746830.0, -1024800.0))
    assert "more than 5 parcels" in str(refused.value) and "never cut" in str(refused.value)


def test_a_parcel_number_is_its_label_else_the_last_part_of_its_reference():
    assert cuzk_parcels.parcel_number("428/10", "761605-428/10") == "428/10"
    assert cuzk_parcels.parcel_number(None, "761605-432") == "432"
    assert cuzk_parcels.parcel_number("  ", "761605-st. 12") == "st. 12"
    assert cuzk_parcels.zone_of("761605-432") == "761605"


def _section(e: float, n: float, left: float, right: float, flags: int = 0):
    return SimpleNamespace(
        centre=(e, n),
        across=(0.0, 1.0),
        daylight_offset=(left, right),
        daylight_height=(0.0, 0.0),
        flags=flags,
    )


def test_the_parcels_crossed_and_their_areas_within_the_footprint_are_the_analytic_values(cadastre):
    """A straight corridor along E on the parcels' edge at N = -1024880, its daylight 12 m to the left and 9 m
    to the right, from E -746990 to -746745, crosses grid parcels as rectangles, 12 m of those north of the
    edge and 9 m of those south of it; the hole of a parcel with one is not counted."""
    cadastre.grid = False
    n_c, left, right = -1024880.0, 12.0, -9.0
    e0, e1 = -746990.0, -746770.0
    for i in range(-12450, -12446):
        cadastre.extra.append(cadastre_service.grid_parcel(i, -25622))  # N -1024880 to -1024840
        cadastre.extra.append(cadastre_service.grid_parcel(i, -25623))  # N -1024920 to -1024880
    hole_outer = (
        (-746770.0, -1024900.0),
        (-746700.0, -1024900.0),
        (-746700.0, -1024850.0),
        (-746770.0, -1024850.0),
        (-746770.0, -1024900.0),
    )
    hole_inner = (
        (-746765.0, -1024885.0),
        (-746760.0, -1024885.0),
        (-746760.0, -1024875.0),
        (-746765.0, -1024875.0),
        (-746765.0, -1024885.0),
    )
    cadastre.extra.append(
        Parcel("CP.hole", "99", "600001-99", (hole_outer, hole_inner), (-746740.0, -1024870.0))
    )
    outcome = _import_parcels((-747030.0, -1024930.0, -746690.0, -1024830.0))
    stations = np.linspace(e0, e1, 23)
    sections = [_section(float(e), n_c, left, right) for e in stations]
    sections.append(_section(e1 + 25.0, n_c, left, right))  # into the parcel with a hole
    footprint = parcel_checks.footprint([sections])
    by_key = {record.key: outcome.payloads[record.id] for record in outcome.dataset.objects}
    rows = {row.number: row for row in parcel_checks.crossings([by_key], footprint)}
    expected: dict[str, float] = {}
    for i in range(-12450, -12446):
        cell_e0 = i * CELL_E
        width = max(0.0, min(e1 + 25.0, cell_e0 + CELL_E) - max(e0, cell_e0))
        expected[cadastre_service.grid_parcel(i, -25622).label] = width * left
        expected[cadastre_service.grid_parcel(i, -25623).label] = width * -right
    expected["99"] = 25.0 * (left - right) - 5.0 * 10.0  # the 5 m by 10 m hole lies inside the band
    for number, area in expected.items():
        if area <= 0.0:
            assert number not in rows
            continue
        assert abs(rows[number].area_m2 - area) <= 0.5, (number, rows[number].area_m2, area)
        assert rows[number].zone == "600001"


def test_a_structure_section_breaks_the_footprint():
    sections = [_section(float(e), 0.0, 5.0, -5.0) for e in (0.0, 10.0, 20.0)]
    sections.append(_section(30.0, 0.0, 5.0, -5.0, flags=parcel_checks.BREAK_FLAGS))
    sections += [_section(float(e), 0.0, 5.0, -5.0) for e in (40.0, 50.0)]
    footprint = parcel_checks.footprint([sections])
    assert abs(footprint.area - (20.0 * 10.0 + 10.0 * 10.0)) < 1e-9


# --- the Kralupy design: the checks report, the report export and a plan sheet ------------------------------


async def _kralupy_corridor(tmp_path) -> tuple[Wire, str, tuple[float, float, float, float], Any]:
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    await wire.ok("import.coypu", {"path": str(KRALUPY_COYPU)})
    alignment_id = (await wire.ok("project.get"))["alignments"][0]["alignment_id"]
    await wire.ok("design.derive", {"alignment_id": alignment_id})
    design_id = next(
        row.id for row in wire.project.design.values() if row.kind == migrations.ALIGNMENT_DESIGN_KIND
    )
    alignment = alignment_of(wire.project, design_id)
    s0 = float(alignment.horizontal.station_start)
    box = _stations_box(alignment, s0, s0 + 600.0, margin=120.0)
    await wire.ok(
        "import.run",
        {
            "path": str(_write_terrain(tmp_path / "ground.las", box)),
            "kind": "terrain",
            "settings": {"horizontal_crs": "EPSG:5514"},
        },
    )
    for item in (await wire.ok("section.list"))["sections"]:
        region = {
            "station_from": s0,
            "station_to": float(alignment.horizontal.station_end),
            "section_ref": item["section_ref"],
        }
        reply, _, _ = await wire.call("section.assign", {"design_id": design_id, "regions": [region]})
        if reply.type == "res":
            break
    await wire.ok("corridor.build", {"design_id": design_id, "spacing_m": 5.0})
    return wire, design_id, box, alignment


async def test_on_kralupy_the_checks_report_and_the_report_export_list_the_parcels_crossed(
    tmp_path, cadastre
):
    from shapely import box as shapely_box

    wire, _design_id, box, _alignment = await _kralupy_corridor(tmp_path)
    await wire.ok(
        "import.run",
        {
            "provider": "cuzk-parcels-wfs",
            "query": _query(box),
            "kind": "basemap",
            "settings": {"horizontal_crs": "EPSG:5514"},
        },
    )
    issues = await wire.ok("checks.issues", {})
    parcels = issues["parcels"]
    assert len(parcels) > 10
    assert all(row["zone"] == "600001" and row["area_m2"] > 0.0 for row in parcels)
    assert len({row["reference"] for row in parcels}) == len(parcels)
    # the grid parcels tile the plane, so their areas within the footprint add up to the footprint's area
    # within the parcels the fetch covered
    project = wire.project
    footprint = parcel_checks.footprint(parcel_checks.variant_corridors(project, project.active_variant_id()))
    fetched = parcel_checks.parcel_sources(project)[0]
    outlines = cuzk_parcels.parcel_outlines(fetched)
    covered = shapely_box(
        min(o.rings[0][:, 0].min() for o in outlines),
        min(o.rings[0][:, 1].min() for o in outlines),
        max(o.rings[0][:, 0].max() for o in outlines),
        max(o.rings[0][:, 1].max() for o in outlines),
    )
    assert abs(sum(row["area_m2"] for row in parcels) - footprint.intersection(covered).area) <= 0.5
    await wire.ok("quantities.compute", {"job_id": "q"})
    target = tmp_path / "report.xlsx"
    await wire.ok("report.export", {"format": "xlsx", "path": str(target), "sections": ["parcels"]})
    with zipfile.ZipFile(target) as book:
        sheets = " ".join(
            book.read(name).decode("utf-8") for name in book.namelist() if name.endswith(".xml")
        )
    assert 'name="parcels"' in sheets and "Area within the footprint" in sheets
    assert f"<t>{parcels[0]['number']}</t>" in sheets


# --- acceptance 5: a plan sheet with the cadastre and the parcels beneath the design ------------------------


async def _plan_with_sources(tmp_path, cadastre) -> tuple[Wire, str, str, str]:
    wire, design_id, box, alignment = await _kralupy_corridor(tmp_path)
    settings = {"horizontal_crs": "EPSG:5514"}
    cadastre_id = (
        await wire.ok(
            "import.run",
            {"provider": "cuzk-cadastre-wms", "query": _query(box), "kind": "imagery", "settings": settings},
        )
    )["source_id"]
    parcels_id = (
        await wire.ok(
            "import.run",
            {"provider": "cuzk-parcels-wfs", "query": _query(box), "kind": "basemap", "settings": settings},
        )
    )["source_id"]
    s0 = float(alignment.horizontal.station_start)
    set_id = (await wire.ok("sheet_set.create", {"name": "Kralupy"}))["sheet_set_id"]
    sheet = (
        await wire.ok(
            "sheet.create",
            {"sheet_set_id": set_id, "title": "Plan", "template": "a3_landscape", "style": "neutral"},
        )
    )["sheet_id"]
    await wire.ok(
        "viewport.add",
        {
            "sheet_id": sheet,
            "viewport": {
                "kind": "plan",
                "rect": [20, 150, 390, 135],
                "scale_n": 1000,
                "target": {
                    "kind": "alignment_range",
                    "alignment_id": design_id,
                    "s_from": s0 + 100.0,
                    "s_to": s0 + 400.0,
                },
                "orientation": "along_alignment",
                "options": {"base_map_sources": cadastre_id, "basemap_records": parcels_id},
            },
        },
    )
    return wire, sheet, cadastre_id, parcels_id


async def _composed(wire: Wire, sheet: str):
    terrain = await handlers._ensure_terrain(wire.session, wire.project)
    index = await handlers._context_index(wire.session, wire.project, wire.project.context_cache())
    prepared = prepare(wire.project, sheet, terrain=terrain, context=index)
    return compose_sheet(prepared.view, prepared.sheet, prepared.definitions, load_font_metrics())


async def test_a_plan_sheet_draws_the_cadastre_and_the_parcels_beneath_the_design_with_the_attribution(
    tmp_path, cadastre
):
    wire, sheet, cadastre_id, parcels_id = await _plan_with_sources(tmp_path, cadastre)
    composed = await _composed(wire, sheet)
    items = composed.viewports[0].model_items
    layers = [item.layer for item in items]
    images = [item for item in items if isinstance(item, DrawingImage) and item.layer == "basemap.cadastre"]
    assert len(images) == 1
    with Image.open(io.BytesIO(images[0].png)) as image:
        assert image.mode == "RGBA" and image.getchannel("A").getextrema() == (0, 255)
    parcels = [item for item in items if isinstance(item, DrawingPath) and item.layer == "basemap.parcels"]
    assert parcels
    first_design = min(index for index, layer in enumerate(layers) if layer.startswith(("track", "corridor")))
    last_source = max(index for index, layer in enumerate(layers) if layer.startswith("basemap."))
    assert last_source < first_design  # drawn before, so beneath, the design
    texts = [item for item in composed.paper_items if isinstance(item, Text)]
    numbers = [text for text in texts if text.layer == "basemap.parcel_numbers"]
    assert numbers and all(re.fullmatch(r"\d+/\d+", text.text) for text in numbers)
    (attribution,) = [text for text in texts if text.role == "attribution"]
    assert (
        "ČÚZK" in attribution.text and attribution.text.count("©") == 2
    )  # the map's and the parcels', once each
    assert not [issue for issue in composed.issues if issue.key == "drawing.basemap_unavailable"]
    for fmt in ("pdf", "dxf", "svg"):
        target = tmp_path / f"plan.{fmt}"
        exported = await wire.ok("drawing.export", {"sheet_ids": [sheet], "format": fmt, "path": str(target)})
        assert not [issue for issue in exported["issues"] if issue["key"] == "drawing.basemap_unavailable"]
        assert target.stat().st_size > 0
    svg = (tmp_path / "plan.svg").read_text(encoding="utf-8")
    assert "data:image/png;base64," in svg and "ČÚZK" in svg
    dxf = (tmp_path / "plan.dxf").read_text(encoding="utf-8", errors="replace")
    assert "basemap.parcels" in dxf.lower() and "basemap.cadastre" in dxf.lower()
    pdf = (tmp_path / "plan.pdf").read_bytes()
    assert b"/SMask" in pdf  # the overlay keeps its transparency on paper
    assert cadastre_id and parcels_id


async def test_a_failing_cadastre_service_leaves_the_sheet_without_it_and_says_so(tmp_path, cadastre):
    wire, sheet, _cadastre_id, _parcels_id = await _plan_with_sources(tmp_path, cadastre)
    cadastre.getmap_status = 503
    composed = await _composed(wire, sheet)
    items = composed.viewports[0].model_items
    assert not [item for item in items if item.layer == "basemap.cadastre"]
    assert [item for item in items if item.layer == "basemap.parcels"]  # the records still draw
    assert [issue for issue in composed.issues if issue.key == "drawing.basemap_unavailable"]
    assert any(item.layer.startswith("track") for item in items)
    target = tmp_path / "plan.pdf"
    exported = await wire.ok("drawing.export", {"sheet_ids": [sheet], "format": "pdf", "path": str(target)})
    assert target.stat().st_size > 0
    assert [issue for issue in exported["issues"] if issue["key"] == "drawing.basemap_unavailable"]


# --- the live capabilities: deselected by default -----------------------------------------------------------


@pytest.mark.network
def test_the_live_cadastral_map_capabilities_offer_the_layers_in_epsg_5514(monkeypatch):
    monkeypatch.setattr(wms, "_BREAKERS", {})
    caps = wms.cuzk_cadastre_provider()._capabilities()
    layers = wms.descriptor_layers(caps, wms.CADASTRE_LAYERS)
    assert caps.endpoint.startswith("https://services.cuzk.gov.cz/")
    assert [layer["key"] for layer in layers] == ["parcel_boundaries", "parcel_numbers", "buildings"]
    assert caps.max_side == 4096
