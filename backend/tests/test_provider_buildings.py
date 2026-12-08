"""T-154 B, criteria 2 and 4, and the fix round 1 rules: the ČÚZK buildings provider imported end to end
against a GML loopback WFS on 127.0.0.1 that the test builds. Synthetic buildings in EPSG:5514 with the
attribute names the probe confirmed. No network and no real response."""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest

from coypu_builder.domain.buildings import HeightRule, building_height
from coypu_builder.domain.crs import ProjectCRS
from coypu_builder.domain.sources import ImportSettings, SourceKind
from coypu_builder.io.providers import cache as provider_cache
from coypu_builder.io.providers import cuzk_buildings, fetch, register_builtin_providers, wfs
from coypu_builder.io.sources.registry import providers
from coypu_builder.io.sources.runner import inspect_provider, run_provider_import
from coypu_builder.io.vector import inspire_bu, register_vector_readers
from coypu_builder.io.vector.packed import unpack_raws
from test_import_framework import isolated_registry  # noqa: F401 (the autouse private registry)
from test_inspire_bu import answer, feature, part_link, point, polygon_of, square
from test_provider_wfs import _Chunked, _StreamSession, allow_local

KROVAK = ProjectCRS("EPSG:5514")
SETTINGS = ImportSettings(horizontal_crs="EPSG:5514", coordinate_order="EN")
# Buffered by 250 m, this clip crosses one column edge (E -748 000) and one row edge (N -1 024 000) of the
# 2 km grid, so it touches exactly four boxes: two columns, [-750 000, -748 000] and [-748 000, -746 000],
# and two rows, [-1 026 000, -1 024 000] and [-1 024 000, -1 022 000].
CLIP = {
    "clip": {
        "type": "bbox",
        "min_e": -748_500.0,
        "min_n": -1_024_500.0,
        "max_e": -747_500.0,
        "max_n": -1_023_500.0,
    }
}
BOXES = 4
FULL_BOX = (-751_000.0, -1_027_000.0, -749_000.0, -1_025_000.0)  # a 2 km square of the test's own grid
QUARTERS = {
    (-751_000.0, -1_027_000.0, -750_000.0, -1_026_000.0),
    (-750_000.0, -1_027_000.0, -749_000.0, -1_026_000.0),
    (-751_000.0, -1_026_000.0, -750_000.0, -1_025_000.0),
    (-750_000.0, -1_026_000.0, -749_000.0, -1_025_000.0),
}
SERVER = "test buildings"
EXCEPTION_REPORT = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<ows:ExceptionReport xmlns:ows="http://www.opengis.net/ows/1.1" version="2.0.0">'
    '<ows:Exception exceptionCode="NoApplicableCode"/></ows:ExceptionReport>'
)
DTD_ANSWER = '<?xml version="1.0"?>\n<!DOCTYPE FeatureCollection []>\n<FeatureCollection/>'
# One building in each of the four boxes of CLIP, each inside the unbuffered clip (the reader keeps only what
# the query asked for, so a building outside the clip is dropped by design).
FOUR = {
    "BA": (-748_400.0, -1_024_400.0),
    "BB": (-748_400.0, -1_023_600.0),
    "BC": (-747_600.0, -1_024_400.0),
    "BD": (-747_600.0, -1_023_600.0),
}


@dataclass
class GmlState:
    base: str = ""
    lock: threading.Lock = field(default_factory=threading.Lock)
    features: list[tuple[tuple[float, float, float, float], str]] = field(default_factory=list)
    requests: list[str] = field(default_factory=list)
    body: str | None = None  # when set, every request is answered with these bytes
    # the next answers in order; None is the normal one
    script: list[str | None] = field(default_factory=list)
    redirect_to: str | None = None  # a box narrower than 1500 m is answered with a redirect to this URL


def _bbox_of(url: str) -> tuple[float, ...]:
    params = dict(parse_qsl(urlsplit(url).query))
    return tuple(float(v) for v in params["BBOX"].split(",")[:4])


def _width(url: str) -> float:
    min_e, _min_n, max_e, _max_n = _bbox_of(url)
    return max_e - min_e


class _GmlHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:
        state: GmlState = self.server.state
        status, headers = 200, {"Content-Type": "application/gml+xml; version=3.2"}
        with state.lock:
            state.requests.append(self.path)
            params = dict(parse_qsl(urlsplit(self.path).query))
            min_e, min_n, max_e, max_n = _bbox_of(self.path)
            scripted = state.script.pop(0) if state.script else None
            if scripted is not None:
                body = scripted.encode("utf-8")
            elif state.body is not None:
                body = state.body.encode("utf-8")
            elif state.redirect_to is not None and max_e - min_e < 1500:
                status, headers, body = 302, {"Location": state.redirect_to}, b""
            else:
                count = int(params.get("count", "1000"))
                hits: list[str] = []
                for (x0, y0, x1, y1), gml in state.features:
                    if x0 <= max_e and x1 >= min_e and y0 <= max_n and y1 >= min_n:
                        hits.append(gml)
                        if len(hits) == count:
                            break
                srs = "urn:ogc:def:crs:EPSG::5514" if hits else None  # an empty answer names no CRS
                body = answer(*hits, srs=srs).encode("utf-8")
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def gml_server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _GmlHandler)
    httpd.daemon_threads = True
    state = GmlState(base=f"http://127.0.0.1:{httpd.server_address[1]}")
    httpd.state = state
    thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    try:
        yield state
    finally:
        httpd.shutdown()
        httpd.server_close()


@pytest.fixture
def buildings(gml_server, monkeypatch):
    register_builtin_providers()
    register_vector_readers()
    monkeypatch.setattr(cuzk_buildings, "ENDPOINT", gml_server.base + "/WFSServer")
    monkeypatch.setattr(cuzk_buildings, "ALLOWED_SCHEMES", ("http", "https"))
    monkeypatch.setattr(cuzk_buildings, "ALLOWED_HOSTS", ("127.0.0.1",))
    monkeypatch.setattr(cuzk_buildings, "_sleep", lambda seconds: None)
    return gml_server


def _building(state: GmlState, gml_id: str, x0: float, y0: float, x1: float, y1: float, floors=None) -> None:
    state.features.append(((x0, y0, x1, y1), feature("Building", gml_id, square(x0, y0, x1, y1), floors)))


def _place_four(state: GmlState) -> None:
    for gml_id, (x, y) in FOUR.items():
        _building(state, gml_id, x, y, x + 2.0, y + 2.0)


def _outcome(cache_dir: Path, query=CLIP):
    return run_provider_import(
        "cuzk-buildings", query, SourceKind.BUILDINGS, SETTINGS, KROVAK, {}, cache_dir=cache_dir
    )


def _by_key(outcome) -> dict:
    return {payload.key: payload for payload in outcome.payloads.values()}


def _left_behind(cache_dir: Path) -> list[Path]:
    """Every answer file or temporary file under the cache: a refused answer must leave none."""
    if not cache_dir.exists():
        return []
    return [path for path in cache_dir.rglob("*") if path.is_file() and path.suffix in (".gml", ".part")]


def _keys(files) -> set[str]:
    return {raw.key for _path, parsed in files for raw in unpack_raws(parsed.packed)}


def _leaves(state: GmlState, cache_dir: Path, box=FULL_BOX, *, budget=None, refresh=False, full_at=None):
    """The answers that cover `box`, through the provider's own reader and the test server's URLs."""
    session = fetch.new_session(fetch.user_agent("test buildings"))
    try:
        return wfs.fetch_gml_leaves(
            session,
            provider_cache.ProviderCache(cache_dir),
            cuzk_buildings.PROVIDER_ID,
            state.base + "/WFSServer",
            cuzk_buildings.TYPE_NAMES,
            cuzk_buildings.SRS,
            box,
            check=allow_local,
            budget=budget or fetch.FetchBudget(),
            server=SERVER,
            sleep=lambda seconds: None,
            full_at=full_at or cuzk_buildings.FULL_AT,
            inspect=cuzk_buildings._read,
            refresh=refresh,
        )
    finally:
        session.close()


# --- registration, gates and planning ---


def test_the_provider_is_registered_under_its_id_with_its_licence_and_attribution():
    register_builtin_providers()
    (provider,) = [p for p in providers() if p.provider_id == "cuzk-buildings"]
    assert provider.title == "ČÚZK buildings (RÚIAN, INSPIRE)"
    assert provider.licence == "CC BY 4.0"
    assert provider.attribution == "© ČÚZK, RÚIAN, CC BY 4.0"
    assert provider.kinds == frozenset({SourceKind.BUILDINGS})


def test_the_gate_is_the_buildings_host_and_its_subdomains_over_https():
    assert cuzk_buildings.ALLOWED_HOSTS == ("services.cuzk.gov.cz",)
    assert cuzk_buildings.ALLOWED_SCHEMES == ("https",)
    url = "https://services.cuzk.gov.cz/wfs/inspire-bu-wfs.asp"
    assert cuzk_buildings._check_url(url) == url
    for refused in (
        "https://ags.cuzk.gov.cz/arcgis/services/ZABAGED_POLOHOPIS/x",
        "http://services.cuzk.gov.cz/wfs/inspire-bu-wfs.asp",
        "https://cuzk.gov.cz/x",
        "https://services.cuzk.gov.cz.example.test/x",
    ):
        with pytest.raises(ValueError):
            cuzk_buildings._check_url(refused)


def test_the_description_promises_no_storey_counts_it_does_not_have():
    assert "mostly absent" in cuzk_buildings.DESCRIPTION
    assert "DMP 1G" not in cuzk_buildings.DESCRIPTION  # the height sentence is the inspect warning, once


def test_inspect_reports_the_boxes_the_requests_and_the_floors_suggestion(buildings):
    _provider, report = inspect_provider("cuzk-buildings", CLIP, KROVAK, {})
    assert report.counts == {"boxes": BOXES, "requests": BOXES}
    assert report.suggested.floors_attribute == "floors"
    assert report.suggested.horizontal_crs == "EPSG:5514"
    assert report.suggested.coordinate_order == "EN"
    assert report.licence_hint == "CC BY 4.0"
    height = "where the data has no storey count, the height comes from DMP 1G minus DMR 5G, else 9 m"
    assert report.warnings.count(height) == 1
    assert report.warnings.count(cuzk_buildings.DESCRIPTION) == 1
    assert buildings.requests == []


def test_inspect_refuses_a_kind_the_provider_does_not_supply(buildings):
    with pytest.raises(ValueError, match="supplies buildings, not terrain"):
        inspect_provider("cuzk-buildings", CLIP, KROVAK, {}, SourceKind.TERRAIN)


def test_a_clip_needing_more_requests_than_the_limit_is_refused_before_any_request(
    buildings, monkeypatch, tmp_path
):
    monkeypatch.setattr(fetch, "MAX_REQUESTS_PER_FETCH", BOXES - 1)
    with pytest.raises(ValueError, match=f"the clip needs {BOXES} requests"):
        inspect_provider("cuzk-buildings", CLIP, KROVAK, {})
    with pytest.raises(ValueError, match="more than the limit"):
        _outcome(tmp_path / "cache")
    assert buildings.requests == []


def test_the_provider_request_check_allows_the_limit_and_refuses_one_more(monkeypatch):
    monkeypatch.setattr(fetch, "MAX_REQUESTS_PER_FETCH", 400)
    assert cuzk_buildings._check_requests([FULL_BOX] * 400) == 400
    with pytest.raises(ValueError, match="more than the limit of 400 requests"):
        cuzk_buildings._check_requests([FULL_BOX] * 401)


# --- the requests and the gate on redirects ---


def test_the_first_request_asks_both_types_in_epsg_5514_with_count_30000_and_no_output_format(
    buildings, tmp_path
):
    _outcome(tmp_path / "cache")
    params = dict(parse_qsl(urlsplit(buildings.requests[0]).query))
    assert params["typeNames"] == "bu:Building,bu:BuildingPart"
    assert params["srsName"] == "urn:ogc:def:crs:EPSG::5514"
    assert params["BBOX"].split(",")[-1] == "urn:ogc:def:crs:EPSG::5514"
    assert params["count"] == "30000"
    assert "outputFormat" not in params


def test_a_redirect_of_a_halved_box_to_another_host_is_refused(buildings, monkeypatch, tmp_path):
    monkeypatch.setattr(cuzk_buildings, "FULL_AT", 2)
    buildings.redirect_to = "http://localhost:1/steal"
    _building(buildings, "R1", -747_800.0, -1_023_800.0, -747_700.0, -1_023_700.0)
    _building(buildings, "R2", -747_600.0, -1_023_800.0, -747_500.0, -1_023_700.0)
    with pytest.raises(ValueError, match="not a ČÚZK buildings host"):
        _outcome(tmp_path / "cache")
    quarters_asked = [request for request in buildings.requests if _width(request) == 1000.0]
    assert len(quarters_asked) == 1  # the first quarter is redirected, and the fetch stops there


# --- the answer is read in full before it is cached (B1) ---------------------------------------------------


def test_an_exception_report_leaves_no_file_and_the_import_is_refused(buildings, tmp_path):
    buildings.body = EXCEPTION_REPORT
    with pytest.raises(ValueError, match="an ExceptionReport: exceptionCode 'NoApplicableCode'"):
        _outcome(tmp_path / "cache")
    assert _left_behind(tmp_path / "cache") == []


def test_a_dtd_answer_leaves_no_file_and_the_import_is_refused(buildings, tmp_path):
    buildings.body = DTD_ANSWER
    with pytest.raises(ValueError, match="has a DTD, which is refused"):
        _outcome(tmp_path / "cache")
    assert _left_behind(tmp_path / "cache") == []


def test_a_nesting_bomb_leaves_no_file_and_the_import_is_refused(buildings, tmp_path):
    buildings.body = answer("<x>" * 100 + "</x>" * 100)
    with pytest.raises(ValueError, match="nests deeper than the limit MAX_DEPTH"):
        _outcome(tmp_path / "cache")
    assert _left_behind(tmp_path / "cache") == []


def test_a_vertex_bomb_leaves_no_file_and_the_import_is_refused(buildings, tmp_path):
    positions = " ".join(["1 2"] * 200_000)
    buildings.body = answer(feature("Building", "VB", polygon_of(positions)))
    with pytest.raises(ValueError, match="more than the limit MAX_FEATURE_VERTICES"):
        _outcome(tmp_path / "cache")
    assert _left_behind(tmp_path / "cache") == []


def test_an_answer_over_the_reader_byte_limit_is_refused_before_it_is_parsed(
    buildings, monkeypatch, tmp_path
):
    monkeypatch.setattr(inspire_bu, "MAX_INSPIRE_BYTES", 10)
    _place_four(buildings)
    with pytest.raises(ValueError, match="more than the limit of 10 bytes"):
        _outcome(tmp_path / "cache")
    assert _left_behind(tmp_path / "cache") == []


def test_an_answer_in_another_crs_is_refused_naming_the_crs_it_reads(buildings, tmp_path):
    buildings.body = answer(
        feature("Building", "W1", square(-748_400.0, -1_023_800.0, -748_300.0, -1_023_700.0)),
        srs="urn:ogc:def:crs:EPSG::4326",
    )
    with pytest.raises(ValueError, match="the provider reads EPSG:5514 with EN"):
        _outcome(tmp_path / "cache")


def test_a_later_answer_in_another_crs_is_refused_too(buildings, tmp_path):
    other = answer(
        feature("Building", "W2", square(-748_400.0, -1_023_800.0, -748_300.0, -1_023_700.0)),
        srs="urn:ogc:def:crs:EPSG::4326",
    )
    buildings.script = [None, other]  # the first box is answered empty, the second in another CRS
    with pytest.raises(ValueError, match="the provider reads EPSG:5514 with EN"):
        _outcome(tmp_path / "cache")


def test_empty_boxes_of_a_multi_box_import_are_accepted(buildings, tmp_path):
    _building(buildings, "BONE", -748_400.0, -1_023_800.0, -748_300.0, -1_023_700.0)
    outcome = _outcome(tmp_path / "cache")
    assert sorted(_by_key(outcome)) == ["cuzk-buildings:BONE"]


# --- end to end ---


def test_a_building_on_the_edge_of_two_boxes_is_kept_once_and_the_others_are_kept(buildings, tmp_path):
    _building(buildings, "BEDGE", -748_050.0, -1_024_500.0, -747_950.0, -1_024_300.0)  # on the column edge
    _building(buildings, "BWEST", -748_400.0, -1_023_800.0, -748_300.0, -1_023_700.0)
    outcome = _outcome(tmp_path / "cache")
    assert sorted(_by_key(outcome)) == ["cuzk-buildings:BEDGE", "cuzk-buildings:BWEST"]
    assert len(buildings.requests) == BOXES  # one request for each box, every answer short


def test_the_skip_counts_of_every_answer_are_summed_into_one_line_per_reason(buildings, tmp_path):
    _building(buildings, "BONE", -747_800.0, -1_023_800.0, -747_700.0, -1_023_700.0)
    for counted, (gml_id, (x, y)) in zip((1, 2, 3, 4), FOUR.items(), strict=True):
        for index in range(counted):
            part = feature("BuildingPart", f"{gml_id}{index}", point(x, y))
            buildings.features.append(((x, y, x, y), part))
    outcome = _outcome(tmp_path / "cache")
    skip = "10 feature(s) skipped: feature with a point geometry only is skipped (no footprint)"
    assert outcome.warnings.count(skip) == 1
    assert sum("point geometry" in warning for warning in outcome.warnings) == 1
    assert sorted(_by_key(outcome)) == ["cuzk-buildings:BONE"]


def test_a_building_of_four_floors_gets_twelve_metres_and_its_floors_end_to_end(buildings, tmp_path):
    _building(buildings, "B4F", -747_800.0, -1_023_800.0, -747_700.0, -1_023_700.0, floors=4)
    _building(buildings, "BNOF", -747_500.0, -1_024_300.0, -747_400.0, -1_024_200.0)
    payloads = _by_key(_outcome(tmp_path / "cache"))
    four = payloads["cuzk-buildings:B4F"]
    assert four.attributes["floors"] == 4
    height = building_height(
        four.attributes, height_attribute=None, floors_attribute=None, surface_heights_m=None
    )
    assert (height.height_m, height.rule) == (12.0, HeightRule.FLOORS)
    bare = payloads["cuzk-buildings:BNOF"]
    assert "floors" not in bare.attributes
    default = building_height(
        bare.attributes, height_attribute=None, floors_attribute=None, surface_heights_m=None
    )
    assert default.rule is HeightRule.DEFAULT


def test_the_first_answer_of_a_building_in_two_boxes_wins(buildings, tmp_path):
    footprint = square(-748_050.0, -1_024_500.0, -747_950.0, -1_024_300.0)

    def copy(floors: int) -> str:
        return answer(feature("Building", "BEDGE", footprint, floors=floors))

    buildings.script = [
        copy(2),
        copy(7),
        None,
        None,
    ]  # the first two requests are the two boxes that share it
    payloads = _by_key(_outcome(tmp_path / "cache"))
    assert list(payloads) == ["cuzk-buildings:BEDGE"]
    assert payloads["cuzk-buildings:BEDGE"].attributes["floors"] == 2


def test_a_part_drawn_as_its_own_footprint_carries_the_building_id_of_its_building(buildings, tmp_path):
    box = (-748_400.0, -1_024_400.0, -748_300.0, -1_024_300.0)
    footprint = square(*box)
    buildings.features.append((box, feature("Building", "BLD", footprint, links=(part_link("PRT"),))))
    buildings.features.append((box, feature("BuildingPart", "PRT", footprint)))
    payloads = _by_key(_outcome(tmp_path / "cache"))
    assert list(payloads) == ["cuzk-buildings:PRT"]
    assert payloads["cuzk-buildings:PRT"].attributes["building_id"] == "BLD"


def test_more_buildings_than_max_features_are_refused(buildings, monkeypatch, tmp_path):
    monkeypatch.setattr(cuzk_buildings, "MAX_FEATURES", 2)
    _place_four(buildings)
    with pytest.raises(fetch.HttpError, match="more buildings than the limit MAX_FEATURES = 2"):
        _outcome(tmp_path / "cache")
    assert len(buildings.requests) == 3  # the third box passes the limit, and no fourth request is sent


def test_a_second_import_reads_the_cached_answers_and_sends_no_request(buildings, tmp_path):
    _building(buildings, "BC", -747_800.0, -1_023_800.0, -747_700.0, -1_023_700.0, floors=2)
    _outcome(tmp_path / "cache")
    first = len(buildings.requests)
    assert _by_key(_outcome(tmp_path / "cache"))["cuzk-buildings:BC"].attributes["floors"] == 2
    assert len(buildings.requests) == first


def test_a_failed_box_is_fetched_again_and_the_verified_boxes_are_not(buildings, tmp_path):
    _place_four(buildings)
    buildings.script = [None, None, EXCEPTION_REPORT]  # the third box is refused: nothing is cached for it
    with pytest.raises(ValueError, match="an ExceptionReport"):
        _outcome(tmp_path / "cache")
    assert len(buildings.requests) == 3
    assert sorted(_by_key(_outcome(tmp_path / "cache"))) == sorted(f"cuzk-buildings:{k}" for k in FOUR)
    # the refused box and the one never asked are fetched; the two verified boxes are read back from the cache
    assert len(buildings.requests) == 3 + 2


def test_the_written_geojson_names_its_crs_and_keeps_its_features(tmp_path):
    cache = provider_cache.ProviderCache(tmp_path / "cache")
    name = cuzk_buildings._write(cache, [FULL_BOX], [])
    document = json.loads(cache.path(name).read_text(encoding="utf-8"))
    assert document["crs"] == {"type": "name", "properties": {"name": "EPSG:5514"}}
    assert document["features"] == []


# --- halving, the byte cap, the cache and the budgets ---


def test_an_answer_of_thirty_thousand_features_halves_its_box_and_every_building_comes_back(
    gml_server, tmp_path
):
    for index in range(30_000):
        x = -751_000.0 + (index % 200) * 10.0
        y = -1_027_000.0 + (index // 200) * 10.0
        _building(gml_server, f"B{index:05d}", x, y, x + 2.0, y + 2.0)
    files = _leaves(gml_server, tmp_path / "cache")
    assert len(gml_server.requests) == 5  # the full box, then its four quarters, each short
    assert _bbox_of(gml_server.requests[0]) == FULL_BOX
    assert {_bbox_of(request) for request in gml_server.requests[1:]} == QUARTERS
    assert _keys(files) == {f"B{index:05d}" for index in range(30_000)}


def test_an_answer_over_the_byte_cap_is_halved_as_a_413_is(gml_server, monkeypatch, tmp_path):
    empty = len(answer().encode("utf-8"))
    one = len(
        answer(
            feature("Building", "Q00", square(-751_000.0, -1_027_000.0, -750_998.0, -1_026_998.0))
        ).encode()
    )
    per_feature = one - empty
    # the cap lies between a quarter (eight features) and the full box (thirty-two features)
    monkeypatch.setattr(fetch, "DEFAULT_CAP_BYTES", empty + 16 * per_feature)
    ids: set[str] = set()
    for quarter_index, quarter in enumerate(sorted(QUARTERS)):
        # eight buildings a quarter: the full box is over the cap, each quarter is under it
        for i in range(8):
            x = quarter[0] + 100.0 + (i % 4) * 200.0
            y = quarter[1] + 100.0 + (i // 4) * 200.0
            gml_id = f"Q{quarter_index}{i}"
            ids.add(gml_id)
            _building(gml_server, gml_id, x, y, x + 2.0, y + 2.0)
    files = _leaves(gml_server, tmp_path / "cache")
    assert len(gml_server.requests) == 5
    assert _bbox_of(gml_server.requests[0]) == FULL_BOX
    assert _keys(files) == ids


def test_a_refused_body_over_the_byte_cap_is_charged_to_the_byte_budget(gml_server, monkeypatch, tmp_path):
    _building(gml_server, "C1", -751_000.0, -1_027_000.0, -750_998.0, -1_026_998.0)
    monkeypatch.setattr(fetch, "DEFAULT_CAP_BYTES", len(answer().encode("utf-8")) + 1)
    with pytest.raises(fetch.HttpError, match="over the limit of 10"):
        _leaves(gml_server, tmp_path / "cache", budget=fetch.FetchBudget(max_bytes=10))
    assert len(gml_server.requests) == 1  # charged at the cap, so the halving stops before the next request


def test_a_byte_cap_that_every_part_exceeds_fails_after_the_halvings(gml_server, monkeypatch, tmp_path):
    monkeypatch.setattr(fetch, "DEFAULT_CAP_BYTES", 1)
    _building(gml_server, "C1", -751_000.0, -1_027_000.0, -750_998.0, -1_026_998.0)
    with pytest.raises(fetch.HttpError, match=r"refused as too large \(over the byte cap\) after 3 halvings"):
        _leaves(gml_server, tmp_path / "cache")
    assert len(gml_server.requests) == 4  # the box, then one part at each of the three halvings


def test_a_cached_answer_the_reader_refuses_is_fetched_again(gml_server, tmp_path):
    _building(gml_server, "C1", -751_000.0, -1_027_000.0, -750_998.0, -1_026_998.0)
    cache_dir = tmp_path / "cache"
    _leaves(gml_server, cache_dir)
    cache = provider_cache.ProviderCache(cache_dir)
    (path,) = list(cache_dir.rglob("*.gml"))
    path.write_bytes(b"<not an answer")
    cache.record(cache.relative(path), url=gml_server.base)  # verified again, now with the refused bytes
    before = len(gml_server.requests)
    files = _leaves(gml_server, cache_dir)
    assert len(gml_server.requests) == before + 1
    assert _keys(files) == {"C1"}


def test_refresh_fetches_a_fresh_answer_again_and_a_plain_call_reads_it_back(gml_server, tmp_path):
    _building(gml_server, "C1", -751_000.0, -1_027_000.0, -750_998.0, -1_026_998.0)
    cache_dir = tmp_path / "cache"
    _leaves(gml_server, cache_dir)
    assert len(gml_server.requests) == 1
    _leaves(gml_server, cache_dir)
    assert len(gml_server.requests) == 1  # a fresh verified answer is read back
    _leaves(gml_server, cache_dir, refresh=True)
    assert len(gml_server.requests) == 2


def test_the_byte_budget_is_counted_and_refused_over_its_limit(gml_server, tmp_path):
    _building(gml_server, "C1", -751_000.0, -1_027_000.0, -750_998.0, -1_026_998.0)
    with pytest.raises(fetch.HttpError, match="over the limit of 100"):
        _leaves(gml_server, tmp_path / "cache", budget=fetch.FetchBudget(max_bytes=100))


def test_the_request_budget_is_checked_before_each_request_and_stops_the_halving(gml_server, tmp_path):
    _building(gml_server, "C1", -751_000.0, -1_027_000.0, -750_998.0, -1_026_998.0)
    _building(gml_server, "C2", -750_500.0, -1_026_500.0, -750_498.0, -1_026_498.0)
    with pytest.raises(fetch.HttpError, match="more than the limit of 1 requests"):
        _leaves(gml_server, tmp_path / "cache", budget=fetch.FetchBudget(max_requests=1), full_at=2)
    assert len(gml_server.requests) == 1


def test_a_trickling_answer_is_refused_by_the_read_deadline_and_nothing_is_cached(monkeypatch, tmp_path):
    monkeypatch.setattr(fetch, "READ_DEADLINE_S", -1.0)
    session = _StreamSession(_Chunked(total=4096, read=[]))
    cache = provider_cache.ProviderCache(tmp_path / "cache")
    with pytest.raises(fetch.HttpError, match="took longer than -1 s to read"):
        wfs.fetch_file(
            session,
            cache,
            cuzk_buildings.PROVIDER_ID,
            "https://127.0.0.1/wfs?BBOX=1,2,3,4",
            check=allow_local,
            budget=fetch.FetchBudget(),
            server=SERVER,
            sleep=lambda seconds: None,
            inspect=cuzk_buildings._read,
        )
    assert _left_behind(tmp_path / "cache") == []


# --- the generic halving and the staging of one answer, directly ---


def test_leaves_halves_a_full_answer_once_per_level(tmp_path):
    box = (0.0, 0.0, 8000.0, 8000.0)
    asked: list[tuple[float, ...]] = []

    def fetch_one(url):
        asked.append(url)
        return url, (99 if url == box else 1)

    found = wfs.leaves(fetch_one, lambda area: area, box, full_at=10, server=SERVER, what="type")
    assert len(found) == 4
    assert len(asked) == 5


def test_leaves_takes_a_413_as_a_full_answer(tmp_path):
    box = (0.0, 0.0, 8000.0, 8000.0)

    def fetch_one(url):
        if url == box:
            raise fetch.HttpError("413", 413)
        return url, 1

    assert len(wfs.leaves(fetch_one, lambda area: area, box, full_at=10, server=SERVER, what="type")) == 4


def test_leaves_gives_up_naming_the_refusal_after_the_last_level(tmp_path):
    box = (0.0, 0.0, 8000.0, 8000.0)

    def refused(url):
        raise fetch.HttpError("413", 413)

    with pytest.raises(fetch.HttpError, match=r"refused as too large \(413\) after 3 halvings"):
        wfs.leaves(refused, lambda area: area, box, full_at=10, server=SERVER, what="type")

    def still_full(url):
        return url, 99

    with pytest.raises(fetch.HttpError, match="still full at 10 features after 3 halvings"):
        wfs.leaves(still_full, lambda area: area, box, full_at=10, server=SERVER, what="type")


def test_leaves_refuses_any_other_status_unchanged(tmp_path):
    box = (0.0, 0.0, 8000.0, 8000.0)

    def failing(url):
        raise fetch.HttpError("boom", 500)

    with pytest.raises(fetch.HttpError, match="boom"):
        wfs.leaves(failing, lambda area: area, box, full_at=10, server=SERVER, what="type")


def test_stage_refused_body_leaves_the_old_file_and_no_temporary_file(tmp_path):
    path = tmp_path / "pages" / "a.gml"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"old")

    def refuse(_file):
        raise ValueError("refused body")

    with pytest.raises(ValueError, match="refused body"):
        wfs._stage(path, b"new", refuse)
    assert path.read_bytes() == b"old"
    assert sorted(p.name for p in path.parent.iterdir()) == ["a.gml"]


def test_stage_accepts_a_body_and_gives_back_what_inspect_gave(tmp_path):
    path = tmp_path / "pages" / "a.gml"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"old")
    count, value = wfs._stage(path, b"new", lambda file: (3, file.read_bytes()))
    assert (count, value) == (3, b"new")
    assert path.read_bytes() == b"new"
    assert sorted(p.name for p in path.parent.iterdir()) == ["a.gml"]


def test_the_reader_byte_limit_is_applied_to_a_file_read_back_from_the_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(inspire_bu, "MAX_INSPIRE_BYTES", 10)
    path = tmp_path / "answer.gml"
    path.write_bytes(answer(feature("Building", "B1", square(0.0, 0.0, 1.0, 1.0))).encode("utf-8"))
    with pytest.raises(ValueError, match="more than the limit of 10 bytes"):
        cuzk_buildings._read(path)


def test_the_reader_byte_limit_is_handed_to_the_parse_job_as_its_cap(monkeypatch, tmp_path):
    from coypu_builder.io import jobs

    seen: list[object] = []
    targets: list[object] = []
    original = jobs.run_parse

    def spy(target, path, limit_bytes=None, label=None):
        seen.append(limit_bytes)
        targets.append(target)
        return original(target, path, limit_bytes, label)

    monkeypatch.setattr(jobs, "run_parse", spy)
    path = tmp_path / "answer.gml"
    path.write_bytes(answer().encode("utf-8"))
    cuzk_buildings._read(path)
    assert seen == [inspire_bu.MAX_INSPIRE_BYTES]
    assert targets == [inspire_bu.ANSWER_TARGET]


def test_a_size_refusal_names_the_box_and_never_the_cache_file(tmp_path, monkeypatch):
    monkeypatch.setattr(inspire_bu, "MAX_INSPIRE_BYTES", 10)
    path = tmp_path / "0123456789abcdef.part"
    path.write_bytes(answer(feature("Building", "B40", square(0.0, 0.0, 1.0, 1.0))).encode("utf-8"))
    label = wfs.box_text(FULL_BOX)
    with pytest.raises(ValueError) as refused:
        cuzk_buildings._read(path, label)
    assert label in str(refused.value)
    assert ".part" not in str(refused.value)


def test_a_child_process_deadline_names_the_box_and_never_the_cache_file(tmp_path, monkeypatch):
    from coypu_builder.io import jobs

    monkeypatch.setattr(jobs, "PROCESS_PARSE_BYTES", 0)  # every answer is parsed in a child process
    monkeypatch.setattr(jobs, "PARSE_DEADLINE_S", 0.0)  # the child cannot answer within its deadline
    path = tmp_path / "0123456789abcdef.part"
    path.write_bytes(answer(feature("Building", "B42", square(0.0, 0.0, 1.0, 1.0))).encode("utf-8"))
    label = wfs.box_text(FULL_BOX)
    with pytest.raises(ValueError) as refused:
        cuzk_buildings._read(path, label)
    assert label in str(refused.value)
    assert ".part" not in str(refused.value)


def test_a_deadline_refusal_names_the_box_and_never_the_cache_file(tmp_path, monkeypatch):
    from coypu_builder.io import jobs

    monkeypatch.setattr(jobs, "PARSE_DEADLINE_S", -1.0)
    path = tmp_path / "0123456789abcdef.part"
    path.write_bytes(answer(feature("Building", "B41", square(0.0, 0.0, 1.0, 1.0))).encode("utf-8"))
    label = wfs.box_text(FULL_BOX)
    with pytest.raises(ValueError) as refused:
        cuzk_buildings._read(path, label)
    assert label in str(refused.value)
    assert ".part" not in str(refused.value)


# --- the refusals and the counted lines through the provider ---


def test_a_deadline_refused_in_the_provider_names_its_box_and_never_the_cache_file(
    buildings, monkeypatch, tmp_path
):
    from coypu_builder.io import jobs

    monkeypatch.setattr(jobs, "PARSE_DEADLINE_S", -1)
    _place_four(buildings)
    with pytest.raises(ValueError) as refused:
        _outcome(tmp_path / "cache")
    message = str(refused.value)
    first_box = wfs.box_text(_bbox_of(buildings.requests[0]))
    assert f"'{first_box}' took longer than" in message
    assert ".part" not in message


def test_a_cached_clip_over_max_features_is_refused_with_no_further_request(buildings, monkeypatch, tmp_path):
    _place_four(buildings)
    _outcome(tmp_path / "cache")
    assert len(buildings.requests) == BOXES
    monkeypatch.setattr(cuzk_buildings, "MAX_FEATURES", 2)
    with pytest.raises(fetch.HttpError, match="more buildings than the limit MAX_FEATURES = 2"):
        _outcome(tmp_path / "cache")
    assert len(buildings.requests) == BOXES


def test_the_counted_lines_of_four_answers_are_summed_into_one_line_each(buildings, tmp_path):
    for index, (gml_id, (x, y)) in enumerate(FOUR.items()):
        for k in range(index + 1):  # box BA holds one of each kind, box BD holds four
            place = x + 10.0 * k
            bbox = (place, y, place + 2.0, y + 2.0)
            footprint = square(*bbox)
            part = f"P{gml_id}{k}"
            buildings.features.append((bbox, feature("BuildingPart", part, footprint)))
            buildings.features.append(
                (bbox, feature("Building", f"R{gml_id}{k}", footprint, links=(part_link(part),)))
            )
            buildings.features.append((bbox, feature("Building", f"M{gml_id}{k}", polygon_of("1 x 2 3 4 5"))))
            buildings.features.append((bbox, feature("BuildingPart", f"D{gml_id}{k}", polygon_of("0 0 1 1"))))
    outcome = _outcome(tmp_path / "cache")
    assert outcome.warnings.count("10 building(s) drawn as their parts, not whole") == 1
    assert outcome.warnings.count("10 polygon(s) with a malformed number were skipped") == 1
    assert outcome.warnings.count("10 ring(s) are degenerate and were skipped") == 1
