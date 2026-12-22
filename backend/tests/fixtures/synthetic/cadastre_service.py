"""A synthetic cadastre on the loopback host (T-259): a WMS of its parcel lines and a WFS of its parcels.

The cadastre is a grid of rectangular parcels, `CELL_E` by `CELL_N` metres, in EPSG:5514, numbered by their
cell, in the cadastral zone `ZONE`, plus any parcels a test adds (`Parcel`, rings exterior first). Nothing in
it is real. `synthetic_cadastre_service()` runs it for as long as its `with` block:

- `/wms` answers GetCapabilities (WMS 1.3.0, the layers of the ČÚZK cadastral map with their scale ranges,
  EPSG:5514, PNG, at most 4096 px) and GetMap: a transparent PNG with the parcel boundaries in `LINE_COLOUR`,
  `LINE_PX` pixels wide, and a dot at each parcel's label point for `parcelni_cisla`. The BBOX is read east
  first, as the live service reads it, so a north-first BBOX draws nothing.
- `/wfs` answers GetFeature for `cp:CadastralParcel` with a BBOX: a GML 3.2 feature collection of every
  parcel the box meets, whole, as the live service answers.

Its `url` is the value of the test-only hook `COYPU_TEST_CADASTRE_SERVICE`. `State` records every request and
can fail GetMap, or name another host in the capabilities. Run as a script it writes its URL to a file and
serves until that file is gone, a stop file is written or its lifetime ends
(`tools/write_cadastre_sample.py`)."""

from __future__ import annotations

import argparse
import io
import math
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

CELL_E = 60.0
CELL_N = 40.0
ZONE = "600001"
ZONE_NAME = "Synthetic zone"
LINE_COLOUR = (255, 230, 0)
LINE_PX = 3
MAX_SIDE = 4096
LAYERS = (
    # name, title, max scale
    ("hranice_parcel", "Hranice parcel", 5000.0),
    ("parcelni_cisla", "Parcelní čísla", 2000.0),
    ("POL_BUDOV", "Polygony hlavních staveb", 5000.0),
)


@dataclass(frozen=True)
class Parcel:
    """A parcel: its id, label, national reference, rings (exterior first, each of (E, N) pairs) and label
    point."""

    gml_id: str
    label: str
    reference: str
    rings: tuple[tuple[tuple[float, float], ...], ...]
    point: tuple[float, float]

    def bounds(self) -> tuple[float, float, float, float]:
        es = [p[0] for p in self.rings[0]]
        ns = [p[1] for p in self.rings[0]]
        return min(es), min(ns), max(es), max(ns)


def grid_parcel(i: int, j: int) -> Parcel:
    """The grid parcel of cell (i, j): E from i·CELL_E, N from j·CELL_N."""
    e0, n0 = i * CELL_E, j * CELL_N
    e1, n1 = e0 + CELL_E, n0 + CELL_N
    ring = ((e0, n0), (e1, n0), (e1, n1), (e0, n1), (e0, n0))
    label = f"{abs(i) % 10000}/{abs(j) % 1000}"
    return Parcel(f"CP.{i}.{j}", label, f"{ZONE}-{label}", (ring,), (e0 + CELL_E / 2, n0 + CELL_N / 2))


@dataclass
class Seen:
    path: str
    query: dict[str, str]


@dataclass
class State:
    url: str = ""
    grid: bool = True
    extra: list[Parcel] = field(default_factory=list)
    log: list[Seen] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)
    getmap_status: int | None = None  # answer GetMap with this status and no body
    getmap_endpoint: str | None = None  # the GetMap address the capabilities name instead of this service's

    def requests(self, request: str) -> list[Seen]:
        with self.lock:
            return [seen for seen in self.log if seen.query.get("REQUEST", "").lower() == request.lower()]

    def parcels_in(self, box: tuple[float, float, float, float]) -> list[Parcel]:
        e0, n0, e1, n1 = box
        found: list[Parcel] = []
        if self.grid:
            for i in range(math.floor(e0 / CELL_E), math.ceil(e1 / CELL_E)):
                for j in range(math.floor(n0 / CELL_N), math.ceil(n1 / CELL_N)):
                    found.append(grid_parcel(i, j))
        for parcel in self.extra:
            b = parcel.bounds()
            if b[0] <= e1 and b[2] >= e0 and b[1] <= n1 and b[3] >= n0:
                found.append(parcel)
        return found


def capabilities(state: State) -> bytes:
    endpoint = state.getmap_endpoint or f"{state.url}/wms?"
    layers = "".join(
        f"<Layer queryable='0'><Name>{name}</Name><Title>{title}</Title>"
        f"<MinScaleDenominator>0</MinScaleDenominator><MaxScaleDenominator>{high:g}</MaxScaleDenominator></Layer>"
        for name, title, high in LAYERS
    )
    text = (
        "<?xml version='1.0' encoding='UTF-8'?>"
        "<WMS_Capabilities version='1.3.0' xmlns='http://www.opengis.net/wms' "
        "xmlns:xlink='http://www.w3.org/1999/xlink'>"
        "<Service><Name>WMS</Name><Title>Synthetic cadastre</Title>"
        f"<MaxWidth>{MAX_SIDE}</MaxWidth><MaxHeight>{MAX_SIDE}</MaxHeight></Service>"
        "<Capability><Request><GetCapabilities><Format>text/xml</Format></GetCapabilities>"
        "<GetMap><Format>image/png</Format><Format>image/jpeg</Format>"
        f"<DCPType><HTTP><Get><OnlineResource xlink:href='{endpoint}'/></Get></HTTP></DCPType></GetMap>"
        "</Request><Exception><Format>XML</Format></Exception>"
        "<Layer><Title>Synthetic cadastral map</Title><CRS>EPSG:5514</CRS><CRS>EPSG:4326</CRS>"
        f"{layers}</Layer></Capability></WMS_Capabilities>"
    )
    return text.encode("utf-8")


def getmap(state: State, query: dict[str, str]) -> bytes:
    from PIL import Image, ImageDraw

    width, height = int(query["WIDTH"]), int(query["HEIGHT"])
    e0, n0, e1, n1 = (float(v) for v in query["BBOX"].split(","))
    names = query.get("LAYERS", "").split(",")
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    def pixel(e: float, n: float) -> tuple[float, float]:
        return (e - e0) / (e1 - e0) * width, (n1 - n) / (n1 - n0) * height

    margin = max(CELL_E, CELL_N)
    for parcel in state.parcels_in((e0 - margin, n0 - margin, e1 + margin, n1 + margin)):
        if "hranice_parcel" in names:
            for ring in parcel.rings:
                draw.line([pixel(*p) for p in ring], fill=(*LINE_COLOUR, 255), width=LINE_PX)
        if "parcelni_cisla" in names:
            x, y = pixel(*parcel.point)
            draw.ellipse((x - 2, y - 2, x + 2, y + 2), fill=(*LINE_COLOUR, 255))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _poslist(ring: tuple[tuple[float, float], ...]) -> str:
    return " ".join(f"{e:.2f} {n:.2f}" for e, n in ring)


def getfeature(state: State, query: dict[str, str]) -> bytes:
    parts = query["BBOX"].split(",")
    box = tuple(float(v) for v in parts[:4])
    members = []
    for parcel in state.parcels_in(box):  # type: ignore[arg-type]
        rings = "".join(
            f"<gml:{'exterior' if k == 0 else 'interior'}><gml:LinearRing><gml:posList>{_poslist(ring)}"
            f"</gml:posList></gml:LinearRing></gml:{'exterior' if k == 0 else 'interior'}>"
            for k, ring in enumerate(parcel.rings)
        )
        members.append(
            f"<member><cp:CadastralParcel gml:id='{parcel.gml_id}'>"
            "<cp:areaValue uom='m2'>0</cp:areaValue>"
            f"<cp:geometry><gml:Polygon gml:id='P.{parcel.gml_id}' srsName='urn:ogc:def:crs:EPSG::5514' "
            f"srsDimension='2'>{rings}</gml:Polygon></cp:geometry>"
            f"<cp:label>{parcel.label}</cp:label>"
            f"<cp:nationalCadastralReference>{parcel.reference}</cp:nationalCadastralReference>"
            f"<cp:referencePoint><gml:Point gml:id='R.{parcel.gml_id}' srsName='urn:ogc:def:crs:EPSG::5514' "
            f"srsDimension='2'><gml:pos>{parcel.point[0]:.2f} {parcel.point[1]:.2f}</gml:pos></gml:Point>"
            "</cp:referencePoint>"
            f"<cp:zoning xlink:href='https://example.invalid/zone?Id=CZ.{ZONE}' xlink:title='{ZONE_NAME}'/>"
            "</cp:CadastralParcel></member>"
        )
    text = (
        "<?xml version='1.0' encoding='utf-8'?>"
        "<FeatureCollection xmlns='http://www.opengis.net/wfs/2.0' "
        "xmlns:gml='http://www.opengis.net/gml/3.2' "
        "xmlns:cp='http://inspire.ec.europa.eu/schemas/cp/4.0' xmlns:xlink='http://www.w3.org/1999/xlink' "
        f"numberMatched='{len(members)}' numberReturned='{len(members)}'>"
        f"{''.join(members)}</FeatureCollection>"
    )
    return text.encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:
        state: State = self.server.state  # type: ignore[attr-defined]
        parts = urlsplit(self.path)
        query = {key.upper(): values[0] for key, values in parse_qs(parts.query).items()}
        with state.lock:
            state.log.append(Seen(parts.path, query))
        request = query.get("REQUEST", "").lower()
        body: bytes | None = None
        kind = "text/xml"
        if parts.path == "/wms" and request == "getcapabilities":
            body = capabilities(state)
        elif parts.path == "/wms" and request == "getmap":
            if state.getmap_status is not None:
                self.send_response(state.getmap_status)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            body, kind = getmap(state, query), "image/png"
        elif parts.path == "/wfs" and request == "getfeature":
            body, kind = getfeature(state, query), "application/gml+xml; version=3.2"
        if body is None:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@contextmanager
def synthetic_cadastre_service(state: State | None = None) -> Iterator[State]:
    """The service on a free loopback port for as long as the block; `state.url` is its base URL."""
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.daemon_threads = True
    held = state or State()
    held.url = f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.state = held  # type: ignore[attr-defined]
    thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    try:
        yield held
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


def main() -> int:
    parser = argparse.ArgumentParser(description="Serve the synthetic cadastre on the loopback host.")
    parser.add_argument("url_file", type=Path, help="where to write the service's URL")
    parser.add_argument("--stop", type=Path, required=True, help="the service ends once this file exists")
    parser.add_argument("--lifetime-s", type=float, default=3600.0)
    args = parser.parse_args()
    with synthetic_cadastre_service() as state:
        part = args.url_file.with_name(args.url_file.name + ".part")
        part.write_bytes(state.url.encode("ascii"))
        part.replace(args.url_file)
        end = time.monotonic() + args.lifetime_s
        while time.monotonic() < end and not args.stop.exists() and args.url_file.exists():
            time.sleep(0.5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
