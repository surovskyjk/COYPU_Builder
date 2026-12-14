"""The shared HTTP layer of the context providers (T-154 A, F49).

One place for what every provider does the same way: the User-Agent, the session, the https-only host check
of every URL and redirect hop, the redirects followed by hand, the retry with backoff, the status-driven
backoff of a WFS server (429 and 503), the byte cap of a streamed body and the per-fetch budget.

Each provider keeps its own allow-list, timeouts and retry policy, and passes them in, so a provider's
behaviour does not change when it moves onto this module. The module imports `requests` lazily, through
`io/gis/envelope.require`, like every other optional dependency.
"""

from __future__ import annotations

import logging
import re
import time
import zlib
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any
from urllib.parse import urljoin, urlsplit

from coypu_io_gis.envelope import require
from coypu_kernel import __version__
from coypu_kernel.cancel import CancelToken

TIMEOUT_S = (10.0, 60.0)  # connect, read
DEFAULT_CAP_BYTES = 64 * 1024 * 1024  # one response, counted while it streams
MAX_REDIRECTS = 5
REDIRECT_STATUSES = (301, 302, 303, 307, 308)
MAX_REQUESTS_PER_FETCH = 400  # every request of one fetch, retries included
MAX_FETCH_BYTES = 1024**3  # every response byte of one fetch
READ_CHUNK = 1 << 13  # the size of one raw read in `iter_capped`: small, so the deadline is checked often
ACCEPT_ENCODING = "gzip, deflate"  # what every session asks for; the bodies are decoded by `iter_capped`
DECODED_CODINGS = ("gzip", "x-gzip", "deflate")  # the codings `iter_capped` inflates; any other is refused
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
    """A response or budget that the layer refuses. `status` is the HTTP status, None for a size or budget.
    `key` and `message_args` are the message's stable key and raw values when the sentence is keyed."""

    def __init__(
        self,
        message: str,
        status: int | None = None,
        *,
        key: str = "",
        message_args: Mapping[str, str | int | float] | None = None,
    ):
        super().__init__(message)
        self.status = status
        self.key = key
        self.message_args = dict(message_args or {})


class RedirectLimitError(OSError):
    """More redirects than `MAX_REDIRECTS`."""


class ServiceUnreachable(OSError):
    """The service could not be reached: a connection error, a DNS failure, a timeout or HTTP 5xx, after its
    retries. Only this failure lets a non-snapshot provider fall back to its cache on an open (F58); a 4xx is
    the service's answer and is never one."""


class CacheMiss(ValueError):
    """A provider's cache does not hold what the import recorded: the open that fell back to the cache cannot
    read the source. The message names the first missing sheet or tile by its id, never a path or a URL."""


def new_session(agent: str, *, identity_encoding: bool = False):
    requests = require("requests")
    install_url_filter()
    session = requests.Session()
    session.headers["User-Agent"] = agent
    session.headers["Accept-Encoding"] = "identity" if identity_encoding else ACCEPT_ENCODING
    return session


def url_text(url: str) -> str:
    """A URL as a message shows it: its first 80 characters. Every message of this module that names a URL
    goes through `url_text` or through the `shown` a caller passes, so a provider whose URL carries a
    secret (the Overpass key) can show its scheme and host only.
    """
    return repr(url[:80])


def check_url(
    url: str,
    *,
    schemes: Sequence[str],
    hosts: Sequence[str],
    what: str,
    host_reason: str,
    error: Callable[[str], Exception] = ValueError,
    shown: Callable[[str], str] = url_text,
) -> str:
    """Only a URL with one of `schemes`, on one of `hosts` (the name itself or a subdomain), without userinfo.
    `cuzk.gov.cz.evil.com` and `cuzk.gov.cz@evil.com` fail. Raises `error` with the reason named."""

    def refuse(reason: str) -> Exception:
        return error(f"{what}: refused URL {shown(url)} ({reason})")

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
    data: Mapping[str, str] | None = None,
    shown: Callable[[str], str] = url_text,
):
    """One request with redirects followed by hand: every hop passes `check` and `before_each` before it is
    sent, and each hop resends the same method and form `data` (the Overpass query is a POST). Returns the
    final response, of any status (its `url` is the last hop). Transport errors are the session's own
    exceptions, for the caller to map."""
    current = url
    form = {} if data is None else {"data": data}
    for _hop in range(MAX_REDIRECTS + 1):
        check(current)
        if before_each is not None:
            before_each()
        response = session.request(
            method, current, headers=headers, stream=stream, timeout=timeout, allow_redirects=False, **form
        )
        location = response.headers.get("Location")
        if response.status_code in REDIRECT_STATUSES and location:
            response.close()
            current = urljoin(current, location)
            continue
        return response
    raise RedirectLimitError(f"{shown(url)}: more than {MAX_REDIRECTS} redirects")


def retry_call[T](
    call: Callable[[], T],
    what: str,
    *,
    delays: Sequence[float],
    retry: type[BaseException] | tuple[type[BaseException], ...],
    error: Callable[[str], Exception],
    sleep: Callable[[float], None] | None = None,
    token: CancelToken | None = None,
) -> T:
    """`call`, retried on `retry` after each delay of `delays`: one attempt per delay plus the first. The last
    failure is raised as `error`, naming `what` and the attempt count. Each delay is a wait on `token` (T-163,
    F86), so a cancel ends it at once; `sleep`, when given, replaces the wait and is for tests."""
    token = fetch_token(token)
    wait: Callable[[float], None] = partial(pause, token=token) if sleep is None else sleep
    attempts = len(delays) + 1
    last: BaseException | None = None
    for attempt in range(attempts):
        if token is not None:
            token.check()
        try:
            return call()
        except retry as exc:
            last = exc
            if attempt < len(delays):
                wait(delays[attempt])
    raise error(f"{what}: giving up after {attempts} attempts ({last})")


def retry_after_s(response: Any) -> float | None:
    """The Retry-After of `response` in seconds when it is an ASCII decimal within [`RETRY_AFTER_MIN_S`,
    `RETRY_AFTER_LIMIT_S`), else None: any other value keeps the schedule. An HTTP date is not read."""
    value = response.headers.get("Retry-After")
    if value is None:
        return None
    text = value.strip()
    if len(text) > 3 or not (text.isascii() and text.isdigit()):
        return None
    seconds = int(text)
    return float(seconds) if RETRY_AFTER_MIN_S <= seconds < RETRY_AFTER_LIMIT_S else None


def fetch_token(token: CancelToken | None = None) -> CancelToken:
    """The token a fetch waits on and checks: the caller's, else the token of the job it runs under (T-163
    Part B), else one that is never cancelled, as before."""
    if token is not None:
        return token
    from coypu_io_gis.jobs import current_token  # deferred: the job module loads numpy (ADR 0012)

    job = current_token()
    return CancelToken() if job is None else job


def pause(seconds: float, token: CancelToken | None = None) -> None:
    """Waits `seconds` on `token` (T-163, F86). A cancel, or the token's deadline, ends the wait at once and
    raises. With no token it waits on the job's token (`fetch_token`); outside a job it cannot be
    cancelled."""
    waiter = fetch_token(token)
    if waiter.wait(seconds):
        waiter.check()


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
    method: str = "GET",
    data: Mapping[str, str] | None = None,
    shown: Callable[[str], str] = url_text,
    busy: Sequence[int] = SERVER_BUSY_STATUSES,
    token: CancelToken | None = None,
):
    """A GET (or, with `method` and `data`, a form POST) that waits out a server's busy statuses, `busy` (the
    shared 429 and 503 by default): after each refusal it waits for the Retry-After of the response when
    that is within `RETRY_AFTER_MIN_S` and `RETRY_AFTER_LIMIT_S`, else for the next of
    `SERVER_BUSY_DELAYS_S`. The wait is on `token` (T-163, F86): a cancel ends it within the token's poll, and
    the token is checked before each attempt. `sleep`, when given, replaces the wait and is for tests.
    Every attempt is a request of `before_each` and a hop checked by `check`.
    The fourth refusal raises `HttpError` naming `server` and the status. Any other status is returned
    for the caller. With `stream`, the body is left unread for `read_capped`.
    """
    token = fetch_token(token)
    if sleep is None:
        wait: Callable[[float], None] = partial(pause, token=token)
    else:
        wait = sleep
    attempts = len(SERVER_BUSY_DELAYS_S) + 1
    for attempt in range(attempts):
        if token is not None:
            token.check()
        response = follow(
            session,
            method,
            url,
            check=check,
            headers=headers,
            stream=stream,
            before_each=before_each,
            data=data,
            shown=shown,
        )
        status = response.status_code
        if status not in busy:
            return response
        response.close()
        if attempt == attempts - 1:
            raise HttpError(f"{server}: HTTP {status} after {attempts} attempts; the fetch failed", status)
        delay = retry_after_s(response)
        wait(SERVER_BUSY_DELAYS_S[attempt] if delay is None else delay)
    raise AssertionError("unreachable: the loop returns or raises")


class BodyTooLong(HttpError):
    """A body over its byte cap: refused as a size, so a GML answer is halved as a 413 is (wfs.leaves)."""


def iter_capped(response: Any, cap: int, *, what: str, too_long: str | None = None) -> Iterator[bytes]:
    """The decoded body of a streamed response, in pieces. The raw bytes are read in short reads of
    `READ_CHUNK` with `decode_content` off. A gzip, x-gzip or deflate body is inflated here: `zlib` detects
    which from the header (`wbits` 47), and each inflate step yields no more than the bytes left under `cap`,
    so a bomb is refused without being decoded whole. The read is refused as soon as the decoded body passes
    `cap` (`too_long` is the message when given) or the whole read passes `READ_DEADLINE_S`. The deadline is
    checked after every raw read, so a body that trickles in is refused on time, compressed or not. Any other
    Content-Encoding is refused by name."""
    coding = str(response.headers.get("Content-Encoding", "")).strip().lower()
    if coding not in ("", "identity", *DECODED_CODINGS):
        raise HttpError(f"{what}: Content-Encoding {coding!r} is not read; refused")
    decoder = None if coding in ("", "identity") else zlib.decompressobj(zlib.MAX_WBITS | 32)
    over = too_long or f"{what}: the response is over {cap} bytes; refused"
    deadline = time.monotonic() + READ_DEADLINE_S
    produced = 0
    seen = 0
    while True:
        raw = response.raw.read1(READ_CHUNK, decode_content=False)
        if time.monotonic() > deadline:
            raise HttpError(f"{what}: the response took longer than {READ_DEADLINE_S:g} s to read; refused")
        if not raw:
            break
        seen += len(raw)
        pending = raw
        while True:
            if decoder is None:
                piece, pending = pending, b""
            else:
                try:
                    piece = decoder.decompress(pending, cap - produced + 1)  # one byte over shows an overrun
                except zlib.error as exc:
                    raise HttpError(f"{what}: the response is not valid {coding}; refused") from exc
                pending = decoder.unconsumed_tail
                if decoder.eof and decoder.unused_data:
                    raise HttpError(f"{what}: data follows the end of the {coding} stream; refused")
            if produced + len(piece) > cap:
                raise BodyTooLong(over)
            produced += len(piece)
            if piece:
                yield piece
            if not pending:
                break
    if decoder is not None and seen:
        try:
            tail = decoder.flush()
        except zlib.error as exc:
            raise HttpError(f"{what}: the response is not valid {coding}; refused") from exc
        if not decoder.eof:
            raise HttpError(f"{what}: the {coding} stream ends before its end; refused")
        if produced + len(tail) > cap:
            raise BodyTooLong(over)
        if tail:
            yield tail


def read_capped(response: Any, cap: int, *, what: str) -> bytes:
    """The decoded body of a streamed response, refused as `iter_capped` refuses it."""
    body = bytearray()
    for piece in iter_capped(response, cap, what=what):
        body += piece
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


_RESPONSES: ContextVar[list[str] | None] = ContextVar("fetch_responses", default=None)


@contextmanager
def responses_read() -> Iterator[list[str]]:
    """Collects the cache names of the service responses one provider fetch reads, from the cache or the
    service. A source's fetch time is the newest of them (T-156 A2, fix round 2): a page reused from the cache
    keeps the time it was fetched, not the time of this import."""
    seen: list[str] = []
    token = _RESPONSES.set(seen)
    try:
        yield seen
    finally:
        _RESPONSES.reset(token)


def note_response(name: str) -> None:
    """Records the cache name of a response this fetch read. Outside a provider fetch it does nothing."""
    seen = _RESPONSES.get()
    if seen is not None:
        seen.append(name)


def fresh(cache: Any, name: str, max_age_days: int) -> bool:
    """True while the index entry of `name` says it was fetched less than `max_age_days` ago. A time without a
    zone is read as UTC; a time more than a day ahead, or one that cannot be read, is stale. Shared by the
    providers that read their cached answers back (WFS, T-154 B; OpenStreetMap, T-154 C).
    """
    entry = cache.get(name)
    if entry is None:
        return False
    try:
        fetched = datetime.fromisoformat(entry.fetched_at)
    except (TypeError, ValueError):
        return False
    if fetched.tzinfo is None:
        fetched = fetched.replace(tzinfo=UTC)
    now = datetime.now(UTC)
    if fetched - now > timedelta(days=1):
        return False
    return now - fetched < timedelta(days=max_age_days)


# A URL in a log message or argument. The filter keeps its scheme and host and drops the rest: a provider's
# endpoint may carry a key in its path or query (T-154 C).
_URL_TEXT = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*://[^\s'\"<>]+")


def _scheme_and_host(url: str) -> str:
    try:
        parts = urlsplit(url)
        netloc = parts.netloc.rpartition("@")[2]
    except ValueError:
        return "a URL"
    return f"{parts.scheme}://{netloc}" if netloc else f"{parts.scheme}://"


def _scrub(text: str) -> str:
    return _URL_TEXT.sub(lambda found: _scheme_and_host(found.group(0)), text)


def _scrub_argument(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    if value.startswith("/"):  # a request path, with or without its query: none of it is kept
        return "/"
    return _scrub(value)


class UrlScrubFilter(logging.Filter):
    """Keeps the scheme and host of every URL a urllib3 record names: the message, its arguments and its
    traceback (T-154 C)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = _scrub(record.msg)
        if isinstance(record.args, Mapping):
            record.args = {key: _scrub_argument(value) for key, value in record.args.items()}
        elif isinstance(record.args, tuple):
            record.args = tuple(_scrub_argument(value) for value in record.args)
        if record.exc_info and not record.exc_text:
            record.exc_text = _scrub(logging.Formatter().formatException(record.exc_info))
        return True


_URL_FILTER = UrlScrubFilter()


def install_url_filter() -> None:
    """Puts the URL filter on the urllib3 logger and on each of its child loggers, which pass their records on
    without running the parent's filters. Idempotent: a logger holds the filter once.
    """
    names = ["urllib3", *(name for name in logging.root.manager.loggerDict if name.startswith("urllib3."))]
    for name in names:
        logging.getLogger(name).addFilter(_URL_FILTER)
