"""WFS 2.0 GetFeature over request boxes (T-154 A): the URL, the halving, the cache and the GeoJSON pages.

A box is asked for one type at a time, in one request of `PAGE_FEATURES` features. A short answer is the
whole box. A full answer, or a 413, means the box may hold more: it is halved and each quarter is asked the
same way, at most `MAX_SPLITS` times. A box still full at the last level fails the fetch with a message that
names the type and the box and asks for a narrower clip. There is no paging: the probe of 2026-12-06 found
`startIndex` unreliable here.

Each answer is one file of the provider cache, keyed by a SHA-256 of the provider id and the request URL
(which carries the parameters). A verified cached answer younger than `PAGE_MAX_AGE_DAYS` is read back without
a request; a re-import with `refresh` fetches every answer again. The server's answer is untrusted input: it
passes the byte cap while it streams, a body with NaN or Infinity or nested too deeply is refused before it is
cached, its features are read as JSON objects only, and the per-fetch budget bounds the requests.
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
MAX_SPLITS = 3  # a full box, or one refused as too large (413), is halved at most this many times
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


def feature_url(endpoint: str, type_name: str, srs: str, box: Box, *, count: int = PAGE_FEATURES) -> str:
    min_e, min_n, max_e, max_n = box
    params = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeNames": type_name,
        "outputFormat": "GEOJSON",
        "srsName": srs,
        "BBOX": f"{min_e:.3f},{min_n:.3f},{max_e:.3f},{max_n:.3f},{srs}",
        "count": str(count),
    }
    return f"{endpoint}?{urlencode(params)}"


def page_name(provider_id: str, url: str) -> str:
    """The cache-relative name of the page `url` asks for: SHA-256 of the provider and the URL."""
    digest = hashlib.sha256(
        json.dumps({"provider": provider_id, "url": url}, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return f"{PAGE_DIR}/{digest}.geojson"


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
        body = fetch.read_capped(response, fetch.DEFAULT_CAP_BYTES, what=f"{server} response")
    finally:
        response.close()
    budget.count_bytes(len(body))
    features = _features(body, server)
    write_atomic(cache.path(name), body)
    cache.record(name, url=url)
    return features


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
    """Every feature of `type_name` in `box`. A full answer, or a 413, halves the box, and each part is asked
    the same way, up to `MAX_SPLITS` halvings. A box still full at the last level raises `HttpError`
    naming the type and the box."""
    return _fetch_area(
        session,
        cache,
        provider_id,
        endpoint,
        type_name,
        srs,
        box,
        0,
        check=check,
        budget=budget,
        server=server,
        sleep=sleep,
        refresh=refresh,
    )


def _box_text(box: Box) -> str:
    min_e, min_n, max_e, max_n = box
    return f"({min_e:.1f}, {min_n:.1f}, {max_e:.1f}, {max_n:.1f})"


def _fetch_area(
    session: Any,
    cache: ProviderCache,
    provider_id: str,
    endpoint: str,
    type_name: str,
    srs: str,
    box: Box,
    splits: int,
    *,
    check: Callable[[str], str],
    budget: fetch.FetchBudget,
    server: str,
    sleep: Callable[[float], None],
    refresh: bool,
) -> list[Mapping[str, Any]]:
    url = feature_url(endpoint, type_name, srs, box)
    try:
        found: list[Mapping[str, Any]] | None = fetch_page(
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
    except fetch.HttpError as exc:
        if exc.status != TOO_LARGE_STATUS:
            raise
        found = None
    if found is not None and len(found) < PAGE_FEATURES:
        return found
    if splits >= MAX_SPLITS:
        reason = "refused as too large (413)" if found is None else f"still full at {PAGE_FEATURES} features"
        raise fetch.HttpError(
            f"{server}: {type_name} in box {_box_text(box)} is {reason} after {MAX_SPLITS} halvings; "
            "import a narrower clip"
        )
    return [
        feature
        for part in halve(box)
        for feature in _fetch_area(
            session,
            cache,
            provider_id,
            endpoint,
            type_name,
            srs,
            part,
            splits + 1,
            check=check,
            budget=budget,
            server=server,
            sleep=sleep,
            refresh=refresh,
        )
    ]
