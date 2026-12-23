"""DXF reader for base maps (T-183, D18): the drawn lines, points and texts of a drawing, read by `ezdxf`.

`ezdxf` (MIT licence) is imported lazily, inside the functions that use it, and comes from the optional `gis`
extra. A file is read through `ezdxf.recover`, so a damaged drawing is repaired and each repair is a warning.
A file that carries a DWG signature is refused by name: the DWG format is supported by conversion only.

The entities a base map draws are LINE, LWPOLYLINE, POLYLINE (2D and 3D), ARC, CIRCLE, ELLIPSE, SPLINE, POINT,
TEXT, MTEXT and ATTRIB, with INSERT and MINSERT expanded through their full transform, HATCH (its boundary
paths only) and DIMENSION (through its block). Any other entity is skipped, and the skipped entities are
counted by type. The points of an entity are flattened in the drawing's own plane (an extrusion of +Z); an
arc, circle, ellipse, spline or bulge is flattened to the chord tolerance of the import settings.

Coordinates are drawing units scaled to metres by `$INSUNITS` (or by the setting), and the transform of the
import (`CrsTransform`) then gives the project CRS. The drawing's `x, y` are read as the token pair of
`coypu_io_landxml.dialects` with the reader's native order EN, so a Křovák drawing with positive values gives
E = -x and N = -y, as CLAUDE.md requires for every format.
"""

from __future__ import annotations

import hashlib
import math
import re
import threading
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from importlib import import_module
from pathlib import Path
from typing import Any

import numpy as np

from coypu_io_gis.envelope import GisExtraMissing
from coypu_io_gis.message_keys import MESSAGES
from coypu_io_gis.sources.registry import (
    CrsTransform,
    ImportedObject,
    InspectReport,
    content_digest,
    in_parse_scope,
    parsed_once,
)
from coypu_io_gis.sources.runner import import_kind, note
from coypu_io_gis.sources.warned import reported, warned
from coypu_io_gis.vector.placement import placed, scale_of
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import keyed
from coypu_model.basemap import MAX_TEXT_CHARS, BaseMapLayer, BaseMapPoint, BaseMapPolyline, BaseMapText
from coypu_model.sources import ImportSettings, SourceKind
from coypu_protocol.messages import MessageRef

FORMAT_ID = "dxf"
SUFFIXES = (".dxf",)
MAX_DXF_BYTES = 512 * 1024 * 1024  # the largest file the reader opens
MAX_VERTICES = 5_000_000  # the most polyline vertices a base map keeps, after the clip
MAX_POINTS = 2_000_000
MAX_TEXTS = 200_000
MAX_NESTING = 16  # the deepest a block may be nested in another; the top-level entities are level 0
CHECK_EVERY = 10_000  # entities between two checks of the parse's token
LOAD_POLL_S = 0.05  # how often the wait for ezdxf's load of a drawing looks at the parse's token
DWG_REFUSAL = MESSAGES["dxf.is_dwg"]
DWG_SIGNATURE = re.compile(rb"AC10\d\d")
# The binary DXF format's own file header, which the reader must match to detect a binary file.
BINARY_SIGNATURE = b"AutoCAD Binary DXF"
ASCII_START = re.compile(rb"\s*0\r?\n\s*SECTION")
UNIT_METRES = {1: 0.0254, 2: 0.3048, 4: 0.001, 5: 0.01, 6: 1.0}  # $INSUNITS: inches, feet, mm, cm, metres
UNIT_NAMES = {1: "inches", 2: "feet", 4: "millimetres", 5: "centimetres", 6: "metres"}
READ_TYPES = frozenset(
    {
        "LINE",
        "LWPOLYLINE",
        "POLYLINE",
        "ARC",
        "CIRCLE",
        "ELLIPSE",
        "SPLINE",
        "POINT",
        "TEXT",
        "MTEXT",
        "INSERT",
        "HATCH",
        "DIMENSION",
    }
)
BYLAYER = 256
BYBLOCK = 0
WHITE = (255, 255, 255)
_HEAD_BYTES = 64


def ezdxf_module() -> Any:
    """The `ezdxf` package, imported when a DXF is read: the optional GIS dependency."""
    try:
        return import_module("ezdxf")
    except ImportError as exc:
        raise GisExtraMissing(
            "the 'ezdxf' package is not installed; install the optional GIS dependencies with "
            "`uv sync --extra gis`"
        ) from exc


def is_dxf_head(head: bytes) -> bool:
    """True when the first bytes of a file are a DXF header (binary or ASCII), or a DWG signature, which this
    reader takes so that it can refuse the file by name."""
    if head.startswith(BINARY_SIGNATURE) or DWG_SIGNATURE.match(head[:6]):
        return True
    text = head[:_HEAD_BYTES].lstrip(b"\xef\xbb\xbf")
    return ASCII_START.match(text) is not None


def check_size(path: Path) -> None:
    size = Path(path).stat().st_size
    if size > MAX_DXF_BYTES:
        raise keyed(MESSAGES, "dxf.too_big", name=Path(path).name, size=size, limit=MAX_DXF_BYTES)


def load_drawing(path: Path, messages: list[MessageRef], token: CancelToken | None = None) -> Any:
    """The drawing of `path`, recovered by `ezdxf`. A DWG file is refused by name; repairs are added to
    `messages`. Raises `ValueError` for a file that is not a readable DXF. With a `token`, a cancel or its
    deadline ends the load at once (`_load_on`)."""
    name = Path(path).name
    check_size(path)
    with open(path, "rb") as stream:
        head = stream.read(6)
    if DWG_SIGNATURE.match(head):
        raise keyed(MESSAGES, "dxf.is_dwg")
    ezdxf_module()  # raises GisExtraMissing when the package is not installed
    if in_parse_scope():
        # the inspect and the read of one import parse the file once: the parse is kept by its content
        drawing, repairs = parsed_once(
            ("dxf", content_digest(path)), lambda: _load_on(token, lambda: _recover(path, name))
        )
    else:
        drawing, repairs = _load_on(token, lambda: _recover(path, name))
    if repairs:
        messages.append(warned("dxf.repaired", name=name, repairs=repairs))
    return drawing


def _load_on(token: CancelToken | None, load: Callable[[], Any]) -> Any:
    """`load()`, waited for on `token` (T-163 Part B): `ezdxf` reads a drawing in one call that nothing can
    interrupt, so the call runs on a worker thread and a cancel or the token's deadline ends the wait within
    `LOAD_POLL_S`; the thread's drawing is then dropped when it ends. Without a token, `load()` here."""
    from coypu_io_gis.jobs import check_deadline  # deferred (ADR 0012)

    if token is None:
        return load()
    box: dict[str, Any] = {}

    def work() -> None:
        try:
            box["value"] = load()
        except BaseException as exc:  # handed to the waiting thread, which raises it
            box["error"] = exc

    worker = threading.Thread(target=work, name="dxf-load", daemon=True)
    worker.start()
    while worker.is_alive():
        if token.wait(LOAD_POLL_S):
            check_deadline(token)
    if "error" in box:
        raise box["error"]
    return box["value"]


def _recover(path: Path, name: str) -> tuple[Any, int]:
    """The drawing of `path` and how many repairs it needed. `ezdxf.readfile` reads a sound file. Only a file
    that it refuses (an ezdxf `DXFError`) goes through `ezdxf.recover`, whose repairs are counted."""
    dxf_error = import_module("ezdxf.lldxf.const").DXFError
    try:
        return import_module("ezdxf").readfile(path), 0
    except (OSError, UnicodeError) as exc:
        raise keyed(MESSAGES, "dxf.unreadable", name=name, reason=str(exc)) from None
    except (dxf_error, StopIteration):
        pass
    recover = import_module("ezdxf.recover")
    try:
        drawing, auditor = recover.readfile(path)
    except (dxf_error, OSError, UnicodeError, ValueError) as exc:
        raise keyed(MESSAGES, "dxf.unreadable", name=name, reason=str(exc)) from None
    except (StopIteration, LookupError, AttributeError, TypeError):  # the file ends inside a structure
        raise keyed(MESSAGES, "dxf.cut_off", name=name) from None
    return drawing, len(auditor.fixes)


def drawing_scale(drawing: Any, override: float | None, messages: list[MessageRef], name: str) -> float:
    """Metres per drawing unit: the setting when given, else the drawing's `$INSUNITS`. A drawing with no
    known unit is read as metres, with a warning."""
    if override is not None:
        return float(override)
    code = drawing.header.get("$INSUNITS", 0)
    metres = UNIT_METRES.get(int(code)) if code is not None else None
    if metres is None:
        messages.append(warned("dxf.unknown_unit", name=name, code=str(code)))
        return 1.0
    return metres


def unit_name(drawing: Any) -> str:
    code = int(drawing.header.get("$INSUNITS", 0) or 0)
    return UNIT_NAMES.get(code, "unknown")


def clip_line(points: np.ndarray, polygon: Any) -> list[np.ndarray]:
    """The parts of a polyline inside `polygon`: the whole line when it lies inside, its cut parts when it
    crosses the boundary, none when it lies outside. Heights are kept by interpolating along the line."""
    if polygon is None:
        return [points]
    min_x, min_y, max_x, max_y = polygon.bounds
    if (
        points[:, 0].max() < min_x
        or points[:, 0].min() > max_x
        or points[:, 1].max() < min_y
        or points[:, 1].min() > max_y
    ):
        return []  # wholly outside the polygon's box, so wholly outside the polygon
    from shapely.geometry import LineString, Point

    line = LineString(points[:, :2])
    if polygon.contains(line):
        return [points]
    if not polygon.intersects(line):
        return []
    seg = np.hypot(*np.diff(points[:, :2], axis=0).T)
    cumulative = np.concatenate([[0.0], np.cumsum(seg)])
    cut = polygon.intersection(line)
    parts: list[np.ndarray] = []
    for piece in getattr(cut, "geoms", [cut]):
        if piece.geom_type != "LineString" or len(piece.coords) < 2:
            continue
        xy = np.asarray(piece.coords, dtype=np.float64)
        along = np.array([line.project(Point(x, y)) for x, y in xy])
        z = np.interp(along, cumulative, points[:, 2])
        parts.append(np.column_stack([xy, z]))
    return parts


def inside_mask(polygon: Any, points: np.ndarray) -> np.ndarray:
    """Which rows of an (n, 3) array lie inside `polygon`; every row when there is no polygon."""
    if polygon is None:
        return np.ones(len(points), dtype=bool)
    from shapely import contains_xy

    return np.asarray(contains_xy(polygon, points[:, 0], points[:, 1]), dtype=bool)


def digest(parts: Iterable[bytes]) -> str:
    """The SHA-256 of a record's content, the content hash of ADR 0009's reconciliation."""
    h = hashlib.sha256()
    for part in parts:
        h.update(len(part).to_bytes(8, "little"))
        h.update(part)
    return h.hexdigest()


def _elevation(entity: Any) -> float:
    """The elevation of a 2D polyline: a number for a LWPOLYLINE, the Z of a vector for a POLYLINE."""
    value = entity.dxf.get("elevation", 0.0)
    return float(getattr(value, "z", value))


def apply(matrix: np.ndarray, points: Any) -> np.ndarray:
    """The points, (n, 3) or one (3,), in the row-vector convention of ezdxf's `Matrix44`: x' = x A + t."""
    pts = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    return pts @ matrix[:3, :3] + matrix[3, :3]


def matrix_of(transform: Any) -> np.ndarray:
    """An ezdxf `Matrix44` as a 4 x 4 float64 array, row-vector convention."""
    return np.array([list(row) for row in transform.rows()], dtype=np.float64)


def world_scale(matrix: np.ndarray) -> float:
    """The largest length a unit vector of the local frame is stretched to: metres per local unit."""
    return float(np.linalg.norm(matrix[:3, :3], axis=1).max())


def bulge_points(start: Sequence[float], end: Sequence[float], bulge: float, sagitta: float) -> np.ndarray:
    """The points of the arc of a polyline segment from `start` to `end`, flattened to `sagitta` (in the same
    units as the points). Both ends are included, and the arc runs from `start` to `end`."""
    p1 = np.asarray(start, dtype=np.float64)[:2]
    p2 = np.asarray(end, dtype=np.float64)[:2]
    chord = float(np.hypot(*(p2 - p1)))
    if bulge == 0.0 or chord == 0.0:
        return np.vstack([p1, p2])
    ezdxf_bulge = import_module("ezdxf.math")
    centre, start_angle, end_angle, radius = ezdxf_bulge.bulge_to_arc(tuple(p1), tuple(p2), bulge)
    sweep = (end_angle - start_angle) % (2.0 * math.pi)
    if sweep == 0.0:
        sweep = 2.0 * math.pi
    if radius <= sagitta:
        step = math.pi / 2
    else:
        step = 2.0 * math.acos(1.0 - sagitta / radius)
    count = max(1, math.ceil(sweep / step))
    angles = start_angle + sweep * np.arange(count + 1) / count
    arc = np.column_stack([centre[0] + radius * np.cos(angles), centre[1] + radius * np.sin(angles)])
    if bulge < 0.0:
        arc = arc[::-1]  # the arc of a negative bulge runs clockwise: ezdxf gives it counter-clockwise
    arc[0] = p1
    arc[-1] = p2
    return arc


def flatten_vertices(
    vertices: Sequence[tuple[float, float, float]], closed: bool, sagitta: float
) -> np.ndarray:
    """A polyline of (x, y, bulge) vertices with its bulges flattened, as (n, 2). A closed polyline ends at
    its first vertex again, so that its closing segment is drawn. A polyline with no bulge is taken as it is,
    in one array operation; only a segment with a bulge is flattened on its own."""
    table = np.asarray(vertices, dtype=np.float64).reshape(-1, 3)
    count = len(table)
    segments = count if closed else count - 1
    end = table[0, :2] if closed else table[-1, :2]
    if not np.any(table[:segments, 2] != 0.0):
        return np.vstack([table[:segments, :2], end[np.newaxis, :]])
    pieces: list[np.ndarray] = []
    for index in range(segments):
        x, y, bulge = table[index]
        nx, ny = table[(index + 1) % count, :2]
        if bulge == 0.0:
            pieces.append(table[index : index + 1, :2])
        else:
            pieces.append(bulge_points((x, y), (nx, ny), bulge, sagitta)[:-1])
    pieces.append(end[np.newaxis, :])
    return np.vstack(pieces)


@dataclass(eq=False)
class Pending:
    """One primitive waiting for the CRS transform: its key and what it is, and its points in metres."""

    key: str
    tag: str  # "line", "point" or "text", or a survey tag from `terrain/dxf_survey.py`
    layer: str
    colour: tuple[int, int, int]
    points: np.ndarray
    extra: dict[str, Any] = field(default_factory=dict)


class Batch:
    """The primitives of a drawing, sent through the CRS transform in one call at `flush`.

    One call matters: a Křovák transform decides its sign rule (`coypu_io_landxml.dialects`) from the values
    of the call, so every point of a drawing must go through it together. The points are held until then."""

    def __init__(
        self, transform: CrsTransform, emit: Callable[[Pending, np.ndarray], None], token: CancelToken
    ) -> None:
        self._transform = transform
        self._emit = emit
        self._token = token
        self._items: list[Pending] = []

    def add(self, pending: Pending) -> None:
        self._items.append(pending)

    def flush(self) -> None:
        from coypu_io_gis.jobs import check_deadline  # deferred (ADR 0012)

        if not self._items:
            return
        check_deadline(self._token)
        stacked = np.vstack([item.points for item in self._items])
        projected = self._transform(stacked)
        offset = 0
        items, self._items = self._items, []
        for item in items:
            count = len(item.points)
            self._emit(item, projected[offset : offset + count])
            offset += count


class BaseMapCollector:
    """Turns the transformed primitives of a drawing into base-map objects: clips them, checks the limits, and
    keeps one record per entity (ADR 0009's keys), with one record per layer for its colour. `layers` is the
    walker that knows the drawing's layer table; it is set before the records are asked for."""

    def __init__(self, polygon: Any, scale: float = 1.0) -> None:
        self.polygon = polygon
        self.scale = scale  # of the drawing's move: a text grows with it
        self.layers: Any = None
        self.objects: list[ImportedObject] = []
        self.layers_used: set[str] = set()
        self.vertices = 0
        self.points = 0
        self.texts = 0

    def emit(self, pending: Pending, projected: np.ndarray) -> None:
        if pending.tag == "line":
            self._line(pending, projected)
        elif pending.tag == "point":
            self._point(pending, projected)
        elif pending.tag == "text":
            self._text(pending, projected)

    def _line(self, pending: Pending, projected: np.ndarray) -> None:
        for index, part in enumerate(clip_line(projected, self.polygon)):
            if len(part) < 2:
                continue
            key = pending.key if index == 0 else f"{pending.key}#{index}"
            self.vertices += len(part)
            if self.vertices > MAX_VERTICES:
                raise keyed(MESSAGES, "dxf.too_many_vertices", limit=MAX_VERTICES)
            payload = BaseMapPolyline(pending.layer, pending.colour, np.ascontiguousarray(part))
            content = digest([b"line", pending.layer.encode(), bytes(pending.colour), part.tobytes()])
            self._record(key, content, payload, pending.layer)

    def _point(self, pending: Pending, projected: np.ndarray) -> None:
        if not inside_mask(self.polygon, projected)[0]:
            return
        self.points += 1
        if self.points > MAX_POINTS:
            raise keyed(MESSAGES, "dxf.too_many_points", limit=MAX_POINTS)
        label = pending.extra.get("label")
        payload = BaseMapPoint(pending.layer, pending.colour, projected[0].copy(), label)
        content = digest(
            [
                b"point",
                pending.layer.encode(),
                bytes(pending.colour),
                projected[0].tobytes(),
                str(label).encode(),
            ]
        )
        self._record(pending.key, content, payload, pending.layer)

    def _text(self, pending: Pending, projected: np.ndarray) -> None:
        if not inside_mask(self.polygon, projected[:1])[0]:
            return
        self.texts += 1
        if self.texts > MAX_TEXTS:
            raise keyed(MESSAGES, "dxf.too_many_texts", limit=MAX_TEXTS)
        direction = projected[1] - projected[0]
        rotation = math.degrees(math.atan2(direction[1], direction[0])) if np.hypot(*direction[:2]) else 0.0
        text = str(pending.extra["text"])[:MAX_TEXT_CHARS]
        height = float(pending.extra["height_m"]) * self.scale
        payload = BaseMapText(pending.layer, pending.colour, projected[0].copy(), text, height, rotation)
        content = digest(
            [
                b"text",
                pending.layer.encode(),
                bytes(pending.colour),
                projected[0].tobytes(),
                text.encode("utf-8", "surrogatepass"),
                np.array([height, rotation]).tobytes(),
            ]
        )
        self._record(pending.key, content, payload, pending.layer)

    def _record(self, key: str, content: str, payload: object, layer: str) -> None:
        self.layers_used.add(layer)
        self.objects.append(ImportedObject(key, content, payload))

    def layer_objects(self) -> list[ImportedObject]:
        """One record per layer that has a primitive left after the clip: the layer's colour."""
        found = []
        for name in sorted(self.layers_used):
            colour = self.layers.layer_colour(name)
            found.append(
                ImportedObject(
                    self.layers.layer_key(name),
                    digest([b"layer", name.encode("utf-8", "surrogatepass"), bytes(colour)]),
                    BaseMapLayer(name, colour),
                )
            )
        return found


class Walker:
    """Walks a drawing's entities, expanding blocks, and sends each primitive to a `Batch` in metres."""

    def __init__(
        self,
        drawing: Any,
        settings: ImportSettings,
        batch: Batch,
        token: CancelToken,
        messages: list[MessageRef],
    ) -> None:
        self.drawing = drawing
        self.batch = batch
        self.token = token
        self.messages = messages
        self.layers = None if settings.layers is None else frozenset(settings.layers)
        self.tolerance = settings.arc_tolerance_m
        self.label_attribute = settings.label_attribute
        self.skipped: Counter[str] = Counter()
        self._ticks = 0
        self._layer_colours: dict[str, tuple[int, int, int]] = {}

    def tick(self) -> None:
        from coypu_io_gis.jobs import check_deadline  # deferred (ADR 0012)

        self._ticks += 1
        if self._ticks % CHECK_EVERY == 0:
            check_deadline(self.token)

    def layer_colour(self, name: str) -> tuple[int, int, int]:
        if name not in self._layer_colours:
            colour = WHITE
            try:
                layer = self.drawing.layers.get(name)
            except Exception:  # a layer the table does not hold is white
                layer = None
            if layer is not None:
                rgb = layer.rgb
                if rgb is not None:
                    colour = tuple(int(c) for c in rgb)
                else:
                    index = abs(int(layer.get_color()))
                    if index:
                        colour = tuple(int(c) for c in import_module("ezdxf.colors").aci2rgb(index))
            self._layer_colours[name] = colour
        return self._layer_colours[name]

    def layer_key(self, name: str) -> str:
        try:
            handle = self.drawing.layers.get(name).dxf.get("handle")
        except Exception:
            handle = None
        return str(handle) if handle else f"layer/{name}"

    def run(self, scale: float) -> None:
        root = np.eye(4) * 1.0
        root[:3, :3] *= scale
        root[3, 3] = 1.0
        self.entities(self.drawing.modelspace(), root, None, None, None, (), 0)

    def _key(self, entity: Any, index: int, prefix: str | None) -> str:
        handle = entity.dxf.get("handle")
        name = str(handle) if handle else f"#{index}"
        return name if prefix is None else f"{prefix}/{name}"

    def _layer(self, entity: Any, layer_ctx: str | None) -> str:
        layer = str(entity.dxf.get("layer", "0"))
        if layer == "0" and layer_ctx is not None:
            return layer_ctx
        return layer

    def _colour(
        self, entity: Any, layer: str, colour_ctx: tuple[int, int, int] | None
    ) -> tuple[int, int, int]:
        if entity.dxf.hasattr("true_color"):
            return tuple(int(c) for c in entity.rgb)
        index = int(entity.dxf.get("color", BYLAYER))
        if index == BYLAYER:
            return self.layer_colour(layer)
        if index == BYBLOCK:
            return colour_ctx if colour_ctx is not None else WHITE
        return tuple(int(c) for c in import_module("ezdxf.colors").aci2rgb(index))

    def _add(
        self, key: str, tag: str, layer: str, colour: tuple[int, int, int], points: np.ndarray, extra=None
    ):
        self.batch.add(
            Pending(key, tag, layer, colour, np.ascontiguousarray(points, dtype=np.float64), extra or {})
        )

    def entities(
        self,
        items: Iterable[Any],
        matrix: np.ndarray,
        layer_ctx: str | None,
        colour_ctx: tuple[int, int, int] | None,
        prefix: str | None,
        chain: tuple[str, ...],
        depth: int,
    ) -> None:
        for index, entity in enumerate(items):
            self.tick()
            kind = entity.dxftype()
            layer = self._layer(entity, layer_ctx)
            if self.layers is not None and layer not in self.layers:
                continue
            key = self._key(entity, index, prefix)
            colour = self._colour(entity, layer, colour_ctx)
            self.entity(kind, entity, key, layer, colour, matrix, chain, depth)

    def entity(self, kind, entity, key, layer, colour, matrix, chain, depth) -> None:
        if kind == "LINE":
            start, end = entity.dxf.start, entity.dxf.end
            self._add(key, "line", layer, colour, apply(matrix, [tuple(start), tuple(end)]))
        elif kind in ("ARC", "CIRCLE", "ELLIPSE", "SPLINE"):
            self._curve(entity, kind, key, layer, colour, matrix)
        elif kind == "LWPOLYLINE":
            self._lwpolyline(entity, key, layer, colour, matrix)
        elif kind == "POLYLINE":
            self._polyline(entity, key, layer, colour, matrix)
        elif kind == "POINT":
            self._add(key, "point", layer, colour, apply(matrix, [tuple(entity.dxf.location)]))
        elif kind in ("TEXT", "MTEXT", "ATTRIB"):
            self._text(entity, kind, key, layer, colour, matrix)
        elif kind == "INSERT":
            self._insert(entity, key, layer, colour, matrix, chain, depth)
        elif kind == "HATCH":
            self._hatch(entity, key, layer, colour, matrix)
        elif kind == "DIMENSION":
            self._dimension(entity, key, layer, colour, matrix, chain, depth)
        else:
            self.skipped[kind] += 1

    def _curve(self, entity, kind, key, layer, colour, matrix) -> None:
        sagitta = self.tolerance / world_scale(matrix)
        points = list(entity.flattening(sagitta))  # ezdxf flattens to the sagitta, in WCS
        if len(points) < 2:
            self.skipped[kind] += 1
            return
        local = np.array([[p.x, p.y, p.z] for p in points], dtype=np.float64)
        self._add(key, "line", layer, colour, apply(matrix, local))

    def _lwpolyline(self, entity, key, layer, colour, matrix) -> None:
        # x, y, start width, end width, bulge: the raw points, read as one array (ezdxf's `get_points` formats
        # each point in Python, and the widths are not used)
        table = np.array(list(entity.lwpoints), dtype=np.float64).reshape(-1, 5)
        closed = bool(entity.closed)
        if len(table) < 2:
            self.skipped["LWPOLYLINE"] += 1
            return
        xy = flatten_vertices(table[:, [0, 1, 4]], closed, self.tolerance / world_scale(matrix))
        local = np.column_stack([xy, np.full(len(xy), _elevation(entity))])
        self._add(key, "line", layer, colour, apply(matrix, local))

    def _polyline(self, entity, key, layer, colour, matrix) -> None:
        if entity.is_poly_face_mesh or entity.is_polygon_mesh:
            self.skipped["POLYLINE mesh"] += 1
            return
        vertices = list(entity.vertices)
        if len(vertices) < 2:
            self.skipped["POLYLINE"] += 1
            return
        closed = bool(entity.is_closed)
        if entity.is_3d_polyline:
            local = np.array([[v.dxf.location.x, v.dxf.location.y, v.dxf.location.z] for v in vertices])
            if closed:
                local = np.vstack([local, local[:1]])
        else:
            elevation = _elevation(entity)
            bulged = [(v.dxf.location.x, v.dxf.location.y, float(v.dxf.get("bulge", 0.0))) for v in vertices]
            xy = flatten_vertices(bulged, closed, self.tolerance / world_scale(matrix))
            local = np.column_stack([xy, np.full(len(xy), elevation)])
        self._add(key, "line", layer, colour, apply(matrix, local))

    def _text(self, entity, kind, key, layer, colour, matrix) -> None:
        if kind == "ATTRIB" and int(entity.dxf.get("flags", 0)) & 1:
            return  # an invisible attribute is not drawn
        if kind == "MTEXT":
            text = entity.plain_text()
            height = float(entity.dxf.get("char_height", 1.0))
        else:
            text = str(entity.dxf.get("text", ""))
            height = float(entity.dxf.get("height", 1.0))
        rotation = math.radians(float(entity.dxf.get("rotation", 0.0)))
        anchor = np.array([tuple(entity.dxf.insert)], dtype=np.float64).reshape(1, 3)
        self.text_at(key, layer, colour, anchor[0], text, height, rotation, matrix)

    def text_at(self, key, layer, colour, anchor, text, height, rotation, matrix) -> None:
        """A text with its anchor and its direction in the parent frame, given in drawing units."""
        basis = apply(matrix, [anchor, np.add(anchor, [math.cos(rotation), math.sin(rotation), 0.0])])
        lift = matrix[1, :3]
        height_m = height * float(np.linalg.norm(lift))
        self._add(key, "text", layer, colour, basis, {"text": text, "height_m": height_m})

    def _insert(self, entity, key, layer, colour, matrix, chain, depth) -> None:
        name = str(entity.dxf.name)
        if name in chain:
            raise keyed(MESSAGES, "dxf.block_in_itself", block=name)
        if depth + 1 > MAX_NESTING:
            raise keyed(MESSAGES, "dxf.nested_too_deep", block=name, limit=MAX_NESTING)
        try:
            block = self.drawing.blocks.get(name)
        except Exception:
            block = None
        if block is None:
            self.messages.append(warned("dxf.block_undefined", block=name))
            return
        elements = list(entity.multi_insert()) if entity.mcount > 1 else [entity]
        for number, element in enumerate(elements):
            element_key = key if len(elements) == 1 else f"{key}[{number}]"
            local = matrix_of(element.matrix44())
            child = local @ matrix
            for attrib in element.attribs:
                self._attribute(attrib, element_key, layer, colour, matrix)
            if self.label_attribute:
                self._label(element, element_key, layer, colour, matrix)
            self.entities(block, child, layer, colour, element_key, chain + (name,), depth + 1)

    def _attribute(self, attrib, key, layer, colour, matrix) -> None:
        tag = str(attrib.dxf.get("tag", ""))
        attribute_key = f"{key}/{tag}"
        self._text(attrib, "ATTRIB", attribute_key, layer, colour, matrix)

    def _label(self, element, key, layer, colour, matrix) -> None:
        for attrib in element.attribs:
            if str(attrib.dxf.get("tag", "")) == self.label_attribute:
                text = str(attrib.dxf.get("text", "")).strip()
                if text:
                    point = apply(matrix, [tuple(element.dxf.insert)])
                    self._add(f"{key}/label", "point", layer, colour, point, {"label": text[:200]})
                return

    def _hatch(self, entity, key, layer, colour, matrix) -> None:
        sagitta = self.tolerance / world_scale(matrix)
        for number, path in enumerate(entity.paths):
            ring = hatch_path_points(path, sagitta)
            if ring is None or len(ring) < 2:
                continue
            path_key = key if number == 0 else f"{key}#{number}"
            self._add(
                path_key, "line", layer, colour, apply(matrix, np.column_stack([ring, np.zeros(len(ring))]))
            )

    def _dimension(self, entity, key, layer, colour, matrix, chain, depth) -> None:
        try:
            children = list(entity.virtual_entities())
        except Exception:
            self.skipped["DIMENSION"] += 1
            return
        self.entities(children, matrix, layer, colour, key, chain, depth)


def hatch_path_points(path: Any, sagitta: float) -> np.ndarray | None:
    """The boundary of one hatch path as (n, 2) points, closed by its first point, or None when it has
    none."""
    if type(path).__name__ == "PolylinePath":
        vertices = [(float(v[0]), float(v[1]), float(v[2]) if len(v) > 2 else 0.0) for v in path.vertices]
        if len(vertices) < 2:
            return None
        return flatten_vertices(vertices, True, sagitta)
    pieces = [edge_points(edge, sagitta)[:-1] for edge in path.edges]
    pieces = [piece for piece in pieces if len(piece)]
    if not pieces:
        return None
    ring = np.vstack(pieces)
    return np.vstack([ring, ring[:1]])


def edge_points(edge: Any, sagitta: float) -> np.ndarray:
    """One edge of a hatch boundary as (n, 2) points, its last point being its end."""
    kind = type(edge).__name__
    if kind == "LineEdge":
        return np.array([tuple(edge.start)[:2], tuple(edge.end)[:2]], dtype=np.float64)
    if kind == "ArcEdge":
        centre = np.asarray(edge.center, dtype=np.float64)[:2]
        radius = float(edge.radius)
        start, end = math.radians(edge.start_angle), math.radians(edge.end_angle)
        if not edge.ccw:
            start, end = end, start  # a clockwise arc is the counter-clockwise one between its ends
        sweep = (end - start) % (2.0 * math.pi)
        step = math.pi / 2 if radius <= sagitta else 2.0 * math.acos(1.0 - sagitta / radius)
        count = max(1, math.ceil(sweep / step))
        angles = start + sweep * np.arange(count + 1) / count
        return centre + radius * np.column_stack([np.cos(angles), np.sin(angles)])
    if kind == "EllipseEdge":
        centre = np.asarray(edge.center, dtype=np.float64)[:2]
        major = np.asarray(edge.major_axis, dtype=np.float64)[:2]
        minor = np.array([-major[1], major[0]]) * float(edge.ratio)
        start, end = edge.start_angle, edge.end_angle
        sweep = (end - start) % (2.0 * math.pi)
        count = max(8, math.ceil(sweep / (math.pi / 16)))
        angles = start + sweep * np.arange(count + 1) / count
        return centre + np.outer(np.cos(angles), major) + np.outer(np.sin(angles), minor)
    control = getattr(edge, "control_points", None)
    if control is None:
        return np.zeros((0, 2))
    return np.asarray([tuple(p)[:2] for p in control], dtype=np.float64)


def drawing_extent(drawing: Any, scale: float) -> tuple[float, float, float, float] | None:
    """The extent of the model space in the drawing's coordinates, in metres (before the CRS transform). A
    polyline and a line are boxed from their own points, read as arrays; any other entity is boxed by ezdxf's
    fast box, which is the box of its control points too. Both are the same box `ezdxf.bbox` (fast) gives."""
    try:
        bbox = import_module("ezdxf.bbox")
        corners: list[np.ndarray] = []
        for entity in drawing.modelspace():
            kind = entity.dxftype()
            if kind == "LWPOLYLINE":
                table = np.array(list(entity.lwpoints), dtype=np.float64).reshape(-1, 5)
                if len(table):
                    corners.append(table[:, :2])
            elif kind == "LINE":
                start, end = entity.dxf.start, entity.dxf.end
                corners.append(np.array([[start.x, start.y], [end.x, end.y]], dtype=np.float64))
            else:
                box = bbox.extents([entity], fast=True)
                if box.has_data:
                    corners.append(
                        np.array(
                            [[box.extmin.x, box.extmin.y], [box.extmax.x, box.extmax.y]], dtype=np.float64
                        )
                    )
    except Exception:
        return None
    if not corners:
        return None
    stacked = np.vstack(corners)
    lower = stacked.min(axis=0)
    upper = stacked.max(axis=0)
    return (
        float(lower[0]) * scale,
        float(lower[1]) * scale,
        float(upper[0]) * scale,
        float(upper[1]) * scale,
    )


class DxfReader:
    """The base-map and survey reader for DXF files. Its kind is the import's kind (`import_kind`): a base map
    by default, a survey (terrain) when the import is a terrain import."""

    format_id = FORMAT_ID
    # what this reader makes of a file; bump it when that changes (T-181). A survey keeps its terrain
    # points as products, and a base map its records (T-200)
    READING_VERSION = 1
    # the settings it does not read (T-200): it reads `height_attribute` (a survey block's height), and never
    # the base map's display settings, so hiding a layer or changing the height mode keeps the parse
    UNREAD_SETTINGS = (
        "surface_model",
        "floors_attribute",
        "near_band_m",
        "tree_spacing_m",
        "height_mode",
        "flat_height_m",
        "hidden_layers",
        "opacity",
    )
    kinds = frozenset({SourceKind.BASEMAP, SourceKind.TERRAIN})
    suffixes = SUFFIXES
    native_order = "EN"
    has_layers = True  # `layers` limits the DXF layers read

    def sniff(self, path: Path) -> bool:
        try:
            with open(path, "rb") as stream:
                head = stream.read(_HEAD_BYTES)
        except OSError:
            return False
        return is_dxf_head(head)

    def inspect(self, path: Path) -> InspectReport:
        from coypu_io_gis.jobs import default_token  # deferred (ADR 0012)

        messages: list[MessageRef] = []
        name = Path(path).name
        drawing = load_drawing(path, messages, default_token(name))
        scale = drawing_scale(drawing, None, messages, name)
        msp = drawing.modelspace()
        counts: Counter[str] = Counter(entity.dxftype() for entity in msp)
        unsupported = {kind: count for kind, count in counts.items() if kind not in READ_TYPES}
        if unsupported:
            listed = ", ".join(f"{kind} ({count})" for kind, count in sorted(unsupported.items()))
            messages.append(warned("dxf.types_skipped", name=name, listed=listed))
        messages.append(warned("dxf.unit", name=name, unit=unit_name(drawing)))
        report_counts = {
            "entities": sum(counts.values()),
            "layers": len(list(drawing.layers)),
            "blocks": len(list(drawing.blocks)),
            "skipped": sum(unsupported.values()),
        }
        return InspectReport(
            format_id=FORMAT_ID,
            kind=import_kind() or SourceKind.BASEMAP,
            declared_crs=None,
            extent=drawing_extent(drawing, scale),
            counts=report_counts,
            suggested=ImportSettings(),
            licence_hint=None,
            **reported(messages),
        )

    def read(
        self, path: Path, settings: ImportSettings, transform: CrsTransform, clip_polygon: object | None
    ) -> Iterable[ImportedObject]:
        if import_kind() == SourceKind.TERRAIN:
            from coypu_io_gis.terrain.dxf_survey import read_survey

            return read_survey(path, settings, transform, clip_polygon)
        return read_basemap(path, settings, transform, clip_polygon)


def read_basemap(
    path: Path, settings: ImportSettings, transform: CrsTransform, clip_polygon: object | None
) -> list[ImportedObject]:
    """The base map of a drawing: one record per primitive, and one per layer for its colour."""
    from coypu_io_gis.jobs import default_token  # deferred (ADR 0012)

    token = default_token(Path(path).name)
    messages: list[MessageRef] = []
    drawing = load_drawing(path, messages, token)
    name = Path(path).name
    scale = drawing_scale(drawing, settings.drawing_unit_m, messages, name)
    collector = BaseMapCollector(clip_polygon, scale_of(settings.placement))
    walker = Walker(
        drawing,
        settings,
        Batch(placed(transform, settings.placement), collector.emit, token),
        token,
        messages,
    )
    collector.layers = walker
    walker.run(scale)
    walker.batch.flush()
    for message in messages:
        note(message)
    if walker.skipped:
        listed = ", ".join(f"{kind} ({count})" for kind, count in sorted(walker.skipped.items()))
        note(warned("dxf.types_skipped", name=name, listed=listed))
    return [*collector.objects, *collector.layer_objects()]
