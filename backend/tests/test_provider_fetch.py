"""T-154 A: the shared HTTP layer (`coypu_io_gis/providers/fetch.py`). Offline: fake responses, and one
loopback server
that
records the request headers. Each acceptance test names the behaviour it proves."""

from __future__ import annotations

import gzip
import random
import subprocess
import sys
import threading
import time
import tracemalloc
import zlib
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from coypu_io_gis.providers import fetch
from coypu_kernel import __version__


class FakeRaw:
    """A urllib3-like raw body: `read1` hands out at most `amt` bytes of `data` per call and b"" at the end,
    and `reads` records the size of every call."""

    def __init__(self, data: bytes = b"", *, total: int = 0, reads: list[int] | None = None):
        self.data = data or b"x" * total
        self.pos = 0
        self.reads: list[int] = [] if reads is None else reads

    def read1(self, amt: int | None = None, decode_content: bool | None = None) -> bytes:
        piece = self.data[self.pos : self.pos + (amt or len(self.data))]
        self.pos += len(piece)
        self.reads.append(len(piece))
        return piece


@dataclass
class FakeResponse:
    status_code: int
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""
    url: str = ""
    closed: bool = False
    raw: FakeRaw = field(init=False)

    def __post_init__(self) -> None:
        self.raw = FakeRaw(self.body)

    def iter_content(self, chunk_size: int):
        """As requests does: each piece waits until it holds `chunk_size` bytes or the body has ended, so a
        trickling body is not handed out one byte at a time."""
        while True:
            piece = bytearray()
            while len(piece) < chunk_size:
                part = self.raw.read1(chunk_size - len(piece), decode_content=True)
                if not part:
                    break
                piece += part
            if not piece:
                return
            yield bytes(piece)

    def close(self) -> None:
        self.closed = True


class FakeSession:
    """Answers each request from a script, and records the URLs and the time of each request."""

    def __init__(self, script):
        self.script = list(script)
        self.urls: list[str] = []

    def request(self, method, url, headers=None, stream=False, timeout=None, allow_redirects=True):
        self.urls.append(url)
        response = self.script.pop(0)
        response.url = url
        return response


ALLOW = dict(schemes=("https",), hosts=("ags.cuzk.gov.cz",), what="test", host_reason="not a test host")


def _check(url: str) -> str:
    return fetch.check_url(url, **ALLOW)


# --- the User-Agent and the session ----------------------------------------------------------------------


@pytest.mark.parametrize("provider", ["CUZK ATOM", "Copernicus DEM", "CUZK ZABAGED"])
def test_the_user_agent_names_the_version_and_the_provider_and_nothing_else(provider):
    agent = fetch.user_agent(provider)
    assert agent == f"COYPU-Builder/{__version__} ({provider} client)"
    assert "/" not in agent.split(__version__, 1)[1]
    assert "@" not in agent
    assert "github" not in agent.lower()


class _Echo(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:
        self.server.agents.append(self.headers.get("User-Agent"))
        body = b"ok"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def test_the_user_agent_is_sent_on_the_wire(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Echo)
    server.agents = []
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    try:
        session = fetch.new_session(fetch.user_agent("CUZK ATOM"))
        url = f"http://127.0.0.1:{server.server_address[1]}/x"
        response = fetch.follow(session, "GET", url, check=lambda u: u)
        assert response.status_code == 200
        response.close()
        session.close()
    finally:
        server.shutdown()
        server.server_close()
    assert server.agents == [fetch.user_agent("CUZK ATOM")]


# --- the host check -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://ags.cuzk.gov.cz/arcgis/services/x",
        "https://services.ags.cuzk.gov.cz/x",
    ],
)
def test_allowed_hosts_and_subdomains_pass(url):
    assert _check(url) == url


@pytest.mark.parametrize(
    ("url", "reason"),
    [
        ("http://ags.cuzk.gov.cz/x", "scheme must be https"),
        ("https://ags.cuzk.gov.cz.evil.com/x", "not a test host"),
        ("https://evil.example/ags.cuzk.gov.cz", "not a test host"),
        ("https://ags.cuzk.gov.cz@evil.example/x", "userinfo"),
        ("https://ags.cuzk.gov.cz/x y", "unexpected characters"),
    ],
)
def test_other_urls_are_refused_before_any_request(url, reason):
    with pytest.raises(ValueError, match=reason):
        _check(url)


# --- redirects ----------------------------------------------------------------------------------------


def test_a_redirect_inside_the_allow_list_is_followed_and_one_outside_is_refused():
    session = FakeSession(
        [
            FakeResponse(302, {"Location": "https://ags.cuzk.gov.cz/next"}),
            FakeResponse(200, body=b"done"),
        ]
    )
    response = fetch.follow(session, "GET", "https://ags.cuzk.gov.cz/start", check=_check)
    assert response.status_code == 200 and session.urls[-1] == "https://ags.cuzk.gov.cz/next"

    session = FakeSession([FakeResponse(302, {"Location": "https://evil.example/x"})])
    with pytest.raises(ValueError, match="not a test host"):
        fetch.follow(session, "GET", "https://ags.cuzk.gov.cz/start", check=_check)
    assert session.urls == ["https://ags.cuzk.gov.cz/start"]


def test_redirects_stop_at_the_limit():
    loop = [FakeResponse(302, {"Location": "https://ags.cuzk.gov.cz/loop"}) for _ in range(10)]
    with pytest.raises(fetch.RedirectLimitError, match="more than 5 redirects"):
        fetch.follow(FakeSession(loop), "GET", "https://ags.cuzk.gov.cz/loop", check=_check)


# --- the retries of a busy server (429 and 503) --------------------------------------------------------


def test_a_429_is_retried_on_the_schedule_and_the_fourth_refusal_names_the_server_and_status():
    sleeps: list[float] = []
    session = FakeSession([FakeResponse(429) for _ in range(4)])
    with pytest.raises(fetch.HttpError, match="ČÚZK ZABAGED WFS: HTTP 429 after 4 attempts") as info:
        fetch.busy_server_get(
            session, "https://ags.cuzk.gov.cz/x", check=_check, server="ČÚZK ZABAGED WFS", sleep=sleeps.append
        )
    assert info.value.status == 429
    assert sleeps == [10.0, 30.0, 60.0]
    assert len(session.urls) == 4


def test_a_busy_server_that_recovers_returns_the_good_response():
    sleeps: list[float] = []
    session = FakeSession([FakeResponse(503), FakeResponse(200, body=b"{}")])
    response = fetch.busy_server_get(
        session, "https://ags.cuzk.gov.cz/x", check=_check, server="s", sleep=sleeps.append
    )
    assert response.status_code == 200
    assert sleeps == [10.0]


def test_a_retry_after_below_120_seconds_replaces_the_scheduled_delay():
    sleeps: list[float] = []
    session = FakeSession([FakeResponse(429, {"Retry-After": "5"}), FakeResponse(200)])
    fetch.busy_server_get(session, "https://ags.cuzk.gov.cz/x", check=_check, server="s", sleep=sleeps.append)
    assert sleeps == [5.0]

    sleeps.clear()
    session = FakeSession([FakeResponse(429, {"Retry-After": "300"}), FakeResponse(200)])
    fetch.busy_server_get(session, "https://ags.cuzk.gov.cz/x", check=_check, server="s", sleep=sleeps.append)
    assert sleeps == [10.0]


def test_other_statuses_are_returned_for_the_caller_to_judge():
    session = FakeSession([FakeResponse(404)])
    response = fetch.busy_server_get(session, "https://ags.cuzk.gov.cz/x", check=_check, server="s")
    assert response.status_code == 404


def test_the_retry_helper_retries_on_its_delays_and_names_the_attempts():
    calls: list[int] = []

    def flaky():
        calls.append(1)
        raise ConnectionError("down")

    sleeps: list[float] = []
    with pytest.raises(OSError, match="giving up after 3 attempts"):
        fetch.retry_call(
            flaky,
            "the feed",
            delays=(1.0, 2.0),
            retry=ConnectionError,
            error=OSError,
            sleep=sleeps.append,
        )
    assert len(calls) == 3 and sleeps == [1.0, 2.0]


# --- the byte cap -------------------------------------------------------------------------------------


def test_the_byte_cap_stops_a_stream_while_it_is_read():
    reads: list[int] = []
    response = FakeResponse(200)
    response.raw = FakeRaw(total=10 * 1024 * 1024, reads=reads)
    with pytest.raises(fetch.HttpError, match="over 3145728 bytes"):
        fetch.read_capped(response, 3 * 1024 * 1024, what="a feed")
    # three megabytes fit in reads of one chunk each; the read that passes the cap is the last one
    assert sum(reads) == 3 * 1024 * 1024 + fetch.READ_CHUNK


def test_a_body_within_the_cap_is_returned_whole():
    assert fetch.read_capped(FakeResponse(200, body=b"abc" * 1000), 4000, what="x") == b"abc" * 1000


# --- the per-fetch budget -----------------------------------------------------------------------------


def test_the_fetch_budget_refuses_the_request_past_its_limit_and_the_bytes_past_its_limit():
    budget = fetch.FetchBudget(max_requests=2, max_bytes=10)
    budget.count_request()
    budget.count_request()
    with pytest.raises(fetch.HttpError, match="more than the limit of 2 requests"):
        budget.count_request()
    with pytest.raises(fetch.HttpError, match="over the limit of 10"):
        budget.count_bytes(11)


def test_the_fetch_limits_are_the_contract_values():
    assert fetch.MAX_REQUESTS_PER_FETCH == 400
    assert fetch.MAX_FETCH_BYTES == 1024**3
    assert fetch.TIMEOUT_S == (10.0, 60.0)
    assert fetch.DEFAULT_CAP_BYTES == 64 * 1024 * 1024
    assert fetch.READ_DEADLINE_S == 300.0


# --- what reaches the session --------------------------------------------------------------------------


class RecordingSession(FakeSession):
    """A FakeSession that also records the keyword arguments of each request."""

    def __init__(self, script):
        super().__init__(script)
        self.kwargs: list[dict] = []

    def request(self, method, url, headers=None, stream=False, timeout=None, allow_redirects=True):
        self.kwargs.append({"stream": stream, "timeout": timeout, "allow_redirects": allow_redirects})
        return super().request(method, url, headers=headers, stream=stream, timeout=timeout)


def test_the_timeout_and_the_no_redirect_flag_reach_every_session_request():
    session = RecordingSession([FakeResponse(200, body=b"ok")])
    fetch.follow(session, "GET", "https://ags.cuzk.gov.cz/start", check=_check)
    assert session.kwargs == [{"stream": False, "timeout": fetch.TIMEOUT_S, "allow_redirects": False}]


def test_busy_server_get_passes_stream_to_the_session():
    session = RecordingSession([FakeResponse(200)])
    fetch.busy_server_get(session, "https://ags.cuzk.gov.cz/x", check=_check, server="s", stream=True)
    assert session.kwargs == [{"stream": True, "timeout": fetch.TIMEOUT_S, "allow_redirects": False}]


class _Redirector(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:
        self.server.paths.append(self.path)
        if self.path == "/start":
            self.send_response(302)
            self.send_header("Location", "/evil")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")


def test_a_real_session_does_not_follow_a_redirect_past_the_check():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Redirector)
    server.paths = []
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def check(url: str) -> str:
        if url.endswith("/evil"):
            raise ValueError("refused by the check")
        return url

    session = fetch.new_session(fetch.user_agent("CUZK ATOM"))
    try:
        with pytest.raises(ValueError, match="refused by the check"):
            fetch.follow(session, "GET", base + "/start", check=check)
    finally:
        session.close()
        server.shutdown()
        server.server_close()
    assert server.paths == ["/start"]


# --- Retry-After: an ASCII decimal within [2, 120) seconds ---------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("120", None),  # the limit itself keeps the schedule
        ("119", 119.0),
        ("2", 2.0),  # the lower bound is inside the window
        ("1", None),
        ("0", None),
        ("٣", None),  # a non-ASCII digit is not read
        ("+5", None),
        ("5.5", None),
        ("", None),
        (" 7 ", 7.0),
    ],
)
def test_retry_after_is_read_only_as_an_ascii_decimal_within_two_to_120_seconds(value, expected):
    assert fetch.retry_after_s(FakeResponse(429, {"Retry-After": value})) == expected


def test_a_retry_after_of_exactly_120_seconds_keeps_the_schedule():
    sleeps: list[float] = []
    session = FakeSession([FakeResponse(429, {"Retry-After": "120"}), FakeResponse(200)])
    fetch.busy_server_get(session, "https://ags.cuzk.gov.cz/x", check=_check, server="s", sleep=sleeps.append)
    assert sleeps == [10.0]


# --- the total deadline of one response read -----------------------------------------------------------


def test_a_response_read_past_the_total_deadline_is_refused(monkeypatch):
    monkeypatch.setattr(fetch, "READ_DEADLINE_S", -1.0)  # every read is past it after its first chunk
    with pytest.raises(fetch.HttpError, match="took longer than -1 s to read; refused"):
        fetch.read_capped(FakeResponse(200, body=b"abc" * 100), 10**6, what="x")


# A chunked loopback server that runs in its own process and sends one byte every 0.1 s. It is only ever
# bound to 127.0.0.1, on a port the OS picks, and it is killed in `finally`. On this Windows loopback a
# Content-Length body is held by the stack until the sender returns (reproduced with a raw socket server, so
# it is not `http.server`), so the Content-Length case is tested with a raw body that waits 0.1 s per byte.
_TRICKLE_SERVER = """
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Transfer-Encoding", "chunked")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            for _ in range(200):
                self.wfile.write(b"1\\r\\nx\\r\\n")
                self.wfile.flush()
                time.sleep(0.1)
        except OSError:
            pass


server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
server.daemon_threads = True
print(server.server_address[1], flush=True)
server.serve_forever()
"""


@contextmanager
def _trickling_server():
    child = subprocess.Popen([sys.executable, "-c", _TRICKLE_SERVER], stdout=subprocess.PIPE, text=True)
    try:
        port = int(child.stdout.readline())  # the server prints its port once it is listening
        yield f"http://127.0.0.1:{port}/"
    finally:
        child.kill()
        child.wait()
        child.stdout.close()


def test_a_chunked_body_that_trickles_in_is_refused_by_the_deadline_within_two_seconds(monkeypatch):
    monkeypatch.setattr(fetch, "READ_DEADLINE_S", 1.0)
    session = fetch.new_session(fetch.user_agent("test"))
    try:
        with _trickling_server() as url:
            response = session.get(url, stream=True, timeout=fetch.TIMEOUT_S)
            try:
                started = time.monotonic()
                with pytest.raises(fetch.HttpError, match="took longer than 1 s to read; refused"):
                    fetch.read_capped(response, fetch.DEFAULT_CAP_BYTES, what="trickle")
                assert time.monotonic() - started < 2.0
            finally:
                response.close()
    finally:
        session.close()


class Trickle(FakeRaw):
    """A body that sends one byte every 0.1 s, as a server that trickles would."""

    def read1(self, amt: int | None = None, decode_content: bool | None = None) -> bytes:
        time.sleep(0.1)
        return super().read1(1, decode_content)


def test_a_content_length_body_that_trickles_in_is_refused_by_the_deadline_within_two_seconds(monkeypatch):
    monkeypatch.setattr(fetch, "READ_DEADLINE_S", 1.0)
    response = FakeResponse(200)
    response.raw = Trickle(
        total=200
    )  # shorter than READ_CHUNK: a blocking iter_content would hold it for 20 s
    started = time.monotonic()
    with pytest.raises(fetch.HttpError, match="took longer than 1 s to read; refused"):
        fetch.read_capped(response, fetch.DEFAULT_CAP_BYTES, what="trickle")
    assert time.monotonic() - started < 2.0


def test_a_retry_after_longer_than_three_characters_is_none_without_being_parsed():
    assert fetch.retry_after_s(FakeResponse(429, {"Retry-After": "0060"})) is None  # 60 if it were parsed
    assert fetch.retry_after_s(FakeResponse(429, {"Retry-After": "9" * 4301})) is None  # int() refuses it


# --- compressed bodies: inflated by `iter_capped`, the deadline checked after every raw read ----------------


def _payload() -> bytes:
    return random.Random(7).randbytes(4000)  # hard to compress, so the compressed stream is long


def test_a_gzip_body_that_trickles_in_is_refused_by_the_deadline_within_two_seconds(monkeypatch):
    monkeypatch.setattr(fetch, "READ_DEADLINE_S", 1.0)
    response = FakeResponse(200, headers={"Content-Encoding": "gzip"})
    response.raw = Trickle(gzip.compress(_payload(), mtime=0))  # about 4 kB at 0.1 s a byte: far past 1 s
    started = time.monotonic()
    with pytest.raises(fetch.HttpError, match="took longer than 1 s to read; refused"):
        fetch.read_capped(response, fetch.DEFAULT_CAP_BYTES, what="trickle")
    assert time.monotonic() - started < 2.0


def test_a_gzip_bomb_is_refused_at_the_cap_and_never_held_whole(monkeypatch):
    bomb = gzip.compress(bytes(100 * 1024 * 1024), mtime=0)  # 100 MiB of zeros, built before measuring
    response = FakeResponse(200, headers={"Content-Encoding": "gzip"})
    response.raw = FakeRaw(bomb)
    tracemalloc.start()
    try:
        with pytest.raises(fetch.HttpError, match="over 67108864 bytes"):
            fetch.read_capped(response, fetch.DEFAULT_CAP_BYTES, what="bomb")
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 128 * 1024 * 1024  # the cap is 64 MiB; the whole 100 MiB is never allocated


def test_an_unknown_content_encoding_is_refused_by_name():
    response = FakeResponse(200, headers={"Content-Encoding": "br"}, body=b"x")
    with pytest.raises(fetch.HttpError, match="Content-Encoding 'br' is not read; refused"):
        fetch.read_capped(response, 100, what="x")


def test_a_gzip_header_on_a_body_that_is_not_gzip_is_refused():
    response = FakeResponse(200, headers={"Content-Encoding": "gzip"}, body=b"plain text, not gzip")
    with pytest.raises(fetch.HttpError, match="is not valid gzip; refused"):
        fetch.read_capped(response, 1000, what="x")


def test_a_gzip_stream_cut_short_is_refused():
    whole = gzip.compress(_payload(), mtime=0)
    response = FakeResponse(200, headers={"Content-Encoding": "gzip"}, body=whole[:-20])
    with pytest.raises(fetch.HttpError, match="ends before its end; refused"):
        fetch.read_capped(response, 10**6, what="x")


def test_bytes_after_the_end_of_a_gzip_stream_are_refused():
    response = FakeResponse(
        200, headers={"Content-Encoding": "gzip"}, body=gzip.compress(b"a", mtime=0) + b"junk"
    )
    with pytest.raises(fetch.HttpError, match="data follows the end of the gzip stream; refused"):
        fetch.read_capped(response, 1000, what="x")


@pytest.mark.parametrize(
    ("coding", "pack"),
    [
        ("gzip", lambda data: gzip.compress(data, mtime=0)),
        ("x-gzip", lambda data: gzip.compress(data, mtime=0)),
        ("deflate", zlib.compress),
    ],
)
def test_a_compressed_page_reads_back_unchanged(coding, pack):
    payload = _payload()
    response = FakeResponse(200, headers={"Content-Encoding": coding}, body=pack(payload))
    assert fetch.read_capped(response, 10**6, what="x") == payload


@pytest.mark.parametrize("coding", ["", "identity"])
def test_an_identity_page_reads_back_unchanged(coding):
    payload = _payload()
    response = FakeResponse(200, headers={"Content-Encoding": coding}, body=payload)
    assert fetch.read_capped(response, 10**6, what="x") == payload


def test_the_cap_of_a_compressed_body_counts_the_decoded_bytes():
    data = bytes(5000)  # compresses to a few dozen bytes, so only the decoded size can exceed the cap
    response = FakeResponse(200, headers={"Content-Encoding": "gzip"}, body=gzip.compress(data, mtime=0))
    assert fetch.read_capped(response, 5000, what="x") == data
    response = FakeResponse(200, headers={"Content-Encoding": "gzip"}, body=gzip.compress(data, mtime=0))
    with pytest.raises(fetch.HttpError, match="over 4999 bytes"):
        fetch.read_capped(response, 4999, what="x")


def test_a_session_asks_for_gzip_or_deflate_and_an_identity_session_asks_for_identity():
    session = fetch.new_session(fetch.user_agent("test"))
    identity = fetch.new_session(fetch.user_agent("test"), identity_encoding=True)
    try:
        assert session.headers["Accept-Encoding"] == "gzip, deflate"
        assert identity.headers["Accept-Encoding"] == "identity"
    finally:
        session.close()
        identity.close()


class _GzipPage(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:
        self.server.accept_encodings.append(self.headers.get("Accept-Encoding"))
        body = gzip.compress(self.server.payload, mtime=0)
        self.send_response(200)
        self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def test_a_real_session_asks_for_gzip_and_reads_a_gzip_page_back():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _GzipPage)
    server.accept_encodings = []
    server.payload = _payload()
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    session = fetch.new_session(fetch.user_agent("test"))
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/page"
        response = session.get(url, stream=True, timeout=fetch.TIMEOUT_S)
        try:
            body = fetch.read_capped(response, fetch.DEFAULT_CAP_BYTES, what="page")
        finally:
            response.close()
    finally:
        session.close()
        server.shutdown()
        server.server_close()
    assert server.accept_encodings == ["gzip, deflate"]
    assert body == server.payload
