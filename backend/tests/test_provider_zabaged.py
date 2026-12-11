"""T-154 A, acceptance 4 and 5: the ČÚZK ZABAGED provider, imported end to end against the loopback WFS of
`test_provider_wfs`. Synthetic features in EPSG:5514, with the attribute names the probe confirmed. The live
probe's answers are not copied here."""

from __future__ import annotations

import pytest
from websockets.asyncio.client import connect

import test_import_framework as framework
from coypu_io_gis.providers import cuzk_zabaged, fetch, register_builtin_providers
from coypu_io_gis.sources.registry import providers
from coypu_io_gis.sources.runner import inspect_provider, run_provider_import
from coypu_io_gis.vector import register_vector_readers
from coypu_kernel import __version__
from coypu_kernel.crs import ProjectCRS
from coypu_model.sources import ImportSettings, SourceKind
from test_import_framework import _call, _session
from test_provider_wfs import WfsState, _cluster, wfs_server  # noqa: F401  (the loopback WFS fixture)

isolated_registry = framework.isolated_registry  # the framework's autouse private registry
server_url = framework.server_url  # the live server of the framework, as its own fixture

KROVAK = ProjectCRS("EPSG:5514")
SETTINGS = ImportSettings(horizontal_crs="EPSG:5514", coordinate_order="EN")
# 7 km by 4.5 km, buffered by 250 m: the buffered clip lies inside two columns (E -752 km to -744 km, edge at
# -748 km) and two rows (N -1 028 km to -1 020 km, edge at -1 024 km), so a clip touches exactly four boxes
CLIP = {
    "clip": {
        "type": "bbox",
        "min_e": -751_500.0,
        "min_n": -1_027_000.0,
        "max_e": -744_500.0,
        "max_n": -1_023_100.0,
    }
}
FAR_CLIP = {
    "clip": {
        "type": "bbox",
        "min_e": -600_000.0,
        "min_n": -1_000_000.0,
        "max_e": -599_000.0,
        "max_n": -999_000.0,
    }
}
BOXES = 4
VEG_TYPES = 5
WATER_TYPES = 2
UA = f"COYPU-Builder/{__version__} (CUZK ZABAGED client)"


@pytest.fixture
def zabaged(wfs_server, monkeypatch):  # noqa: F811
    register_builtin_providers()
    register_vector_readers()
    monkeypatch.setattr(cuzk_zabaged, "ENDPOINT", wfs_server.base + "/WFSServer")
    monkeypatch.setattr(cuzk_zabaged, "ALLOWED_SCHEMES", ("http", "https"))
    monkeypatch.setattr(cuzk_zabaged, "ALLOWED_HOSTS", ("127.0.0.1",))
    sleeps: list[float] = []
    monkeypatch.setattr(cuzk_zabaged, "_sleep", lambda seconds, token=None: sleeps.append(seconds))
    wfs_server.sleeps = sleeps
    _populate(wfs_server)
    return wfs_server


def _populate(state: WfsState) -> None:
    # a wood that straddles the common edge of the two columns (E = -748 000): it is returned twice, kept once
    state.add("Lesní_půda_se_stromy", "2001", -748_050.0, -1_025_100.0, -747_950.0, -1_025_000.0)
    # a categorised wood: VYSKA_K class 3 (8 to 20 m) and DRUH_K J (needleleaved)
    state.add(
        "Lesní_půda_se_stromy_kategorizovaná__plocha_",
        "3001",
        -750_100.0,
        -1_025_100.0,
        -750_000.0,
        -1_025_000.0,
    )
    state.features["Lesní_půda_se_stromy_kategorizovaná__plocha_"][-1]["feature"]["properties"] = {
        "fid_zbg": "3001",
        "vyska_k": "3",
        "druh_k": "J",
    }
    state.add("Liniová_vegetace", "4001", -745_100.0, -1_025_100.0, -745_000.0, -1_025_000.0)
    state.features["Liniová_vegetace"][-1]["feature"]["properties"] = {"FID_ZBG": "4001", "TYPVEG_K": "S"}
    state.add("Liniová_vegetace", "4002", -745_100.0, -1_024_100.0, -745_000.0, -1_024_000.0)
    state.features["Liniová_vegetace"][-1]["feature"]["properties"] = {"FID_ZBG": "4002", "TYPVEG_K": "X"}
    state.add("Lesní_půda_s_křovinatým_porostem", "5002", -750_100.0, -1_024_100.0, -750_000.0, -1_024_000.0)
    state.features["Lesní_půda_s_křovinatým_porostem"][-1]["feature"]["properties"] = {"fid_zbg": ""}
    state.add("Vodní_tok", "7001", -745_000.0, -1_026_000.0, -744_900.0, -1_025_900.0)
    state.add("Vodní_plocha", "8001", -749_100.0, -1_026_100.0, -749_000.0, -1_026_000.0)
    state.features["Vodní_plocha"][-1]["feature"]["properties"] = {"FID_ZBG": "8001", "TYP_VP_P": "jezero"}
    state.add("Vodní_plocha", "8002", -749_500.0, -1_026_100.0, -749_400.0, -1_026_000.0)
    state.features["Vodní_plocha"][-1]["feature"]["properties"] = {
        "FID_ZBG": "8002",
        "TYP_VP_P": "ostatní vodní plocha",
    }


def _outcome(cache_dir, kind, query=CLIP, settings=SETTINGS, previous=None):
    return run_provider_import(
        "cuzk-zabaged", query, kind, settings, KROVAK, {}, previous=previous, cache_dir=cache_dir
    )


def _by_key(outcome) -> dict:
    return {payload.key: payload for payload in outcome.payloads.values()}


def test_the_provider_is_registered_under_its_id_with_its_licence_and_attribution():
    register_builtin_providers()
    (provider,) = [p for p in providers() if p.provider_id == "cuzk-zabaged"]
    assert provider.licence == "CC BY 4.0"
    assert provider.attribution == "© ČÚZK, ZABAGED®, CC BY 4.0"
    assert provider.kinds == frozenset({SourceKind.VEGETATION, SourceKind.WATER})


def test_the_gate_is_the_zabaged_host_only():
    assert cuzk_zabaged._check_url("https://ags.cuzk.gov.cz/arcgis/services/ZABAGED_POLOHOPIS/x") == (
        "https://ags.cuzk.gov.cz/arcgis/services/ZABAGED_POLOHOPIS/x"
    )
    for url in ("https://services.cuzk.gov.cz/x", "https://cuzk.gov.cz/x", "http://ags.cuzk.gov.cz/x"):
        with pytest.raises(ValueError):
            cuzk_zabaged._check_url(url)


def test_inspect_with_no_kind_estimates_each_kind_and_names_both_counts(zabaged):
    _provider, report = inspect_provider("cuzk-zabaged", CLIP, KROVAK, {})
    assert report.counts == {
        "boxes": BOXES,
        "requests_vegetation": BOXES * VEG_TYPES,
        "requests_water": BOXES * WATER_TYPES,
    }
    assert report.suggested.horizontal_crs == "EPSG:5514"
    assert report.suggested.coordinate_order == "EN"
    assert report.licence_hint == "CC BY 4.0"
    assert any("vegetation: 4 box(es)" in w and "at least 20 request(s)" in w for w in report.warnings)


def test_inspect_with_a_kind_estimates_that_kind_only(zabaged):
    _provider, report = inspect_provider("cuzk-zabaged", CLIP, KROVAK, {}, SourceKind.WATER)
    assert report.kind is SourceKind.WATER
    assert report.counts == {"boxes": BOXES, "requests": BOXES * WATER_TYPES}


def test_inspect_accepts_exactly_the_request_limit_and_refuses_one_more(zabaged, monkeypatch):
    monkeypatch.setattr(fetch, "MAX_REQUESTS_PER_FETCH", BOXES * VEG_TYPES)
    _provider, report = inspect_provider("cuzk-zabaged", CLIP, KROVAK, {}, SourceKind.VEGETATION)
    assert report.counts["requests"] == BOXES * VEG_TYPES
    monkeypatch.setattr(fetch, "MAX_REQUESTS_PER_FETCH", BOXES * VEG_TYPES - 1)
    with pytest.raises(ValueError, match="the clip needs 20 requests for vegetation"):
        inspect_provider("cuzk-zabaged", CLIP, KROVAK, {}, SourceKind.VEGETATION)
    assert zabaged.requests == []


def test_inspect_with_no_kind_is_refused_only_when_neither_kind_fits(zabaged, monkeypatch):
    monkeypatch.setattr(fetch, "MAX_REQUESTS_PER_FETCH", 7)
    with pytest.raises(ValueError, match="the clip needs 20 requests for vegetation, 8 requests for water"):
        inspect_provider("cuzk-zabaged", CLIP, KROVAK, {})
    assert zabaged.requests == []

    monkeypatch.setattr(fetch, "MAX_REQUESTS_PER_FETCH", 10)
    _provider, report = inspect_provider("cuzk-zabaged", CLIP, KROVAK, {})
    assert report.counts["requests_water"] == BOXES * WATER_TYPES
    assert any("more than the limit of 10, not fetched" in w for w in report.warnings)


def test_inspect_refuses_a_kind_the_provider_does_not_supply(zabaged):
    with pytest.raises(ValueError, match="supplies vegetation and water, not terrain"):
        inspect_provider("cuzk-zabaged", CLIP, KROVAK, {}, SourceKind.TERRAIN)


def test_a_vegetation_import_fetches_only_the_vegetation_types_and_keeps_one_copy_of_each_feature(
    zabaged, tmp_path
):
    outcome = _outcome(tmp_path / "cache", SourceKind.VEGETATION)
    assert len(zabaged.requests) == BOXES * VEG_TYPES
    keys = {payload.key: payload for payload in outcome.payloads.values()}
    assert set(keys) == {
        "zabaged:Lesní_půda_se_stromy:2001",
        "zabaged:Lesní_půda_se_stromy_kategorizovaná__plocha_:3001",
        "zabaged:Liniová_vegetace:4001",
    }


def test_vegetation_classifies_as_the_table_says_and_vyska_k_gives_the_height(zabaged, tmp_path):
    keys = _by_key(_outcome(tmp_path / "cache", SourceKind.VEGETATION))
    assert keys["zabaged:Lesní_půda_se_stromy:2001"].subclass == "wood"
    categorised = keys["zabaged:Lesní_půda_se_stromy_kategorizovaná__plocha_:3001"]
    assert categorised.subclass == "wood"
    assert categorised.attributes["height"] == 14.0
    assert categorised.attributes["leaf_type"] == "needleleaved"
    assert categorised.attributes["zabaged_type"] == "Lesní_půda_se_stromy_kategorizovaná__plocha_"
    assert keys["zabaged:Liniová_vegetace:4001"].subclass == "tree_row"


def test_the_water_import_keeps_lakes_streams_and_the_rest_of_the_water_areas(zabaged, tmp_path):
    outcome = _outcome(tmp_path / "cache", SourceKind.WATER)
    keys = _by_key(outcome)
    assert len(zabaged.requests) == BOXES * WATER_TYPES
    assert keys["zabaged:Vodní_plocha:8001"].subclass == "lake"
    assert keys["zabaged:Vodní_plocha:8002"].subclass == "water"
    assert keys["zabaged:Vodní_tok:7001"].subclass == "stream"
    assert not any(k.startswith("zabaged:Lesní") for k in keys)


def test_a_feature_without_its_fid_is_skipped_with_a_warning(zabaged, tmp_path):
    outcome = _outcome(tmp_path / "cache", SourceKind.VEGETATION)
    assert any("have no FID_ZBG and are skipped" in w for w in outcome.warnings)


def test_a_second_import_of_the_same_clip_repeats_no_request(zabaged, tmp_path):
    cache = tmp_path / "cache"
    _outcome(cache, SourceKind.VEGETATION)
    sent = len(zabaged.requests)
    second = _outcome(cache, SourceKind.VEGETATION)
    assert len(zabaged.requests) == sent
    assert len(second.payloads) == 3


def test_a_re_import_fetches_every_page_again(zabaged, tmp_path):
    cache = tmp_path / "cache"
    first = _outcome(cache, SourceKind.VEGETATION)
    sent = len(zabaged.requests)
    _outcome(cache, SourceKind.VEGETATION, previous=first.dataset)
    assert len(zabaged.requests) == 2 * sent


def test_a_type_with_no_features_writes_no_file_and_shows_no_warning(zabaged, tmp_path):
    outcome = _outcome(tmp_path / "cache", SourceKind.VEGETATION)
    assert not any("no feature" in w for w in outcome.warnings)
    assert len(outcome.payloads) == 3


def test_when_every_type_is_empty_the_import_still_completes_with_nothing(zabaged, tmp_path):
    outcome = _outcome(tmp_path / "cache", SourceKind.VEGETATION, query=FAR_CLIP)
    assert len(outcome.payloads) == 0


def test_the_provider_user_agent_is_sent_on_the_wire(zabaged, tmp_path):
    _outcome(tmp_path / "cache", SourceKind.VEGETATION)
    assert zabaged.agents
    assert set(zabaged.agents) == {UA}


def test_the_provider_request_budget_stops_a_fetch_that_halving_overruns(zabaged, tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "MAX_REQUESTS_PER_FETCH", BOXES * WATER_TYPES)  # the plan itself fits
    _cluster(zabaged, "D", -750_000.0, -1_026_000.0, 1100, spacing=0.0)  # one box that never empties
    with pytest.raises(OSError, match="more than the limit of 8 requests"):
        _outcome(tmp_path / "cache", SourceKind.WATER)


def test_the_default_settings_read_the_crs_the_written_file_names(zabaged, tmp_path):
    outcome = _outcome(tmp_path / "cache", SourceKind.VEGETATION, settings=ImportSettings())
    coords = _by_key(outcome)["zabaged:Lesní_půda_se_stromy:2001"].coords
    assert coords[:, 0].min() == pytest.approx(-748_050.0)
    assert coords[:, 0].max() == pytest.approx(-747_950.0)


async def test_import_inspect_with_a_provider_and_a_kind_estimates_that_kind_over_the_wire(
    zabaged, server_url
):
    async with connect(server_url) as ws:
        await _session(ws)
        reply = await _call(
            ws, "1", "import.inspect", {"provider": cuzk_zabaged.PROVIDER_ID, "query": CLIP, "kind": "water"}
        )
        assert reply.type == "res", reply.error
        assert reply.result["counts"] == {"boxes": BOXES, "requests": BOXES * WATER_TYPES}


def test_one_fetch_at_a_time_holds_the_provider_lock(monkeypatch, tmp_path):
    seen: list[bool] = []

    def spy(self, query, cache_dir, token=None):
        seen.append(cuzk_zabaged._FETCH_LOCK.locked())
        return []

    monkeypatch.setattr(cuzk_zabaged.CuzkZabagedProvider, "_fetch", spy)
    cuzk_zabaged.CuzkZabagedProvider().fetch({}, tmp_path)
    assert seen == [True]


def test_a_busy_server_is_waited_out_during_an_import(zabaged, tmp_path):
    zabaged.busy["Liniová_vegetace"] = [(429, "3")]
    _outcome(tmp_path / "cache", SourceKind.VEGETATION)
    assert zabaged.sleeps == [3.0]


def test_a_fourth_refusal_fails_the_import_naming_the_service_and_status(zabaged, tmp_path):
    zabaged.busy["Liniová_vegetace"] = [(503, None)] * 4
    with pytest.raises(OSError, match="ČÚZK ZABAGED WFS: HTTP 503 after 4 attempts"):
        _outcome(tmp_path / "cache", SourceKind.VEGETATION)
