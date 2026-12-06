"""T-151, Part A: the ČÚZK DMP 1G provider (`io/providers/cuzk_terrain.py`). A surface model by map sheet,
suggested
as one (`surface_model`), recorded as one whatever the request sent, and skipped by the bare-ground queries.
The
service is a loopback fake (no network), and the provider cache is a private folder of the test.
"""

from __future__ import annotations

import threading
from http.server import ThreadingHTTPServer

import numpy as np
import pytest

from coypu_builder import config
from coypu_builder.domain.sources import ImportSettings, SourceKind
from coypu_builder.domain.terrain_surface import TerrainStack, surface_for_source
from coypu_builder.io.gis import cuzk_atom
from coypu_builder.io.gis.cuzk_atom import CuzkDataset
from coypu_builder.io.providers import cache as provider_cache
from coypu_builder.io.providers import cuzk_terrain, register_builtin_providers
from coypu_builder.io.sources import registry
from coypu_builder.io.sources.runner import inspect_provider, run_provider_import
from coypu_builder.io.terrain import register_builtin_readers
from fixtures.synthetic.cuzk_service import BBOX_QUERY, KROVAK, SHEET_BOXES, _laz_zip, _publish
from test_cuzk_atom import Handler as AtomHandler
from test_cuzk_atom import State as AtomState

SETTINGS = ImportSettings(horizontal_crs="EPSG:5514", vertical_crs="EPSG:5705", surface_model=False)


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    """Fresh registries with the built-in readers and providers, a private provider cache, and no waiting."""
    monkeypatch.setattr(registry, "_READERS", {})
    monkeypatch.setattr(registry, "_PROVIDERS", {})
    monkeypatch.setattr(registry, "_PLUGIN_REPORT", None)
    monkeypatch.setattr(registry, "entry_points", lambda group: [])
    monkeypatch.setattr(config, "config_path", lambda: tmp_path / "user-config" / "config.toml")
    register_builtin_readers()
    register_builtin_providers()
    monkeypatch.setattr(provider_cache, "providers_cache_root", lambda: tmp_path / "provider-cache")
    monkeypatch.setattr(cuzk_atom, "_sleep", lambda seconds: None)


@pytest.fixture
def atom():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), AtomHandler)
    httpd.state = AtomState()
    thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    httpd.state.base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        yield httpd.state
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


@pytest.fixture
def dmp(atom, monkeypatch, tmp_path):
    """A loopback ČÚZK DMP 1G service of two sheets; the allow-list stays on, and only the loopback host "
    "joins it."""
    monkeypatch.setattr(cuzk_atom, "ALLOWED_SCHEMES", ("http", "https"))
    monkeypatch.setattr(cuzk_atom, "ALLOWED_HOSTS", ("127.0.0.1", *cuzk_atom.ALLOWED_HOSTS))
    monkeypatch.setitem(cuzk_atom.SERVICE_FEEDS, CuzkDataset.DMP1G, atom.base + "/DMP1G.xml")
    work = tmp_path / "work"
    work.mkdir()
    bodies = {code: _laz_zip(work, code, seed=number) for number, code in enumerate(SHEET_BOXES, 1)}
    _publish(atom, bodies, dataset=CuzkDataset.DMP1G)
    return atom


def test_dmp1g_is_registered_beside_dmr5g_and_dmr4g_as_a_las_surface_model():
    found = {p.provider_id: p for p in registry.providers()}
    provider = found["cuzk-dmp1g"]
    assert provider.format_id == "las"
    assert provider.surface_model is True
    assert provider.licence == found["cuzk-dmr5g"].licence == "CC BY 4.0"
    assert provider.attribution == "© ČÚZK"


def test_the_dmp1g_feed_is_the_one_the_atom_client_names():
    assert (
        cuzk_atom.SERVICE_FEEDS[CuzkDataset.DMP1G] == "https://atom.cuzk.gov.cz/DMP1G-SJTSK/DMP1G-SJTSK.xml"
    )


def test_the_dmp1g_provider_says_it_is_a_surface_model_and_the_dmr5g_does_not():
    dmp1g = cuzk_terrain.cuzk_dmp1g_provider()
    dmr5g = cuzk_terrain.cuzk_dmr5g_provider()
    assert dmp1g.surface_model is True and dmr5g.surface_model is False
    assert dmp1g.description.startswith(
        "A surface model: buildings and vegetation included. It gives building and canopy heights, and "
        "bare-ground queries skip it."
    )


def test_inspect_suggests_the_surface_model_flag(dmp):
    _provider, report = inspect_provider("cuzk-dmp1g", BBOX_QUERY, KROVAK, {})
    assert report.suggested.surface_model is True
    assert report.suggested.horizontal_crs == "EPSG:5514"


def test_an_import_records_the_flag_whatever_the_request_sent(dmp):
    outcome = run_provider_import("cuzk-dmp1g", BBOX_QUERY, SourceKind.TERRAIN, SETTINGS, KROVAK, {})
    assert outcome.dataset.settings.surface_model is True
    assert outcome.dataset.origin.provider_id == "cuzk-dmp1g"
    assert outcome.dataset.format_id == "las"


def test_a_bare_ground_query_skips_the_dmp1g_source_while_the_display_sees_it(dmp):
    outcome = run_provider_import("cuzk-dmp1g", BBOX_QUERY, SourceKind.TERRAIN, SETTINGS, KROVAK, {})
    surface = surface_for_source(list(outcome.payloads.values()))
    stack = TerrainStack((surface,), surface_model=(outcome.dataset.settings.surface_model,))
    points = np.column_stack([np.linspace(-746950.0, -746100.0, 9), np.linspace(-1025500.0, -1024500.0, 9)])
    top, _owner = stack.heights_and_source(points[:, 0], points[:, 1])
    bare, _owner = stack.heights_and_source(points[:, 0], points[:, 1], bare_ground=True)
    assert np.isfinite(top).any()
    assert np.isnan(bare).all()
