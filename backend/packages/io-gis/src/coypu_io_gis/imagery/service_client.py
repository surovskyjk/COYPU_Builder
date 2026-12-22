"""The HTTP client, circuit breaker and fetch slots that the streamed imagery services share (T-134 Part B,
moved out of `cuzk_wmts.py` by T-259 for the WMS layer).

A `ServiceClient` makes one GET through its host's `Breaker`, retried on transient failures with backoff,
following at most `MAX_REDIRECTS` redirects, each hop checked before it is requested, and with every body
capped. At most as many requests as its slots allow are in flight. A service module subclasses it and gives
the hooks (`_check`, `_breaker_of`, `_pause`, `_slots`, `_timeout`) from its own module names, so that its
allow-list, breakers, clock and back-off stay that module's own, as its tests expect.

requests is imported when a client is made, as the `gis` extra requires.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import urljoin, urlsplit

from coypu_io_gis.envelope import require
from coypu_io_gis.message_keys import MESSAGES
from coypu_kernel import __version__
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import render

MAX_ATTEMPTS = 3
MAX_REDIRECTS = 5
REDIRECT_STATUSES = (301, 302, 303, 307, 308)
CHUNK = 65536
BREAKER_TRIP_AFTER = 3  # exhausted transient failures in a row
BREAKER_COOL_DOWN_S = 30.0  # the first cool-down; it doubles after each failed probe, up to the maximum
BREAKER_COOL_DOWN_MAX_S = 300.0
log = logging.getLogger(__name__)


class Transient(Exception):
    """A failure worth retrying: a 5xx or 429, a timeout, a dropped connection or a truncated body. `short` is
    the phrase a person reads in a warning ("cannot connect"); `detail` is the exception text, for the log."""

    def __init__(self, short: str, detail: str = "") -> None:
        super().__init__(short)
        self.short = short
        self.detail = detail or short


class Missing(OSError):
    """The service has no such resource (HTTP 403 or 404). Not retried, and an answer, not a failure."""


class Exhausted(OSError):
    """A transient failure that the retries ran out on. It counts toward the host's breaker."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class BreakerOpen(OSError):
    """The host's breaker is open, or its half-open probe is out: no request is made."""


class Deadline(OSError):
    """The render's deadline passed before the tile's next request."""


def check_deadline(deadline: float | None) -> None:
    if deadline is not None and time.monotonic() >= deadline:
        raise Deadline("the render's deadline passed before the tile could be requested")


def host_of(url: str) -> str:
    return urlsplit(url).hostname or ""


class Breaker:
    """One host's breaker. Closed, it counts exhausted transient failures and trips after
    `BREAKER_TRIP_AFTER` in a row; a success resets the count. Open, it admits no request for its cool-down,
    `BREAKER_COOL_DOWN_S`, doubling after each failed probe up to `BREAKER_COOL_DOWN_MAX_S`. Then it is
    half-open: one probe, with one attempt, is admitted. Its success closes the breaker; its failure reopens
    it with the doubled cool-down. `label` names the service and `shown` what the view shows meanwhile, in its
    one warning; `now` is its clock, which a service module overrides so that a test can move it."""

    label = "the service"
    shown = "nothing is drawn from it"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.state = "closed"  # "closed", "open" or "half_open"
        self.failures = 0
        self.cool_down_s = BREAKER_COOL_DOWN_S
        self.opened_at = 0.0
        self.reason = ""

    def now(self) -> float:
        return time.monotonic()

    def admit(self) -> bool:
        """True when this request is the half-open probe, False for a request of a closed breaker. Raises
        `BreakerOpen` when no request may be made now."""
        with self._lock:
            if self.state == "closed":
                return False
            if self.state == "open" and self.now() - self.opened_at >= self.cool_down_s:
                self.state = "half_open"
                return True
            raise BreakerOpen(self._refusal())

    def check_retry(self) -> None:
        """Before a retry and again after its backoff: a breaker that opened meanwhile refuses it."""
        with self._lock:
            if self.state != "closed":
                raise BreakerOpen(self._refusal())

    def recheck(self, probe: bool) -> None:
        """After a worker has waited for a fetch slot, before it sends: a request of a closed breaker is sent
        only while the breaker is still closed. The probe is the one request a half-open breaker admits."""
        with self._lock:
            if not probe and self.state != "closed":
                raise BreakerOpen(self._refusal())

    def succeeded(self, probe: bool) -> None:
        with self._lock:
            if probe and self.state == "half_open":
                self._close()
            elif self.state == "closed":
                self.failures = 0

    def failed(self, reason: str, probe: bool) -> None:
        with self._lock:
            self.reason = reason
            if probe and self.state == "half_open":
                self.cool_down_s = min(2 * self.cool_down_s, BREAKER_COOL_DOWN_MAX_S)
                self._open()
            elif self.state == "closed":
                self.failures += 1
                if self.failures >= BREAKER_TRIP_AFTER:
                    self._open()

    def abandon(self, probe: bool) -> None:
        """A probe with no verdict (a refused URL, or the render's deadline) starts its cool-down again."""
        with self._lock:
            if probe and self.state == "half_open":
                self._open()

    def warning(self) -> str | None:
        """The one aggregated warning of an open or half-open breaker; None once it is closed."""
        with self._lock:
            if self.state == "closed":
                return None
            return f"{self.label} is not reachable ({self.reason}); {self.shown}; {self._when()}"

    def _open(self) -> None:
        self.state = "open"
        self.opened_at = self.now()

    def _close(self) -> None:
        self.state = "closed"
        self.failures = 0
        self.cool_down_s = BREAKER_COOL_DOWN_S
        self.reason = ""

    def _when(self) -> str:
        if self.state == "half_open":
            return "a retry is in progress"
        left = self.opened_at + self.cool_down_s - self.now()
        return f"retrying in {max(0.0, left):.0f} s"

    def _refusal(self) -> str:
        return f"no request is made while the service cannot be reached ({self.reason}); {self._when()}"


@dataclass(frozen=True)
class Reply:
    status: int
    body: bytes | None
    etag: str | None
    last_modified: str | None
    probe: bool = False  # whether this request was the breaker's half-open probe: the caller settles it


class ServiceClient:
    """One requests session with the service's headers. Every hop is checked; every body is capped. A service
    module gives the hooks; `label` names the service in errors and the log, `agent` in the User-Agent."""

    label = "the service"
    agent = "imagery client"

    def __init__(self, token: CancelToken | None = None) -> None:
        self._requests = require("requests")
        self.token = CancelToken() if token is None else token  # the back-off waits on it (T-163, F86)
        self._session = self._requests.Session()
        self._session.headers["User-Agent"] = f"COYPU-Builder/{__version__} ({self.agent})"
        self._session.headers["Accept-Encoding"] = "identity"  # the bytes must be the file's own

    # --- the hooks of a service module -----------------------------------------------------------------

    def _check(self, url: str) -> str:
        raise NotImplementedError

    def _breaker_of(self, url: str) -> Breaker:
        raise NotImplementedError

    def _pause(self, attempt: int) -> None:
        """The wait before attempt `attempt` (2 or more), on the client's token."""
        raise NotImplementedError

    def _slots(self) -> threading.BoundedSemaphore:
        raise NotImplementedError

    def _timeout(self) -> tuple[float, float]:
        raise NotImplementedError

    # --- the requests -----------------------------------------------------------------------------------

    def __enter__(self) -> ServiceClient:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._session.close()

    def get(
        self, url: str, *, limit: int, headers: dict[str, str] | None = None, deadline: float | None = None
    ) -> Reply:
        """One GET through the host's breaker, retried on transient failures with backoff. The outcomes:
        `Missing` for a 403 or 404; `OSError` for a body over `limit` or another status; `Exhausted` when
        the retries run out (it counts against the breaker); `BreakerOpen` or `Deadline` when no request is
        made; `ValueError` for a refused URL. A 403, 404 or other status is an answer, so the host counts as
        up. A reply of 200 or 304 is returned unsettled: the caller settles it once it has decoded it, so
        that a bad body is a failure and not a success first."""
        breaker = self._breaker_of(url)
        probe = breaker.admit()
        try:
            reply = self._retrying(
                url, breaker=breaker, limit=limit, headers=headers, probe=probe, deadline=deadline
            )
        except Exhausted as exc:  # its reason is the short phrase; the attempts were logged
            breaker.failed(exc.reason, probe)
            raise
        except (BreakerOpen, Deadline, ValueError):
            breaker.abandon(probe)
            raise
        except OSError:
            breaker.succeeded(probe)
            raise
        except BaseException:
            breaker.abandon(probe)
            raise
        return replace(reply, probe=probe)

    def _retrying(
        self,
        url: str,
        *,
        breaker: Breaker,
        limit: int,
        headers: dict[str, str] | None,
        probe: bool,
        deadline: float | None,
    ) -> Reply:
        """The attempts of one request. The probe of a half-open breaker makes a single attempt. Before a
        retry, and again after its backoff, the breaker is checked, so nothing is slept or requested while
        open."""
        attempts = 1 if probe else MAX_ATTEMPTS
        reason = ""
        for attempt in range(1, attempts + 1):
            if attempt > 1:
                breaker.check_retry()
                self._pause(attempt)
                breaker.check_retry()
            check_deadline(deadline)
            try:
                return self._once(
                    url, limit=limit, headers=headers, breaker=breaker, probe=probe, deadline=deadline
                )
            except Transient as exc:
                reason = exc.short
                log.info("%s: attempt %d of %d failed: %s", self.label, attempt, attempts, exc.detail)
        raise Exhausted(reason)

    def _once(
        self,
        url: str,
        *,
        limit: int,
        headers: dict[str, str] | None,
        breaker: Breaker,
        probe: bool,
        deadline: float | None,
    ) -> Reply:
        current = url
        with self._slots():
            # a worker that waited for a fetch slot re-checks the breaker and the deadline before sending
            breaker.recheck(probe)
            check_deadline(deadline)
            for _hop in range(MAX_REDIRECTS + 1):
                self._check(current)
                try:
                    response = self._session.request(
                        "GET",
                        current,
                        headers=headers,
                        stream=True,
                        timeout=self._timeout(),
                        allow_redirects=False,
                    )
                except (self._requests.Timeout, self._requests.ConnectionError) as exc:
                    short = "timed out" if isinstance(exc, self._requests.Timeout) else "cannot connect"
                    raise Transient(short, f"{type(exc).__name__}: {exc}") from exc
                try:
                    location = response.headers.get("Location")
                    if response.status_code in REDIRECT_STATUSES and location:
                        current = urljoin(current, location)
                        continue
                    return self._reply(current, response, limit, deadline)
                finally:
                    response.close()
        raise OSError(
            render(
                MESSAGES,
                "imagery.too_many_redirects",
                {"label": self.label, "url": url, "count": MAX_REDIRECTS},
            )
        )

    def _reply(self, url: str, response: Any, limit: int, deadline: float | None) -> Reply:
        status = response.status_code
        etag, last_modified = response.headers.get("ETag"), response.headers.get("Last-Modified")
        if status == 304:
            return Reply(304, None, etag, last_modified)
        if status in (403, 404):
            raise Missing(f"HTTP {status}")
        if status >= 500 or status == 429:
            raise Transient(f"HTTP {status}")
        if status != 200:
            raise OSError(
                render(MESSAGES, "imagery.http_status", {"label": self.label, "url": url, "status": status})
            )
        declared = response.headers.get("Content-Length")
        if declared is not None and (not declared.isdigit() or int(declared) > limit):
            raise OSError(
                render(MESSAGES, "imagery.length_over", {"declared": repr(declared), "limit": limit})
            )
        body = bytearray()
        try:
            for chunk in response.iter_content(CHUNK):
                check_deadline(deadline)  # a slow body must not hold the render past its deadline
                body += chunk
                if len(body) > limit:
                    raise OSError(render(MESSAGES, "imagery.body_over", {"limit": limit}))
        except self._requests.RequestException as exc:
            raise Transient("connection lost", f"{type(exc).__name__}: {exc}") from exc
        return Reply(200, bytes(body), etag, last_modified)
