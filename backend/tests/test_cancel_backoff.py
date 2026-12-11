"""The back-off waits of the providers are on the caller's token (T-163 contract 3, F86): a cancel ends a wait
that is in progress within one poll, instead of after the whole Retry-After or the whole back-off. Each module
family has a test: the shared fetch helpers, the ATOM feed, the WMTS tiles, the WFS pages and the Copernicus
range reads."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

import pytest

from coypu_document.cache import ProviderCache
from coypu_io_gis import cuzk_atom
from coypu_io_gis.imagery import cuzk_wmts
from coypu_io_gis.providers import copernicus, fetch, wfs
from coypu_kernel.cancel import Cancelled, CancelToken

# how long a cancelled wait may take to return, measured from the cancel (T-163, contract 3)
PROMPT_S = 0.1


@dataclass
class _Response:
    status_code: int
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""
    url: str = ""

    def close(self) -> None:
        pass


class _Session:
    """Answers every request with the same busy status, so the only way out is the back-off."""

    def __init__(self, response: _Response) -> None:
        self.response = response
        self.requests = 0

    def request(self, method, url, headers=None, stream=False, timeout=None, allow_redirects=True, **_form):
        self.requests += 1
        return _Response(self.response.status_code, dict(self.response.headers), url=url)


def _check(url: str) -> str:
    return fetch.check_url(
        url,
        schemes=("https",),
        hosts=("ags.cuzk.gov.cz",),
        what="test",
        host_reason="not a test host",
    )


def _run_and_cancel_after(call, token: CancelToken, after_s: float) -> tuple[BaseException | None, float]:
    """Runs `call` in a thread, cancels `token` after `after_s`, and gives the outcome and the time from the
    cancel to the return of `call`."""
    outcome: list[BaseException | None] = []
    finished: list[float] = []

    def target() -> None:
        try:
            call()
        except BaseException as exc:  # the outcome is the point of the test
            outcome.append(exc)
        else:
            outcome.append(None)
        finally:
            finished.append(time.monotonic())

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    time.sleep(after_s)
    cancelled_at = time.monotonic()
    token.cancel()
    thread.join(timeout=10.0)
    assert not thread.is_alive(), "the wait did not end after the cancel"
    return outcome[0], finished[0] - cancelled_at


def test_pause_on_a_token_returns_at_once_when_it_is_cancelled():
    token = CancelToken()
    error, elapsed = _run_and_cancel_after(lambda: fetch.pause(60.0, token), token, 0.1)
    assert isinstance(error, Cancelled)
    assert elapsed < PROMPT_S


def test_pause_without_a_token_waits_the_full_time():
    started = time.monotonic()
    fetch.pause(0.05)
    assert time.monotonic() - started >= 0.04


def test_retry_call_waits_on_its_token_between_attempts():
    token = CancelToken(label="the retry")

    def fail() -> None:
        raise OSError("the server dropped the connection")

    error, elapsed = _run_and_cancel_after(
        lambda: fetch.retry_call(
            fail, "the test", delays=(60.0,), retry=OSError, error=RuntimeError, token=token
        ),
        token,
        0.1,
    )
    assert isinstance(error, Cancelled)
    assert elapsed < PROMPT_S


def test_a_busy_retry_after_wait_ends_within_a_poll_of_a_cancel():
    session = _Session(_Response(503, {"Retry-After": "60"}))
    token = CancelToken(label="the test server")
    error, elapsed = _run_and_cancel_after(
        lambda: fetch.busy_server_get(
            session, "https://ags.cuzk.gov.cz/x", check=_check, server="s", token=token
        ),
        token,
        0.1,
    )
    assert isinstance(error, Cancelled)
    assert elapsed < PROMPT_S
    assert session.requests == 1  # the cancelled wait did not start another attempt


def test_a_token_already_cancelled_stops_busy_server_get_before_the_first_request():
    session = _Session(_Response(200))
    token = CancelToken()
    token.cancel()
    with pytest.raises(Cancelled):
        fetch.busy_server_get(session, "https://ags.cuzk.gov.cz/x", check=_check, server="s", token=token)
    assert session.requests == 0


def test_a_wfs_page_backoff_ends_within_a_poll_of_a_cancel(tmp_path):
    # the family of the buildings, zabaged and Overpass providers: their pages wait through `busy_server_get`
    session = _Session(_Response(503, {"Retry-After": "60"}))
    token = CancelToken(label="the wfs page")
    cache = ProviderCache(tmp_path)
    budget = fetch.FetchBudget(max_requests=100, max_bytes=10**9)
    error, elapsed = _run_and_cancel_after(
        lambda: wfs.fetch_page(
            session,
            cache,
            "test-provider",
            "https://ags.cuzk.gov.cz/x",
            check=_check,
            budget=budget,
            server="s",
            token=token,
        ),
        token,
        0.1,
    )
    assert isinstance(error, Cancelled)
    assert elapsed < PROMPT_S


def test_an_atom_retry_wait_ends_within_a_poll_of_a_cancel(monkeypatch):
    monkeypatch.setattr(cuzk_atom, "_BACKOFF_BASE_S", 60.0)  # the first wait would be a minute
    token = CancelToken(label="the ATOM feed")

    def fail() -> None:
        raise cuzk_atom._Retryable("HTTP 503")

    error, elapsed = _run_and_cancel_after(lambda: cuzk_atom._retrying(fail, "the feed", token), token, 0.1)
    assert isinstance(error, Cancelled)
    assert elapsed < PROMPT_S


def test_a_wmts_tile_retry_wait_ends_within_a_poll_of_a_cancel(monkeypatch):
    monkeypatch.setattr(cuzk_wmts, "_BACKOFF_BASE_S", 60.0)
    token = CancelToken(label="the orthophoto")
    client = cuzk_wmts._Client(token)

    def transient(*_args, **_kwargs):
        raise cuzk_wmts._Transient("cannot connect")

    monkeypatch.setattr(client, "_once", transient)
    try:
        error, elapsed = _run_and_cancel_after(
            lambda: client._retrying(
                "https://ags.cuzk.gov.cz/x",
                breaker=cuzk_wmts._Breaker(),
                limit=1024,
                headers=None,
                probe=False,
                deadline=None,
            ),
            token,
            0.1,
        )
    finally:
        client.close()
    assert isinstance(error, Cancelled)
    assert elapsed < PROMPT_S


def test_a_copernicus_retry_wait_ends_within_a_poll_of_a_cancel(monkeypatch):
    token = CancelToken(label="the copernicus read")
    client = copernicus._Http(token)

    def refuse(url, start, end):
        raise copernicus._Transient("the server dropped the connection")

    monkeypatch.setattr(client, "_get_range", refuse)
    error, elapsed = _run_and_cancel_after(
        lambda: client.get_range("https://example.invalid/tile.tif", 0, 9),
        token,
        0.1,
    )
    # the first back-off is `_BACKOFF_BASE_S` (one second): a cancel at 0.1 s must not wait it out
    assert isinstance(error, Cancelled)
    assert elapsed < PROMPT_S


def test_the_copernicus_client_checks_its_token_before_each_attempt(monkeypatch):
    token = CancelToken()
    token.cancel()
    client = copernicus._Http(token)
    attempts: list[int] = []

    def count(url, start, end):
        attempts.append(1)
        return b"", 0

    monkeypatch.setattr(client, "_get_range", count)
    with pytest.raises(Cancelled):
        client.get_range("https://example.invalid/tile.tif", 0, 9)
    assert attempts == []
