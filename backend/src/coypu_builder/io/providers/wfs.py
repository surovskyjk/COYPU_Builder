"""WFS 2.0 GetFeature over request boxes (T-154 A, B): the URL, the halving, the cache and the answers.

A box is asked for its types in one request of `count` features. A short answer is the whole box. A full
answer, a 413, or a body over the byte cap means the box may hold more: it is halved and each quarter is asked
the same way, at most `MAX_SPLITS` times. A box still full at the last level fails the fetch with a message
that names the type and the box and asks for a narrower clip. There is no paging: the probe of 2026-12-06
found `startIndex` unreliable on ZABAGED.

The halving is one recursion, `leaves`, for every answer: ZABAGED's GeoJSON pages (`fetch_box`) and the
INSPIRE BU GML pages (`fetch_gml_leaves`, T-154 B), whose full answer is 30 000 features.

Each answer is one file of the provider cache, keyed by a SHA-256 of the provider id and the request URL
(which carries the parameters). A verified cached answer younger than `PAGE_MAX_AGE_DAYS` is read back without
a request; a re-import with `refresh` fetches every answer again. The server's answer is untrusted input: it
passes the byte cap while it streams, a body with NaN or Infinity or nested too deeply is refused before it is
cached, its features are read as JSON objects only, a GML answer is parsed in full by its reader before it is
cached, a cached one that the reader refuses is fetched again, and the per-fetch budget bounds the requests.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from uuid import uuid4

from coypu_builder.io.providers import fetch
from coypu_builder.io.providers.cache import ProviderCache
from coypu_builder.io.providers.tiling import Box, halve

PAGE_FEATURES = 1000
PAGE_DIR = "pages"
PAGE_MAX_AGE_DAYS = 30  # a cached answer older than this is fetched again by a new import
MAX_SPLITS = 3  # a full box, a 413, or a body over the byte cap, is halved at most this many times
TOO_LARGE_STATUS = 413


class _NonFinite(ValueError):
    """A NaN or Infinity token in a JSON body."""


def _refuse_non_finite(token: str) -> None:
    raise _NonFinite(f"a non-finite number ({token})")


def _finite_float(text: str) -> float:
    """A JSON number with a fraction or an exponent. `1e999` reads as infinity, so it is refused here."""
    value = float(text)
    if not math.isfinite(value):
        raise _NonFinite(f"a non-finite number ({text})")
    return value


def feature_url(
    endpoint: str,
    type_name: str,
    srs: str,
    box: Box,
    *,
    count: int = PAGE_FEATURES,
    output: str | None = "GEOJSON",
) -> str:
    """The GetFeature URL of `box`. `output` None leaves the format to the server (GML 3.2.1 for INSPIRE
    BU)."""
    min_e, min_n, max_e, max_n = box
    params: dict[str, str] = {"service": "WFS", "version": "2.0.0", "request": "GetFeature"}
    params["typeNames"] = type_name
    if output is not None:
        params["outputFormat"] = output
    params["srsName"] = srs
    params["BBOX"] = f"{min_e:.3f},{min_n:.3f},{max_e:.3f},{max_n:.3f},{srs}"
    params["count"] = str(count)
    return f"{endpoint}?{urlencode(params)}"


def page_name(provider_id: str, url: str, suffix: str = ".geojson") -> str:
    """The cache-relative name of the page `url` asks for: SHA-256 of the provider and the URL."""
    digest = hashlib.sha256(
        json.dumps({"provider": provider_id, "url": url}, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return f"{PAGE_DIR}/{digest}{suffix}"


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"~{uuid4().hex[:12]}.part")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _features(body: bytes, server: str) -> list[Mapping[str, Any]]:
    try:
        document = json.loads(body, parse_constant=_refuse_non_finite, parse_float=_finite_float)
    except _NonFinite as exc:
        raise fetch.HttpError(f"{server}: the response holds {exc}; refused") from exc
    except RecursionError as exc:
        raise fetch.HttpError(f"{server}: the response is nested too deeply; refused") from exc
    except ValueError as exc:
        raise fetch.HttpError(f"{server}: the response is not JSON") from exc
    features = document.get("features") if isinstance(document, dict) else None
    if not isinstance(features, list) or not all(isinstance(f, dict) for f in features):
        raise fetch.HttpError(f"{server}: the response holds no GeoJSON feature list")
    return features


def _fresh(cache: ProviderCache, name: str) -> bool:
    """True while the index entry of `name` says it was fetched less than `PAGE_MAX_AGE_DAYS` ago. A time
    without a zone is read as UTC; a time more than a day ahead, or one that cannot be read, is stale."""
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
    return now - fetched < timedelta(days=PAGE_MAX_AGE_DAYS)


def _read_body(response: Any, budget: fetch.FetchBudget, server: str) -> bytes:
    """The body of one answer within the byte cap. A body over the cap is charged to the fetch's byte budget
    at the cap before it is refused, so the refused answer still counts toward the fetch's byte limit."""
    try:
        return fetch.read_capped(response, fetch.DEFAULT_CAP_BYTES, what=f"{server} response")
    except fetch.BodyTooLong:
        budget.count_bytes(fetch.DEFAULT_CAP_BYTES)
        raise


def fetch_page(
    session: Any,
    cache: ProviderCache,
    provider_id: str,
    url: str,
    *,
    check: Callable[[str], str],
    budget: fetch.FetchBudget,
    server: str,
    sleep: Callable[[float], None],
    refresh: bool = False,
) -> list[Mapping[str, Any]]:
    """The features of one answer: from the cache when it is verified and fresh (and `refresh` is off), else
    fetched, read within the byte cap, checked, and cached."""
    name = page_name(provider_id, url)
    if not refresh and cache.verify(name) and _fresh(cache, name):
        cache.touch([name])
        return _features(cache.path(name).read_bytes(), server)
    # The old page stays until a new one replaces it atomically, so a failed fetch leaves it for the next try.
    response = fetch.busy_server_get(
        session, url, check=check, server=server, before_each=budget.count_request, sleep=sleep, stream=True
    )
    try:
        if response.status_code != 200:
            raise fetch.HttpError(
                f"{server}: HTTP {response.status_code} for a feature request", response.status_code
            )
        body = _read_body(response, budget, server)
    finally:
        response.close()
    budget.count_bytes(len(body))
    features = _features(body, server)
    write_atomic(cache.path(name), body)
    cache.record(name, url=url)
    return features


def fetch_file(
    session: Any,
    cache: ProviderCache,
    provider_id: str,
    url: str,
    *,
    check: Callable[[str], str],
    budget: fetch.FetchBudget,
    server: str,
    sleep: Callable[[float], None],
    inspect: Callable[[Path], tuple[int, Any]],
    refresh: bool = False,
    suffix: str = ".gml",
) -> tuple[Path, int, Any]:
    """One answer kept as a file. A cached file that is verified and fresh is read back through `inspect`,
    and one that `inspect` refuses is fetched again. Otherwise the answer is read within the byte cap,
    `inspect` parses it in full, and only then is it written in place of the old one. `inspect` returns what
    the answer counts (its features) and its parse. Returns the file, the count and the parse."""
    name = page_name(provider_id, url, suffix)
    path = cache.path(name)
    if not refresh and cache.verify(name) and _fresh(cache, name):
        try:
            count, value = inspect(path)
        except ValueError:
            pass  # a cached file its reader refuses is fetched again
        else:
            cache.touch([name])
            return path, count, value
    response = fetch.busy_server_get(
        session, url, check=check, server=server, before_each=budget.count_request, sleep=sleep, stream=True
    )
    try:
        if response.status_code != 200:
            raise fetch.HttpError(
                f"{server}: HTTP {response.status_code} for a feature request", response.status_code
            )
        body = _read_body(response, budget, server)
    finally:
        response.close()
    budget.count_bytes(len(body))
    count, value = _stage(path, body, inspect)
    cache.record(name, url=url)
    return path, count, value


def _stage(path: Path, body: bytes, inspect: Callable[[Path], tuple[int, Any]]) -> tuple[int, Any]:
    """Writes `body` beside `path`, has `inspect` parse it in full, and only then moves it into place. A body
    that `inspect` refuses leaves no file, and the old one stays in place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"~{uuid4().hex[:12]}.part")
    try:
        tmp.write_bytes(body)
        count, value = inspect(tmp)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return count, value


def box_text(box: Box) -> str:
    min_e, min_n, max_e, max_n = box
    return f"({min_e:.1f}, {min_n:.1f}, {max_e:.1f}, {max_n:.1f})"


def leaves[T](
    fetch_one: Callable[[str], tuple[T, int]],
    url_for: Callable[[Box], str],
    box: Box,
    *,
    full_at: int,
    server: str,
    what: str,
    splits: int = 0,
) -> list[T]:
    """The answers of the boxes that cover `box`, each not full. `fetch_one(url)` gives an answer and its
    count; a 413, or a body over the byte cap, gives no answer and counts as full. An answer of `full_at`
    features or more is halved, and each part is asked the same way, up to `MAX_SPLITS` halvings. A box
    still full at the last level raises `HttpError` naming `what` and the box."""
    try:
        value, count = fetch_one(url_for(box))
        why = ""
    except fetch.HttpError as exc:
        if isinstance(exc, fetch.BodyTooLong):
            why = "refused as too large (over the byte cap)"
        elif exc.status == TOO_LARGE_STATUS:
            why = "refused as too large (413)"
        else:
            raise
        value, count = None, None
    if count is not None and count < full_at:
        return [value]
    if splits >= MAX_SPLITS:
        reason = why if count is None else f"still full at {full_at} features"
        raise fetch.HttpError(
            f"{server}: {what} in box {box_text(box)} is {reason} after {MAX_SPLITS} halvings; "
            "import a narrower clip"
        )
    return [
        found
        for part in halve(box)
        for found in leaves(
            fetch_one, url_for, part, full_at=full_at, server=server, what=what, splits=splits + 1
        )
    ]


def fetch_box(
    session: Any,
    cache: ProviderCache,
    provider_id: str,
    endpoint: str,
    type_name: str,
    srs: str,
    box: Box,
    *,
    check: Callable[[str], str],
    budget: fetch.FetchBudget,
    server: str,
    sleep: Callable[[float], None],
    refresh: bool = False,
) -> list[Mapping[str, Any]]:
    """Every feature of `type_name` in `box`, as GeoJSON pages of `PAGE_FEATURES`. A full answer, a 413, or a
    body over the byte cap halves the box (see `leaves`)."""

    def url_for(area: Box) -> str:
        return feature_url(endpoint, type_name, srs, area)

    def fetch_one(url: str) -> tuple[list[Mapping[str, Any]], int]:
        found = fetch_page(
            session,
            cache,
            provider_id,
            url,
            check=check,
            budget=budget,
            server=server,
            sleep=sleep,
            refresh=refresh,
        )
        return found, len(found)

    pages = leaves(fetch_one, url_for, box, full_at=PAGE_FEATURES, server=server, what=type_name)
    return [feature for found in pages for feature in found]


def fetch_gml_leaves(
    session: Any,
    cache: ProviderCache,
    provider_id: str,
    endpoint: str,
    type_names: str,
    srs: str,
    box: Box,
    *,
    check: Callable[[str], str],
    budget: fetch.FetchBudget,
    server: str,
    sleep: Callable[[float], None],
    full_at: int,
    inspect: Callable[[Path], tuple[int, Any]],
    refresh: bool = False,
) -> list[tuple[Path, Any]]:
    """The GML answers that cover `box`: `type_names` is asked together, in the format the server gives, with
    `count` of `full_at`, and an answer of `full_at` features or more is halved. Returns the cached file of
    each answer that is not full, `inspect` having accepted it."""

    def url_for(area: Box) -> str:
        return feature_url(endpoint, type_names, srs, area, count=full_at, output=None)

    def fetch_one(url: str) -> tuple[tuple[Path, Any], int]:
        path, count, value = fetch_file(
            session,
            cache,
            provider_id,
            url,
            check=check,
            budget=budget,
            server=server,
            sleep=sleep,
            inspect=inspect,
            refresh=refresh,
        )
        return (path, value), count

    return leaves(fetch_one, url_for, box, full_at=full_at, server=server, what=type_names)
