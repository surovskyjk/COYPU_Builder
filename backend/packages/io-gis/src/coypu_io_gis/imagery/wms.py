"""A streamed WMS 1.3.0 overlay, and the ČÚZK cadastral map as one, `cuzk-cadastre-wms` (T-259).

The import reads the service's GetCapabilities document once (`WmsProvider.fetch`) and writes a small `.wms`
descriptor into the provider cache: the GetMap endpoint the capabilities name, the CRS, the image format, the
largest image side the service takes, the clip, and the service layers this provider offers, each with its
scale range. Nothing else is downloaded at import. The reader `wms-descriptor` turns the descriptor and the
layers the user chose (`ImportSettings.layers`, by key) into a `WmsSource` payload, and `WmsLayer` asks one
GetMap per window when a window is rendered.

Axis order. The layer is asked in EPSG:5514 with BBOX = min E, min N, max E, max N: the probe of the live
service on 2026-12-21 drew the parcels of a known place with that order and nothing with the north first (the
order the capabilities' own BoundingBox gives for EPSG:5514 too). `getmap_url` pins it.

An overlay. The cadastral map is transparent line work: its layer is an overlay (`overlay = True`), blended
over the composed imagery by its `opacity` (`coypu_kernel.imagery.blend_overlays`), never chosen as a pixel's
first valid layer. A window whose scale (its pixel / 0.28 mm) lies outside the layer's scale range is not
requested: the layer reports `imagery.overlay_out_of_scale` once, with the scale it draws at. Within the
range, only the service layers whose own range holds the window's scale are asked for.

Network access is https only, to `ALLOWED_HOSTS` on `ALLOWED_PORTS`; every URL, the endpoint the capabilities
name and every redirect hop included, is checked before it is requested (`service_client`). At most
`WMS_CONCURRENCY` requests are in flight, a request has a deadline of `RENDER_DEADLINE_S`, a per-host breaker
stops requests while the service is down, and an image is at most `MAX_SIDE_PX` a side. Capabilities are
parsed with `defusedxml`. Each answer is kept in the provider cache under the SHA-256 of the provider id and
the URL, and used without a request for `MAX_AGE_S`.

Pillow and requests are imported when they are first used, as the `gis` extra requires.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

import numpy as np

from coypu_document import cache as provider_cache
from coypu_io_gis.envelope import require
from coypu_io_gis.imagery import cuzk_wmts, service_client
from coypu_io_gis.message_keys import MESSAGES
from coypu_io_gis.providers import check_keys, clip_from_query, clip_to_query, fetch
from coypu_io_gis.sources.registry import CrsTransform, ImportedObject, InspectReport
from coypu_io_gis.sources.runner import fetch_note, provider_context, sha256_file
from coypu_io_gis.sources.terms import CUZK_CADASTRE_ATTRIBUTION, CUZK_CADASTRE_LICENCE, CUZK_CADASTRE_NOTICE
from coypu_io_gis.sources.warned import reported, warned
from coypu_kernel.cancel import CancelToken
from coypu_kernel.imagery import DEFAULT_OVERLAY_OPACITY, Bounds
from coypu_kernel.messages import keyed, render
from coypu_model.sources import ImportSettings, SourceKind
from coypu_protocol.messages import MessageRef

PIXEL_PER_SCALE_M = 0.00028  # the OGC 0.28 mm pixel: a window's scale is its pixel divided by this
MAX_SIDE_PX = 4096  # the most a GetMap asks a side, whatever the service declares
MAX_IMAGE_BYTES = 16 * 1024 * 1024
MAX_CAPABILITIES_BYTES = 8 * 1024 * 1024
MAX_DESCRIPTOR_BYTES = 1024 * 1024
MAX_LAYERS = 32
WMS_CONCURRENCY = 4
CONNECT_TIMEOUT_S = 4.0
READ_TIMEOUT_S = 15.0
RENDER_DEADLINE_S = 15.0  # a request not answered by then degrades at once
MAX_AGE_S = 30 * 86400.0  # a cached answer is used without a request for this long
SCALE_TOLERANCE = 1.0001  # a window at the layer's limit draws: the limit is inclusive
DESCRIPTOR_FORMAT = "wms-descriptor"
DESCRIPTOR_VERSION = 1
DESCRIPTOR_FIELDS = frozenset(
    {
        "format",
        "version",
        "provider_id",
        "label",
        "endpoint",
        "crs",
        "image_format",
        "max_side",
        "clip",
        "layers",
    }
)
LAYER_FIELDS = frozenset({"key", "name", "title", "min_scale", "max_scale", "default"})
GETMAP_DIR = "getmap"
WMS_NS = "{http://www.opengis.net/wms}"
XLINK_HREF = "{http://www.w3.org/1999/xlink}href"
HORIZONTAL_CRS = "EPSG:5514"
DEFAULT_BUFFER_M = 250.0
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")
_KEY = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")
_SLOTS = threading.BoundedSemaphore(WMS_CONCURRENCY)  # process-wide: at most this many GetMaps in flight
_TIMEOUT_S = (CONNECT_TIMEOUT_S, READ_TIMEOUT_S)
_BREAKER_LOCK = threading.Lock()
_BACKOFF_BASE_S = 1.0
_sleep = fetch.pause
_clock = time.monotonic

# --- the cadastral map --------------------------------------------------------------------------------------

CADASTRE_PROVIDER_ID = "cuzk-cadastre-wms"
CADASTRE_CAPABILITIES_URL = (
    "https://services.cuzk.gov.cz/wms/local-km-wms.asp?SERVICE=WMS&REQUEST=GetCapabilities&VERSION=1.3.0"
)
ALLOWED_SCHEMES: tuple[str, ...] = ("https",)
ALLOWED_HOSTS: tuple[str, ...] = ("services.cuzk.gov.cz",)  # exactly this host (T-154 approved it)
ALLOWED_PORTS: tuple[int | None, ...] = (None, 443)
TEST_SERVICE = "COYPU_TEST_CADASTRE_SERVICE"
"""The test-only hook (T-259): the base URL of a synthetic service on the loopback host, whose `/wms` then
stands for the cadastral map's service (and `/wfs` for the parcels, `providers/cuzk_parcels.py`). Unset or
empty, nothing changes."""
TEST_HOSTS: tuple[str, ...] = ("127.0.0.1", "localhost")


@dataclass(frozen=True)
class OfferedLayer:
    """A service layer a provider offers: its stable key (what `ImportSettings.layers` names), the service's
    layer name, its English title, whether it is chosen by default, and the scale range the provider expects
    (the capabilities' own range wins)."""

    key: str
    name: str
    title: str
    default: bool


CADASTRE_LAYERS: tuple[OfferedLayer, ...] = (
    OfferedLayer("parcel_boundaries", "hranice_parcel", "Parcel boundaries", True),
    OfferedLayer("parcel_numbers", "parcelni_cisla", "Parcel numbers", True),
    OfferedLayer("buildings", "POL_BUDOV", "Buildings", False),
)


def use_test_service(url: str | None) -> None:
    """Point the cadastral map at the synthetic WMS `url` and allow that loopback host over http. A value
    that is not a bare `http://` URL on the loopback host is refused with a ValueError of the variable's name
    and the value. None or an empty text changes nothing."""
    global ALLOWED_SCHEMES, ALLOWED_HOSTS, ALLOWED_PORTS, CADASTRE_CAPABILITIES_URL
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
    CADASTRE_CAPABILITIES_URL = f"{url.rstrip('/')}/wms?SERVICE=WMS&REQUEST=GetCapabilities&VERSION=1.3.0"
    ALLOWED_SCHEMES = tuple(dict.fromkeys((*ALLOWED_SCHEMES, "http")))
    ALLOWED_HOSTS = tuple(dict.fromkeys((str(parts.hostname), *ALLOWED_HOSTS)))
    ALLOWED_PORTS = tuple(dict.fromkeys((*ALLOWED_PORTS, parts.port)))


use_test_service(os.environ.get(TEST_SERVICE))  # test-only: read once, when the backend starts


# --- the URL allow-list and the client ----------------------------------------------------------------------


def check_url(url: str) -> str:
    """Only an URL of one of `ALLOWED_SCHEMES` on exactly one of `ALLOWED_HOSTS`, on a port of
    `ALLOWED_PORTS`, without userinfo. Raises a keyed `ValueError`."""

    def refuse(reason: str) -> ValueError:
        return keyed(MESSAGES, "wms.refused_url", url=url[:80], reason=reason)

    if not url.isascii() or any(ch.isspace() or ch == "\\" for ch in url):
        raise refuse("unexpected characters")
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError as exc:
        raise refuse("unparsable") from exc
    if parts.scheme not in ALLOWED_SCHEMES:
        raise refuse("scheme")
    if "@" in parts.netloc or parts.username is not None or parts.password is not None:
        raise refuse("userinfo")
    if port not in ALLOWED_PORTS:
        raise refuse("port")
    if host not in ALLOWED_HOSTS:
        raise refuse("host")
    return url


class _Breaker(service_client.Breaker):
    """The breaker of one WMS host, on this module's clock."""

    label = "the cadastral map"
    shown = "the overlay is not drawn"

    def now(self) -> float:
        return _clock()


_BREAKERS: dict[str, _Breaker] = {}


def _breaker(host: str) -> _Breaker:
    with _BREAKER_LOCK:
        breaker = _BREAKERS.get(host)
        if breaker is None:
            breaker = _BREAKERS[host] = _Breaker()
        return breaker


class _Client(service_client.ServiceClient):
    """The WMS client: this module's allow-list, breakers, back-off, slots and timeouts."""

    label = "the cadastral map"
    agent = "WMS client"

    def _check(self, url: str) -> str:
        return check_url(url)

    def _breaker_of(self, url: str) -> service_client.Breaker:
        return _breaker(service_client.host_of(url))

    def _pause(self, attempt: int) -> None:
        _sleep(_BACKOFF_BASE_S * 2 ** (attempt - 2), self.token)

    def _slots(self) -> threading.BoundedSemaphore:
        return _SLOTS

    def _timeout(self) -> tuple[float, float]:
        return _TIMEOUT_S


def _settle(url: str, reply: service_client.Reply) -> None:
    _breaker(service_client.host_of(url)).succeeded(reply.probe)


# --- the payload --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class WmsSublayer:
    """One service layer asked for: its key, its service name and title, and the scale range it draws in."""

    key: str
    name: str
    title: str
    min_scale: float = 0.0
    max_scale: float = math.inf

    def draws_at(self, scale: float) -> bool:
        return self.min_scale / SCALE_TOLERANCE <= scale <= self.max_scale * SCALE_TOLERANCE


@dataclass(frozen=True)
class WmsSource:
    """The payload of one streamed WMS overlay: the GetMap endpoint, the service layers asked for (in drawing
    order), the CRS, the image format, the largest side, the clip in EPSG:5514 and the provider that keeps
    its cache. Built from a descriptor; nothing here is fetched."""

    provider_id: str
    label: str
    endpoint: str
    layers: tuple[WmsSublayer, ...]
    clip: Bounds
    crs: str = HORIZONTAL_CRS
    image_format: str = "image/png"
    transparent: bool = True
    max_side: int = MAX_SIDE_PX

    @property
    def min_scale(self) -> float:
        return min((layer.min_scale for layer in self.layers), default=0.0)

    @property
    def max_scale(self) -> float:
        return max((layer.max_scale for layer in self.layers), default=math.inf)


def getmap_url(
    source: WmsSource, layers: Sequence[WmsSublayer], bounds: Bounds, width: int, height: int
) -> str:
    """The GetMap URL of `bounds` (min E, min N, max E, max N), WMS 1.3.0, in the source's CRS: the BBOX is
    easting first, as the live service draws it (module docstring)."""
    min_e, min_n, max_e, max_n = bounds
    params = {
        "SERVICE": "WMS",
        "VERSION": "1.3.0",
        "REQUEST": "GetMap",
        "LAYERS": ",".join(layer.name for layer in layers),
        "STYLES": ",".join("" for _layer in layers),
        "CRS": source.crs,
        "BBOX": f"{min_e:.3f},{min_n:.3f},{max_e:.3f},{max_n:.3f}",
        "WIDTH": str(width),
        "HEIGHT": str(height),
        "FORMAT": source.image_format,
        "TRANSPARENT": "TRUE" if source.transparent else "FALSE",
    }
    base = source.endpoint.rstrip("?&")
    separator = "&" if "?" in base else "?"
    return f"{base}{separator}{urlencode(params, safe=',:/')}"


# --- capabilities and the descriptor ------------------------------------------------------------------------


def _xml_root(content: bytes) -> Any:
    defusedxml = require("defusedxml")
    safe_et = require("defusedxml.ElementTree")
    try:
        return safe_et.fromstring(content, forbid_dtd=True)
    except (defusedxml.DefusedXmlException, safe_et.ParseError) as exc:
        raise keyed(MESSAGES, "wms.capabilities_unreadable", reason=str(exc)) from exc


def _scale(text: str | None, default: float) -> float:
    if text is None or not text.strip():
        return default
    try:
        value = float(text)
    except ValueError as exc:
        raise keyed(MESSAGES, "wms.capabilities_number", text=text[:40]) from exc
    if not (math.isfinite(value) and value >= 0.0):
        raise keyed(MESSAGES, "wms.capabilities_number", text=text[:40])
    return value


@dataclass(frozen=True)
class Capabilities:
    """What the import keeps of a GetCapabilities document: the GetMap endpoint, the image formats, the
    largest side, and each named layer's CRSs (its own and its ancestors') and scale range."""

    endpoint: str
    formats: tuple[str, ...]
    max_side: int
    layers: Mapping[str, tuple[frozenset[str], float, float]] = field(default_factory=dict)


def parse_capabilities(content: bytes) -> Capabilities:
    """A WMS 1.3.0 GetCapabilities document. The GetMap endpoint must pass the allow-list, so a document that
    names another host is refused before any GetMap is built. Raises a keyed `ValueError`."""
    root = _xml_root(content)
    if root.tag != WMS_NS + "WMS_Capabilities":
        raise keyed(MESSAGES, "wms.not_capabilities")
    resource = root.find(
        f"{WMS_NS}Capability/{WMS_NS}Request/{WMS_NS}GetMap/{WMS_NS}DCPType/{WMS_NS}HTTP/{WMS_NS}Get/"
        f"{WMS_NS}OnlineResource"
    )
    endpoint = resource.get(XLINK_HREF) if resource is not None else None
    if not endpoint:
        raise keyed(MESSAGES, "wms.no_getmap")
    check_url(endpoint)
    formats = tuple(
        (element.text or "").strip()
        for element in root.findall(f"{WMS_NS}Capability/{WMS_NS}Request/{WMS_NS}GetMap/{WMS_NS}Format")
    )
    side = MAX_SIDE_PX
    for name in ("MaxWidth", "MaxHeight"):
        text = root.findtext(f"{WMS_NS}Service/{WMS_NS}{name}")
        if text and text.strip().isdigit() and int(text) > 0:
            side = min(side, int(text))
    layers: dict[str, tuple[frozenset[str], float, float]] = {}

    def walk(element: Any, crs: frozenset[str], low: float, high: float) -> None:
        own = crs | {(c.text or "").strip() for c in element.findall(WMS_NS + "CRS")}
        low = _scale(element.findtext(WMS_NS + "MinScaleDenominator"), low)
        high = _scale(element.findtext(WMS_NS + "MaxScaleDenominator"), high)
        name = (element.findtext(WMS_NS + "Name") or "").strip()
        if name and len(layers) < 10_000:
            layers[name] = (frozenset(own), low, high)
        for child in element.findall(WMS_NS + "Layer"):
            walk(child, frozenset(own), low, high)

    capability = root.find(WMS_NS + "Capability")
    for top in capability.findall(WMS_NS + "Layer") if capability is not None else ():
        walk(top, frozenset(), 0.0, math.inf)
    return Capabilities(endpoint, formats, side, layers)


def descriptor_layers(capabilities: Capabilities, offered: Sequence[OfferedLayer]) -> list[dict[str, Any]]:
    """The offered layers as the capabilities declare them: each must exist and be offered in EPSG:5514."""
    out: list[dict[str, Any]] = []
    for layer in offered:
        found = capabilities.layers.get(layer.name)
        if found is None:
            raise keyed(MESSAGES, "wms.layer_missing", layer=layer.name)
        crs, low, high = found
        if HORIZONTAL_CRS not in crs:
            raise keyed(MESSAGES, "wms.layer_crs", layer=layer.name, crs=HORIZONTAL_CRS)
        out.append(
            {
                "key": layer.key,
                "name": layer.name,
                "title": layer.title,
                "min_scale": low,
                "max_scale": None if math.isinf(high) else high,
                "default": layer.default,
            }
        )
    return out


def write_descriptor(cache_dir: Path, payload: Mapping[str, Any]) -> Path:
    """The descriptor as LF JSON in `cache_dir`, written atomically. It holds no timestamp, so an unchanged
    service gives an unchanged descriptor and an unchanged content hash."""
    text = json.dumps(payload, ensure_ascii=True, indent=1, sort_keys=True) + "\n"
    path = Path(cache_dir) / f"{payload['provider_id']}.wms"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"~{uuid4().hex[:12]}.tmp")
    try:
        tmp.write_bytes(text.encode("ascii"))
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return path


def _number(value: Any, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise keyed(MESSAGES, "wms.descriptor_field", field=what)
    return float(value)


@dataclass(frozen=True)
class Descriptor:
    provider_id: str
    label: str
    endpoint: str
    image_format: str
    max_side: int
    clip: Bounds
    layers: tuple[tuple[WmsSublayer, bool], ...]  # each offered layer and whether it is a default


def read_descriptor(path: Path) -> Descriptor:
    """The descriptor at `path`, checked field by field: it is data, not trust, and its endpoint must pass
    the allow-list before anything is requested. Raises a keyed `ValueError`."""
    path = Path(path)
    if path.stat().st_size > MAX_DESCRIPTOR_BYTES:
        raise keyed(MESSAGES, "wms.descriptor_unreadable", name=path.name)
    try:
        data = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise keyed(MESSAGES, "wms.descriptor_unreadable", name=path.name) from exc
    if not isinstance(data, dict) or data.get("format") != DESCRIPTOR_FORMAT:
        raise keyed(MESSAGES, "wms.descriptor_unreadable", name=path.name)
    if data.get("version") != DESCRIPTOR_VERSION or set(data) != DESCRIPTOR_FIELDS:
        raise keyed(MESSAGES, "wms.descriptor_version", name=path.name)
    if data["crs"] != HORIZONTAL_CRS:
        raise keyed(MESSAGES, "wms.descriptor_field", field="crs")
    for name in ("provider_id", "label", "endpoint", "image_format"):
        if not isinstance(data[name], str) or not data[name]:
            raise keyed(MESSAGES, "wms.descriptor_field", field=name)
    check_url(data["endpoint"])
    side = data["max_side"]
    if isinstance(side, bool) or not isinstance(side, int) or not 1 <= side <= MAX_SIDE_PX:
        raise keyed(MESSAGES, "wms.descriptor_field", field="max_side")
    clip = data["clip"]
    if not isinstance(clip, list) or len(clip) != 4:
        raise keyed(MESSAGES, "wms.descriptor_field", field="clip")
    box = tuple(_number(v, "clip") for v in clip)
    if not (box[0] < box[2] and box[1] < box[3]):
        raise keyed(MESSAGES, "wms.descriptor_field", field="clip")
    raw_layers = data["layers"]
    if not isinstance(raw_layers, list) or not 1 <= len(raw_layers) <= MAX_LAYERS:
        raise keyed(MESSAGES, "wms.descriptor_field", field="layers")
    layers: list[tuple[WmsSublayer, bool]] = []
    for item in raw_layers:
        if not isinstance(item, dict) or set(item) != LAYER_FIELDS:
            raise keyed(MESSAGES, "wms.descriptor_field", field="layers")
        key, name, title = item["key"], item["name"], item["title"]
        if not (isinstance(key, str) and _KEY.match(key)) or not (
            isinstance(name, str) and _TOKEN.match(name)
        ):
            raise keyed(MESSAGES, "wms.descriptor_field", field="layers")
        if not isinstance(title, str) or not isinstance(item["default"], bool):
            raise keyed(MESSAGES, "wms.descriptor_field", field="layers")
        high = math.inf if item["max_scale"] is None else _number(item["max_scale"], "max_scale")
        layers.append(
            (WmsSublayer(key, name, title, _number(item["min_scale"], "min_scale"), high), item["default"])
        )
    return Descriptor(
        data["provider_id"],
        data["label"],
        data["endpoint"],
        data["image_format"],
        side,
        (box[0], box[1], box[2], box[3]),
        tuple(layers),
    )


def chosen_layers(descriptor: Descriptor, keys: Sequence[str] | None) -> tuple[WmsSublayer, ...]:
    """The descriptor's layers that `keys` names, in the descriptor's order; None chooses its defaults. A key
    the descriptor does not offer is refused."""
    offered = {layer.key: layer for layer, _default in descriptor.layers}
    if keys is None:
        return tuple(layer for layer, default in descriptor.layers if default)
    unknown = [key for key in keys if key not in offered]
    if unknown:
        raise keyed(MESSAGES, "wms.layer_unknown", layer=unknown[0], offered=", ".join(offered))
    wanted = set(keys)
    return tuple(layer for layer, _default in descriptor.layers if layer.key in wanted)


# --- the provider -------------------------------------------------------------------------------------------


def _require_project_crs(epsg: int | None, name: str, label: str) -> None:
    if epsg != 5514:
        raise keyed(MESSAGES, "wms.project_crs", label=label, crs=HORIZONTAL_CRS, project=name)


def _polygon_bounds(polygon: Any) -> Bounds:
    min_e, min_n, max_e, max_n = (float(v) for v in polygon.bounds)
    return (min_e, min_n, max_e, max_n)


class WmsProvider:
    """A WMS overlay as an imagery provider: the capabilities are read at inspect and at fetch, and the fetch
    writes the descriptor. The layers to draw are the import's `layers` setting, by key."""

    kinds = frozenset({SourceKind.IMAGERY})
    format_id = DESCRIPTOR_FORMAT

    def __init__(
        self,
        provider_id: str,
        title: str,
        description: str,
        label: str,
        offered: tuple[OfferedLayer, ...],
        licence: str,
        attribution: str,
        notices: tuple[str, ...],
    ) -> None:
        self.provider_id = provider_id
        self.title = title
        self.description = description
        self.label = label
        self.offered = offered
        self.licence = licence
        self.attribution = attribution
        self.notices = notices

    @property
    def server(self) -> str:
        return f"{ALLOWED_SCHEMES[0]}://{ALLOWED_HOSTS[0]}"

    def capabilities_url(self) -> str:
        return CADASTRE_CAPABILITIES_URL

    def normalise_query(self, query: Any) -> dict[str, Any]:
        check_keys(query, ("clip",))
        return {"clip": clip_to_query(clip_from_query(query, DEFAULT_BUFFER_M))}

    def _capabilities(self, token: CancelToken | None = None) -> Capabilities:
        url = self.capabilities_url()
        with _Client(token) as client:
            reply = client.get(url, limit=MAX_CAPABILITIES_BYTES)
        _settle(url, reply)
        if reply.body is None:
            raise OSError(render(MESSAGES, "wms.capabilities_empty", {"label": self.label}))
        return parse_capabilities(reply.body)

    def _bounds(self, query: Any) -> tuple[Any, Bounds]:
        context = provider_context()
        _require_project_crs(context.project_crs.epsg, context.project_crs.name, self.label)
        clip = clip_from_query(query, DEFAULT_BUFFER_M)
        return clip, _polygon_bounds(context.clip_polygon(clip))

    def inspect(self, query: Any) -> InspectReport:
        clip, bounds = self._bounds(query)
        capabilities = self._capabilities()
        layers = descriptor_layers(capabilities, self.offered)
        defaults = tuple(layer["key"] for layer in layers if layer["default"])
        return InspectReport(
            format_id=DESCRIPTOR_FORMAT,
            kind=SourceKind.IMAGERY,
            declared_crs=HORIZONTAL_CRS,
            extent=bounds,
            counts={f"layer:{layer['key']}": 1 for layer in layers},
            suggested=ImportSettings(horizontal_crs=HORIZONTAL_CRS, clip=clip, layers=defaults),
            licence_hint=self.licence,
            **reported(
                [warned("wms.streamed", label=self.label, scale=_largest_scale(layers)), *self._notes()]
            ),
        )

    def _notes(self) -> list[MessageRef]:
        return [warned("wms.overlay", label=self.label, opacity=round(DEFAULT_OVERLAY_OPACITY * 100))]

    def fetch(self, query: Any, cache_dir: Path, token: CancelToken | None = None) -> list[Path]:
        _clip, bounds = self._bounds(query)
        capabilities = self._capabilities(token)
        if "image/png" not in capabilities.formats:
            raise keyed(MESSAGES, "wms.no_png", label=self.label)
        layers = descriptor_layers(capabilities, self.offered)
        path = write_descriptor(
            Path(cache_dir),
            {
                "format": DESCRIPTOR_FORMAT,
                "version": DESCRIPTOR_VERSION,
                "provider_id": self.provider_id,
                "label": self.label,
                "endpoint": capabilities.endpoint,
                "crs": HORIZONTAL_CRS,
                "image_format": "image/png",
                "max_side": capabilities.max_side,
                "clip": list(bounds),
                "layers": layers,
            },
        )
        fetch_note(warned("wms.capabilities_read", label=self.label, layers=len(layers)))
        return [path]


def _largest_scale(layers: Sequence[Mapping[str, Any]]) -> int:
    highs = [layer["max_scale"] for layer in layers if layer["max_scale"] is not None]
    return round(max(highs)) if highs else 0


def cuzk_cadastre_provider() -> WmsProvider:
    return WmsProvider(
        CADASTRE_PROVIDER_ID,
        "ČÚZK cadastral map (WMS)",
        MESSAGES["wms.cadastre_description"],
        "ČÚZK cadastral map",
        CADASTRE_LAYERS,
        CUZK_CADASTRE_LICENCE,
        CUZK_CADASTRE_ATTRIBUTION,
        (CUZK_CADASTRE_NOTICE,),
    )


# --- the reader ---------------------------------------------------------------------------------------------


class WmsDescriptorReader:
    format_id = DESCRIPTOR_FORMAT
    kinds = frozenset({SourceKind.IMAGERY})
    suffixes = (".wms",)
    native_order = "EN"
    has_layers = True  # `ImportSettings.layers` names the service layers to draw, by key

    def sniff(self, path: Path) -> bool:
        try:
            with Path(path).open("rb") as handle:
                head = handle.read(4096)
        except OSError:
            return False
        return b'"wms-descriptor"' in head

    def inspect(self, path: Path) -> InspectReport:
        descriptor = read_descriptor(path)
        return InspectReport(
            format_id=DESCRIPTOR_FORMAT,
            kind=SourceKind.IMAGERY,
            declared_crs=HORIZONTAL_CRS,
            extent=descriptor.clip,
            counts={f"layer:{layer.key}": 1 for layer, _default in descriptor.layers},
            suggested=ImportSettings(
                horizontal_crs=HORIZONTAL_CRS,
                layers=tuple(layer.key for layer, default in descriptor.layers if default),
            ),
            licence_hint=None,
            **reported([warned("wms.descriptor_streamed", label=descriptor.label)]),
        )

    def read(
        self, path: Path, settings: ImportSettings, transform: CrsTransform, clip_polygon: object | None
    ) -> list[ImportedObject]:
        descriptor = read_descriptor(path)
        _require_project_crs(transform.project_crs.epsg, transform.project_crs.name, descriptor.label)
        layers = chosen_layers(descriptor, settings.layers)
        if not layers:
            raise keyed(MESSAGES, "wms.no_layer", label=descriptor.label)
        clip = descriptor.clip
        if clip_polygon is not None:
            low_e, low_n, high_e, high_n = _polygon_bounds(clip_polygon)
            clip = (max(clip[0], low_e), max(clip[1], low_n), min(clip[2], high_e), min(clip[3], high_n))
            if not (clip[0] < clip[2] and clip[1] < clip[3]):
                raise keyed(MESSAGES, "wms.clip_outside", label=descriptor.label)
        source = WmsSource(
            provider_id=descriptor.provider_id,
            label=descriptor.label,
            endpoint=descriptor.endpoint,
            layers=layers,
            clip=clip,
            image_format=descriptor.image_format,
            max_side=descriptor.max_side,
        )
        keys = "+".join(layer.key for layer in layers)
        digest = hashlib.sha256(f"{sha256_file(path)}:{keys}".encode()).hexdigest()
        return [ImportedObject(f"{descriptor.provider_id}/{keys}", digest, source)]


# --- the layer ----------------------------------------------------------------------------------------------


def window_scale(bounds: Bounds, size: int) -> float:
    """The scale denominator of a square window of `size` pixels: its pixel over the OGC 0.28 mm pixel."""
    return (bounds[2] - bounds[0]) / size / PIXEL_PER_SCALE_M


def answer_path(provider_id: str, url: str) -> Path:
    """Where the answer to `url` is kept: the provider's cache folder, under the SHA-256 of the provider id
    and the URL."""
    digest = hashlib.sha256(
        json.dumps({"provider": provider_id, "url": url}, sort_keys=True).encode("utf-8")
    ).hexdigest()
    return provider_cache.provider_cache_dir(provider_id) / GETMAP_DIR / digest[:2] / f"{digest}.png"


def _decode(body: bytes, width: int, height: int) -> tuple[np.ndarray, np.ndarray]:
    """(RGB, alpha) of a PNG or JPEG answer of exactly `width` x `height`. A palette's transparency index and
    an alpha channel are kept; an opaque image is alpha 255. Anything else raises `ValueError`."""
    image_module = require("PIL.Image")
    try:
        with image_module.open(io.BytesIO(body)) as image:
            if image.format not in ("PNG", "JPEG") or image.size != (width, height):
                raise ValueError(image.format)
            image.load()
            rgba = np.asarray(image.convert("RGBA"), dtype=np.uint8)
    except ValueError:
        raise
    except Exception as exc:  # a decoder error is a failed request, never a crash
        raise ValueError(type(exc).__name__) from exc
    return np.ascontiguousarray(rgba[..., :3]), np.ascontiguousarray(rgba[..., 3])


class WmsLayer:
    """An overlay over one WMS: construction and `bounds()` touch no network, and `render_rgba` asks one
    GetMap per window (split into windows of at most the service's largest side), through the host's breaker,
    in a worker thread. The constructor's arguments are the contract of T-259; `from_source` builds one from
    a `WmsSource` payload."""

    network_bound = True
    overlay = True

    def __init__(
        self,
        endpoint: str,
        layers: Sequence[WmsSublayer],
        styles: Sequence[str] = (),
        crs: str = HORIZONTAL_CRS,
        format: str = "image/png",
        transparent: bool = True,
        min_scale: float | None = None,
        max_scale: float | None = None,
        *,
        source_id: str = "",
        provider_id: str = CADASTRE_PROVIDER_ID,
        label: str = "the overlay",
        clip: Bounds = (-math.inf, -math.inf, math.inf, math.inf),
        max_side: int = MAX_SIDE_PX,
        opacity: float = DEFAULT_OVERLAY_OPACITY,
    ) -> None:
        del styles  # the default style of each layer is asked: `STYLES` is a list of empty names
        self.source_id = source_id
        self.source = WmsSource(
            provider_id=provider_id,
            label=label,
            endpoint=endpoint,
            layers=tuple(layers),
            clip=clip,
            crs=crs,
            image_format=format,
            transparent=transparent,
            max_side=min(max_side, MAX_SIDE_PX),
        )
        self.min_scale = self.source.min_scale if min_scale is None else min_scale
        self.max_scale = self.source.max_scale if max_scale is None else max_scale
        self.opacity = opacity
        self._warnings: dict[tuple[object, ...], MessageRef] = {}
        self._lock = threading.Lock()

    @classmethod
    def from_source(cls, source_id: str, source: WmsSource) -> WmsLayer:
        return cls(
            source.endpoint,
            source.layers,
            crs=source.crs,
            format=source.image_format,
            transparent=source.transparent,
            source_id=source_id,
            provider_id=source.provider_id,
            label=source.label,
            clip=source.clip,
            max_side=source.max_side,
        )

    @property
    def resolution_m(self) -> float:
        """The finest pixel the layer draws at: it orders nothing (an overlay takes no part in the choice)."""
        low = self.min_scale if self.min_scale > 0.0 else 1.0
        return low * PIXEL_PER_SCALE_M

    def bounds(self) -> Bounds:
        return self.source.clip

    def warning_refs(self) -> tuple[MessageRef, ...]:
        with self._lock:
            refs = tuple(self._warnings.values())
        aggregated = _breaker(service_client.host_of(self.source.endpoint)).warning()
        return refs if aggregated is None else (*refs, MessageRef(key="", message=aggregated))

    def warning_messages(self) -> tuple[str, ...]:
        return tuple(ref.message for ref in self.warning_refs())

    def in_scale(self, bounds: Bounds, size: int) -> bool:
        scale = window_scale(bounds, size)
        return self.min_scale / SCALE_TOLERANCE <= scale <= self.max_scale * SCALE_TOLERANCE

    def render(self, bounds: Bounds, size: int) -> tuple[np.ndarray, np.ndarray]:
        """The overlay as an `ImageryLayer`: its colours, valid where its alpha is at least one half."""
        rgb, alpha = self.render_rgba(bounds, size)
        valid = alpha >= 128
        rgb = rgb.copy()
        rgb[~valid] = 0
        return rgb, valid

    def render_rgba(
        self, bounds: Bounds, size: int, deadline: float | None = None
    ) -> tuple[np.ndarray, np.ndarray]:
        """(RGB, alpha) over the square `bounds`, row 0 north; alpha 0 outside the clip, outside the scale
        range, and where a request failed. `deadline` (monotonic) bounds the requests; None gives each render
        `RENDER_DEADLINE_S`."""
        min_e, min_n, max_e, max_n = bounds
        edge = max_e - min_e
        if edge <= 0.0 or abs((max_n - min_n) - edge) > 1e-9 * edge or size <= 0:
            return np.zeros((max(size, 0), max(size, 0), 3), np.uint8), np.zeros(
                (max(size, 0),) * 2, np.uint8
            )
        window = self.render_window(bounds, size, size, deadline)
        return window.rgb, window.alpha

    def render_window(
        self, bounds: Bounds, width: int, height: int, deadline: float | None = None
    ) -> WindowRender:
        """The overlay over `bounds` at `width` x `height` pixels, row 0 north (a plan sheet's box, T-259):
        its colours and alpha, how many of its requests failed, and whether it lay outside the scale range
        (then nothing is requested). The pixels need not be square; the scale is read from the east axis."""
        min_e, min_n, max_e, max_n = bounds
        rgb = np.zeros((height, width, 3), dtype=np.uint8)
        alpha = np.zeros((height, width), dtype=np.uint8)
        if max_e <= min_e or max_n <= min_n or width <= 0 or height <= 0:
            return WindowRender(rgb, alpha, 0, False)
        if cuzk_wmts._clipped(bounds, self.source.clip) is None:
            return WindowRender(rgb, alpha, 0, False)
        pixel_e = (max_e - min_e) / width
        pixel_n = (max_n - min_n) / height
        scale = pixel_e / PIXEL_PER_SCALE_M
        if not self.min_scale / SCALE_TOLERANCE <= scale <= self.max_scale * SCALE_TOLERANCE:
            self._note(
                ("out_of_scale",),
                warned("imagery.overlay_out_of_scale", label=self.source.label, scale=round(self.max_scale)),
            )
            return WindowRender(rgb, alpha, 0, True)
        layers = [layer for layer in self.source.layers if layer.draws_at(scale)]
        if not layers:
            return WindowRender(rgb, alpha, 0, False)
        end = time.monotonic() + RENDER_DEADLINE_S if deadline is None else deadline
        across = max(1, math.ceil(width / self.source.max_side))
        down = max(1, math.ceil(height / self.source.max_side))
        cols = [round(i * width / across) for i in range(across + 1)]
        rows = [round(i * height / down) for i in range(down + 1)]
        missing = 0
        for row in range(down):
            for col in range(across):
                top, bottom, left, right = rows[row], rows[row + 1], cols[col], cols[col + 1]
                window = (
                    min_e + left * pixel_e,
                    max_n - bottom * pixel_n,
                    min_e + right * pixel_e,
                    max_n - top * pixel_n,
                )
                got = self._image(layers, window, right - left, bottom - top, end)
                if got is None:
                    missing += 1
                    continue
                rgb[top:bottom, left:right] = got[0]
                alpha[top:bottom, left:right] = got[1]
        cuzk_wmts._record_missing(missing)
        alpha[~_inside(bounds, width, height, self.source.clip)] = 0
        if missing == 0:
            with self._lock:
                self._warnings.pop(("failed",), None)
        return WindowRender(rgb, alpha, missing, False)

    def _image(
        self, layers: Sequence[WmsSublayer], window: Bounds, width: int, height: int, deadline: float
    ) -> tuple[np.ndarray, np.ndarray] | None:
        url = getmap_url(self.source, layers, window, width, height)
        path = answer_path(self.source.provider_id, url)
        provider_cache.ensure_outside_repository(path.parent)
        cached = _stored(path, width, height)
        if cached is not None and cuzk_wmts._age(path) < MAX_AGE_S:
            return cached
        try:
            with _Client() as client:
                reply = client.get(url, limit=MAX_IMAGE_BYTES, deadline=deadline)
        except service_client.BreakerOpen:
            return cached
        except (OSError, ValueError) as exc:
            if cached is not None:
                return cached
            self._note(
                ("failed",), warned("wms.request_failed", label=self.source.label, reason=_reason(exc))
            )
            return None
        if reply.body is None:
            _settle(url, reply)
            return cached
        try:
            decoded = _decode(reply.body, width, height)
        except ValueError:
            _breaker(service_client.host_of(url)).failed("unusable image", reply.probe)
            if cached is not None:
                return cached
            self._note(
                ("failed",), warned("wms.request_failed", label=self.source.label, reason="unusable image")
            )
            return None
        _settle(url, reply)
        try:
            cuzk_wmts._atomic_write(path, reply.body)
        except OSError:
            pass  # the image is good; only its copy on disk failed
        return decoded

    def _note(self, key: tuple[object, ...], ref: MessageRef) -> None:
        with self._lock:
            if key in self._warnings or len(self._warnings) < 20:
                self._warnings[key] = ref


@dataclass(frozen=True, eq=False)
class WindowRender:
    """One render of an overlay window: (h, w, 3) colours, (h, w) alpha, the requests that failed, and
    whether the window was outside the layer's scale range."""

    rgb: np.ndarray
    alpha: np.ndarray
    missing: int
    out_of_scale: bool


def _inside(bounds: Bounds, width: int, height: int, clip: Bounds) -> np.ndarray:
    """Which pixels of the window have their centre inside the clip box (row 0 is north)."""
    min_e, min_n, max_e, max_n = bounds
    east = min_e + (np.arange(width, dtype=np.float64) + 0.5) * ((max_e - min_e) / width)
    north = max_n - (np.arange(height, dtype=np.float64) + 0.5) * ((max_n - min_n) / height)
    inside_e = (east >= clip[0]) & (east <= clip[2])
    inside_n = (north >= clip[1]) & (north <= clip[3])
    return inside_n[:, None] & inside_e[None, :]


def _stored(path: Path, width: int, height: int) -> tuple[np.ndarray, np.ndarray] | None:
    try:
        body = path.read_bytes()
    except OSError:
        return None
    try:
        return _decode(body, width, height)
    except ValueError:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
        return None


def _reason(exc: BaseException) -> str:
    if isinstance(exc, service_client.Exhausted):
        return exc.reason
    if isinstance(exc, service_client.Deadline):
        return "the render's deadline passed"
    return str(exc)


def layer_for_source(source_id: str, source: WmsSource) -> WmsLayer:
    return WmsLayer.from_source(source_id, source)
