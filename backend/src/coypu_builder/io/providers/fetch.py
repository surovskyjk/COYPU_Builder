"""The shared HTTP layer of the context providers (T-154 A, F49).

One place for what every provider does the same way: the User-Agent, the session, the https-only host check of
every URL and redirect hop, the redirects followed by hand, the retry with backoff, the status-driven backoff
of a WFS server (429 and 503), the byte cap of a streamed body and the per-fetch budget.

Each provider keeps its own allow-list, timeouts and retry policy, and passes them in, so a provider's
behaviour does not change when it moves onto this module. The module imports `requests` lazily, through
`io/gis/envelope.require`, like every other optional dependency.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any
from urllib.parse import urljoin, urlsplit

from coypu_builder import __version__
from coypu_builder.io.gis.envelope import require

TIMEOUT_S = (10.0, 60.0)  # connect, read
DEFAULT_CAP_BYTES = 64 * 1024 * 1024  # one response, counted while it streams
MAX_REDIRECTS = 5
REDIRECT_STATUSES = (301, 302, 303, 307, 308)
MAX_REQUESTS_PER_FETCH = 400  # every request of one fetch, retries included
MAX_FETCH_BYTES = 1024**3  # every response byte of one fetch
READ_CHUNK = 1 << 13  # small, so a compressed chunk inflates to a bounded size before the cap is checked
SERVER_BUSY_STATUSES = (429, 503)  # retried after the schedule of `SERVER_BUSY_DELAYS_S`
SERVER_BUSY_DELAYS_S = (10.0, 30.0, 60.0)  # a fourth refusal fails the fetch
RETRY_AFTER_MIN_S = 2.0  # a Retry-After replaces the scheduled delay only within [MIN, LIMIT) seconds
RETRY_AFTER_LIMIT_S = 120.0
READ_DEADLINE_S = 300.0  # the whole read of one response, on top of the per-read timeout


def user_agent(provider: str) -> str:
    """`COYPU-Builder/<version> (<provider> client)`: the application and the provider, as the ATOM, WMTS and
    Copernicus clients send it. It names no repository and no account, and a contact URL is the user's
    decision."""
    return f"COYPU-Builder/{__version__} ({provider} client)"


class HttpError(OSError):
    """A response or budget that the layer refuses. `status` is the HTTP status, None for a size or budget."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class RedirectLimitError(OSError):
    """More redirects than `MAX_REDIRECTS`."""


def new_session(agent: str, *, identity_encoding: bool = False):
    requests = require("requests")
    session = requests.Session()
    session.headers["User-Agent"] = agent
    if identity_encoding:
        session.headers["Accept-Encoding"] = "identity"  # the bytes must be the file's own
    return session


def check_url(
    url: str,
    *,
    schemes: Sequence[str],
    hosts: Sequence[str],
    what: str,
    host_reason: str,
    error: Callable[[str], Exception] = ValueError,
) -> str:
    """Only a URL with one of `schemes`, on one of `hosts` (the name itself or a subdomain), without userinfo.
    `cuzk.gov.cz.evil.com` and `cuzk.gov.cz@evil.com` fail. Raises `error` with the reason named."""

    def refuse(reason: str) -> Exception:
        return error(f"{what}: refused URL {url[:80]!r} ({reason})")

    if not url.isascii() or any(ch.isspace() or ch == "\\" for ch in url):
        raise refuse("unexpected characters")
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
    except ValueError as exc:
        raise refuse("unparsable") from exc
    if parts.scheme not in schemes:
        raise refuse(f"scheme must be {' or '.join(schemes)}")
    if "@" in parts.netloc or parts.username is not None or parts.password is not None:
        raise refuse("userinfo is not allowed")
    if not any(host == allowed or host.endswith("." + allowed) for allowed in hosts):
        raise refuse(host_reason)
    return url


def follow(
    session: Any,
    method: str,
    url: str,
    *,
    check: Callable[[str], str],
    headers: Mapping[str, str] | None = None,
    stream: bool = False,
    timeout: tuple[float, float] = TIMEOUT_S,
    before_each: Callable[[], None] | None = None,
):
    """One request with redirects followed by hand: every hop passes `check` and `before_each` before it is
    sent. Returns the final response, of any status (its `url` is the last hop). Transport errors are the
    session's own exceptions, for the caller to map."""
    current = url
    for _hop in range(MAX_REDIRECTS + 1):
        check(current)
        if before_each is not None:
            before_each()
        response = session.request(
            method, current, headers=headers, stream=stream, timeout=timeout, allow_redirects=False
        )
        location = response.headers.get("Location")
        if response.status_code in REDIRECT_STATUSES and location:
            response.close()
            current = urljoin(current, location)
            continue
        return response
    raise RedirectLimitError(f"{url}: more than {MAX_REDIRECTS} redirects")


def retry_call[T](
    call: Callable[[], T],
    what: str,
    *,
    delays: Sequence[float],
    retry: type[BaseException] | tuple[type[BaseException], ...],
    error: Callable[[str], Exception],
    sleep: Callable[[float], None],
) -> T:
    """`call`, retried on `retry` after each delay of `delays`: one attempt per delay plus the first. The
    last failure is raised as `error`, naming `what` and the attempt count."""
    attempts = len(delays) + 1
    last: BaseException | None = None
    for attempt in range(attempts):
        try:
            return call()
        except retry as exc:
            last = exc
            if attempt < len(delays):
                sleep(delays[attempt])
    raise error(f"{what}: giving up after {attempts} attempts ({last})")


def retry_after_s(response: Any) -> float | None:
    """The Retry-After of `response` in seconds when it is an ASCII decimal within [`RETRY_AFTER_MIN_S`,
    `RETRY_AFTER_LIMIT_S`), else None: any other value keeps the schedule. An HTTP date is not read."""
    value = response.headers.get("Retry-After")
    if value is None:
        return None
    text = value.strip()
    if not (text.isascii() and text.isdigit()):
        return None
    seconds = int(text)
    return float(seconds) if RETRY_AFTER_MIN_S <= seconds < RETRY_AFTER_LIMIT_S else None


def pause(seconds: float) -> None:
    time.sleep(seconds)


def busy_server_get(
    session: Any,
    url: str,
    *,
    check: Callable[[str], str],
    server: str,
    headers: Mapping[str, str] | None = None,
    before_each: Callable[[], None] | None = None,
    sleep: Callable[[float], None] | None = None,
    stream: bool = False,
):
    """A GET that waits out a server's 429 or 503: after each refusal it sleeps for the Retry-After of the
    response when that is within `RETRY_AFTER_MIN_S` and `RETRY_AFTER_LIMIT_S`, else for the next of
    `SERVER_BUSY_DELAYS_S`. The fourth refusal raises `HttpError` naming `server` and the status. Any other
    status is returned for the caller. With `stream`, the body is left unread for `read_capped`."""
    wait = pause if sleep is None else sleep
    attempts = len(SERVER_BUSY_DELAYS_S) + 1
    for attempt in range(attempts):
        response = follow(
            session, "GET", url, check=check, headers=headers, stream=stream, before_each=before_each
        )
        status = response.status_code
        if status not in SERVER_BUSY_STATUSES:
            return response
        response.close()
        if attempt == attempts - 1:
            raise HttpError(f"{server}: HTTP {status} after {attempts} attempts; the fetch failed", status)
        delay = retry_after_s(response)
        wait(SERVER_BUSY_DELAYS_S[attempt] if delay is None else delay)
    raise AssertionError("unreachable: the loop returns or raises")


def read_capped(response: Any, cap: int, *, what: str) -> bytes:
    """The body of a streamed response, read in chunks and refused as soon as it passes `cap` bytes or the
    whole read passes `READ_DEADLINE_S`."""
    body = bytearray()
    deadline = time.monotonic() + READ_DEADLINE_S
    for chunk in response.iter_content(READ_CHUNK):
        if len(body) + len(chunk) > cap:
            raise HttpError(f"{what}: the response is over {cap} bytes; refused")
        body += chunk
        if time.monotonic() > deadline:
            raise HttpError(f"{what}: the response took longer than {READ_DEADLINE_S:g} s to read; refused")
    return bytes(body)


class FetchBudget:
    """The requests and bytes one fetch may use. Exceeding either raises `HttpError`."""

    def __init__(self, max_requests: int = MAX_REQUESTS_PER_FETCH, max_bytes: int = MAX_FETCH_BYTES):
        self.max_requests = max_requests
        self.max_bytes = max_bytes
        self.requests = 0
        self.bytes = 0

    def count_request(self) -> None:
        if self.requests >= self.max_requests:
            raise HttpError(
                f"the fetch would send request {self.requests + 1}, more than the limit of "
                f"{self.max_requests} requests; fetch refused"
            )
        self.requests += 1

    def count_bytes(self, size: int) -> None:
        self.bytes += size
        if self.bytes > self.max_bytes:
            raise HttpError(f"the fetch has received {self.bytes} bytes, over the limit of {self.max_bytes}")
