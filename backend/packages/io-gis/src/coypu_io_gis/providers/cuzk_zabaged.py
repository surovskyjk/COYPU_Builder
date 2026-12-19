"""The ČÚZK ZABAGED provider (T-154 A): vegetation and water from the national base map, over its WFS.

The WFS serves EPSG:5514 only. The probe of 2026-12-06 confirmed the GeoJSON order: a position is
(E, N), with negative values (the project's sign rule then changes nothing), and the file carries a legacy
`crs` member that names EPSG:5514. The service's attribute names are not in one case: `FID_ZBG` in one type,
`fid_zbg` in another, so the provider writes every name upper-cased. Each feature gets `zabaged_type` (the
WFS type's local name) and the id `zabaged:<type>:<FID_ZBG>`, and the features of a fetch are written, once
each, as one GeoJSON file per type that has features (every type when all are empty), which the ordinary
GeoJSON reader then reads under the `zabaged` scheme (`coypu_model/context.py`).

Network access is https only, to `ALLOWED_HOSTS` alone. One fetch runs at a time (a module lock), because the
imports run in worker threads and the server is shared. The data is CC BY 4.0, attributed
"© ČÚZK, ZABAGED®, CC BY 4.0".
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from coypu_document import cache as provider_cache
from coypu_io_gis.message_keys import MESSAGES as GIS_MESSAGES
from coypu_io_gis.providers import check_keys, clip_from_query, clip_in_crs, clip_to_query, fetch, tiling, wfs
from coypu_io_gis.sources.registry import InspectReport
from coypu_io_gis.sources.runner import fetch_note, provider_context
from coypu_io_gis.sources.warned import reported, warned
from coypu_kernel.cancel import CancelToken
from coypu_model.context import ZABAGED_FID, ZABAGED_SCHEME, ZABAGED_TYPE, zabaged_attributes
from coypu_model.sources import ImportSettings, SourceKind

PROVIDER_ID = "cuzk-zabaged"
TITLE = "ČÚZK ZABAGED"
DESCRIPTION = GIS_MESSAGES["zabaged.description"]
ENDPOINT = "https://ags.cuzk.gov.cz/arcgis/services/ZABAGED_POLOHOPIS/MapServer/WFSServer"
ALLOWED_SCHEMES: tuple[str, ...] = ("https",)
ALLOWED_HOSTS: tuple[str, ...] = ("ags.cuzk.gov.cz",)  # this host and its subdomains: the ZABAGED WFS (T-154)
SERVER = "ČÚZK ZABAGED WFS"
SRS = "urn:ogc:def:crs:EPSG::5514"
HORIZONTAL_CRS = "EPSG:5514"
COORDINATE_ORDER = "EN"  # the probe's order: a GeoJSON position is (E, N)
TYPE_PREFIX = "ZABAGED_POLOHOPIS:"
BOX_EDGE_M = 4000.0
DEFAULT_BUFFER_M = 250.0
QUERY_FIELDS = ("clip",)
FORMAT_ID = "geojson"
LICENCE = "CC BY 4.0"
ATTRIBUTION = "© ČÚZK, ZABAGED®, CC BY 4.0"
VEGETATION_TYPES = (
    "Lesní_půda_se_stromy",
    "Lesní_půda_se_stromy_kategorizovaná__plocha_",
    "Lesní_půda_s_křovinatým_porostem",
    "Významný_nebo_osamělý_strom__lesík",
    "Liniová_vegetace",
)
WATER_TYPES = ("Vodní_plocha", "Vodní_tok")
_FETCH_LOCK = threading.Lock()  # one fetch at a time: the imports run in worker threads


def _sleep(seconds: float, token: CancelToken | None = None) -> None:
    fetch.pause(seconds, token)


def _check_url(url: str) -> str:
    return fetch.check_url(
        url,
        schemes=ALLOWED_SCHEMES,
        hosts=ALLOWED_HOSTS,
        what="ČÚZK ZABAGED",
        host_reason="not a ČÚZK ZABAGED host",
    )


def _types_for(kind: SourceKind | None) -> tuple[str, ...]:
    if kind is SourceKind.VEGETATION:
        return VEGETATION_TYPES
    if kind is SourceKind.WATER:
        return WATER_TYPES
    return (*VEGETATION_TYPES, *WATER_TYPES)


def _check_requests(boxes: list, types: tuple[str, ...]) -> int:
    """One request per box and type is the least a fetch sends, and a full box is halved on top.
    A plan whose least count exceeds the fetch limit is refused here, before any download."""
    needed = len(boxes) * len(types)
    if needed > fetch.MAX_REQUESTS_PER_FETCH:
        raise ValueError(
            f"the clip needs {needed} requests ({len(boxes)} boxes of {BOX_EDGE_M:g} m for {len(types)} "
            f"types), more than the limit of {fetch.MAX_REQUESTS_PER_FETCH} requests a fetch; "
            "use a smaller clip"
        )
    return needed


def _too_many_requests(boxes: list, needed: Mapping[SourceKind, int]) -> str:
    asked = ", ".join(f"{count} requests for {kind.value}" for kind, count in needed.items())
    return (
        f"the clip needs {asked} ({len(boxes)} boxes of {BOX_EDGE_M:g} m), more than the limit of "
        f"{fetch.MAX_REQUESTS_PER_FETCH} requests a fetch; use a smaller clip"
    )


def _record(raw: Mapping[str, Any], local: str) -> dict[str, Any] | None:
    """One WFS feature as the file the reader takes: its key, its type and its upper-cased attributes."""
    properties = raw.get("properties")
    upper = {str(name).upper(): value for name, value in (properties or {}).items() if value is not None}
    fid = str(upper.get(ZABAGED_FID, "")).strip()
    if not fid:
        return None
    attributes: dict[str, Any] = {**upper, ZABAGED_TYPE: local}
    attributes.update(zabaged_attributes(local, attributes))
    return {
        "type": "Feature",
        "id": f"zabaged:{local}:{fid}",
        "geometry": raw.get("geometry"),
        "properties": attributes,
    }


def _write_features(cache: provider_cache.ProviderCache, local: str, boxes: list, features: list) -> str:
    key = hashlib.sha256(json.dumps([PROVIDER_ID, local, boxes], ensure_ascii=False).encode("utf-8"))
    name = f"features/{key.hexdigest()}.geojson"
    document = {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": HORIZONTAL_CRS}},
        "features": features,
    }
    body = json.dumps(document, ensure_ascii=False, allow_nan=False).encode("utf-8")
    wfs.write_atomic(cache.path(name), body)
    cache.record(name, url=f"{ENDPOINT}?typeNames={TYPE_PREFIX}{local}")
    return name


class CuzkZabagedProvider:
    provider_id = PROVIDER_ID
    # T-156 B2: the scheme and the one allow-listed host, for the client's re-import confirmation.
    server = f"{ALLOWED_SCHEMES[0]}://{ALLOWED_HOSTS[0]}"
    title = TITLE
    description = DESCRIPTION
    kinds = frozenset({SourceKind.VEGETATION, SourceKind.WATER})
    licence = LICENCE
    attribution = ATTRIBUTION
    format_id = FORMAT_ID
    attribute_scheme = ZABAGED_SCHEME  # the reader's features are classified by the ZABAGED table
    snapshot = True  # the source embeds the pages it fetched: an open reads them and never fetches (T-156 A2)
    surface_model = False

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
        """The plan for the kind the import asks for. With no kind, each kind's count is given, and the plan
        is refused only when neither kind fits the request limit."""
        clip, polygon, boxes = self._plan(query)
        kind = provider_context().kind
        if kind is not None and kind not in self.kinds:
            raise ValueError(f"{TITLE} supplies vegetation and water, not {kind.value}")
        kinds = (kind,) if kind is not None else (SourceKind.VEGETATION, SourceKind.WATER)
        needed = {each: len(boxes) * len(_types_for(each)) for each in kinds}
        limit = fetch.MAX_REQUESTS_PER_FETCH
        if all(count > limit for count in needed.values()):
            raise ValueError(_too_many_requests(boxes, needed))
        counts: dict[str, int] = {"boxes": len(boxes)}
        if kind is None:
            counts.update({f"requests_{each.value}": needed[each] for each in kinds})
        else:
            counts["requests"] = needed[kind]
        return InspectReport(
            format_id=FORMAT_ID,
            kind=SourceKind.VEGETATION if kind is None else kind,
            declared_crs=HORIZONTAL_CRS,
            extent=tuple(float(v) for v in polygon.bounds),
            counts=counts,
            suggested=ImportSettings(
                horizontal_crs=HORIZONTAL_CRS,
                coordinate_order=COORDINATE_ORDER,
                clip=clip,
            ),
            licence_hint=LICENCE,
            **reported(
                [
                    *(
                        warned(
                            "zabaged.requests" if needed[each] <= limit else "zabaged.requests_over_limit",
                            kind=each.value,
                            boxes=len(boxes),
                            edge=BOX_EDGE_M,
                            types=len(_types_for(each)),
                            requests=needed[each],
                            limit=limit,
                        )
                        for each in kinds
                    ),
                    warned("zabaged.one_request", splits=wfs.MAX_SPLITS),
                    warned("zabaged.description"),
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
        context = provider_context()
        _clip, polygon, boxes = self._plan(query)
        types = _types_for(context.kind)
        _check_requests(boxes, types)
        directory = Path(cache_dir)
        cache = provider_cache.ProviderCache(directory)
        budget = fetch.FetchBudget(max_requests=fetch.MAX_REQUESTS_PER_FETCH, max_bytes=fetch.MAX_FETCH_BYTES)
        session = fetch.new_session(fetch.user_agent("CUZK ZABAGED"))
        found: dict[str, list[dict[str, Any]]] = {}
        try:
            for local in types:
                seen: dict[str, dict[str, Any]] = {}
                refused = 0
                for box in boxes:
                    for raw in wfs.fetch_box(
                        session,
                        cache,
                        PROVIDER_ID,
                        ENDPOINT,
                        TYPE_PREFIX + local,
                        SRS,
                        box,
                        check=_check_url,
                        budget=budget,
                        server=SERVER,
                        sleep=lambda seconds: _sleep(seconds, token),
                        token=token,
                        refresh=context.refresh,
                    ):
                        record = _record(raw, local)
                        if record is None:
                            refused += 1
                        else:
                            seen.setdefault(record["id"], record)
                if refused:
                    fetch_note(warned("zabaged.no_fid", count=refused, layer=local))
                found[local] = list(seen.values())
        finally:
            session.close()
        # a type with no features writes no file, unless every type is empty
        filled = [local for local in types if found[local]] or list(types)
        names = [_write_features(cache, local, boxes, found[local]) for local in filled]
        cache.touch(names)
        cache.evict(protect=names)
        return [cache.path(name) for name in names]


def cuzk_zabaged_provider() -> CuzkZabagedProvider:
    return CuzkZabagedProvider()
