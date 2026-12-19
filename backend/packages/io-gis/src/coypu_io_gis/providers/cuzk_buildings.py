"""The ČÚZK buildings provider (T-154 B): building outlines from the INSPIRE Buildings WFS.

One GetFeature per box asks `bu:Building` and `bu:BuildingPart` together, in EPSG:5514, as GML 3.2.1. The
probe of 2026-12-07 found both types in one answer, each feature with its `gml:id`. An answer of 30 000
features is taken as cut off, so its box is halved (`wfs.fetch_gml_leaves`). Each answer is parsed in full by
the INSPIRE BU reader (`coypu_io_gis/vector/inspire_bu.py`) before it is cached: an answer that the reader
refuses leaves no file, and a cached file that the reader refuses is fetched again. The CRS of an answer that
has features is checked for every answer, not only the first. A building in two boxes is kept once, the first
answer's copy. The buildings of a fetch are written as one GeoJSON file, keyed `cuzk-buildings:<gml:id>`,
which the ordinary GeoJSON reader then reads: the storeys are its `floors` attribute, the FLOORS rule of T-151
turns them into a height, and a part's `building_id` is its naming Building.

Network access is https only, to `services.cuzk.gov.cz` and its subdomains, checked before every request. One
fetch runs at a time (a module lock), because the imports run in worker threads and the server is shared. The
data is CC BY 4.0, attributed "© ČÚZK, RÚIAN, CC BY 4.0"."""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, cast

from coypu_document import cache as provider_cache
from coypu_io_gis.message_keys import MESSAGES as GIS_MESSAGES
from coypu_io_gis.providers import check_keys, clip_from_query, clip_in_crs, clip_to_query, fetch, tiling, wfs
from coypu_io_gis.sources.registry import InspectReport
from coypu_io_gis.sources.runner import fetch_note, provider_context
from coypu_io_gis.sources.warned import reported, warned
from coypu_io_gis.vector.packed import ParsedFile
from coypu_kernel.cancel import CancelToken
from coypu_model.context import MAX_FEATURES
from coypu_model.sources import ImportSettings, SourceKind
from coypu_protocol.messages import MessageRef

PROVIDER_ID = "cuzk-buildings"
TITLE = "ČÚZK buildings (RÚIAN, INSPIRE)"
DESCRIPTION = GIS_MESSAGES["cuzk.buildings_description"]
ENDPOINT = "https://services.cuzk.gov.cz/wfs/inspire-bu-wfs.asp"
ALLOWED_SCHEMES: tuple[str, ...] = ("https",)
ALLOWED_HOSTS: tuple[str, ...] = ("services.cuzk.gov.cz",)  # this host and its subdomains (T-154 B)
SERVER = "ČÚZK buildings WFS"
TYPE_NAMES = "bu:Building,bu:BuildingPart"
SRS = "urn:ogc:def:crs:EPSG::5514"
HORIZONTAL_CRS = "EPSG:5514"
COORDINATE_ORDER = "EN"  # the probe of 2026-12-07: the first position of an answer is (E, N)
BOX_EDGE_M = 2000.0
FULL_AT = 30_000  # the server's limit per query: an answer of this many features is cut off
DEFAULT_BUFFER_M = 250.0
QUERY_FIELDS = ("clip",)
FORMAT_ID = "geojson"
KEY_PREFIX = "cuzk-buildings:"
FLOORS = "floors"
BUILDING_ID = "building_id"
LICENCE = "CC BY 4.0"
ATTRIBUTION = "© ČÚZK, RÚIAN, CC BY 4.0"
_FETCH_LOCK = threading.Lock()  # one fetch at a time, for every import of this provider (T-154 B)


def _sleep(seconds: float, token: CancelToken | None = None) -> None:
    fetch.pause(seconds, token)


def _check_url(url: str) -> str:
    return fetch.check_url(
        url,
        schemes=ALLOWED_SCHEMES,
        hosts=ALLOWED_HOSTS,
        what="ČÚZK buildings",
        host_reason="not a ČÚZK buildings host",
    )


def _check_requests(boxes: list) -> int:
    """One request per box is the least a fetch sends, and a full box is halved on top. A plan whose least
    count exceeds the fetch limit is refused here, before any download."""
    if len(boxes) > fetch.MAX_REQUESTS_PER_FETCH:
        raise ValueError(
            f"the clip needs {len(boxes)} requests ({len(boxes)} boxes of {BOX_EDGE_M:g} m), more than the "
            f"limit of {fetch.MAX_REQUESTS_PER_FETCH} requests a fetch; use a smaller clip"
        )
    return len(boxes)


def _read(path: Path, label: str | None = None) -> tuple[int, ParsedFile]:
    """One answer, parsed in full by the reader before it is cached (`wfs.fetch_file`). The reader refuses an
    answer that is not a feature collection, has a DTD, nests too deep, or has a vertex bomb; the CRS rule
    applies when the answer holds features. Returns the feature count, which the halving tests, and the parse,
    which the provider merges. A refusal for size or time names `label` (the box) and not the cache file."""
    from coypu_io_gis import jobs  # deferred (ADR 0012)
    from coypu_io_gis.vector.inspire_bu import ANSWER_TARGET, MAX_INSPIRE_BYTES

    try:
        parsed = cast(ParsedFile, jobs.run_parse(ANSWER_TARGET, path, MAX_INSPIRE_BYTES, label))
    except ValueError as exc:
        raise ValueError(f"{SERVER}: {exc}") from None
    features = parsed.counts.get("feature", 0)
    if features and (parsed.declared_crs != HORIZONTAL_CRS or parsed.axis_order != COORDINATE_ORDER):
        raise ValueError(
            f"{SERVER}: an answer names {parsed.declared_crs} with {parsed.axis_order} coordinates; "
            f"the provider reads {HORIZONTAL_CRS} with {COORDINATE_ORDER}"
        )
    return features, parsed


def _feature(raw: Any) -> dict[str, Any]:
    """One building of the reader as a GeoJSON feature: its footprint in EPSG:5514, closed rings, its floors
    and its `building_id` when it has them."""
    polygons: list[list[list[list[float]]]] = []
    for polygon in raw.polygons:
        rings: list[list[list[float]]] = []
        for ring in polygon:
            coordinates = ring.tolist()
            if coordinates and coordinates[0] != coordinates[-1]:
                coordinates.append(coordinates[0])
            rings.append(coordinates)
        polygons.append(rings)
    if len(polygons) == 1:
        geometry: dict[str, Any] = {"type": "Polygon", "coordinates": polygons[0]}
    else:
        geometry = {"type": "MultiPolygon", "coordinates": polygons}
    properties: dict[str, Any] = {
        name: raw.attributes[name] for name in (FLOORS, BUILDING_ID) if name in raw.attributes
    }
    return {"type": "Feature", "id": KEY_PREFIX + raw.key, "geometry": geometry, "properties": properties}


def _write(cache: provider_cache.ProviderCache, boxes: list, features: list[dict[str, Any]]) -> str:
    key = hashlib.sha256(json.dumps([PROVIDER_ID, TYPE_NAMES, boxes], ensure_ascii=False).encode("utf-8"))
    name = f"features/{key.hexdigest()}.geojson"
    document = {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": HORIZONTAL_CRS}},
        "features": features,
    }
    body = json.dumps(document, ensure_ascii=False, allow_nan=False).encode("utf-8")
    wfs.write_atomic(cache.path(name), body)
    cache.record(name, url=ENDPOINT)
    return name


def _inspector(box: tiling.Box, seen: set[str]) -> Callable[[Path], tuple[int, ParsedFile]]:
    """The staging hook of one box: `_read` the answer, then add its buildings to `seen`, the distinct
    buildings of every answer so far. An answer that takes `seen` past MAX_FEATURES is refused here, before
    the next request. The refusal is an HttpError, not a ValueError: `wfs.fetch_file` takes a ValueError from
    a cached answer as a reason to fetch it again, and this one must not send that request."""
    from coypu_io_gis.vector.packed import unpack_raws

    label = wfs.box_text(box)

    def inspect(path: Path) -> tuple[int, ParsedFile]:
        count, parsed = _read(path, label)
        seen.update(KEY_PREFIX + raw.key for raw in unpack_raws(parsed.packed))
        if len(seen) > MAX_FEATURES:
            raise fetch.HttpError(
                f"{SERVER}: the clip holds more buildings than the limit MAX_FEATURES = {MAX_FEATURES}; "
                "import a narrower clip"
            )
        return count, parsed

    return inspect


class CuzkBuildingsProvider:
    provider_id = PROVIDER_ID
    # T-156 B2: the scheme and the one allow-listed host, for the client's re-import confirmation.
    server = f"{ALLOWED_SCHEMES[0]}://{ALLOWED_HOSTS[0]}"
    title = TITLE
    description = DESCRIPTION
    kinds = frozenset({SourceKind.BUILDINGS})
    licence = LICENCE
    attribution = ATTRIBUTION
    format_id = FORMAT_ID
    attribute_scheme = "none"  # the buildings need no subclass scheme: the storeys are an attribute
    surface_model = False
    snapshot = True  # the source embeds the features it fetched: an open reads them, never fetches (T-156 A2)

    def normalise_query(self, query: Mapping[str, Any]) -> dict[str, Any]:
        check_keys(query, QUERY_FIELDS)
        return {"clip": clip_to_query(clip_from_query(query, DEFAULT_BUFFER_M))}

    def _plan(self, query: Mapping[str, Any]):
        context = provider_context()
        clip = clip_from_query(query, DEFAULT_BUFFER_M)
        polygon = clip_in_crs(context.clip_polygon(clip), context.project_crs, HORIZONTAL_CRS)
        boxes = tiling.grid(polygon.bounds, BOX_EDGE_M, polygon)
        return clip, polygon, boxes

    def inspect(self, query: Mapping[str, Any]) -> InspectReport:
        clip, polygon, boxes = self._plan(query)
        kind = provider_context().kind
        if kind is not None and kind not in self.kinds:
            raise ValueError(f"{TITLE} supplies buildings, not {kind.value}")
        requests = _check_requests(boxes)
        return InspectReport(
            format_id=FORMAT_ID,
            kind=SourceKind.BUILDINGS,
            declared_crs=HORIZONTAL_CRS,
            extent=tuple(float(v) for v in polygon.bounds),
            counts={"boxes": len(boxes), "requests": requests},
            suggested=ImportSettings(
                horizontal_crs=HORIZONTAL_CRS,
                coordinate_order=COORDINATE_ORDER,
                clip=clip,
                floors_attribute=FLOORS,
            ),
            licence_hint=LICENCE,
            **reported(
                [
                    warned(
                        "cuzk.buildings_boxes",
                        boxes=len(boxes),
                        edge=BOX_EDGE_M,
                        requests=requests,
                        full_at=FULL_AT,
                        splits=wfs.MAX_SPLITS,
                    ),
                    warned("cuzk.buildings_shared_server"),
                    warned("cuzk.buildings_heights"),
                    warned("cuzk.buildings_description"),
                ]
            ),
        )

    def fetch(
        self, query: Mapping[str, Any], cache_dir: Path, token: CancelToken | None = None
    ) -> list[Path]:
        with _FETCH_LOCK:
            return self._fetch(query, cache_dir, token)

    def _fetch(
        self, query: Mapping[str, Any], cache_dir: Path, token: CancelToken | None = None
    ) -> list[Path]:
        from coypu_io_gis.vector.inspire_bu import COUNT_LINES, SKIP_PREFIX, count_line
        from coypu_io_gis.vector.packed import unpack_raws

        context = provider_context()
        _clip, _polygon, boxes = self._plan(query)
        _check_requests(boxes)
        cache = provider_cache.ProviderCache(Path(cache_dir))
        budget = fetch.FetchBudget(max_requests=fetch.MAX_REQUESTS_PER_FETCH, max_bytes=fetch.MAX_FETCH_BYTES)
        session = fetch.new_session(fetch.user_agent("CUZK buildings"))
        seen: set[str] = set()  # the distinct buildings of every answer so far, counted as each is parsed
        answers: list[tuple[Path, ParsedFile]] = []
        try:
            for box in boxes:
                answers.extend(
                    wfs.fetch_gml_leaves(
                        session,
                        cache,
                        PROVIDER_ID,
                        ENDPOINT,
                        TYPE_NAMES,
                        SRS,
                        box,
                        check=_check_url,
                        budget=budget,
                        server=SERVER,
                        sleep=lambda seconds: _sleep(seconds, token),
                        token=token,
                        full_at=FULL_AT,
                        inspect=_inspector(box, seen),
                        refresh=context.refresh,
                    )
                )
        finally:
            session.close()
        features: dict[str, dict[str, Any]] = {}
        totals: dict[str, int] = {}  # each counted line, summed over the answers
        notes: dict[str, MessageRef] = {}  # the reader's other messages by English, each once, for every box
        for _path, parsed in answers:
            own_lines: set[str] = set()
            for counted, count in parsed.counts.items():
                if counted.startswith(SKIP_PREFIX) or counted in COUNT_LINES:
                    totals[counted] = totals.get(counted, 0) + count
                    own_lines.add(count_line(counted, count).message)
            for message in parsed.messages:
                if message.message not in own_lines:
                    notes.setdefault(message.message, message)
            for raw in unpack_raws(parsed.packed):
                # first seen wins: a building in two boxes is kept as the first box gave it
                key = KEY_PREFIX + raw.key
                if key not in features:
                    features[key] = _feature(raw)
        for counted, total in totals.items():
            line = count_line(counted, total)
            notes[line.message] = line
        for message in notes.values():
            fetch_note(message)
        name = _write(cache, boxes, list(features.values()))
        cache.touch([name])
        cache.evict(protect=[name])
        return [cache.path(name)]


def cuzk_buildings_provider() -> CuzkBuildingsProvider:
    return CuzkBuildingsProvider()
