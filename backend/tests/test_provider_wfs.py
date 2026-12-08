"""T-154 A, acceptance 3: the WFS box requests, the halving of a full box, the cache and the busy server.
Everything runs against a loopback WFS on 127.0.0.1 that the test builds. The server is written from what the
probe confirmed: a GeoJSON answer for `typeNames`, a box in `BBOX`, and `count`. It does not honour
`startIndex`, which the probe found unreliable, so a full answer is halved, not paged."""

from __future__ import annotations

import json
import re
import threading
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest

from coypu_builder import __version__
from coypu_builder.io.providers import cache as provider_cache
from coypu_builder.io.providers import fetch, wfs
from coypu_builder.io.providers.tiling import Box
from test_provider_fetch import FakeRaw

SRS = "urn:ogc:def:crs:EPSG::5514"
PROVIDER = "test-wfs"
TYPE = "ZABAGED_POLOHOPIS:Vodní_tok"
BOX: Box = (-751_100.0, -1_027_100.0, -747_100.0, -1_023_100.0)  # 4 km square, as the provider cuts it


@dataclass
class WfsState:
    base: str = ""
    lock: threading.Lock = field(default_factory=threading.Lock)
    features: dict[str, list[dict]] = field(default_factory=lambda: defaultdict(list))
    requests: list[str] = field(default_factory=list)
    busy: dict[str, list[tuple[int, str | None]]] = field(default_factory=lambda: defaultdict(list))
    box_limit_m: float | None = None  # a box wider than this is refused with 413, as a too-large box is
    raw: dict[str, bytes] = field(default_factory=dict)  # a type answered with these bytes, not its features
    agents: list[str] = field(default_factory=list)  # the User-Agent of every request, in order

    def add(self, local: str, fid: str, x0: float, y0: float, x1: float, y1: float) -> None:
        geometry = {
            "type": "Polygon",
            "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]],
        }
        self.features[local].append(
            {
                "bbox": (x0, y0, x1, y1),
                "feature": {"type": "Feature", "geometry": geometry, "properties": {"FID_ZBG": fid}},
            }
        )


class _WfsHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:
        state: WfsState = self.server.state
        path = self.path
        params = dict(parse_qsl(urlsplit(path).query))
        local = params["typeNames"].split(":")[-1]
        with state.lock:
            state.requests.append(path)
            state.agents.append(self.headers.get("User-Agent") or "")
            status, headers, body = self._answer(state, local, params)
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _answer(self, state: WfsState, local: str, params: dict[str, str]):
        if state.busy[local]:
            status, retry_after = state.busy[local].pop(0)
            headers = {"Retry-After": retry_after} if retry_after is not None else {}
            return status, headers, b"busy"
        if local in state.raw:
            return 200, {"Content-Type": "application/json"}, state.raw[local]
        min_e, min_n, max_e, max_n = (float(v) for v in params["BBOX"].split(",")[:4])
        if state.box_limit_m is not None and (max_e - min_e > state.box_limit_m):
            return 413, {}, b"too large"
        count = int(params.get("count", "1000"))
        hits = [
            item["feature"]
            for item in state.features[local]
            if item["bbox"][0] <= max_e and item["bbox"][2] >= min_e
            and item["bbox"][1] <= max_n and item["bbox"][3] >= min_n
        ]  # fmt: skip
        document = {
            "type": "FeatureCollection",
            "crs": {"type": "name", "properties": {"name": "EPSG:5514"}},
            "features": hits[:count],
        }
        return 200, {"Content-Type": "application/json"}, json.dumps(document).encode("utf-8")


@pytest.fixture
def wfs_server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _WfsHandler)
    httpd.daemon_threads = True
    state = WfsState(base=f"http://127.0.0.1:{httpd.server_address[1]}")
    httpd.state = state
    thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    try:
        yield state
    finally:
        httpd.shutdown()
        httpd.server_close()


def allow_local(url: str) -> str:
    return fetch.check_url(
        url, schemes=("http", "https"), hosts=("127.0.0.1",), what="test WFS", host_reason="not local"
    )


def _cache(tmp_path: Path) -> provider_cache.ProviderCache:
    return provider_cache.ProviderCache(tmp_path / "cache")


def _fetch(state: WfsState, cache, sleeps=None, budget=None, box: Box = BOX, refresh: bool = False) -> list:
    session = fetch.new_session(fetch.user_agent("test WFS"))
    try:
        return wfs.fetch_box(
            session,
            cache,
            PROVIDER,
            state.base + "/WFSServer",
            TYPE,
            SRS,
            box,
            check=allow_local,
            budget=budget or fetch.FetchBudget(),
            server="test WFS",
            sleep=(sleeps if sleeps is not None else []).append,
            refresh=refresh,
        )
    finally:
        session.close()


def _cluster(state: WfsState, prefix: str, x0: float, y0: float, n: int, spacing: float = 10.0) -> None:
    """`n` one-metre features from (x0, y0), 20 to a row, `spacing` metres apart. With spacing 0 they share
    one place, so every level of the halving holds all of them."""
    for i in range(n):
        x = x0 + (i % 20) * spacing
        y = y0 + (i // 20) * spacing
        state.add("Vodní_tok", f"{prefix}{i:04d}", x, y, x + 1.0, y + 1.0)


def test_a_short_answer_is_the_whole_box_in_one_request(wfs_server, tmp_path):
    for i in range(3):
        wfs_server.add("Vodní_tok", f"F{i}", -749_000.0, -1_025_000.0, -748_990.0, -1_024_990.0)
    features = _fetch(wfs_server, _cache(tmp_path))
    assert len(features) == 3
    assert len(wfs_server.requests) == 1
    assert "count=1000" in wfs_server.requests[0] and "startIndex" not in wfs_server.requests[0]


def test_a_full_answer_halves_the_box_and_every_feature_comes_back_once(wfs_server, tmp_path):
    _cluster(wfs_server, "SW", -751_000.0, -1_027_000.0, 400)
    _cluster(wfs_server, "SE", -749_000.0, -1_027_000.0, 400)
    _cluster(wfs_server, "NW", -751_000.0, -1_025_000.0, 400)
    _cluster(wfs_server, "NE", -749_000.0, -1_025_000.0, 400)
    cache = _cache(tmp_path)
    features = _fetch(wfs_server, cache)
    ids = [f["properties"]["FID_ZBG"] for f in features]
    assert len(ids) == 1600 and len(set(ids)) == 1600
    assert len(wfs_server.requests) == 5  # the full box, then its four quarters, each short

    again = _fetch(wfs_server, cache)
    assert len(again) == 1600
    assert len(wfs_server.requests) == 5  # every answer came from the cache, verified by SHA-256


def test_a_box_still_full_at_the_last_level_fails_naming_the_type_and_the_box(wfs_server, tmp_path):
    _cluster(wfs_server, "X", -751_000.0, -1_027_000.0, 1100, spacing=0.0)  # all in the south-west corner
    last_box = "(-751100.0, -1027100.0, -750600.0, -1026600.0)"  # the south-west box after three halvings
    with pytest.raises(fetch.HttpError, match=re.escape(f"{TYPE} in box {last_box}")) as info:
        _fetch(wfs_server, _cache(tmp_path))
    assert "still full at 1000 features after 3 halvings" in str(info.value)
    assert "import a narrower clip" in str(info.value)
    assert info.value.status is None


def test_the_request_budget_stops_the_halving(wfs_server, tmp_path):
    _cluster(wfs_server, "X", -751_000.0, -1_027_000.0, 1100, spacing=0.0)
    with pytest.raises(fetch.HttpError, match="more than the limit of 2 requests"):
        _fetch(wfs_server, _cache(tmp_path), budget=fetch.FetchBudget(max_requests=2))


def test_a_box_the_server_refuses_as_too_large_is_halved_and_every_feature_comes_back_once(
    wfs_server, tmp_path
):
    wfs_server.box_limit_m = 3000.0  # the 4 km box is refused; its four 2 km parts are not
    for index, (x, y) in enumerate([(-750_500.0, -1_026_500.0), (-748_500.0, -1_026_500.0),
                                    (-750_500.0, -1_024_500.0), (-748_500.0, -1_024_500.0)]):  # fmt: skip
        wfs_server.add("Vodní_tok", f"Q{index}", x, y, x + 100.0, y + 100.0)
    features = _fetch(wfs_server, _cache(tmp_path))
    fids = sorted(f["properties"]["FID_ZBG"] for f in features)
    assert fids == ["Q0", "Q1", "Q2", "Q3"]
    assert len(wfs_server.requests) == 5


def test_a_413_still_refused_at_the_last_level_fails_naming_the_refusal(wfs_server, tmp_path):
    wfs_server.box_limit_m = 100.0  # every level is refused as too large
    with pytest.raises(fetch.HttpError, match="refused as too large \\(413\\) after 3 halvings") as info:
        _fetch(wfs_server, _cache(tmp_path))
    assert TYPE in str(info.value)


def test_an_answer_over_the_byte_cap_is_halved_as_a_413_is(wfs_server, monkeypatch, tmp_path):
    _cluster(wfs_server, "SW", -751_000.0, -1_027_000.0, 10)
    _cluster(wfs_server, "SE", -749_000.0, -1_027_000.0, 10)
    _cluster(wfs_server, "NW", -751_000.0, -1_025_000.0, 10)
    _cluster(wfs_server, "NE", -749_000.0, -1_025_000.0, 10)
    # the whole box is forty features and each quarter ten: the cap lies between the two bodies
    crs = {"type": "name", "properties": {"name": "EPSG:5514"}}
    empty = len(json.dumps({"type": "FeatureCollection", "crs": crs, "features": []}).encode("utf-8"))
    per_feature = len(json.dumps(wfs_server.features["Vodní_tok"][0]["feature"]).encode("utf-8")) + 2
    monkeypatch.setattr(fetch, "DEFAULT_CAP_BYTES", empty + 20 * per_feature)
    features = _fetch(wfs_server, _cache(tmp_path))
    assert len({f["properties"]["FID_ZBG"] for f in features}) == 40
    assert len(wfs_server.requests) == 5  # the full box, refused by its size, then its four quarters


def test_a_busy_server_is_waited_out_and_its_retry_after_is_the_delay(wfs_server, tmp_path):
    wfs_server.busy["Vodní_tok"] = [(429, "2")]
    wfs_server.add("Vodní_tok", "X1", -749_000.0, -1_025_000.0, -748_990.0, -1_024_990.0)
    sleeps: list[float] = []
    features = _fetch(wfs_server, _cache(tmp_path), sleeps=sleeps)
    assert len(features) == 1
    assert sleeps == [2.0]


def test_a_fourth_refusal_fails_the_fetch_naming_the_server_and_status(wfs_server, tmp_path):
    wfs_server.busy["Vodní_tok"] = [(503, None)] * 4
    with pytest.raises(OSError, match="test WFS: HTTP 503 after 4 attempts"):
        _fetch(wfs_server, _cache(tmp_path), sleeps=[])


def test_a_502_from_wfs_is_not_retried_and_fails_the_fetch(wfs_server, tmp_path):
    # T-154 C fix 2: the Overpass provider alone retries a 502; the shared busy statuses stay 429 and 503.
    wfs_server.busy["Vodní_tok"] = [(502, None)]
    sleeps: list[float] = []
    with pytest.raises(OSError, match="502"):
        _fetch(wfs_server, _cache(tmp_path), sleeps=sleeps)
    assert sleeps == []
    assert wfs_server.busy["Vodní_tok"] == []


def test_the_page_name_is_the_sha256_of_the_provider_and_the_url():
    url = "https://example.test/x?BBOX=1,2,3,4"
    name = wfs.page_name("cuzk-zabaged", url)
    assert name.startswith("pages/") and name.endswith(".geojson")
    assert len(name) == len("pages/") + 64 + len(".geojson")
    assert wfs.page_name("other", url) != name
    assert wfs.page_name("cuzk-zabaged", url + "&x") != name


def test_the_feature_url_carries_the_box_crs_count_and_geojson_output_and_no_start_index():
    url = wfs.feature_url("https://ags.cuzk.gov.cz/x", TYPE, SRS, BOX)
    assert "outputFormat=GEOJSON" in url and "srsName=urn%3Aogc%3Adef%3Acrs%3AEPSG%3A%3A5514" in url
    assert "count=1000" in url and "startIndex" not in url
    assert "BBOX=-751100.000%2C-1027100.000%2C-747100.000%2C-1023100.000%2Curn" in url


def test_the_user_agent_of_the_wfs_session_is_the_versioned_provider_label():
    session = fetch.new_session(fetch.user_agent("test WFS"))
    try:
        assert session.headers["User-Agent"] == f"COYPU-Builder/{__version__} (test WFS client)"
    finally:
        session.close()


# --- the answer is streamed, capped and checked before it is cached -------------------------------------


class _Chunked:
    """A response of `total` bytes whose raw body records the size of every short read."""

    status_code = 200
    headers: dict[str, str] = {}

    def __init__(self, total: int, read: list[int]):
        self.raw = FakeRaw(total=total, reads=read)

    def close(self) -> None:
        pass


class _StreamSession:
    def __init__(self, response: _Chunked):
        self.response = response
        self.streams: list[bool] = []

    def request(self, method, url, headers=None, stream=False, timeout=None, allow_redirects=True):
        self.streams.append(stream)
        return self.response


def test_a_wfs_answer_is_streamed_and_a_lowered_cap_stops_the_read(monkeypatch, tmp_path):
    monkeypatch.setattr(fetch, "DEFAULT_CAP_BYTES", 2 * 1024 * 1024)
    read: list[int] = []
    session = _StreamSession(_Chunked(total=3 * 1024 * 1024, read=read))
    with pytest.raises(fetch.HttpError, match="over 2097152 bytes"):
        wfs.fetch_page(
            session,
            _cache(tmp_path),
            PROVIDER,
            "https://127.0.0.1/x",
            check=allow_local,
            budget=fetch.FetchBudget(),
            server="test WFS",
            sleep=lambda s: None,
        )
    assert session.streams == [True]  # the body is read in short reads, not all at once
    assert sum(read) == 2 * 1024 * 1024 + fetch.READ_CHUNK  # the read that passes the cap is the last one


def test_a_wfs_answer_is_counted_against_the_byte_budget(wfs_server, tmp_path):
    wfs_server.add("Vodní_tok", "B1", -749_000.0, -1_025_000.0, -748_990.0, -1_024_990.0)
    with pytest.raises(fetch.HttpError, match="has received"):
        _fetch(wfs_server, _cache(tmp_path), budget=fetch.FetchBudget(max_bytes=10))


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        (
            b'{"type":"FeatureCollection","features":[{"type":"Feature","geometry":{"type":"Point",'
            b'"coordinates":[NaN,1]},"properties":{}}]}',
            "non-finite number (NaN)",
        ),  # fmt: skip
        (b'{"type":"FeatureCollection","features":[],"bbox":[Infinity,0,1,1]}', "non-finite number (Inf"),
        (b"[" * 200_000 + b"]" * 200_000, "nested too deeply"),
        (b'{"type":"FeatureCollection","features":[],"bbox":[1e999,0,1,1]}', "non-finite number (1e999)"),
    ],
    ids=["nan", "infinity", "deep-nest", "exponent"],
)
def test_a_page_with_a_non_finite_number_or_too_deep_a_nest_is_refused_before_it_is_cached(
    wfs_server, tmp_path, body, reason
):
    wfs_server.raw[TYPE.split(":")[-1]] = body
    cache = _cache(tmp_path)
    with pytest.raises(fetch.HttpError, match=re.escape(reason)):
        _fetch(wfs_server, cache)
    assert not [p for p in tmp_path.rglob("*") if p.is_file()]  # no file of any kind reached the cache folder


def test_a_cached_page_older_than_thirty_days_is_fetched_again(wfs_server, tmp_path):
    wfs_server.add("Vodní_tok", "A1", -749_000.0, -1_025_000.0, -748_990.0, -1_024_990.0)
    cache = _cache(tmp_path)
    _fetch(wfs_server, cache)
    _fetch(wfs_server, cache)
    assert len(wfs_server.requests) == 1  # young: read back from the cache
    index = cache.index_path
    data = json.loads(index.read_text(encoding="utf-8"))
    for item in data["files"]:
        item["fetched_at"] = "2020-01-01T00:00:00+00:00"
    index.write_text(json.dumps(data), encoding="utf-8")
    _fetch(wfs_server, cache)
    assert len(wfs_server.requests) == 2  # thirty days have passed: fetched again


def test_a_refresh_fetches_every_page_again_even_when_it_is_fresh(wfs_server, tmp_path):
    wfs_server.add("Vodní_tok", "R1", -749_000.0, -1_025_000.0, -748_990.0, -1_024_990.0)
    cache = _cache(tmp_path)
    _fetch(wfs_server, cache)
    _fetch(wfs_server, cache, refresh=True)
    assert len(wfs_server.requests) == 2


def _set_fetched_at(cache: provider_cache.ProviderCache, value: str) -> None:
    """Write `value` as the fetched time of every page in the cache index, which is plain JSON."""
    data = json.loads(cache.index_path.read_text(encoding="utf-8"))
    for item in data["files"]:
        item["fetched_at"] = value
    cache.index_path.write_text(json.dumps(data), encoding="utf-8")


def _days_ago(days: float) -> str:
    return (datetime.now(UTC) - timedelta(days=days)).isoformat(timespec="seconds")


@pytest.mark.parametrize(
    ("days", "requests"), [(29, 1), (31, 2)], ids=["twenty-nine-days", "thirty-one-days"]
)
def test_a_cached_page_at_twenty_nine_or_thirty_one_days_is_read_back_or_fetched_again(
    wfs_server, tmp_path, days, requests
):
    wfs_server.add("Vodní_tok", "P1", -749_000.0, -1_025_000.0, -748_990.0, -1_024_990.0)
    cache = _cache(tmp_path)
    _fetch(wfs_server, cache)
    _set_fetched_at(cache, _days_ago(days))
    _fetch(wfs_server, cache)
    assert len(wfs_server.requests) == requests


@pytest.mark.parametrize(
    ("fetched_at", "requests"),
    [
        (
            (datetime.now(UTC) - timedelta(hours=1)).replace(tzinfo=None).isoformat(timespec="seconds"),
            1,
        ),  # a time without a zone is UTC, and an hour ago is fresh
        (
            (datetime.now(UTC) + timedelta(hours=1)).isoformat(timespec="seconds"),
            1,
        ),  # a day ahead is accepted
        (
            (datetime.now(UTC) + timedelta(days=2)).isoformat(timespec="seconds"),
            2,
        ),  # more than a day ahead is stale
        ("yesterday, roughly", 2),  # a time that cannot be read is stale
    ],
    ids=["naive-hour-ago", "hour-ahead", "two-days-ahead", "unreadable"],
)
def test_a_fetched_time_is_fresh_or_stale_by_the_rules_of_the_cache(
    wfs_server, tmp_path, fetched_at, requests
):
    wfs_server.add("Vodní_tok", "F1", -749_000.0, -1_025_000.0, -748_990.0, -1_024_990.0)
    cache = _cache(tmp_path)
    _fetch(wfs_server, cache)
    _set_fetched_at(cache, fetched_at)
    _fetch(wfs_server, cache)
    assert len(wfs_server.requests) == requests


def test_a_failed_refresh_keeps_the_old_page_for_the_next_attempt(wfs_server, tmp_path):
    wfs_server.add("Vodní_tok", "K1", -749_000.0, -1_025_000.0, -748_990.0, -1_024_990.0)
    cache = _cache(tmp_path)
    before = _fetch(wfs_server, cache)
    wfs_server.raw[TYPE.split(":")[-1]] = b'{"type":"FeatureCollection","features":[],"bbox":[NaN]}'
    with pytest.raises(fetch.HttpError, match="non-finite"):
        _fetch(wfs_server, cache, refresh=True)
    assert len(list((tmp_path / "cache").rglob("*.geojson"))) == 1  # the old page is still on disk
    assert _fetch(wfs_server, cache) == before  # read back: fresh and verified, so no request
    assert len(wfs_server.requests) == 2


def test_a_failed_replace_leaves_no_temp_file_and_the_old_page_intact(tmp_path, monkeypatch):
    path = tmp_path / "pages" / "a.geojson"
    wfs.write_atomic(path, b"old")

    def refuse(source, target):
        raise OSError("replace refused")

    monkeypatch.setattr(wfs.os, "replace", refuse)
    with pytest.raises(OSError, match="replace refused"):
        wfs.write_atomic(path, b"new")
    assert path.read_bytes() == b"old"
    assert [p.name for p in path.parent.iterdir()] == ["a.geojson"]
