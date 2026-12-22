"""The ČÚZK cadastral parcels provider (T-259): parcel boundaries and numbers from the INSPIRE CP WFS.

One GetFeature per window asks `cp:CadastralParcel` in EPSG:5514, as GML 3.2, for windows of at most 1 km²
(`BOX_EDGE_M`) over the corridor's envelope. The probe of 2026-12-21 found the service answer whole parcels,
not parcels cut at the window, each with its `gml:id`, and with positions east first: a parcel in two windows
comes twice, and is kept once, the first window's copy. An answer of `FULL_AT` parcels is taken as cut off,
so its window is halved (`wfs.fetch_gml_leaves`). More than `MAX_PARCELS` distinct parcels refuse the fetch
with the count, before the next request: a parcel list is never cut silently.

The parcels of a fetch are written as one `.parcels` JSON file, which `CuzkParcelsReader` turns into base-map
records (ADR 0009's keys): each ring a closed polyline on the layer `parcels`, keyed
`cuzk-parcels:<reference>#p<j>r<k>`, and the parcel's number (its label, else the last part of its national
reference) a text at its reference point on the layer `parcel_numbers`, keyed
`cuzk-parcels:<reference>#number`. The heights are zero, so the records drape on the terrain. `parcel_table`
reads the records back into parcels for the checks report's "Parcels" table (T-259): number, cadastral zone
(the code before the dash of the national reference) and outline.

Network access is https only, to `services.cuzk.gov.cz` and its subdomains, checked before every request. One
fetch runs at a time (a module lock). The data is CC BY 4.0 (`sources/terms.py`)."""

from __future__ import annotations

import hashlib
import json
import os
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import numpy as np

from coypu_document import cache as provider_cache
from coypu_io_gis.message_keys import MESSAGES
from coypu_io_gis.providers import check_keys, clip_from_query, clip_in_crs, clip_to_query, fetch, tiling, wfs
from coypu_io_gis.sources.registry import CrsTransform, ImportedObject, InspectReport
from coypu_io_gis.sources.runner import fetch_note, provider_context
from coypu_io_gis.sources.terms import CUZK_CADASTRE_LICENCE, CUZK_PARCELS_ATTRIBUTION
from coypu_io_gis.sources.warned import reported, warned
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import keyed, render
from coypu_model.basemap import BaseMapLayer, BaseMapPolyline, BaseMapText
from coypu_model.sources import ImportSettings, SourceKind

PROVIDER_ID = "cuzk-parcels-wfs"
TITLE = "ČÚZK cadastral parcels (INSPIRE)"
ENDPOINT = "https://services.cuzk.gov.cz/wfs/inspire-cp-wfs.asp"
ALLOWED_SCHEMES: tuple[str, ...] = ("https",)
ALLOWED_HOSTS: tuple[str, ...] = ("services.cuzk.gov.cz",)  # this host and its subdomains
SERVER = "ČÚZK cadastral parcels WFS"
TYPE_NAMES = "cp:CadastralParcel"
SRS = "urn:ogc:def:crs:EPSG::5514"
HORIZONTAL_CRS = "EPSG:5514"
BOX_EDGE_M = 1000.0  # a window of at most 1 km² (T-259)
FULL_AT = 5000  # an answer of this many parcels is taken as cut off, and its window is halved
MAX_PARCELS = 20_000  # the distinct parcels one fetch keeps at most; more refuse the fetch (T-259)
MAX_ANSWER_BYTES = 256 * 1024 * 1024
MAX_PARCEL_VERTICES = 2_000_000  # every vertex of a fetch
DEFAULT_BUFFER_M = 250.0
QUERY_FIELDS = ("clip",)
FORMAT_ID = "cuzk-parcels"
FILE_FORMAT = "cuzk-parcels"
FILE_VERSION = 1
SUFFIX = ".parcels"
KEY_PREFIX = "cuzk-parcels:"
NUMBER_SUFFIX = "#number"
BOUNDARY_LAYER = "parcels"
NUMBER_LAYER = "parcel_numbers"
BOUNDARY_COLOUR = (255, 196, 0)
NUMBER_COLOUR = (255, 236, 160)
NUMBER_HEIGHT_M = 2.0  # a parcel number 2 m high: 2 mm on a 1:1000 plan
MAX_FILE_BYTES = 512 * 1024 * 1024
MAX_TEXT = 64
TEST_SERVICE = "COYPU_TEST_CADASTRE_SERVICE"
"""The test-only hook (T-259): the base URL of a synthetic service on the loopback host, whose `/wfs` then
stands for the parcels WFS (and `/wms` for the cadastral map, `imagery/wms.py`). Unset or empty, nothing
changes."""
TEST_HOSTS: tuple[str, ...] = ("127.0.0.1", "localhost")
GML_NS = "http://www.opengis.net/gml/3.2"
XLINK_TITLE = "{http://www.w3.org/1999/xlink}title"
_FETCH_LOCK = threading.Lock()


def use_test_service(url: str | None) -> None:
    """Point the parcels at the synthetic WFS `url` and allow that loopback host over http. A value that is
    not a bare `http://` URL on the loopback host is refused with a ValueError of the variable's name and the
    value. None or an empty text changes nothing."""
    global ENDPOINT, ALLOWED_SCHEMES, ALLOWED_HOSTS
    if not url:
        return
    parts = urlsplit(url)
    if (
        parts.scheme != "http"
        or parts.hostname not in TEST_HOSTS
        or parts.username is not None
        or parts.path.strip("/")
        or parts.query
        or parts.fragment
    ):
        raise ValueError(TEST_SERVICE, url)
    ENDPOINT = f"{url.rstrip('/')}/wfs"
    ALLOWED_SCHEMES = tuple(dict.fromkeys((*ALLOWED_SCHEMES, "http")))
    ALLOWED_HOSTS = tuple(dict.fromkeys((str(parts.hostname), *ALLOWED_HOSTS)))


use_test_service(os.environ.get(TEST_SERVICE))  # test-only: read once, when the backend starts


def _sleep(seconds: float, token: CancelToken | None = None) -> None:
    fetch.pause(seconds, token)


def _check_url(url: str) -> str:
    return fetch.check_url(
        url,
        schemes=ALLOWED_SCHEMES,
        hosts=ALLOWED_HOSTS,
        what="ČÚZK cadastral parcels",
        host_reason="not a ČÚZK host",
    )


@dataclass(frozen=True)
class Parcel:
    """One cadastral parcel of an answer: its `gml:id`, national reference, number, zone code and name,
    declared area [m²], reference point (E, N) and polygons (each its rings, exterior first, (n, 2) E, N)."""

    gml_id: str
    reference: str
    number: str
    zone: str
    zone_name: str
    area_m2: float | None
    point: tuple[float, float] | None
    polygons: tuple[tuple[np.ndarray, ...], ...]


def parcel_number(label: str | None, reference: str) -> str:
    """The number printed on a parcel: its label, else the part of the national reference after its last
    dash."""
    if label and label.strip():
        return label.strip()[:MAX_TEXT]
    return reference.rsplit("-", 1)[-1][:MAX_TEXT]


def zone_of(reference: str) -> str:
    """The cadastral zone's code: the part of the national reference before its first dash."""
    return reference.split("-", 1)[0] if "-" in reference else ""


def _text(element: Any, name: str) -> str | None:
    from coypu_io_gis.vector.gml import local_name

    for child in element:
        if local_name(child.tag) == name:
            return (child.text or "").strip() or None
    return None


def _child(element: Any, name: str) -> Any | None:
    from coypu_io_gis.vector.gml import local_name

    for child in element:
        if local_name(child.tag) == name:
            return child
    return None


def parse_answer(path: Path, vertices: list[int] | None = None) -> list[Parcel]:
    """The parcels of one GML 3.2 answer, parsed with defusedxml (no DTD). A feature without an id, a
    reference or a readable polygon is skipped. Raises a keyed `ValueError` for a document that is not a
    feature collection, names a CRS other than EPSG:5514, or passes the vertex limit."""
    from coypu_io_gis.vector import gml
    from coypu_io_gis.vector.packed import epsg_code

    safe_et, common = gml.xml_modules()
    path = Path(path)
    if path.stat().st_size > MAX_ANSWER_BYTES:
        raise keyed(MESSAGES, "parcels.answer_too_large", limit=MAX_ANSWER_BYTES)
    try:
        root = safe_et.parse(str(path), forbid_dtd=True).getroot()
    except (common.DefusedXmlException, safe_et.ParseError) as exc:
        raise keyed(MESSAGES, "parcels.answer_unreadable", reason=gml.refusal(exc, common)) from exc
    if gml.local_name(root.tag) != "FeatureCollection":
        raise keyed(MESSAGES, "parcels.not_features")
    counted = vertices if vertices is not None else [0]
    budget = gml.Budget()
    names: set[str] = set()  # the srsNames checked so far
    found: list[Parcel] = []
    for element in root.iter():
        if gml.local_name(element.tag) != "CadastralParcel":
            continue
        for node in element.iter():
            name = node.get("srsName")
            if name is not None and name not in names:
                if epsg_code(name) != HORIZONTAL_CRS:
                    raise keyed(MESSAGES, "parcels.answer_crs", crs=name[:80], expected=HORIZONTAL_CRS)
                names.add(name)
        gml_id = gml.id_of(element)
        reference = _text(element, "nationalCadastralReference")
        if not gml_id or not reference or gml.id_over_limit(gml_id) or len(reference) > MAX_TEXT:
            continue
        geometry = _child(element, "geometry")
        if geometry is None:
            continue
        budget.total = 0
        rings, _malformed, _degenerate = gml.polygons(geometry, budget, set(), default=2)
        polygons = tuple(tuple(np.ascontiguousarray(ring[:, :2]) for ring in polygon) for polygon in rings)
        if not polygons:
            continue
        counted[0] += sum(len(ring) for polygon in polygons for ring in polygon)
        if counted[0] > MAX_PARCEL_VERTICES:
            raise keyed(MESSAGES, "parcels.too_many_vertices", limit=MAX_PARCEL_VERTICES)
        area_text = _text(element, "areaValue")
        try:
            area = float(area_text) if area_text is not None else None
        except ValueError:
            area = None
        point = None
        reference_point = _child(element, "referencePoint")
        if reference_point is not None:
            for node in reference_point.iter():
                if gml.local_name(node.tag) == "pos":
                    try:
                        values = [float(v) for v in (node.text or "").split()]
                    except ValueError:
                        values = []
                    if len(values) >= 2 and all(np.isfinite(values[:2])):
                        point = (values[0], values[1])
        zone_name = ""
        zoning = _child(element, "zoning")
        if zoning is not None:
            zone_name = (zoning.get(XLINK_TITLE) or "").strip()[:MAX_TEXT]
        found.append(
            Parcel(
                gml_id=gml_id,
                reference=reference,
                number=parcel_number(_text(element, "label"), reference),
                zone=zone_of(reference),
                zone_name=zone_name,
                area_m2=area if area is not None and np.isfinite(area) else None,
                point=point,
                polygons=polygons,
            )
        )
    return found


def _document(parcels: Sequence[Parcel]) -> dict[str, Any]:
    return {
        "format": FILE_FORMAT,
        "version": FILE_VERSION,
        "crs": HORIZONTAL_CRS,
        "parcels": [
            {
                "id": parcel.gml_id,
                "reference": parcel.reference,
                "number": parcel.number,
                "zone": parcel.zone,
                "zone_name": parcel.zone_name,
                "area_m2": parcel.area_m2,
                "point": None if parcel.point is None else list(parcel.point),
                "polygons": [[ring.tolist() for ring in polygon] for polygon in parcel.polygons],
            }
            for parcel in parcels
        ],
    }


def _write(cache: provider_cache.ProviderCache, boxes: list, parcels: Sequence[Parcel]) -> str:
    key = hashlib.sha256(json.dumps([PROVIDER_ID, TYPE_NAMES, boxes]).encode("utf-8")).hexdigest()
    name = f"parcels/{key}{SUFFIX}"
    body = json.dumps(_document(parcels), ensure_ascii=False, allow_nan=False).encode("utf-8")
    wfs.write_atomic(cache.path(name), body)
    cache.record(name, url=ENDPOINT)
    return name


class CuzkParcelsProvider:
    provider_id = PROVIDER_ID
    server = f"{ALLOWED_SCHEMES[0]}://{ALLOWED_HOSTS[0]}"
    title = TITLE
    description = MESSAGES["parcels.description"]
    kinds = frozenset({SourceKind.BASEMAP})
    licence = CUZK_CADASTRE_LICENCE
    attribution = CUZK_PARCELS_ATTRIBUTION
    format_id = FORMAT_ID
    surface_model = False
    snapshot = True  # the source embeds the parcels it fetched: an open reads them, never fetches

    def normalise_query(self, query: Mapping[str, Any]) -> dict[str, Any]:
        check_keys(query, QUERY_FIELDS)
        return {"clip": clip_to_query(clip_from_query(query, DEFAULT_BUFFER_M))}

    def _plan(self, query: Mapping[str, Any]):
        context = provider_context()
        if context.project_crs.epsg != 5514:
            raise keyed(
                MESSAGES, "wms.project_crs", label=TITLE, crs=HORIZONTAL_CRS, project=context.project_crs.name
            )
        clip = clip_from_query(query, DEFAULT_BUFFER_M)
        polygon = clip_in_crs(context.clip_polygon(clip), context.project_crs, HORIZONTAL_CRS)
        boxes = tiling.grid(polygon.bounds, BOX_EDGE_M, polygon)
        if len(boxes) > fetch.MAX_REQUESTS_PER_FETCH:
            raise keyed(
                MESSAGES,
                "parcels.too_many_windows",
                windows=len(boxes),
                edge=BOX_EDGE_M,
                limit=fetch.MAX_REQUESTS_PER_FETCH,
            )
        return clip, polygon, boxes

    def inspect(self, query: Mapping[str, Any]) -> InspectReport:
        clip, polygon, boxes = self._plan(query)
        return InspectReport(
            format_id=FORMAT_ID,
            kind=SourceKind.BASEMAP,
            declared_crs=HORIZONTAL_CRS,
            extent=tuple(float(v) for v in polygon.bounds),
            counts={"windows": len(boxes)},
            suggested=ImportSettings(horizontal_crs=HORIZONTAL_CRS, clip=clip, height_mode="drape"),
            licence_hint=CUZK_CADASTRE_LICENCE,
            **reported(
                [
                    warned("parcels.windows", windows=len(boxes), edge=BOX_EDGE_M, limit=MAX_PARCELS),
                    warned("parcels.description"),
                ]
            ),
        )

    def fetch(
        self, query: Mapping[str, Any], cache_dir: Path, token: CancelToken | None = None
    ) -> list[Path]:
        with _FETCH_LOCK:
            return self._fetch(query, cache_dir, token)

    def _fetch(self, query: Mapping[str, Any], cache_dir: Path, token: CancelToken | None) -> list[Path]:
        context = provider_context()
        _clip, _polygon, boxes = self._plan(query)
        cache = provider_cache.ProviderCache(Path(cache_dir))
        budget = fetch.FetchBudget(max_requests=fetch.MAX_REQUESTS_PER_FETCH, max_bytes=fetch.MAX_FETCH_BYTES)
        session = fetch.new_session(fetch.user_agent("CUZK parcels"))
        seen: dict[str, Parcel] = {}  # first seen wins: a parcel in two windows is kept as the first gave it
        vertices = [0]

        def inspect(path: Path) -> tuple[int, list[Parcel]]:
            parcels = parse_answer(path, vertices)
            for parcel in parcels:
                seen.setdefault(parcel.gml_id, parcel)
            if len(seen) > MAX_PARCELS:
                raise fetch.HttpError(
                    render(MESSAGES, "parcels.too_many", {"server": SERVER, "limit": MAX_PARCELS})
                )
            return len(parcels), parcels

        try:
            for box in boxes:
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
                    inspect=inspect,
                    refresh=context.refresh,
                )
        finally:
            session.close()
        parcels = sorted(seen.values(), key=lambda parcel: parcel.reference)
        fetch_note(warned("parcels.fetched", parcels=len(parcels), windows=len(boxes)))
        name = _write(cache, boxes, parcels)
        cache.touch([name])
        cache.evict(protect=[name])
        return [cache.path(name)]


def cuzk_parcels_provider() -> CuzkParcelsProvider:
    return CuzkParcelsProvider()


# --- the reader ---------------------------------------------------------------------------------------------


def _load(path: Path) -> list[Mapping[str, Any]]:
    path = Path(path)
    if path.stat().st_size > MAX_FILE_BYTES:
        raise keyed(MESSAGES, "parcels.file_unreadable", name=path.name)
    try:
        data = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise keyed(MESSAGES, "parcels.file_unreadable", name=path.name) from exc
    if not isinstance(data, dict) or data.get("format") != FILE_FORMAT or data.get("crs") != HORIZONTAL_CRS:
        raise keyed(MESSAGES, "parcels.file_unreadable", name=path.name)
    if data.get("version") != FILE_VERSION or not isinstance(data.get("parcels"), list):
        raise keyed(MESSAGES, "parcels.file_version", name=path.name)
    return data["parcels"]


def _ring(raw: Any) -> np.ndarray | None:
    try:
        ring = np.asarray(raw, dtype=np.float64)
    except (TypeError, ValueError):
        return None
    if ring.ndim != 2 or ring.shape[1] != 2 or len(ring) < 3 or not bool(np.isfinite(ring).all()):
        return None
    return ring


def _digest(*parts: bytes) -> str:
    sha = hashlib.sha256()
    for part in parts:
        sha.update(len(part).to_bytes(8, "little"))
        sha.update(part)
    return sha.hexdigest()


class CuzkParcelsReader:
    """The `.parcels` file of a fetch as base-map records: boundaries and numbers (module docstring)."""

    format_id = FORMAT_ID
    kinds = frozenset({SourceKind.BASEMAP})
    suffixes = (SUFFIX,)
    native_order = "EN"
    READING_VERSION = 1
    UNREAD_SETTINGS = (
        "surface_model",
        "height_attribute",
        "floors_attribute",
        "near_band_m",
        "tree_spacing_m",
        "height_mode",
        "flat_height_m",
        "hidden_layers",
        "opacity",
    )

    def sniff(self, path: Path) -> bool:
        try:
            with Path(path).open("rb") as handle:
                head = handle.read(4096)
        except OSError:
            return False
        return f'"{FILE_FORMAT}"'.encode() in head

    def inspect(self, path: Path) -> InspectReport:
        parcels = _load(path)
        return InspectReport(
            format_id=FORMAT_ID,
            kind=SourceKind.BASEMAP,
            declared_crs=HORIZONTAL_CRS,
            extent=None,
            counts={"parcels": len(parcels)},
            suggested=ImportSettings(horizontal_crs=HORIZONTAL_CRS, height_mode="drape"),
            licence_hint=CUZK_CADASTRE_LICENCE,
            **reported([]),
        )

    def read(
        self, path: Path, settings: ImportSettings, transform: CrsTransform, clip_polygon: object | None
    ) -> list[ImportedObject]:
        del settings, clip_polygon  # the fetch chose the parcels: a parcel is kept whole, never cut
        if transform.project_crs.epsg != 5514:
            raise keyed(
                MESSAGES,
                "wms.project_crs",
                label=TITLE,
                crs=HORIZONTAL_CRS,
                project=transform.project_crs.name,
            )
        objects: list[ImportedObject] = []
        used: set[str] = set()
        for raw in _load(path):
            if not isinstance(raw, dict):
                continue
            reference = raw.get("reference")
            number = raw.get("number")
            if not isinstance(reference, str) or not reference or len(reference) > MAX_TEXT:
                continue
            if not isinstance(number, str) or len(number) > MAX_TEXT:
                number = parcel_number(None, reference)
            key = KEY_PREFIX + reference
            for j, polygon in enumerate(raw.get("polygons") or ()):
                for k, ring_raw in enumerate(polygon if isinstance(polygon, list) else ()):
                    ring = _ring(ring_raw)
                    if ring is None:
                        continue
                    closed = np.vstack([ring, ring[:1]]) if not np.array_equal(ring[0], ring[-1]) else ring
                    points = np.zeros((len(closed), 3), dtype=np.float64)
                    points[:, :2] = closed
                    payload = BaseMapPolyline(BOUNDARY_LAYER, BOUNDARY_COLOUR, np.ascontiguousarray(points))
                    content = _digest(b"line", BOUNDARY_LAYER.encode(), points.tobytes())
                    objects.append(ImportedObject(f"{key}#p{j}r{k}", content, payload))
                    used.add(BOUNDARY_LAYER)
            point = raw.get("point")
            if isinstance(point, list) and len(point) == 2:
                anchor = np.array([*point, 0.0], dtype=np.float64)
                if bool(np.isfinite(anchor).all()) and number:
                    payload_text = BaseMapText(
                        NUMBER_LAYER, NUMBER_COLOUR, anchor, number, NUMBER_HEIGHT_M, 0.0
                    )
                    content = _digest(
                        b"text", NUMBER_LAYER.encode(), anchor.tobytes(), number.encode("utf-8")
                    )
                    objects.append(ImportedObject(key + NUMBER_SUFFIX, content, payload_text))
                    used.add(NUMBER_LAYER)
        for name, colour in ((BOUNDARY_LAYER, BOUNDARY_COLOUR), (NUMBER_LAYER, NUMBER_COLOUR)):
            if name in used:
                content = _digest(b"layer", name.encode(), bytes(colour))
                objects.append(
                    ImportedObject(f"{KEY_PREFIX}layer:{name}", content, BaseMapLayer(name, colour))
                )
        return objects


# --- the parcels table --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ParcelOutline:
    """One parcel as the checks report reads it back from a source's records: its key (the national
    reference), its number, its zone code and its rings (each (n, 2) E, N), exterior and holes alike, to be
    composed by the even-odd rule."""

    reference: str
    number: str
    zone: str
    rings: tuple[np.ndarray, ...]


def parcel_outlines(objects: Mapping[str, object]) -> list[ParcelOutline]:
    """The parcels of a `cuzk-parcels` source's records, by key: the rings of each parcel and its number. A
    record that is not one of this reader's is ignored."""
    rings: dict[str, list[np.ndarray]] = {}
    numbers: dict[str, str] = {}
    for key, payload in objects.items():
        if not key.startswith(KEY_PREFIX):
            continue
        reference, _sep, part = key[len(KEY_PREFIX) :].partition("#")
        if isinstance(payload, BaseMapPolyline) and part.startswith("p"):
            rings.setdefault(reference, []).append(np.ascontiguousarray(payload.points[:, :2]))
        elif isinstance(payload, BaseMapText) and "#" + part == NUMBER_SUFFIX:
            numbers[reference] = payload.text
    return [
        ParcelOutline(
            reference,
            numbers.get(reference, parcel_number(None, reference)),
            zone_of(reference),
            tuple(found),
        )
        for reference, found in sorted(rings.items())
    ]


def is_parcels_source(format_id: str) -> bool:
    return format_id == FORMAT_ID
