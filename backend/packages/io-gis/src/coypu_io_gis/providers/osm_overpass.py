"""The OpenStreetMap provider through Overpass (T-154 C): buildings, vegetation and water from OSM XML.

A query asks one box of one kind: the tag clauses of T-150's `osm` table for the kind (no user text enters
them), the box's bounding box in WGS 84, and `(._;>;);` with `out body qt;`, so the answer is a complete
OSM XML graph. The boxes are 3 km on the `tiling.py` lattice, requested one at a time from one Overpass
server. Before the first request of a fetch, the server's status is read and the fetch waits, at most
`SLOT_WAIT_S` in all, for a free slot. A 504, or an error remark in a 200 answer, halves the box, at most
`MAX_HALVINGS` times. An answer with an error remark is never cached, and every answer is checked by
defusedxml (no DTD, no entities) before it is cached.

The answers of a fetch are merged into one OSM XML file in three streaming passes (nodes, ways, relations),
first seen wins per type and id, and the file goes through T-150's OSM XML reader on the runner's normal
path.

The endpoint is the one value a user may key (a key in the path or the query). It reaches the provider
through `ProviderContext.sent_query` only: `normalise_query` drops it, so the stored query, the dataset
record and the project file never hold it. Every message of this module names the scheme and host of the
server at most, and a provider error leaves through `_public_failure`, which keeps no exception chain. The
data is ODbL 1.0, attributed "© OpenStreetMap contributors".
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4
from xml.etree import ElementTree as ET
from xml.etree.ElementTree import ParseError

import numpy as np

from coypu_document import cache as provider_cache
from coypu_io_gis.envelope import GisExtraMissing
from coypu_io_gis.message_keys import MESSAGES as GIS_MESSAGES
from coypu_io_gis.providers import check_keys, clip_from_query, clip_in_crs, clip_to_query, fetch, tiling
from coypu_io_gis.providers.tiling import Box
from coypu_io_gis.sources.registry import InspectReport
from coypu_io_gis.sources.runner import fetch_note, provider_context
from coypu_io_gis.vector.osm_xml import DECLARED_CRS, MAX_OSM_BYTES
from coypu_io_gis.vector.osm_xml import FORMAT_ID as OSM_FORMAT_ID
from coypu_kernel.cancel import CancelToken
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.messages import render
from coypu_model.context import MAX_VERTICES, OSM_RULES, OSM_SCHEME
from coypu_model.sources import ImportSettings, SourceKind

PROVIDER_ID = "osm-overpass"
TITLE = "OpenStreetMap (Overpass)"
DESCRIPTION = (
    "Buildings, woods, scrub, tree rows, water bodies and streams from OpenStreetMap, fetched in 3 km boxes "
    "from the public Overpass server. That server is shared: use it gently."
)
DEFAULT_ENDPOINT = "https://overpass-api.de/api/interpreter"
ENDPOINT_FIELD = "endpoint"
QUERY_FIELDS = ("clip", ENDPOINT_FIELD)
MAX_ENDPOINT_CHARS = 2048
LOOPBACK_HOST = "127.0.0.1"
FORMAT_ID = OSM_FORMAT_ID
LICENCE = "ODbL 1.0"
ATTRIBUTION = "© OpenStreetMap contributors, https://www.openstreetmap.org/copyright"
SERVER_LABEL = "Overpass server"
BOX_EDGE_M = 3000.0
DEFAULT_BUFFER_M = 250.0
PLAN_CRS = "EPSG:5514"  # the CRS of the request boxes; the query's bounding box is WGS 84
EDGE_POINTS = 8  # the box's edges are densified to this many segments before the transform
BBOX_WIDEN_DEG = 1e-6
BBOX_DECIMALS = 7
QUERY_TIMEOUT_S = 120
QUERY_MAX_SIZE = 268435456  # the server's memory limit for one answer, in bytes
ANSWER_CAP_BYTES = 256 * 1024 * 1024  # one box answer, counted while it streams
# A status body over STATUS_CAP_BYTES is refused and the status is left unread; a status line over
# STATUS_LINE_MAX characters is not read.
STATUS_CAP_BYTES = 4 * 1024
STATUS_LINE_MAX = 200
SLOT_WAIT_S = 60.0  # the wait for a free slot, in all, before the first request of a fetch
MAX_HALVINGS = 2  # a box is halved at most twice: one box becomes at most 16 requests
# A 502 from the public server is waited out on the shared schedule and never halves the box: only a 504 or an
# error remark does (T-154 C fix 2). The shared SERVER_BUSY_STATUSES stay (429, 503) for the other providers.
OVERPASS_BUSY_STATUSES = (429, 502, 503)
MERGE_ORDER = ("node", "way", "relation")
MERGE_HEADER = b'<?xml version="1.0" encoding="UTF-8"?>\n<osm version="0.6">\n'
MERGE_FOOTER = b"</osm>\n"
# An Overpass error remark. The other remarks are notes.
ERROR_REMARK = re.compile(r"\s*runtime error:", re.IGNORECASE)
FREE_SLOTS = re.compile(r"\b(\d{1,9}) slots? available now")
SLOT_AFTER = re.compile(r"available after\b[^\n]*?\bin (\d{1,9}) seconds?")
PAGE_MAX_AGE_DAYS = 30  # as the other providers: an answer younger than this is read back from the cache
# The element caps, checked as an answer streams: the node references of a way and the members of a relation
# (both OpenStreetMap's own limits), and the tags of one element.
MAX_WAY_NODES = 2000
MAX_RELATION_MEMBERS = 32000
MAX_ELEMENT_TAGS = 1000
MAX_ELEMENT_ATTRIBUTES = 100
# Every child of one owner counts against this: the largest named cap, plus the tags a relation at its own
# member limit still holds, so a relation at OpenStreetMap's limit passes with its tags.
MAX_OWNER_CHILDREN = MAX_RELATION_MEMBERS + MAX_ELEMENT_TAGS
MAX_MARKUP_RUN_BYTES = 65536  # no tag or text of an OSM answer runs this long without a `<`
_EVENTS_PER_DEADLINE_CHECK = 10000  # the scan and the merge check the parse deadline this often
KINDS = (SourceKind.BUILDINGS, SourceKind.VEGETATION, SourceKind.WATER)
_FETCH_LOCK = threading.Lock()  # one fetch at a time, for every import of this provider (T-154 C)


class _Overloaded(Exception):
    """A 504, or an error remark in a 200 answer: the box is too large for the server now, so it is halved."""


def _sleep(seconds: float, token: CancelToken | None = None) -> None:
    fetch.pause(seconds, token)


def _xml() -> tuple[Any, Any]:
    try:
        return import_module("defusedxml.ElementTree"), import_module("defusedxml.common")
    except ImportError as exc:
        raise GisExtraMissing(
            "the 'defusedxml' package is not installed; install the optional GIS dependencies with "
            "`uv sync --extra gis`"
        ) from exc


def check_endpoint(url: str) -> str:
    """The endpoint gate (T-154 C): `https` to any host, or `http` to 127.0.0.1 alone; no user information, no
    fragment, no other scheme, and at most `MAX_ENDPOINT_CHARS` characters. A refusal names the reason,
    never the URL. It runs before every request, status reads included, and on every redirect hop.
    """
    if len(url) > MAX_ENDPOINT_CHARS:
        raise ValueError(f"the Overpass endpoint is longer than {MAX_ENDPOINT_CHARS} characters; refused")
    if not url.isascii() or any(ch.isspace() or ch == "\\" for ch in url):
        raise ValueError("the Overpass endpoint holds an unexpected character; refused")
    if "#" in url:
        raise ValueError("the Overpass endpoint holds a fragment; refused")
    parts = _split(url)
    if parts is None:
        raise ValueError("the Overpass endpoint cannot be read; refused")
    if "@" in parts.netloc or parts.username is not None or parts.password is not None:
        raise ValueError("the Overpass endpoint holds user information; refused")
    host = parts.hostname or ""
    if parts.scheme == "https":
        if not host:
            raise ValueError("the Overpass endpoint has no host; refused")
        return url
    if parts.scheme == "http":
        if host == LOOPBACK_HOST:
            return url
        raise ValueError("the Overpass endpoint may use http only on 127.0.0.1; use https")
    raise ValueError("the Overpass endpoint must be https (or http on 127.0.0.1); refused")


def _split(url: str):
    try:
        parts = urlsplit(url)
        parts.port  # noqa: B018  (a port that does not read is a ValueError here)
    except ValueError:
        return None
    return parts


def endpoint_of(sent: Mapping[str, Any]) -> str:
    """The endpoint a request was sent with, checked by the gate; the default when none was given."""
    value = sent.get(ENDPOINT_FIELD)
    if value is None or value == "":
        return DEFAULT_ENDPOINT
    if not isinstance(value, str):
        raise ValueError("the Overpass endpoint must be text")
    return check_endpoint(value)


def status_url(endpoint: str) -> str | None:
    """The endpoint with its final path segment `interpreter` replaced by `status`, the query kept. None when
    the path does not end in `interpreter`: the status is then not read.
    """
    parts = urlsplit(endpoint)
    head, _, last = parts.path.rpartition("/")
    if last != "interpreter":
        return None
    return urlunsplit((parts.scheme, parts.netloc, f"{head}/status", parts.query, ""))


def shown(url: str | None) -> str:
    """The scheme and host (and port) of a URL: the only part of the server a message names."""
    if not url:
        return "the Overpass server"
    parts = _split(url)
    if parts is None or not parts.hostname:
        return "the Overpass server"
    netloc = parts.hostname if parts.port is None else f"{parts.hostname}:{parts.port}"
    return f"{parts.scheme}://{netloc}"


def _label(endpoint: str) -> str:
    return f"{SERVER_LABEL} {shown(endpoint)}"


def _quote(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def clauses(kind: SourceKind) -> tuple[str, ...]:
    """One `nwr` clause per tag rule of T-150's `osm` table for `kind`: a key clause, with the excluded values
    as `!=` filters, or one `=` clause per accepted value. The geometry of a rule is left to the reader.
    """
    out: dict[str, None] = {}
    for rule in OSM_RULES:
        if rule.kind is not kind:
            continue
        tag = _quote(rule.tag)
        if rule.values is None:
            excluded = "".join(f'["{tag}"!="{_quote(value)}"]' for value in sorted(rule.excluded))
            out[f'nwr["{tag}"]{excluded}'] = None
        else:
            for value in sorted(rule.values):
                out[f'nwr["{tag}"="{_quote(value)}"]'] = None
    return tuple(out)


def bbox_of(box: Box) -> tuple[str, str, str, str]:
    """The box's edges densified, transformed to WGS 84 (lon, lat, always x first), widened by
    `BBOX_WIDEN_DEG` and written as `south, west, north, east`.
    """
    min_e, min_n, max_e, max_n = box
    if not all(math.isfinite(value) for value in box):
        raise ValueError("the box holds a coordinate that is not a finite number; refused")
    t = np.linspace(0.0, 1.0, EDGE_POINTS + 1)
    along_e = min_e + (max_e - min_e) * t
    along_n = min_n + (max_n - min_n) * t
    e = np.concatenate([along_e, along_e, np.full_like(t, min_e), np.full_like(t, max_e)])
    n = np.concatenate([np.full_like(t, min_n), np.full_like(t, max_n), along_n, along_n])
    lon, lat = ProjectCRS(PLAN_CRS).to_wgs84(e, n)
    south = float(np.min(lat)) - BBOX_WIDEN_DEG
    north = float(np.max(lat)) + BBOX_WIDEN_DEG
    west = float(np.min(lon)) - BBOX_WIDEN_DEG
    east = float(np.max(lon)) + BBOX_WIDEN_DEG
    return tuple(f"{value:.{BBOX_DECIMALS}f}" for value in (south, west, north, east))  # type: ignore[return-value]


def overpass_query(kind: SourceKind, box: Box) -> str:
    """The Overpass QL of one box and kind: the `osm` table's clauses, the bounding box, and the recursion
    that adds each way's nodes and each relation's members.
    """
    south, west, north, east = bbox_of(box)
    union = "".join(f"{clause};" for clause in clauses(kind))
    return (
        f"[out:xml][timeout:{QUERY_TIMEOUT_S}][maxsize:{QUERY_MAX_SIZE}][bbox:{south},{west},{north},{east}];\n"
        f"({union});\n"
        "(._;>;);\n"
        "out body qt;\n"
    )


def _box_text(box: Box) -> str:
    min_e, min_n, max_e, max_n = box
    return f"({min_e:.1f}, {min_n:.1f}, {max_e:.1f}, {max_n:.1f})"


def answer_name(query: str) -> str:
    digest = hashlib.sha256(json.dumps([PROVIDER_ID, query], ensure_ascii=False).encode("utf-8")).hexdigest()
    return f"answers/{digest}.osm"


def merged_name(kind: SourceKind, queries: Sequence[str]) -> str:
    digest = hashlib.sha256(
        json.dumps([PROVIDER_ID, kind.value, list(queries)], ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return f"merged/{digest}.osm"


@dataclass(frozen=True)
class SlotState:
    free: int
    after_s: float | None  # the wait the status names when no slot is free


def parse_status(text: str) -> SlotState | None:
    """The free slots and the wait an Overpass status names; None when the text names neither. Only lines of
    at most `STATUS_LINE_MAX` characters are read, and a number has at most nine digits. When the status names
    several waits, the earliest one is the wait (T-154 C fix 2).
    """
    free: int | None = None
    after: float | None = None
    for line in text.splitlines():
        if len(line) > STATUS_LINE_MAX:
            continue
        found = FREE_SLOTS.search(line)
        if found is not None:
            free = int(found.group(1))
        found = SLOT_AFTER.search(line)
        if found is not None:
            value = float(found.group(1))
            after = value if after is None else min(after, value)
    if free is None and after is None:
        return None
    return SlotState(free or 0, after)


_ALL_CHILDREN = (
    ""  # the count key of every child of one owner: no XML name is empty, so it clashes with no tag name
)


def _count_child(owner: Any, child: Any, counts: dict[str, int], label: str) -> None:
    """Counts a child of a streamed element and refuses an element over its cap (T-154 C). The named caps come
    first: `MAX_ELEMENT_TAGS` tags, `MAX_WAY_NODES` node references in a way, `MAX_RELATION_MEMBERS` members
    in a relation. Then every child of the owner counts against `MAX_OWNER_CHILDREN`, whatever its name, so
    no element can hold more children than that. A refusal names the box.
    """
    if child.tag == "tag":
        cap, what = MAX_ELEMENT_TAGS, "tags"
    elif owner.tag == "way" and child.tag == "nd":
        cap, what = MAX_WAY_NODES, "node references"
    elif owner.tag == "relation" and child.tag == "member":
        cap, what = MAX_RELATION_MEMBERS, "members"
    else:
        cap, what = 0, ""
    if cap:
        counts[child.tag] = counts.get(child.tag, 0) + 1
        if counts[child.tag] > cap:
            raise ValueError(
                f"{label}: a {owner.tag} holds more than the cap of {cap} {what}; the fetch is refused"
            )
    counts[_ALL_CHILDREN] = counts.get(_ALL_CHILDREN, 0) + 1
    if counts[_ALL_CHILDREN] > MAX_OWNER_CHILDREN:
        raise ValueError(
            f"{label}: a {owner.tag} holds more than the cap of {MAX_OWNER_CHILDREN} children; "
            "the fetch is refused"
        )


def _children(path: Path, label: str, token: CancelToken) -> Iterator[Any]:
    """The children of the `osm` root of one answer, streamed: each is yielded as it closes and cleared after,
    so no whole answer is held. The element caps are checked as the children open, and the token every
    `_EVENTS_PER_DEADLINE_CHECK` events. DTDs, entities and external references are refused; a root that is
    not
    `osm` is refused.
    """
    from coypu_io_gis import jobs  # deferred (ADR 0012)

    etree, common = _xml()
    try:
        with path.open("rb") as handle:
            depth = 0
            events = 0
            root: Any = None
            owner: Any = None
            counts: dict[str, int] = {}
            for event, elem in etree.iterparse(
                handle, events=("start", "end"), forbid_dtd=True, forbid_entities=True, forbid_external=True
            ):
                events += 1
                if events % _EVENTS_PER_DEADLINE_CHECK == 0:
                    jobs.check_deadline(token)
                if event == "start":
                    depth += 1
                    if depth > 3:
                        raise ValueError(
                            f"{label}: an element is nested deeper than OpenStreetMap XML allows; refused"
                        )
                    if len(elem.attrib) > MAX_ELEMENT_ATTRIBUTES:
                        raise ValueError(
                            f"{label}: an element holds more than the cap of {MAX_ELEMENT_ATTRIBUTES} "
                            "attributes; the fetch is refused"
                        )
                    if depth == 1:
                        if elem.tag != "osm":
                            raise ValueError(f"{label}: an answer is not OpenStreetMap XML")
                        root = elem
                    elif depth == 2:
                        owner = elem
                        counts = {}
                    elif depth == 3:
                        _count_child(owner, elem, counts, label)
                    continue
                if depth == 2:
                    yield elem
                    root.clear()
                    owner = None
                depth -= 1
    except common.DefusedXmlException:
        raise ValueError(f"{label}: an answer is refused by the XML safety checks") from None
    except ParseError:
        raise ValueError(f"{label}: an answer is not well-formed XML") from None


def has_error_remark(path: Path, label: str, token: CancelToken | None = None) -> bool:
    """True when the answer carries a `runtime error:` remark (a timeout or a memory limit). The scan takes
    `token`, by default `jobs.PARSE_DEADLINE_S` from its start (T-163)."""
    from coypu_io_gis import jobs  # deferred (ADR 0012)

    if token is None:
        token = jobs.default_token(label)
    error = False
    for elem in _children(path, label, token):
        if elem.tag == "remark" and ERROR_REMARK.match(elem.text or ""):
            error = True
    return error


def _identity(elem: Any, tag: str, label: str) -> int:
    try:
        return int(elem.get("id", ""))
    except ValueError:
        raise ValueError(f"{label}: a {tag} has no whole-number id") from None


def merge_answers(answers: Sequence[tuple[Path, str]], out: Path, token: CancelToken | None = None) -> int:
    """The elements of `answers` as one OSM XML file, in three passes (nodes, ways, relations); the first seen
    wins per type and id. Each answer comes with the label that names its box. The element count is bounded by
    `MAX_VERTICES` and the size by `MAX_OSM_BYTES`, the limits of the OSM XML reader; over one, the fetch
    fails. The three passes share one token, by default `jobs.PARSE_DEADLINE_S` from the call (T-163). Returns
    the element count.
    """
    from coypu_io_gis import jobs  # deferred (ADR 0012)

    if token is None:
        token = jobs.default_token(out.name)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f"~{uuid4().hex[:12]}.part")
    written = 0
    elements = 0
    try:
        with tmp.open("wb") as handle:
            handle.write(MERGE_HEADER)
            written += len(MERGE_HEADER)
            for tag in MERGE_ORDER:
                seen: set[int] = set()
                for answer, where in answers:
                    for elem in _children(answer, where, token):
                        if elem.tag != tag:
                            continue
                        ident = _identity(elem, tag, where)
                        if ident in seen:
                            continue
                        seen.add(ident)
                        elements += 1
                        if elements > MAX_VERTICES:
                            raise ValueError(
                                f"the boxes hold more than the limit MAX_VERTICES = {MAX_VERTICES} elements; "
                                "import a narrower clip"
                            )
                        line = (ET.tostring(elem, encoding="unicode") + "\n").encode("utf-8")
                        written += len(line)
                        if written > MAX_OSM_BYTES:
                            raise ValueError(
                                f"the boxes merge to more than the limit of {MAX_OSM_BYTES} bytes; "
                                "import a narrower clip"
                            )
                        handle.write(line)
            handle.write(MERGE_FOOTER)
        os.replace(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)
    return elements


def _public_failure(exc: Exception, endpoint: str | None) -> Exception:
    """The exception a provider error leaves as. It holds the server's scheme and host and nothing else, and
    it is built outside the handler that caught `exc`, so it carries no `__context__` or `__cause__` to the
    original.
    """
    from pyproj.exceptions import ProjError  # deferred: pyproj is slow to import at start-up

    label = _label(endpoint) if endpoint else "the Overpass server"
    if isinstance(exc, fetch.RedirectLimitError):
        return OSError(f"{label}: more than {fetch.MAX_REDIRECTS} redirects")
    text = str(exc)
    for url in (endpoint, status_url(endpoint) if endpoint else None):
        if url:
            text = text.replace(url, shown(url))
    if isinstance(exc, fetch.HttpError):
        return fetch.HttpError(text, exc.status, key=exc.key, message_args=exc.message_args)
    if isinstance(exc, (GisExtraMissing, ProjError)) or type(exc) is ValueError:
        return type(exc)(text)
    if isinstance(exc, OSError):
        return OSError(f"{label}: the request failed ({type(exc).__name__})")
    return RuntimeError(f"{label}: the import failed ({type(exc).__name__})")


def _endpoint_of_context() -> str | None:
    try:
        return endpoint_of(provider_context().sent_query)
    except ValueError:
        return None


def markup_run(run: int, piece: bytes, where: str) -> int:
    """The length of the run of bytes without a `<` at the end of `piece`, given the run `run` before it. A
    run over `MAX_MARKUP_RUN_BYTES` is refused as the answer streams in, so no parse ever reads such a body.
    Runs are counted across chunk boundaries: `run` carries over from the piece before."""
    head, *tails = piece.split(b"<")
    run = _run_checked(run + len(head), where)
    for tail in tails:
        run = _run_checked(len(tail), where)
    return run


def _run_checked(run: int, where: str) -> int:
    if run > MAX_MARKUP_RUN_BYTES:
        raise ValueError(
            f"{where}: an answer holds a run of more than {MAX_MARKUP_RUN_BYTES} bytes without markup; "
            "the fetch is refused"
        )
    return run


class _Fetch:
    """The state of one fetch: the session, the cache, the request budget, and whether the status was read."""

    def __init__(
        self,
        session: Any,
        cache: provider_cache.ProviderCache,
        budget: fetch.FetchBudget,
        endpoint: str,
        *,
        refresh: bool,
        token: CancelToken | None = None,
    ) -> None:
        self.session = session
        self.token = fetch.fetch_token(token)  # waits on it (T-163, F86): the caller's, else its job's
        self.cache = cache
        self.budget = budget
        self.endpoint = endpoint
        self.label = _label(endpoint)
        self.status = status_url(endpoint)
        self.refresh = refresh
        self.waited = False

    def read_status(self) -> SlotState | None:
        """The server's status, or None when it cannot be read or parsed: an unreadable status means the fetch
        goes on, never that it fails. Each read is a request of the budget; a body over `STATUS_CAP_BYTES` is
        refused.
        """
        if self.status is None:
            return None
        self.budget.count_request()
        try:
            response = fetch.follow(
                self.session, "GET", self.status, check=check_endpoint, stream=True, shown=shown
            )
        except (OSError, ValueError):
            return None
        try:
            if response.status_code != 200:
                return None
            text = fetch.read_capped(response, STATUS_CAP_BYTES, what=f"{self.label} status")
            return parse_status(text.decode("utf-8", "replace"))
        except (OSError, ValueError):
            return None
        finally:
            response.close()

    def wait_for_slot(self) -> None:
        """Waits for a free slot, at most `SLOT_WAIT_S` in all, on the status's own wait. Then it goes on: the
        server's 429 or 503 is then handled by the shared backoff.
        """
        waited = 0.0
        while True:
            state = self.read_status()
            if state is None or state.free > 0 or state.after_s is None:
                return
            remaining = SLOT_WAIT_S - waited
            if remaining <= 0:
                return
            step = min(max(state.after_s, 1.0), remaining)
            _sleep(step, self.token)
            waited += step

    def answers(self, kind: SourceKind, box: Box, depth: int) -> list[tuple[str, Path, str]]:
        """The (query, cached answer, box text) triples that cover `box`. An overloaded box is halved, at most
        `MAX_HALVINGS` times; a box still refused at the last level fails the fetch, naming the box.
        """
        query = overpass_query(kind, box)
        where = f"{self.label}, the box {_box_text(box)}"
        try:
            return [(query, self.one(query, where), _box_text(box))]
        except _Overloaded:
            if depth >= MAX_HALVINGS:
                raise fetch.HttpError(
                    f"{self.label}: the {kind.value} box {_box_text(box)} is still refused after "
                    f"{MAX_HALVINGS} halvings (a timeout or an error); import a narrower clip, or try later"
                ) from None
            return [triple for part in tiling.halve(box) for triple in self.answers(kind, part, depth + 1)]

    def one(self, query: str, where: str) -> Path:
        name = answer_name(query)
        path = self.cache.path(name)
        if not self.refresh and self.cache.verify(name) and fetch.fresh(self.cache, name, PAGE_MAX_AGE_DAYS):
            self.cache.touch([name])
            fetch.note_response(name)
            return path
        if not self.waited:
            self.waited = True
            self.wait_for_slot()
        try:
            response = fetch.busy_server_get(
                self.session,
                self.endpoint,
                check=check_endpoint,
                server=self.label,
                before_each=self.budget.count_request,
                sleep=lambda seconds: _sleep(seconds, self.token),
                token=self.token,
                stream=True,
                method="POST",
                data={"data": query},
                shown=shown,
                busy=OVERPASS_BUSY_STATUSES,
            )
        except fetch.HttpError as exc:
            if exc.status != 502:
                raise
            raise fetch.HttpError(
                render(GIS_MESSAGES, "osm.bad_gateway", {"status": 502}),
                502,
                key="osm.bad_gateway",
                message_args={"status": 502},
            ) from None
        try:
            if response.status_code == 504:
                raise _Overloaded()
            if response.status_code != 200:
                raise fetch.HttpError(
                    f"{self.label}: HTTP {response.status_code} for a query", response.status_code
                )
            staged = self.stage(response, where)
        finally:
            response.close()
        try:
            os.replace(staged, path)
        finally:
            staged.unlink(missing_ok=True)
        self.cache.record(name, url=query)
        fetch.note_response(name)
        return path

    def stage(self, response: Any, where: str) -> Path:
        """The answer, streamed into a file beside its cache entry and checked before it can be kept. An error
        remark raises `_Overloaded`; the file is removed in every case but a clean answer's.
        """
        tmp = self.cache.path(f"answers/~{uuid4().hex[:12]}.part")
        tmp.parent.mkdir(parents=True, exist_ok=True)
        try:
            run = 0
            with tmp.open("wb") as handle:
                for piece in fetch.iter_capped(response, ANSWER_CAP_BYTES, what=f"{self.label} answer"):
                    self.budget.count_bytes(len(piece))
                    run = markup_run(run, piece, where)
                    handle.write(piece)
            if has_error_remark(tmp, where):
                raise _Overloaded()
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        return tmp


class OsmOverpassProvider:
    provider_id = PROVIDER_ID
    server = ""  # T-156 B2: the Overpass server is the user's choice in Settings, so the provider names none
    title = TITLE
    description = DESCRIPTION
    kinds = frozenset(KINDS)
    licence = LICENCE
    attribution = ATTRIBUTION
    format_id = FORMAT_ID
    attribute_scheme = OSM_SCHEME  # the reader classifies by the `osm` table
    surface_model = False
    snapshot = True  # the source embeds the merged answer: an open reads it and never fetches (T-156 A2)

    def normalise_query(self, query: Mapping[str, Any]) -> dict[str, Any]:
        """The clip only. The endpoint is checked here, so a refused one comes at once, and is then dropped:
        the stored query never holds it.
        """
        check_keys(query, QUERY_FIELDS)
        endpoint_of(query)
        return {"clip": clip_to_query(clip_from_query(query, DEFAULT_BUFFER_M))}

    def _plan(self, query: Mapping[str, Any]):
        context = provider_context()
        clip = clip_from_query(query, DEFAULT_BUFFER_M)
        polygon = clip_in_crs(context.clip_polygon(clip), context.project_crs, PLAN_CRS)
        boxes = tiling.grid(polygon.bounds, BOX_EDGE_M, polygon)
        return clip, polygon, boxes

    def inspect(self, query: Mapping[str, Any]) -> InspectReport:
        try:
            return self._inspect(query)
        except Exception as exc:
            failure = _public_failure(exc, _endpoint_of_context())
        raise failure

    def _inspect(self, query: Mapping[str, Any]) -> InspectReport:
        clip, polygon, boxes = self._plan(query)
        context = provider_context()
        endpoint = endpoint_of(context.sent_query)
        kind = context.kind
        if kind is not None and kind not in self.kinds:
            raise ValueError(f"{TITLE} supplies buildings, vegetation and water, not {kind.value}")
        reads = 1 if status_url(endpoint) else 0
        kinds = (kind,) if kind is not None else KINDS
        needed = {each: len(boxes) + reads for each in kinds}
        limit = fetch.MAX_REQUESTS_PER_FETCH
        if all(count > limit for count in needed.values()):
            asked = ", ".join(f"{count} requests for {each.value}" for each, count in needed.items())
            raise ValueError(
                f"the clip needs {asked} ({len(boxes)} boxes of {BOX_EDGE_M:g} m), more than the limit of "
                f"{limit} requests a fetch; use a smaller clip"
            )
        counts: dict[str, int] = {"boxes": len(boxes)}
        if kind is None:
            counts.update({f"requests_{each.value}": needed[each] for each in kinds})
        else:
            counts["requests"] = needed[kind]
        return InspectReport(
            format_id=FORMAT_ID,
            kind=SourceKind.BUILDINGS if kind is None else kind,
            declared_crs=DECLARED_CRS,
            extent=tuple(float(v) for v in polygon.bounds),
            counts=counts,
            suggested=ImportSettings(horizontal_crs=DECLARED_CRS, clip=clip),
            licence_hint=LICENCE,
            warnings=(
                f"{len(boxes)} box(es) of {BOX_EDGE_M:g} m: at least {needed[kind or KINDS[0]]} request(s) "
                "including one status read; a box that times out is halved up to "
                f"{MAX_HALVINGS} times",
                "the server is shared: one request at a time, and a fetch waits for a free slot first",
                DESCRIPTION,
            ),
        )

    def fetch(
        self, query: Mapping[str, Any], cache_dir: Path, token: CancelToken | None = None
    ) -> list[Path]:
        failure: Exception | None = None
        with _FETCH_LOCK:
            try:
                return self._fetch(query, cache_dir, token)
            except Exception as exc:
                failure = _public_failure(exc, _endpoint_of_context())
        raise failure

    def _fetch(
        self, query: Mapping[str, Any], cache_dir: Path, token: CancelToken | None = None
    ) -> list[Path]:
        context = provider_context()
        kind = context.kind
        if kind is None:
            raise ValueError(f"{TITLE} needs a kind: buildings, vegetation or water")
        endpoint = endpoint_of(context.sent_query)
        _clip, _polygon, boxes = self._plan(query)
        if len(boxes) + (1 if status_url(endpoint) else 0) > fetch.MAX_REQUESTS_PER_FETCH:
            raise ValueError(
                f"the clip needs {len(boxes)} boxes of {BOX_EDGE_M:g} m, more than the limit of "
                f"{fetch.MAX_REQUESTS_PER_FETCH} requests a fetch; use a smaller clip"
            )
        cache = provider_cache.ProviderCache(Path(cache_dir))
        budget = fetch.FetchBudget(max_requests=fetch.MAX_REQUESTS_PER_FETCH, max_bytes=fetch.MAX_FETCH_BYTES)
        session = fetch.new_session(fetch.user_agent("OpenStreetMap Overpass"))
        state = _Fetch(session, cache, budget, endpoint, refresh=context.refresh, token=token)
        pairs: list[tuple[str, Path, str]] = []
        try:
            for box in boxes:
                pairs.extend(state.answers(kind, box, 0))
        finally:
            session.close()
        queries = [query_text for query_text, _path, _box in pairs]
        name = merged_name(kind, queries)
        merge_answers(
            [(path, f"{state.label}, the {kind.value} box {box}") for _query_text, path, box in pairs],
            cache.path(name),
        )
        cache.record(name, url=f"{PROVIDER_ID} {kind.value}")
        cache.touch([name])
        cache.evict(protect=[name])
        fetch_note(f"{len(pairs)} box answer(s) of {kind.value} were read")
        return [cache.path(name)]


def osm_overpass_provider() -> OsmOverpassProvider:
    return OsmOverpassProvider()
