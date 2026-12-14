"""T-154 C: the OpenStreetMap provider through Overpass (`coypu_io_gis/providers/osm_overpass.py`). Offline:
one
loopback server on 127.0.0.1 plays the Overpass server, with a status read, scripted answers and a request
log. Each test names the behaviour it proves, and the privacy tests put a marker in the endpoint's key and
search every output for it.
"""

from __future__ import annotations

import gzip
import json
import logging
import math
import re
import threading
import tracemalloc
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs

import pytest

from coypu_document import cache as provider_cache
from coypu_io_gis.providers import clip_to_query, fetch, osm_overpass
from coypu_io_gis.sources import registry, runner
from coypu_io_gis.vector import osm_xml
from coypu_kernel.cancel import CancelToken
from coypu_kernel.crs import ProjectCRS
from coypu_model.context import OSM_RULES
from coypu_model.sources import BBoxClip, SourceKind

MARKER = "k3y-marker-7f2a"
CELL = 3000.0  # the lattice edge of the request boxes, in metres
PRAGUE_LON, PRAGUE_LAT = 14.3065, 50.2374  # the Kralupy fixture's area, to place the test boxes


def _cell_box(column: int, row: int) -> tuple[float, float, float, float]:
    return (column * CELL, row * CELL, (column + 1) * CELL, (row + 1) * CELL)


def _kralupy_cell() -> tuple[int, int]:
    e, n = ProjectCRS("EPSG:4326").to_crs("EPSG:5514", PRAGUE_LON, PRAGUE_LAT)
    return int(math.floor(float(e) / CELL)), int(math.floor(float(n) / CELL))


def _inset_clip(box: tuple[float, float, float, float], margin: float = 500.0) -> BBoxClip:
    min_e, min_n, max_e, max_n = box
    return BBoxClip(min_e + margin, min_n + margin, max_e - margin, max_n - margin)


def _osm(elements: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<osm version="0.6" generator="Overpass API test">\n'
        f"{elements}</osm>\n"
    ).encode()


def _node(ident: int, lon: float, lat: float, name: str | None = None) -> str:
    tags = f'<tag k="name" v="{name}"/>' if name else ""
    return f'<node id="{ident}" lat="{lat}" lon="{lon}">{tags}</node>\n'


def _answer_for(query: str) -> bytes:
    """A small valid answer for any query: one tagged building way with its nodes."""
    return _osm(
        _node(1, 14.300, 50.240, "A")
        + _node(2, 14.301, 50.240)
        + _node(3, 14.301, 50.241)
        + '<way id="10"><nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="1"/>'
        + '<tag k="building" v="yes"/></way>\n'
    )


@dataclass
class _Script:
    """What the fake server answers. `answer(data)` gives (status, body, headers) for one query;
    `status(index)` gives (status, body) for the Nth status read.
    """

    answer: object = None
    status_texts: list[str] = field(default_factory=lambda: ["2 slots available now.\n"])
    status_code: int = 200
    status_headers: dict = field(default_factory=dict)
    posts: list[dict] = field(default_factory=list)
    gets: list[dict] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def respond_post(self, data: str) -> tuple[int, bytes, dict[str, str]]:
        if self.answer is None:
            return 200, _answer_for(data), {}
        return self.answer(data)

    def respond_status(self) -> tuple[int, bytes]:
        with self.lock:
            index = min(max(len(self.gets) - 1, 0), len(self.status_texts) - 1)
        return self.status_code, self.status_texts[index].encode("utf-8")


def _handler(script: _Script):
    class Handler(BaseHTTPRequestHandler):  # HTTP/1.0: one request per connection, so no keep-alive reads
        def log_message(self, *args: object) -> None:  # the tests keep stderr quiet
            return

        def _send(self, status: int, body: bytes, headers: dict[str, str]) -> None:
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True  # the provider refused the answer and closed: nothing to send to

        def do_GET(self) -> None:
            with script.lock:
                script.gets.append({"path": self.path, "agent": self.headers.get("User-Agent", "")})
            status, body = script.respond_status()
            self._send(status, body, {"Content-Type": "text/plain", **script.status_headers})

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            form = parse_qs(self.rfile.read(length).decode("utf-8"))
            data = form.get("data", [""])[0]
            with script.lock:
                script.posts.append(
                    {"path": self.path, "agent": self.headers.get("User-Agent", ""), "data": data}
                )
            status, body, headers = script.respond_post(data)
            self._send(status, body, headers)

    return Handler


@pytest.fixture
def overpass(monkeypatch):
    """A loopback Overpass server. Yields (base url, script); the sleeps the provider asks for are recorded
    in `sleeps`, not waited for."""
    script = _Script()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(script))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    sleeps: list[float] = []
    monkeypatch.setattr(osm_overpass, "_sleep", lambda seconds, token=None: sleeps.append(seconds))
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        yield base, script, sleeps
    finally:
        server.shutdown()
        server.server_close()


def _context(monkeypatch, kind: SourceKind | None, sent: dict | None = None, refresh: bool = False):
    context = runner.ProviderContext(
        ProjectCRS("EPSG:5514"),
        {},
        kind,
        osm_overpass.OSM_SCHEME,
        refresh=refresh,
        sent_query=dict(sent or {}),
    )
    token = runner._PROVIDER_CONTEXT.set(context)
    return token


def _fetch(monkeypatch, base: str, box_clip: BBoxClip, kind: SourceKind, cache_dir: Path, refresh=False):
    sent = {"endpoint": f"{base}/api/interpreter?key={MARKER}"}
    token = _context(monkeypatch, kind, sent, refresh)
    try:
        provider = osm_overpass.OsmOverpassProvider()
        query = provider.normalise_query({"clip": clip_to_query(box_clip)})
        return provider.fetch(query, cache_dir)
    finally:
        runner._PROVIDER_CONTEXT.reset(token)


# --- the gate -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://overpass-api.de/api/interpreter",
        "https://example.org:8443/key/api/interpreter?key=abc",
        "http://127.0.0.1/api/interpreter",
        "http://127.0.0.1:12345/api/interpreter",
    ],
)
def test_the_gate_accepts_https_and_loopback_http(url):
    assert osm_overpass.check_endpoint(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "http://overpass-api.de/api/interpreter",  # plain http to a public host
        "http://localhost:8080/api/interpreter",  # only the literal 127.0.0.1 counts
        "http://127.0.0.2/api/interpreter",
        "http://127.0.0.1.evil.example/api/interpreter",  # a host that only starts with the loopback address
        "ftp://overpass-api.de/api/interpreter",
        "https://user:secret@overpass-api.de/api/interpreter",  # user information
        "https://overpass-api.de/api/interpreter#fragment",
        "https://overpass-api.de/api/interpreter?x=" + "a" * 2100,  # over 2 048 characters
        "https:///api/interpreter",  # no host
        "https://overpass-api.de/api/interpreter with space",
    ],
)
def test_the_gate_refuses_the_other_forms_and_names_no_url(url):
    with pytest.raises(ValueError) as caught:
        osm_overpass.check_endpoint(url)
    text = str(caught.value)
    assert "api/interpreter" not in text
    assert "secret" not in text
    assert "a" * 40 not in text


def test_a_redirect_to_a_refused_host_is_refused_before_it_is_sent(overpass, monkeypatch, tmp_path):
    """A redirect of the server to plain http on a public host is refused by the gate on that hop, so no
    request reaches it. The redirect itself is one request of the budget."""
    base, script, _sleeps = overpass
    script.answer = lambda data: (302, b"", {"Location": "http://example.org/steal"})
    with pytest.raises(ValueError, match="may use http only on 127.0.0.1"):
        _fetch(monkeypatch, base, _inset_clip(_cell_box(*_kralupy_cell())), SourceKind.BUILDINGS, tmp_path)
    assert all("example.org" not in post["path"] for post in script.posts)


def test_the_endpoint_is_checked_on_entry_before_any_request():
    with pytest.raises(ValueError, match="http may be used on 127.0.0.1|may use http only"):
        osm_overpass.OsmOverpassProvider().normalise_query({"endpoint": "http://example.org/api/interpreter"})


# --- the endpoint's shape and the status URL -------------------------------------------------------


def test_the_status_url_replaces_a_final_interpreter_and_keeps_the_key():
    url = f"https://example.org/{MARKER}/api/interpreter?key={MARKER}"
    assert osm_overpass.status_url(url) == f"https://example.org/{MARKER}/api/status?key={MARKER}"


def test_a_path_without_a_final_interpreter_has_no_status_read():
    assert osm_overpass.status_url("https://example.org/custom/endpoint") is None


def test_the_shown_text_is_scheme_and_host_only():
    assert osm_overpass.shown(f"https://overpass-api.de/api/interpreter?key={MARKER}") == (
        "https://overpass-api.de"
    )
    assert osm_overpass.shown(f"http://127.0.0.1:9000/{MARKER}/api/interpreter") == "http://127.0.0.1:9000"


def test_the_default_endpoint_is_the_public_server():
    assert osm_overpass.endpoint_of({}) == "https://overpass-api.de/api/interpreter"


# --- the query ------------------------------------------------------------------------------------


@pytest.mark.parametrize("kind", [SourceKind.BUILDINGS, SourceKind.VEGETATION, SourceKind.WATER])
def test_the_query_for_each_kind_holds_the_osm_table_clauses(kind):
    query = osm_overpass.overpass_query(kind, _cell_box(*_kralupy_cell()))
    rules = [rule for rule in OSM_RULES if rule.kind is kind]
    assert rules
    for rule in rules:
        if rule.values is None:
            assert f'nwr["{rule.tag}"]' in query
            for value in rule.excluded:
                assert f'["{rule.tag}"!="{value}"]' in query
        else:
            for value in rule.values:
                assert f'nwr["{rule.tag}"="{value}"]' in query
    assert "(._;>;);" in query and query.rstrip().endswith("out body qt;")
    assert "[out:xml][timeout:120][maxsize:268435456][bbox:" in query


def test_the_clauses_come_only_from_the_table_and_escape_quotes(monkeypatch):
    rule = OSM_RULES[0]
    tricky = type(rule)(rule.kind, 'na"me', frozenset({'a"b\\c'}), reads=frozenset({'na"me'}))
    monkeypatch.setattr(osm_overpass, "OSM_RULES", (tricky,))
    query = osm_overpass.overpass_query(SourceKind.BUILDINGS, _cell_box(*_kralupy_cell()))
    assert 'nwr["na\\"me"="a\\"b\\\\c"]' in query


@pytest.mark.parametrize("kind", [SourceKind.BUILDINGS, SourceKind.VEGETATION, SourceKind.WATER])
def test_the_bbox_contains_the_box_and_is_written_with_seven_decimals(kind):
    box = _cell_box(*_kralupy_cell())
    assert all(len(v.split(".")[1]) == 7 for v in osm_overpass.bbox_of(box))
    south, west, north, east = (float(v) for v in osm_overpass.bbox_of(box))
    min_e, min_n, max_e, max_n = box
    project = ProjectCRS("EPSG:5514")
    steps = 64
    for index in range(steps + 1):
        t = index / steps
        for e, n in (
            (min_e + (max_e - min_e) * t, min_n),
            (min_e + (max_e - min_e) * t, max_n),
            (min_e, min_n + (max_n - min_n) * t),
            (max_e, min_n + (max_n - min_n) * t),
        ):
            lon, lat = project.to_wgs84(e, n)
            assert south < float(lat) < north
            assert west < float(lon) < east


def test_the_bbox_is_written_south_west_north_east():
    box = _cell_box(*_kralupy_cell())
    south, west, north, east = (float(v) for v in osm_overpass.bbox_of(box))
    assert south < 50.24 < north
    assert west < 14.32 < east


# --- the status read and the wait -----------------------------------------------------------------


def test_the_status_is_read_before_the_first_request_and_the_fetch_waits_for_its_slot(
    overpass, monkeypatch, tmp_path
):
    base, script, sleeps = overpass
    script.status_texts = [
        "Slot available after: 2026-12-07T10:00:35Z, in 35 seconds.\n",
        "2 slots available now.\n",
    ]
    _fetch(monkeypatch, base, _inset_clip(_cell_box(*_kralupy_cell())), SourceKind.BUILDINGS, tmp_path)
    assert sleeps == [35.0]
    assert [g["path"].split("?")[0] for g in script.gets] == ["/api/status", "/api/status"]
    assert len(script.posts) == 1


def test_the_wait_for_a_slot_is_at_most_sixty_seconds_in_all(overpass, monkeypatch, tmp_path):
    base, script, sleeps = overpass
    script.status_texts = ["Slot available after: X, in 500 seconds.\n"]
    _fetch(monkeypatch, base, _inset_clip(_cell_box(*_kralupy_cell())), SourceKind.WATER, tmp_path)
    assert sum(sleeps) == pytest.approx(60.0)
    assert len(script.posts) == 1


def test_a_status_that_cannot_be_read_goes_on_without_waiting(overpass, monkeypatch, tmp_path):
    base, script, sleeps = overpass
    script.status_code = 500
    script.status_texts = ["Internal error.\n"]
    _fetch(monkeypatch, base, _inset_clip(_cell_box(*_kralupy_cell())), SourceKind.WATER, tmp_path)
    assert sleeps == []
    assert len(script.posts) == 1


def test_a_status_with_no_recognised_line_goes_on_without_waiting(overpass, monkeypatch, tmp_path):
    base, script, sleeps = overpass
    script.status_texts = ["Connected as: 1\nCurrent time: now\n"]
    _fetch(monkeypatch, base, _inset_clip(_cell_box(*_kralupy_cell())), SourceKind.WATER, tmp_path)
    assert sleeps == []


def test_a_429_goes_through_the_shared_backoff(overpass, monkeypatch, tmp_path):
    base, script, sleeps = overpass
    calls = {"n": 0}

    def answer(data):
        calls["n"] += 1
        if calls["n"] == 1:
            return 429, b"busy", {}
        return 200, _answer_for(data), {}

    script.answer = answer
    _fetch(monkeypatch, base, _inset_clip(_cell_box(*_kralupy_cell())), SourceKind.BUILDINGS, tmp_path)
    assert sleeps == [10.0]
    assert len(script.posts) == 2


# --- halving and error remarks --------------------------------------------------------------------


def _bbox_text(box) -> str:
    return ",".join(osm_overpass.bbox_of(box))


def test_a_504_halves_the_box_into_four_answers(overpass, monkeypatch, tmp_path):
    base, script, _sleeps = overpass
    box = _cell_box(*_kralupy_cell())
    top = _bbox_text(box)

    def answer(data):
        if f"[bbox:{top}]" in data:
            return 504, b"Gateway Timeout", {}
        return 200, _answer_for(data), {}

    script.answer = answer
    _fetch(monkeypatch, base, _inset_clip(box), SourceKind.BUILDINGS, tmp_path)
    assert len(script.posts) == 1 + 4


def test_an_error_remark_halves_the_box_and_the_answer_is_never_cached(overpass, monkeypatch, tmp_path):
    base, script, _sleeps = overpass
    box = _cell_box(*_kralupy_cell())
    top = _bbox_text(box)
    remark = 'runtime error: Query timed out in "query" at line 1 after 120 seconds. ERRORMARK-42'

    def answer(data):
        if f"[bbox:{top}]" in data:
            return 200, _osm(f"<remark> {remark} </remark>\n"), {}
        return 200, _answer_for(data), {}

    script.answer = answer
    _fetch(monkeypatch, base, _inset_clip(box), SourceKind.BUILDINGS, tmp_path)
    assert len(script.posts) == 1 + 4
    stored = [p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()]
    assert not any(b"ERRORMARK-42" in data for data in stored)


def test_halving_stops_at_two_levels_and_names_the_box(overpass, monkeypatch, tmp_path):
    base, script, _sleeps = overpass
    script.answer = lambda data: (504, b"Gateway Timeout", {})
    box = _cell_box(*_kralupy_cell())
    with pytest.raises(OSError, match="narrower clip|try later") as caught:
        _fetch(monkeypatch, base, _inset_clip(box), SourceKind.BUILDINGS, tmp_path)
    assert (
        len(script.posts) == 3
    )  # the box, its first quarter, and its first quarter's first quarter: the fail-fast
    assert "(" in str(caught.value) and "buildings" in str(caught.value)


def test_an_answer_that_is_not_osm_xml_is_refused(overpass, monkeypatch, tmp_path):
    base, script, _sleeps = overpass
    script.answer = lambda data: (200, b"<html><body>no</body></html>", {})
    with pytest.raises(ValueError, match="not OpenStreetMap XML"):
        _fetch(monkeypatch, base, _inset_clip(_cell_box(*_kralupy_cell())), SourceKind.BUILDINGS, tmp_path)


def test_an_answer_with_a_dtd_is_refused_before_it_is_cached(overpass, monkeypatch, tmp_path):
    base, script, _sleeps = overpass
    dtd = b'<?xml version="1.0"?>\n<!DOCTYPE osm [<!ENTITY x "y">]>\n<osm version="0.6">&x;</osm>\n'
    script.answer = lambda data: (200, dtd, {})
    with pytest.raises(ValueError, match="safety checks|DTD|refused"):
        _fetch(monkeypatch, base, _inset_clip(_cell_box(*_kralupy_cell())), SourceKind.BUILDINGS, tmp_path)
    assert not list(tmp_path.rglob("answers/*.osm"))


def test_an_answer_over_the_byte_cap_is_refused_and_leaves_no_file(overpass, monkeypatch, tmp_path):
    base, script, _sleeps = overpass
    monkeypatch.setattr(osm_overpass, "ANSWER_CAP_BYTES", 64)
    script.answer = lambda data: (200, _answer_for(data), {})
    with pytest.raises(OSError, match="over 64 bytes"):
        _fetch(monkeypatch, base, _inset_clip(_cell_box(*_kralupy_cell())), SourceKind.BUILDINGS, tmp_path)
    assert not list(tmp_path.rglob("*.osm"))
    assert not list(tmp_path.rglob("*.part"))


def test_a_gzip_answer_is_read_back_unchanged(overpass, monkeypatch, tmp_path):
    base, script, _sleeps = overpass
    script.answer = lambda data: (200, gzip.compress(_answer_for(data)), {"Content-Encoding": "gzip"})
    paths = _fetch(
        monkeypatch, base, _inset_clip(_cell_box(*_kralupy_cell())), SourceKind.BUILDINGS, tmp_path
    )
    parsed = osm_xml._parse_document(paths[0], SourceKind.BUILDINGS)
    assert [raw.key for raw in parsed.raws] == ["way/10"]


# --- caching and the merge ------------------------------------------------------------------------


def test_a_second_fetch_reads_the_cached_answers_and_sends_no_request(overpass, monkeypatch, tmp_path):
    base, script, _sleeps = overpass
    clip = _inset_clip(_cell_box(*_kralupy_cell()))
    _fetch(monkeypatch, base, clip, SourceKind.BUILDINGS, tmp_path)
    posts, gets = len(script.posts), len(script.gets)
    _fetch(monkeypatch, base, clip, SourceKind.BUILDINGS, tmp_path)
    assert len(script.posts) == posts
    assert len(script.gets) == gets


def test_a_refresh_fetches_every_answer_again(overpass, monkeypatch, tmp_path):
    base, script, _sleeps = overpass
    clip = _inset_clip(_cell_box(*_kralupy_cell()))
    _fetch(monkeypatch, base, clip, SourceKind.BUILDINGS, tmp_path)
    posts = len(script.posts)
    _fetch(monkeypatch, base, clip, SourceKind.BUILDINGS, tmp_path, refresh=True)
    assert len(script.posts) == posts + 1


WAY_10 = (
    '<way id="10"><nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="1"/><tag k="building" v="yes"/></way>\n'
)
RELATION_20 = (
    '<relation id="20"><member type="way" ref="10" role="outer"/><tag k="type" v="multipolygon"/>'
    '<tag k="building" v="yes"/></relation>\n'
)


def test_the_merge_deduplicates_and_orders_nodes_then_ways_then_relations(tmp_path):
    first = tmp_path / "a.osm"
    second = tmp_path / "b.osm"
    first.write_bytes(
        _osm(
            _node(1, 14.300, 50.240, "A")
            + _node(2, 14.301, 50.240)
            + _node(3, 14.301, 50.241)
            + WAY_10
            + RELATION_20
        )
    )
    second.write_bytes(_osm(_node(1, 14.300, 50.240, "B") + _node(4, 14.302, 50.240) + WAY_10 + RELATION_20))
    out = tmp_path / "merged.osm"
    count = osm_overpass.merge_answers([(first, "test box A"), (second, "test box B")], out)
    text = out.read_text(encoding="utf-8")
    tags = re.findall(r"<(node|way|relation) id=\"(\d+)\"", text)
    assert tags == [
        ("node", "1"),
        ("node", "2"),
        ("node", "3"),
        ("node", "4"),
        ("way", "10"),
        ("relation", "20"),
    ]
    assert count == 6
    assert 'v="A"' in text and 'v="B"' not in text  # the first box's node wins
    assert "osm_base" not in text and "generator" not in text  # the root names no server
    parsed = osm_xml._parse_document(out, SourceKind.BUILDINGS)
    keys = [raw.key for raw in parsed.raws]
    assert len(keys) == len(set(keys))


def test_two_boxes_sharing_a_way_give_one_of_each_after_the_merge_and_the_read(
    overpass, monkeypatch, tmp_path
):
    base, script, _sleeps = overpass
    column, row = _kralupy_cell()
    west = _cell_box(column, row)
    east = _cell_box(column + 1, row)
    clip = BBoxClip(west[0] + 500, west[1] + 500, east[2] - 500, west[3] - 500)

    def answer(data):
        return 200, _answer_for(data), {}

    script.answer = answer
    paths = _fetch(monkeypatch, base, clip, SourceKind.BUILDINGS, tmp_path)
    assert len(script.posts) == 2
    parsed = osm_xml._parse_document(paths[0], SourceKind.BUILDINGS)
    keys = [raw.key for raw in parsed.raws]
    assert keys == ["way/10"]


def test_the_merged_file_names_no_server_and_no_key(overpass, monkeypatch, tmp_path):
    base, script, _sleeps = overpass
    paths = _fetch(
        monkeypatch, base, _inset_clip(_cell_box(*_kralupy_cell())), SourceKind.BUILDINGS, tmp_path
    )
    assert MARKER not in paths[0].read_text(encoding="utf-8")


def test_a_merge_over_the_element_limit_fails_and_asks_for_a_narrower_clip(tmp_path, monkeypatch):
    source = tmp_path / "a.osm"
    source.write_bytes(_osm(_node(1, 14.3, 50.2) + _node(2, 14.3, 50.3)))
    monkeypatch.setattr(osm_overpass, "MAX_VERTICES", 1)
    with pytest.raises(ValueError, match="narrower clip"):
        osm_overpass.merge_answers([(source, "test box")], tmp_path / "m.osm")


def test_a_merge_over_the_byte_limit_fails_and_asks_for_a_narrower_clip(tmp_path, monkeypatch):
    source = tmp_path / "a.osm"
    source.write_bytes(_osm(_node(1, 14.3, 50.2) + _node(2, 14.3, 50.3)))
    monkeypatch.setattr(osm_overpass, "MAX_OSM_BYTES", 40)
    with pytest.raises(ValueError, match="narrower clip"):
        osm_overpass.merge_answers([(source, "test box")], tmp_path / "m.osm")


# --- the privacy rule -----------------------------------------------------------------------------


def test_the_endpoint_never_reaches_the_stored_query():
    provider = osm_overpass.OsmOverpassProvider()
    query = provider.normalise_query(
        {"clip": clip_to_query(BBoxClip(0, 0, 1000, 1000)), "endpoint": f"https://example.org/{MARKER}"}
    )
    assert MARKER not in json.dumps(query)
    assert set(query) == {"clip"}


def test_the_endpoint_is_not_in_the_repr_of_the_context():
    context = runner.ProviderContext(ProjectCRS("EPSG:5514"), {}, sent_query={"endpoint": MARKER})
    assert MARKER not in repr(context)


def test_an_import_through_a_keyed_endpoint_leaves_the_marker_in_no_saved_record(
    overpass, monkeypatch, tmp_path
):
    base, script, _sleeps = overpass
    box = _cell_box(*_kralupy_cell())
    cache_dir = tmp_path / "cache"
    outcome_query = None
    token = _context(monkeypatch, SourceKind.BUILDINGS, {"endpoint": f"{base}/api/interpreter?key={MARKER}"})
    try:
        provider = osm_overpass.OsmOverpassProvider()
        stored = provider.normalise_query({"clip": clip_to_query(_inset_clip(box))})
        outcome_query = json.dumps(stored, sort_keys=True)
        files = provider.fetch(stored, cache_dir)
    finally:
        runner._PROVIDER_CONTEXT.reset(token)
    assert MARKER not in outcome_query
    assert len(script.posts) == 1
    for path in cache_dir.rglob("*"):
        assert MARKER not in str(path)
        if path.is_file():
            assert MARKER.encode() not in path.read_bytes()
    for path in files:
        assert MARKER not in path.read_text(encoding="utf-8")


def test_a_failed_request_names_only_the_scheme_and_host_and_keeps_no_chain(overpass, monkeypatch, tmp_path):
    base, script, _sleeps = overpass
    script.answer = lambda data: (400, b"bad", {})
    with pytest.raises(fetch.HttpError) as caught:
        _fetch(monkeypatch, base, _inset_clip(_cell_box(*_kralupy_cell())), SourceKind.BUILDINGS, tmp_path)
    text = str(caught.value)
    assert MARKER not in text and "/api/" not in text
    assert caught.value.__context__ is None and caught.value.__cause__ is None


def test_a_transport_failure_names_no_url_and_keeps_no_chain(monkeypatch, tmp_path):
    dead = "http://127.0.0.1:9/api/interpreter?key=" + MARKER  # the discard port: nothing listens there
    token = _context(monkeypatch, SourceKind.BUILDINGS, {"endpoint": dead})
    try:
        provider = osm_overpass.OsmOverpassProvider()
        query = provider.normalise_query({"clip": clip_to_query(_inset_clip(_cell_box(*_kralupy_cell())))})
        with pytest.raises(OSError) as caught:
            provider.fetch(query, tmp_path)
    finally:
        runner._PROVIDER_CONTEXT.reset(token)
    text = str(caught.value)
    assert MARKER not in text and "/api/" not in text
    assert caught.value.__context__ is None and caught.value.__cause__ is None


# --- inspect, the budget and the registry ---------------------------------------------------------


def test_inspect_refuses_a_plan_above_the_request_limit_with_the_count(monkeypatch):
    token = _context(monkeypatch, SourceKind.BUILDINGS, {})
    try:
        provider = osm_overpass.OsmOverpassProvider()
        big = BBoxClip(-1_000_000.0, -1_000_000.0, -1_000_000.0 + 66_000.0, -1_000_000.0 + 66_000.0)
        with pytest.raises(ValueError, match=r"needs \d+ boxes|requests a fetch"):
            provider.inspect({"clip": clip_to_query(big)})
    finally:
        runner._PROVIDER_CONTEXT.reset(token)


def test_inspect_counts_one_status_read_with_the_boxes(monkeypatch):
    token = _context(monkeypatch, SourceKind.WATER, {})
    try:
        provider = osm_overpass.OsmOverpassProvider()
        box = _cell_box(*_kralupy_cell())
        report = provider.inspect({"clip": clip_to_query(_inset_clip(box))})
    finally:
        runner._PROVIDER_CONTEXT.reset(token)
    assert report.counts == {"boxes": 1, "requests": 2}
    assert report.kind is SourceKind.WATER
    assert all(MARKER not in w for w in report.warnings)


def test_fetch_without_a_kind_is_refused(monkeypatch, tmp_path):
    token = _context(monkeypatch, None, {})
    try:
        provider = osm_overpass.OsmOverpassProvider()
        with pytest.raises(ValueError, match="needs a kind"):
            provider.fetch(
                provider.normalise_query({"clip": clip_to_query(_inset_clip((0, 0, 3000, 3000)))}), tmp_path
            )
    finally:
        runner._PROVIDER_CONTEXT.reset(token)


def test_the_provider_is_registered_with_its_licence_and_attribution():
    from coypu_io_gis.providers import register_builtin_providers

    register_builtin_providers()
    provider = next(p for p in registry.providers() if p.provider_id == "osm-overpass")
    assert provider.licence == "ODbL 1.0"
    assert provider.attribution.startswith("© OpenStreetMap contributors")
    assert "https://www.openstreetmap.org/copyright" in provider.attribution
    assert provider.kinds == frozenset({SourceKind.BUILDINGS, SourceKind.VEGETATION, SourceKind.WATER})
    assert provider.format_id == "osm-xml"


def test_the_user_agent_on_the_wire_names_the_application_and_the_provider(overpass, monkeypatch, tmp_path):
    base, script, _sleeps = overpass
    _fetch(monkeypatch, base, _inset_clip(_cell_box(*_kralupy_cell())), SourceKind.BUILDINGS, tmp_path)
    agent = script.posts[0]["agent"]
    assert agent.startswith("COYPU-Builder/")
    assert "(OpenStreetMap Overpass client)" in agent
    assert "@" not in agent and "github" not in agent.lower()


def test_the_parse_status_reads_free_slots_and_the_wait():
    free = osm_overpass.parse_status("Rate limit: 2\n2 slots available now.\n")
    assert free == osm_overpass.SlotState(2, None)
    busy = osm_overpass.parse_status("Slot available after: 2026-12-07T10:00:35Z, in 35 seconds.\n")
    assert busy == osm_overpass.SlotState(0, 35.0)
    assert osm_overpass.parse_status("nothing here") is None


def test_the_cache_index_holds_no_endpoint(overpass, monkeypatch, tmp_path):
    base, script, _sleeps = overpass
    _fetch(monkeypatch, base, _inset_clip(_cell_box(*_kralupy_cell())), SourceKind.BUILDINGS, tmp_path)
    index = provider_cache.ProviderCache(tmp_path).index_path.read_text(encoding="utf-8")
    assert MARKER not in index and base not in index


# --- the hardening of the provider (T-154 C, round 1) ---------------------------------------------


def _read_status_once(base: str, tmp_path: Path, budget: fetch.FetchBudget | None = None):
    session = fetch.new_session(fetch.user_agent("test"))
    state = osm_overpass._Fetch(
        session,
        provider_cache.ProviderCache(tmp_path),
        budget or fetch.FetchBudget(),
        f"{base}/api/interpreter",
        refresh=False,
    )
    try:
        return state.read_status()
    finally:
        session.close()


def test_a_status_redirect_to_a_refused_host_is_checked_and_never_sent(overpass, monkeypatch, tmp_path):
    base, script, _sleeps = overpass
    script.status_code = 302
    script.status_headers = {"Location": "http://127.0.0.2/api/status"}
    hops: list[str] = []
    gate = osm_overpass.check_endpoint

    def recording(url: str) -> str:
        hops.append(url)
        return gate(url)

    monkeypatch.setattr(osm_overpass, "check_endpoint", recording)
    assert _read_status_once(base, tmp_path) is None
    assert "http://127.0.0.2/api/status" in hops
    assert len(script.gets) == 1


def test_a_status_read_is_charged_to_the_request_budget(overpass, tmp_path):
    base, script, _sleeps = overpass
    budget = fetch.FetchBudget(max_requests=1)
    session = fetch.new_session(fetch.user_agent("test"))
    state = osm_overpass._Fetch(
        session, provider_cache.ProviderCache(tmp_path), budget, f"{base}/api/interpreter", refresh=False
    )
    try:
        assert state.read_status() == osm_overpass.SlotState(2, None)
        with pytest.raises(fetch.HttpError, match="fetch refused"):
            state.read_status()
    finally:
        session.close()
    assert budget.requests == 1
    assert len(script.gets) == 1


def test_a_cached_answer_older_than_the_page_age_is_fetched_again(overpass, monkeypatch, tmp_path):
    base, script, _sleeps = overpass
    box = _inset_clip(_cell_box(*_kralupy_cell()))
    cache_dir = tmp_path / "cache"
    _fetch(monkeypatch, base, box, SourceKind.BUILDINGS, cache_dir)
    first = len(script.posts)
    _fetch(monkeypatch, base, box, SourceKind.BUILDINGS, cache_dir)
    assert len(script.posts) == first
    monkeypatch.setattr(osm_overpass, "PAGE_MAX_AGE_DAYS", 0)
    _fetch(monkeypatch, base, box, SourceKind.BUILDINGS, cache_dir)
    assert len(script.posts) == first + 1


def test_the_answer_cap_is_256_mib():
    assert osm_overpass.ANSWER_CAP_BYTES == 256 * 1024 * 1024


def test_a_status_line_over_the_line_limit_is_not_read():
    assert osm_overpass.parse_status("1" * 4301 + " slots available now.\n") is None
    assert osm_overpass.parse_status("9" * 65536) is None
    assert osm_overpass.parse_status("2 slots available now.\n" + "x" * 65536) == osm_overpass.SlotState(
        2, None
    )
    assert osm_overpass.parse_status("2 slots available now." + " " * 300 + "\n") is None


def test_a_number_has_at_most_nine_digits_and_a_longer_one_is_no_slot_count():
    assert osm_overpass.parse_status("1234567890 slots available now.\n") is None
    assert osm_overpass.parse_status("Slot available after: x, in 35 seconds.\n") == osm_overpass.SlotState(
        0, 35.0
    )


def test_only_a_runtime_error_remark_marks_an_answer_as_overloaded(tmp_path):
    runtime = tmp_path / "runtime.osm"
    runtime.write_bytes(_osm('<remark> runtime error: Query timed out in "query" at line 1. </remark>\n'))
    assert osm_overpass.has_error_remark(runtime, "test box") is True
    note = tmp_path / "note.osm"
    note.write_bytes(_osm("<remark> runtime remark: the timeout was set to 120 seconds. </remark>\n"))
    assert osm_overpass.has_error_remark(note, "test box") is False


def _way_with_nodes(count: int) -> str:
    refs = "".join(f'<nd ref="{index}"/>' for index in range(count))
    return f'<way id="10">{refs}<tag k="building" v="yes"/></way>\n'


def test_a_way_over_the_node_reference_cap_is_refused_and_names_its_box(tmp_path):
    over = tmp_path / "over.osm"
    over.write_bytes(_osm(_way_with_nodes(osm_overpass.MAX_WAY_NODES + 1)))
    with pytest.raises(ValueError, match="test box A: a way holds more than the cap of 2000 node references"):
        osm_overpass.has_error_remark(over, "test box A")
    exact = tmp_path / "exact.osm"
    exact.write_bytes(_osm(_way_with_nodes(osm_overpass.MAX_WAY_NODES)))
    assert osm_overpass.has_error_remark(exact, "test box") is False


def test_an_element_over_the_tag_cap_is_refused_and_names_its_box(tmp_path):
    tags = "".join(f'<tag k="k{index}" v="v"/>' for index in range(osm_overpass.MAX_ELEMENT_TAGS + 1))
    source = tmp_path / "tags.osm"
    source.write_bytes(_osm(f'<node id="1" lat="50.2" lon="14.3">{tags}</node>\n'))
    with pytest.raises(ValueError, match="test box: a node holds more than the cap of 1000 tags"):
        osm_overpass.has_error_remark(source, "test box")


def test_a_relation_over_the_member_cap_is_refused_and_names_its_box(tmp_path):
    members = "".join(
        f'<member type="way" ref="{index}" role="outer"/>'
        for index in range(osm_overpass.MAX_RELATION_MEMBERS + 1)
    )
    source = tmp_path / "members.osm"
    source.write_bytes(_osm(f'<relation id="20">{members}</relation>\n'))
    with pytest.raises(ValueError, match="test box: a relation holds more than the cap of 32000 members"):
        osm_overpass.has_error_remark(source, "test box")


def test_a_hostile_answer_is_refused_in_bounded_memory(tmp_path):
    nodes = "".join(_node(index, 14.3, 50.2) for index in range(1, 50001))
    source = tmp_path / "hostile.osm"
    source.write_bytes(_osm(nodes + _way_with_nodes(osm_overpass.MAX_WAY_NODES + 1)))
    size = source.stat().st_size
    tracemalloc.start()
    try:
        with pytest.raises(ValueError, match="holds more than the cap of 2000 node references"):
            osm_overpass.has_error_remark(source, "test box")
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    print(f"hostile answer: {size} bytes, traced peak {peak} bytes, ratio {peak / size:.2f}")
    assert peak < 4 * size


def test_the_url_filter_keeps_scheme_and_host_of_a_urllib3_record_and_drops_the_rest(caplog):
    fetch.new_session(fetch.user_agent("test"))  # installs the filter on the urllib3 loggers
    logger = logging.getLogger("urllib3.connectionpool")
    url = f"https://overpass-api.de/api/interpreter?key={MARKER}"
    with caplog.at_level(logging.DEBUG, logger="urllib3"):
        logger.warning("Failed to parse headers (url=%s): %s", url, "bad header")
        logger.debug(
            '%s://%s "%s %s" %s', "https", "overpass-api.de", "POST", f"/api/interpreter?key={MARKER}", 200
        )
        try:
            raise OSError(f"refused {url}")
        except OSError:
            logger.warning("the connection broke", exc_info=True)
    assert MARKER not in caplog.text
    assert "https://overpass-api.de" in caplog.text


@pytest.mark.parametrize(
    "box",
    [(math.nan, 0.0, 1.0, 1.0), (0.0, math.inf, 1.0, 1.0), (0.0, 0.0, -math.inf, 1.0)],
)
def test_a_box_with_a_coordinate_that_is_not_finite_is_refused(box):
    with pytest.raises(ValueError, match="not a finite number"):
        osm_overpass.bbox_of(box)


# --- the second fix round (T-154 C fix 2): the depth and child caps, the earliest slot, the 502 retry ---


def _overrun(owner: str, child: str) -> bytes:
    """`owner` holds one more than the cap of children, and 20 000 more, then a broken tail. A scan that
    refuses at the cap never reads the tail; one that read it all would fail on the tail, not on the cap."""
    count = osm_overpass.MAX_RELATION_MEMBERS + 1 + 20000
    return _osm(f'<{owner} id="1">' + child * count + f"</{owner}>\n" + "<<broken")


@pytest.mark.parametrize(
    ("owner", "child"),
    [("node", '<nd ref="1"/>'), ("way", '<member type="way" ref="1"/>'), ("way", "<x/>")],
)
def test_an_owner_over_the_child_cap_is_refused_whatever_its_children_are_named(tmp_path, owner, child):
    source = tmp_path / "over.osm"
    source.write_bytes(_overrun(owner, child))
    cap = osm_overpass.MAX_OWNER_CHILDREN
    with pytest.raises(ValueError, match=f"test box: a {owner} holds more than the cap of {cap} children"):
        osm_overpass.has_error_remark(source, "test box")


def test_an_element_nested_below_depth_three_is_refused_before_the_rest_is_read(tmp_path):
    source = tmp_path / "deep.osm"
    source.write_bytes(
        _osm('<node id="1"><tag k="k" v="v"><y/></tag></node>\n' + '<node id="9"/>' * 20000 + "<<broken")
    )
    with pytest.raises(
        ValueError, match="test box: an element is nested deeper than OpenStreetMap XML allows"
    ):
        osm_overpass.has_error_remark(source, "test box")


def test_the_child_count_restarts_for_each_owner(tmp_path):
    each = osm_overpass.MAX_RELATION_MEMBERS - 1
    ways = "".join(f'<way id="{ident}">' + "<x/>" * each + "</way>\n" for ident in (1, 2))
    source = tmp_path / "two.osm"
    source.write_bytes(_osm(ways))
    assert osm_overpass.has_error_remark(source, "test box") is False


def test_the_earliest_slot_wait_is_taken_in_either_order():
    early = "Slot available after: x, in 10 seconds.\n"
    late = "Slot available after: x, in 35 seconds.\n"
    assert osm_overpass.parse_status(early + late) == osm_overpass.SlotState(0, 10.0)
    assert osm_overpass.parse_status(late + early) == osm_overpass.SlotState(0, 10.0)


def test_a_status_body_over_the_cap_is_not_read(overpass, tmp_path):
    base, script, _sleeps = overpass
    script.status_texts = ["2 slots available now.\n" + "\n" * 5000]
    assert _read_status_once(base, tmp_path) is None


def test_a_cached_answer_is_fresh_by_the_clock_not_by_the_constant(overpass, monkeypatch, tmp_path):
    base, script, _sleeps = overpass
    box = _inset_clip(_cell_box(*_kralupy_cell()))
    cache_dir = tmp_path / "cache"
    _fetch(monkeypatch, base, box, SourceKind.BUILDINGS, cache_dir)
    recorded = len(script.posts)
    start = datetime.now(UTC)

    class _Clock(datetime):
        later = timedelta(0)

        @classmethod
        def now(cls, tz=None):
            return start + cls.later

    monkeypatch.setattr(fetch, "datetime", _Clock)
    _Clock.later = timedelta(days=29)
    _fetch(monkeypatch, base, box, SourceKind.BUILDINGS, cache_dir)
    assert len(script.posts) == recorded
    _Clock.later = timedelta(days=31)
    _fetch(monkeypatch, base, box, SourceKind.BUILDINGS, cache_dir)
    assert len(script.posts) == recorded + 1


def test_a_cap_failure_during_a_fetch_names_the_box(overpass, monkeypatch, tmp_path):
    base, script, _sleeps = overpass
    box = _cell_box(*_kralupy_cell())
    script.answer = lambda data: (200, _osm(_way_with_nodes(osm_overpass.MAX_WAY_NODES + 1)), {})
    with pytest.raises(ValueError, match="a way holds more than the cap of 2000 node references") as info:
        _fetch(monkeypatch, base, _inset_clip(box), SourceKind.BUILDINGS, tmp_path)
    assert osm_overpass._box_text(box) in str(info.value)


def test_a_502_is_waited_out_on_the_shared_schedule_and_the_answer_is_read(overpass, monkeypatch, tmp_path):
    base, script, sleeps = overpass
    calls = {"n": 0}

    def answer(data):
        calls["n"] += 1
        if calls["n"] <= 2:
            return 502, b"bad gateway", {}
        return 200, _answer_for(data), {}

    script.answer = answer
    _fetch(monkeypatch, base, _inset_clip(_cell_box(*_kralupy_cell())), SourceKind.BUILDINGS, tmp_path)
    assert sleeps == [10.0, 30.0]
    assert len(script.posts) == 3


def test_four_502s_fail_naming_the_status_and_never_halve_the_box(overpass, monkeypatch, tmp_path):
    base, script, sleeps = overpass
    script.answer = lambda data: (502, b"bad gateway", {})
    with pytest.raises(fetch.HttpError) as info:
        _fetch(monkeypatch, base, _inset_clip(_cell_box(*_kralupy_cell())), SourceKind.BUILDINGS, tmp_path)
    assert (
        str(info.value)
        == "HTTP 502 from the Overpass server: try later, or choose another server in Settings."
    )
    assert info.value.key == "osm.bad_gateway"
    assert info.value.message_args == {"status": 502}
    assert sleeps == [10.0, 30.0, 60.0]
    assert len(script.posts) == 4


def test_the_endpoint_gate_runs_on_each_502_retry(overpass, monkeypatch, tmp_path):
    base, script, _sleeps = overpass
    script.answer = lambda data: (
        (502, b"bad gateway", {}) if len(script.posts) < 3 else (200, _answer_for(data), {})
    )
    checked: list[str] = []
    real_check = osm_overpass.check_endpoint
    monkeypatch.setattr(osm_overpass, "check_endpoint", lambda url: (checked.append(url), real_check(url))[1])
    _fetch(monkeypatch, base, _inset_clip(_cell_box(*_kralupy_cell())), SourceKind.BUILDINGS, tmp_path)
    assert len(script.posts) == 3
    assert sum(1 for url in checked if url.startswith(f"{base}/api/interpreter?key=")) >= 3


def test_each_502_retry_is_a_request_of_the_budget(overpass, tmp_path):
    base, script, _sleeps = overpass
    script.answer = lambda data: (502, b"bad gateway", {})
    budget = fetch.FetchBudget(max_requests=3)  # the status read, then the first two posts
    session = fetch.new_session(fetch.user_agent("test"))
    state = osm_overpass._Fetch(
        session, provider_cache.ProviderCache(tmp_path), budget, f"{base}/api/interpreter", refresh=True
    )
    query = osm_overpass.overpass_query(SourceKind.BUILDINGS, _cell_box(*_kralupy_cell()))
    try:
        with pytest.raises(fetch.HttpError, match="would send request 4"):
            state.one(query, "test box")
    finally:
        session.close()
    assert len(script.posts) == 2


# --- the third fix round (T-154 C fix 3): the markup runs, the attributes, the owner cap, the deadlines ---


class _Raw:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.at = 0

    def read1(self, size: int, decode_content: bool = False) -> bytes:
        piece = self.data[self.at : self.at + size]
        self.at += len(piece)
        return piece


def _staged(tmp_path: Path, data: bytes) -> Path:
    state = osm_overpass._Fetch.__new__(osm_overpass._Fetch)
    state.cache = provider_cache.ProviderCache(tmp_path)
    state.budget = fetch.FetchBudget(max_requests=10, max_bytes=fetch.MAX_FETCH_BYTES)
    state.label = "test"
    return state.stage(SimpleNamespace(headers={}, raw=_Raw(data)), "test box")


def _parse_must_not_run(*_args, **_kwargs):
    raise AssertionError("the answer was parsed before it was refused")


def test_a_run_without_markup_passes_at_the_cap_and_one_byte_more_is_refused():
    cap = osm_overpass.MAX_MARKUP_RUN_BYTES
    assert osm_overpass.markup_run(0, b"a" * cap, "test box") == cap
    assert osm_overpass.markup_run(0, b"<" + b"a" * cap, "test box") == cap
    assert osm_overpass.markup_run(cap - 10, b"a" * 10, "test box") == cap  # across two chunks
    with pytest.raises(ValueError, match="test box: an answer holds a run of more than 65536 bytes"):
        osm_overpass.markup_run(0, b"a" * (cap + 1), "test box")
    with pytest.raises(ValueError, match="test box: an answer holds a run of more than 65536 bytes"):
        osm_overpass.markup_run(cap - 10, b"a" * 11, "test box")
    with pytest.raises(ValueError, match="test box"):
        osm_overpass.markup_run(0, b"<" + b"a" * (cap + 1), "test box")


def test_a_streamed_answer_with_a_run_one_byte_over_the_cap_is_refused_while_staging(tmp_path, monkeypatch):
    monkeypatch.setattr(osm_overpass, "has_error_remark", _parse_must_not_run)
    cap = osm_overpass.MAX_MARKUP_RUN_BYTES
    with pytest.raises(ValueError, match="test box: an answer holds a run of more than 65536 bytes"):
        _staged(tmp_path, b"<osm><remark>" + b"x" * (cap + 1) + b"</remark></osm>")
    assert list(tmp_path.rglob("*.part")) == []


def test_a_million_attribute_element_is_refused_while_staging_before_any_parse(tmp_path, monkeypatch):
    monkeypatch.setattr(osm_overpass, "has_error_remark", _parse_must_not_run)
    attributes = " ".join(f'a{index}="1"' for index in range(1_000_000))
    with pytest.raises(ValueError, match="test box: an answer holds a run of more than 65536 bytes"):
        _staged(tmp_path, f'<osm><node id="1" {attributes}/></osm>'.encode())


def test_a_64_mib_remark_is_refused_while_staging(tmp_path, monkeypatch):
    monkeypatch.setattr(osm_overpass, "has_error_remark", _parse_must_not_run)
    body = b"<osm><remark>" + b"x" * (64 * 1024 * 1024) + b"</remark></osm>"
    with pytest.raises(ValueError, match="test box: an answer holds a run of more than 65536 bytes"):
        _staged(tmp_path, body)


def test_a_normal_answer_passes_the_run_check_and_is_staged_unchanged(tmp_path):
    answer = _osm(_node(1, 14.3, 50.2, "Kralupy") + _way_with_nodes(20))
    path = _staged(tmp_path, answer)
    assert path.read_bytes() == answer
    assert osm_overpass.has_error_remark(path, "test box") is False


def _element_with(count: int) -> bytes:
    attributes = " ".join(['id="1"'] + [f'a{index}="x"' for index in range(count - 1)])
    return _osm(f"<node {attributes}/>\n")


def test_an_element_at_the_attribute_cap_passes_and_one_more_is_refused_in_the_scan(tmp_path):
    cap = osm_overpass.MAX_ELEMENT_ATTRIBUTES
    source = tmp_path / "attrs.osm"
    source.write_bytes(_element_with(cap))
    assert osm_overpass.has_error_remark(source, "test box") is False
    source.write_bytes(_element_with(cap + 1))
    with pytest.raises(ValueError, match="test box: an element holds more than the cap of 100 attributes"):
        osm_overpass.has_error_remark(source, "test box")


@pytest.mark.parametrize(
    ("owner", "child", "limit", "what"),
    [
        ("node", '<tag k="k{i}" v="v"/>', osm_overpass.MAX_ELEMENT_TAGS, "tags"),
        ("way", '<nd ref="{i}"/>', osm_overpass.MAX_WAY_NODES, "node references"),
        (
            "relation",
            '<member type="way" ref="{i}" role="outer"/>',
            osm_overpass.MAX_RELATION_MEMBERS,
            "members",
        ),
    ],
)
def test_each_named_cap_passes_at_its_limit_and_is_refused_one_over(tmp_path, owner, child, limit, what):
    def element(count: int) -> bytes:
        body = "".join(child.format(i=index) for index in range(count))
        return _osm(f'<{owner} id="1">{body}</{owner}>\n')

    source = tmp_path / "cap.osm"
    source.write_bytes(element(limit))
    assert osm_overpass.has_error_remark(source, "test box") is False
    source.write_bytes(element(limit + 1))
    with pytest.raises(ValueError, match=f"test box: a {owner} holds more than the cap of {limit} {what}"):
        osm_overpass.has_error_remark(source, "test box")


def test_a_relation_at_the_member_limit_with_its_tags_passes_and_one_more_child_is_refused(tmp_path):
    members = "".join(
        f'<member type="way" ref="{index}" role="outer"/>'
        for index in range(osm_overpass.MAX_RELATION_MEMBERS)
    )
    tags = "".join(f'<tag k="k{index}" v="v"/>' for index in range(osm_overpass.MAX_ELEMENT_TAGS))
    source = tmp_path / "owner.osm"
    source.write_bytes(_osm(f'<relation id="1">{members}{tags}</relation>\n'))
    assert osm_overpass.has_error_remark(source, "test box") is False
    source.write_bytes(_osm(f'<relation id="1">{members}{tags}<x/></relation>\n'))
    with pytest.raises(ValueError, match="test box: a relation holds more than the cap of 33000 children"):
        osm_overpass.has_error_remark(source, "test box")


def _many_events(count: int) -> bytes:
    return _osm("".join(f'<node id="{index}"/>' for index in range(count)))


def test_a_scan_past_its_deadline_names_the_box_and_no_file(tmp_path):
    source = tmp_path / "late-answer.osm"
    source.write_bytes(_many_events(6000))
    expired = CancelToken(0.0, "test box")  # a deadline that has passed when the scan starts (T-163)
    with pytest.raises(ValueError, match="'test box' took longer than 0 s to read") as info:
        osm_overpass.has_error_remark(source, "test box", token=expired)
    assert "late-answer" not in str(info.value)


def test_a_merge_past_its_deadline_names_the_box_and_no_file(tmp_path):
    source = tmp_path / "late-answer.osm"
    source.write_bytes(_many_events(6000))
    expired = CancelToken(0.0, "test box")
    with pytest.raises(ValueError, match="'test box' took longer than 0 s to read") as info:
        osm_overpass.merge_answers([(source, "test box")], tmp_path / "merged.osm", token=expired)
    assert "late-answer" not in str(info.value)
    assert "merged" not in str(info.value)


def test_a_502_with_retry_after_five_seconds_sleeps_five(overpass, monkeypatch, tmp_path):
    base, script, sleeps = overpass
    calls = {"n": 0}

    def answer(data):
        calls["n"] += 1
        if calls["n"] == 1:
            return 502, b"bad gateway", {"Retry-After": "5"}
        return 200, _answer_for(data), {}

    script.answer = answer
    _fetch(monkeypatch, base, _inset_clip(_cell_box(*_kralupy_cell())), SourceKind.BUILDINGS, tmp_path)
    assert sleeps == [5.0]
    assert len(script.posts) == 2
