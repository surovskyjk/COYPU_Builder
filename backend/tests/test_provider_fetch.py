"""T-154 A: the shared HTTP layer (`io/providers/fetch.py`). Offline: fake responses, and one loopback server
that
records the request headers. Each acceptance test names the behaviour it proves."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from coypu_builder import __version__
from coypu_builder.io.providers import fetch


@dataclass
class FakeResponse:
    status_code: int
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""
    url: str = ""
    closed: bool = False

    def close(self) -> None:
        self.closed = True

    def iter_content(self, size: int):
        for start in range(0, len(self.body), size):
            yield self.body[start : start + size]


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
    consumed: list[int] = []

    class Streamed(FakeResponse):
        def iter_content(self, size: int):
            for index in range(10):
                consumed.append(index)
                yield b"x" * (1024 * 1024)

    with pytest.raises(fetch.HttpError, match="over 3145728 bytes"):
        fetch.read_capped(Streamed(200), 3 * 1024 * 1024, what="a feed")
    assert len(consumed) == 4  # three megabytes fit, the fourth chunk passes the cap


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
