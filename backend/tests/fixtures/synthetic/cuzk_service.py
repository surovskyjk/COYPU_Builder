"""The ČÚZK sheet service of the provider tests: a local feed, its sheets, and the helpers that build them."""

from __future__ import annotations

import hashlib
import io
import threading
import time
import zipfile
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import laspy
import numpy as np

from coypu_builder.domain.crs import ProjectCRS
from coypu_builder.io.gis.cuzk_atom import (
    CuzkDataset,
)
from fixtures.synthetic.terrain import sample_irregular


@dataclass
class Route:
    body: bytes
    etag: str | None = '"v1"'
    last_modified: str | None = "Mon, 19 Jan 2026 12:40:46 GMT"
    content_type: str = "application/octet-stream"
    get_body: bytes | None = None  # served on GET instead of `body` (HEAD still describes `body`)
    redirect: str | None = None  # answer 302 with this Location
    head_status: int | None = None  # answer HEAD with this status
    get_status: int | None = None  # answer GET with this status (HEAD still succeeds)


@dataclass
class Seen:
    method: str
    path: str
    headers: dict[str, str]
    status: int = 0


@dataclass
class State:
    routes: dict[str, Route] = field(default_factory=dict)
    log: list[Seen] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)
    active: int = 0
    max_active: int = 0
    delay: float = 0.0
    fail_next: dict[str, list[int]] = field(default_factory=dict)
    cut_once: set[str] = field(default_factory=set)

    def requests(self, method: str | None = None, path: str | None = None) -> list[Seen]:
        return [r for r in self.log if (method is None or r.method == method) and path in (None, r.path)]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:
        self._handle()

    def do_HEAD(self) -> None:
        self._handle()

    def _handle(self) -> None:
        state: State = self.server.state
        self._released = False
        seen = Seen(self.command, self.path, {k.lower(): v for k, v in self.headers.items()})
        with state.lock:
            state.log.append(seen)
            state.active += 1
            state.max_active = max(state.max_active, state.active)
        try:
            seen.status = self._serve(state, seen)
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            self._release()

    def _release(self) -> None:
        """Count this request as finished just before its last byte leaves, so the client cannot start the
        next one while the server still counts this one as active."""
        if not self._released:
            self._released = True
            with self.server.state.lock:
                self.server.state.active -= 1

    def _reply(self, status: int, headers: dict[str, str], body: bytes = b"", cut: bool = False) -> int:
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        if self.command == "HEAD" or not body:
            self._release()
            self.end_headers()
            return status
        self.end_headers()
        state: State = self.server.state
        limit = len(body) // 2 if cut else len(body)
        for start in range(0, limit, 4096):
            if start + 4096 >= limit:
                self._release()
            self.wfile.write(body[start : min(start + 4096, limit)])
            self.wfile.flush()
            if state.delay and start + 4096 < limit:
                time.sleep(state.delay)
        return status

    def _serve(self, state: State, seen: Seen) -> int:
        with state.lock:
            queued = state.fail_next.get(self.path)
            status = queued.pop(0) if queued else None
        if status is not None:
            return self._reply(status, {"Content-Length": "0"})
        route = state.routes.get(self.path)
        if route is None:
            return self._reply(404, {"Content-Length": "0"})
        if route.redirect:
            return self._reply(302, {"Location": route.redirect, "Content-Length": "0"})
        forced = route.head_status if self.command == "HEAD" else route.get_status
        if forced:
            return self._reply(forced, {"Content-Length": "0"})
        base: dict[str, str] = {"Accept-Ranges": "bytes", "Content-Type": route.content_type}
        if route.etag:
            base["ETag"] = route.etag
        if route.last_modified:
            base["Last-Modified"] = route.last_modified
        if route.etag and seen.headers.get("if-none-match") == route.etag:
            return self._reply(304, base)
        body = route.get_body if (route.get_body is not None and self.command == "GET") else route.body
        total = len(body)
        range_header = seen.headers.get("range")
        if range_header and seen.headers.get("if-range", route.etag) == route.etag:
            start = int(range_header.removeprefix("bytes=").split("-")[0])
            if start >= total:
                return self._reply(416, {**base, "Content-Range": f"bytes */{total}", "Content-Length": "0"})
            headers = {
                **base,
                "Content-Range": f"bytes {start}-{total - 1}/{total}",
                "Content-Length": str(total - start),
            }
            return self._reply(206, headers, body[start:])
        cut = self.command == "GET" and self.path in state.cut_once
        if cut:
            state.cut_once.discard(self.path)
        return self._reply(200, {**base, "Content-Length": str(total)}, body, cut=cut)


def _entry_xml(ident: str, title: str, feed_url: str, polygon: str, updated: str) -> str:
    return f"""  <entry>
    <id>{feed_url}</id>
    <title>{title}</title>
    <updated>{updated}</updated>
    <link href="{feed_url}" rel="alternate" title="dataset feed" type="application/atom+xml" />
    <inspire_dls:spatial_dataset_identifier_code>{ident}</inspire_dls:spatial_dataset_identifier_code>
    <georss:polygon>{polygon}</georss:polygon>
  </entry>
"""


def _service_feed(entries: list[str]) -> bytes:
    return (
        "<?xml version='1.0' encoding='UTF-8'?>\n"
        '<feed xmlns:georss="http://www.georss.org/georss" '
        'xmlns:inspire_dls="http://inspire.ec.europa.eu/schemas/inspire_dls/1.0" '
        'xmlns="http://www.w3.org/2005/Atom">\n  <title>synthetic service</title>\n'
        + "".join(entries)
        + "</feed>\n"
    ).encode()


def _dataset_feed(file_url: str, length: int, polygon: str) -> bytes:
    return f"""<?xml version='1.0' encoding='UTF-8'?>
<feed xmlns:georss="http://www.georss.org/georss" xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>{file_url}</id>
    <title>synthetic</title>
    <updated>2026-01-19T13:40:46+02:00</updated>
    <link href="{file_url}" length="{length}" rel="alternate" type="application/vnd.laszip" />
    <georss:polygon>{polygon}</georss:polygon>
  </entry>
</feed>
""".encode()


KROVAK = ProjectCRS("EPSG:5514")


SHEET_BOX = (-747100.0, -1025700.0, -745900.0, -1024300.0)


HALF = (SHEET_BOX[0] + SHEET_BOX[2]) / 2.0


SHEET_BOXES = {
    "TESTA1": (SHEET_BOX[0], SHEET_BOX[1], HALF, SHEET_BOX[3]),
    "TESTB1": (HALF, SHEET_BOX[1], SHEET_BOX[2], SHEET_BOX[3]),
}


CLIP_BOX = (-747000.0, -1025600.0, -746000.0, -1024400.0)  # across both sheets


BBOX_QUERY = {
    "clip": {"type": "bbox", **dict(zip(("min_e", "min_n", "max_e", "max_n"), CLIP_BOX, strict=True))}
}


def _write_laz(path: Path, points: np.ndarray) -> Path:
    header = laspy.LasHeader(point_format=6, version="1.4")
    header.scales = [1e-6] * 3
    header.offsets = [float(np.round(points[:, 0].mean())), float(np.round(points[:, 1].mean())), 150.0]
    las = laspy.LasData(header)
    las.x, las.y, las.z = points[:, 0], points[:, 1], points[:, 2]
    las.classification = np.full(len(points), 8, dtype=np.uint8)
    las.write(path)
    return path


def _sheet_points(code: str, seed: int, bump: float = 0.0) -> np.ndarray:
    box = SHEET_BOXES[code]
    cloud = sample_irregular(box, 8.0, seed=seed)
    cloud[:, 2] += bump
    return cloud


def _laz_zip(tmp: Path, code: str, seed: int = 1, bump: float = 0.0) -> bytes:
    """A ČÚZK-style sheet: a ZIP holding `<code>.laz`."""
    laz = _write_laz(tmp / f"{code}.laz", _sheet_points(code, seed, bump))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        archive.write(laz, arcname=f"{code}.laz")
    laz.unlink()
    return buffer.getvalue()


def _outline(box) -> str:
    """georss:polygon text (latitude first) of an S-JTSK box."""
    min_e, min_n, max_e, max_n = box
    e = np.array([min_e, max_e, max_e, min_e, min_e])
    n = np.array([min_n, min_n, max_n, max_n, min_n])
    lon, lat = KROVAK.to_wgs84(e, n)
    return " ".join(f"{float(la)!r} {float(lo)!r}" for lo, la in zip(lon, lat, strict=True))


def _publish(state: State, bodies: dict[str, bytes], dataset: CuzkDataset = CuzkDataset.DMR5G) -> None:
    entries = []
    for code, body in bodies.items():
        polygon = _outline(SHEET_BOXES[code])
        feed_path, file_path = f"/{dataset.value}/feeds/{code}.xml", f"/{dataset.value}/files/{code}.zip"
        entries.append(
            _entry_xml(
                f"CZ-00025712-CUZK_{dataset.value}_{code}",
                f"Synthetic - mapový list: Sheet {code}",
                state.base + feed_path,
                polygon,
                "2026-01-19T13:40:46+02:00",
            )
        )
        state.routes[feed_path] = Route(
            _dataset_feed(state.base + file_path, len(body), polygon),
            etag=f'"feed-{code}-{hashlib.md5(body).hexdigest()[:8]}"',
        )
        state.routes[file_path] = Route(body, etag=f'"{code}-{hashlib.md5(body).hexdigest()[:8]}"')
    state.routes[f"/{dataset.value}.xml"] = Route(_service_feed(entries), etag=f'"service-{dataset.value}"')


def _file_gets(state: State) -> list:
    return [r for r in state.requests("GET") if "/files/" in r.path]
