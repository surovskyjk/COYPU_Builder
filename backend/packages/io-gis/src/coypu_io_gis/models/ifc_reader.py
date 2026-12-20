"""The IFC context reader (T-226, ADR 0024 §11): another party's IFC model, one context object per product.

`inspect` reports the schema, the product count and the ten largest classes, the CRS of the map conversion
when its name is an EPSG code, and the extent of the product placements: placed by the map conversion, or in
model metres without one. A file with no product counts its `IfcAlignment`s as `alignments` (T-250). `read`
takes each product's triangles from T-192's `read_ifc_elements` in model metres and places them by the file's
map conversion, or else by the import's insertion point and rotation; a file with neither is refused with
`ifc.insertion_required`, and never placed at the origin. The placed points then go through the import's
`CrsTransform`, which applies the coordinate order, the Křovák sign rule and any CRS change; heights are not
transformed, as for every source.

ifcopenshell's tessellation holds the GIL for long stretches (ADR 0003's addendum); its open releases it
(measured for T-223 B). The tessellation is the long part of a context read, so a file over `PROCESS_BYTES` is
read in a child process (`coypu_io_gis/jobs.py`), and a smaller one in the calling thread. Either way the work
returns the same bytes, in a fixed form that `decode_reply` checks before it builds anything from them: the
magic `CIF1`, a 4-byte little-endian header length, a UTF-8 JSON header, then (for a read) the vertices as
float64 and the triangles as int32. Nothing is unpickled. A keyed refusal of the child crosses as its key and
plain arguments, and only the keys of `CHILD_KEYS` are accepted.

A product over `MAX_PRODUCT_TRIANGLES` is skipped and counted (`ifc.product_too_large`); a source over
`MAX_SOURCE_TRIANGLES` is refused (`ifc.source_too_large`). A product over `MAX_DRAWN_TRIANGLES` is imported,
counted in the warning `context.product_frame_too_large` and left out of its tile's mesh (T-246). Each
product's id is its expanded GlobalId when that id is free, else the UUID version 5 of the source id and the
GlobalId (`object_ids`, contract 4).
"""

from __future__ import annotations

import json
import math
import re
import struct
import sys
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

import numpy as np

from coypu_io_ifc import context_import
from coypu_io_ifc.context_import import Georeference
from coypu_io_ifc.errors import refuse
from coypu_io_ifc.guid import entity_id_of
from coypu_io_ifc.message_keys import MESSAGES as IFC_MESSAGES
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import MessageError
from coypu_model.context_models import (
    MAX_DRAWN_TRIANGLES,
    MAX_PRODUCT_TRIANGLES,
    MAX_SOURCE_TRIANGLES,
    ContextProduct,
    anchor_of,
    product_hash,
)
from coypu_model.message_keys import MESSAGES as MODEL_MESSAGES
from coypu_model.sources import ImportSettings, SourceKind

if TYPE_CHECKING:
    from coypu_io_gis.sources.registry import CrsTransform, ImportedObject, InspectReport
    from coypu_protocol.messages import MessageRef

FORMAT_ID: Final = "ifc"
INSPECT_TARGET = "coypu_io_gis.models.ifc_reader:inspect_job"
READ_TARGET = "coypu_io_gis.models.ifc_reader:read_job"
SHOWN_CLASSES: Final = 10  # the largest classes the inspection counts
ALIGNMENTS_COUNT: Final = "alignments"
"""The count an inspection adds for a file with no product and at least one `IfcAlignment` (T-250): such a
file is alignments for `import.ifc_alignments`, and Detect refuses it as a model."""
# A file over this is opened in a child process. It is below `jobs.PROCESS_PARSE_BYTES`: an IFC file costs
# far more per byte than a JSON one, and the open of a 1 MiB file holds the GIL for about 0.2 s.
PROCESS_BYTES = 1024 * 1024
MAX_HEADER_BYTES: Final = 256 * 1024 * 1024
MAX_PRODUCTS: Final = 2_000_000  # the products a reply may name
CHILD_KEYS: Final = frozenset(
    {
        "ifc.unavailable",
        "ifc.unreadable",
        "ifc.file_too_large",
        "ifc.insertion_required",
        "ifc.source_too_large",
    }
)
_MAGIC = b"CIF1"
_LENGTH = struct.Struct("<I")
_PRELUDE = len(_MAGIC) + _LENGTH.size
_HEAD = 4096
_SNIFF = re.compile(rb"FILE_SCHEMA\s*\(\s*\(\s*'IFC", re.IGNORECASE)
_GEOREF_FIELDS = (
    "eastings",
    "northings",
    "orthogonal_height",
    "x_axis_abscissa",
    "x_axis_ordinate",
    "scale",
    "crs_name",
    "scale_y",
    "scale_z",
)


class ReplyRefused(Exception):
    """A reply that fails a check; `decode_reply` turns it into the keyed `ifc.child_reply`."""


@dataclass(frozen=True)
class InspectReply:
    schema: str
    georeference: Georeference | None
    products: int
    classes: Mapping[str, int]
    extent: tuple[float, float, float, float] | None
    alignments: int = 0  # the file's `IfcAlignment`s (T-250): an alignment-only file is not a model

    def cache_nbytes(self) -> int:
        """Its size for the parse cache, which keeps an `import.inspect`'s answer for the import that follows
        it (T-163 contract 5): a few hundred bytes and each class name."""
        return 512 + sum(64 + len(name) for name in self.classes)


@dataclass(frozen=True)
class ProductMesh:
    global_id: str
    ifc_class: str
    name: str
    container: tuple[str, ...]
    vertices: np.ndarray  # float64 (n, 3), model metres
    triangles: np.ndarray  # int32 (m, 3), counter-clockwise from outside


@dataclass(frozen=True)
class ReadReply:
    schema: str
    georeference: Georeference | None
    products: tuple[ProductMesh, ...]
    skipped: int
    peak_bytes: int | None  # the child's peak memory, when it ran in one and its system says


# --- the work, in a child process or in the calling thread --------------------------------------------------


def _frame(header: dict[str, Any], sections: tuple[Any, ...] = ()) -> bytes:
    text = json.dumps(header, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")
    return b"".join((_MAGIC, _LENGTH.pack(len(text)), text, *sections))


def _refused(error: MessageError) -> bytes:
    args = {
        str(name): value
        for name, value in error.message_args.items()
        if isinstance(value, str | int | float) and not isinstance(value, bool)
    }
    return _frame({"kind": "refused", "key": error.key, "args": args})


def _georef_json(georeference: Georeference | None) -> dict[str, Any] | None:
    if georeference is None:
        return None
    return {name: getattr(georeference, name) for name in _GEOREF_FIELDS}


def peak_bytes() -> int | None:
    """This process's peak memory in bytes: the peak working set on Windows, the high-water resident set
    (`VmHWM`) on Linux, the maximum resident set size elsewhere; None when the system does not say.

    Linux carries `ru_maxrss` across fork and exec, so a spawned child would report its parent's peak
    (CI run 49816545867: 2915 MiB for a child that used a few hundred); `VmHWM` belongs to the process image
    alone."""
    try:
        if sys.platform.startswith("linux"):
            with open("/proc/self/status", encoding="ascii") as status:
                for line in status:
                    if line.startswith("VmHWM:"):
                        return int(line.split()[1]) * 1024
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class Counters(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            counters = Counters()
            counters.cb = ctypes.sizeof(Counters)
            kernel32 = ctypes.WinDLL("kernel32")
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi = ctypes.WinDLL("psapi")
            psapi.GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD)
            process = kernel32.GetCurrentProcess()
            if not psapi.GetProcessMemoryInfo(process, ctypes.byref(counters), counters.cb):
                return None
            return int(counters.PeakWorkingSetSize)
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(peak) * (1 if sys.platform == "darwin" else 1024)
    except Exception:  # a diagnostic only: no number is better than a failed read
        return None


def _extent(points: list[tuple[float, float, float]]) -> list[float] | None:
    if not points:
        return None
    xy = np.asarray(points, dtype=np.float64)[:, :2]
    low, high = xy.min(axis=0), xy.max(axis=0)
    return [float(low[0]), float(low[1]), float(high[0]), float(high[1])]


def inspect_job(path: str, *, token: CancelToken | None = None) -> bytes:
    """The inspection of the IFC file at `path`, in the reply form. A module-level function, so a large file
    is inspected in a child process; the thread path passes its `token`, checked before the file is opened."""
    try:
        if token is not None:
            token.check()
        model = context_import.open_model(Path(path))
        georeference = context_import.georeference_of(model)
        infos = context_import.products_of(model, details=False)
    except MessageError as error:
        return _refused(error)
    try:
        alignments = len(model.by_type("IfcAlignment"))
    except RuntimeError:  # a schema without alignments (IFC4, IFC2X3)
        alignments = 0
    classes: dict[str, int] = {}
    for info in infos:
        classes[info.ifc_class] = classes.get(info.ifc_class, 0) + 1
    located = [info.location for info in infos if info.location is not None]
    if georeference is not None and located:
        placed = context_import.place_by_georeference(np.asarray(located), georeference)
        located = [tuple(row) for row in placed.tolist()]
    header = {
        "kind": "inspect",
        "schema": context_import.schema_of(model),
        "georef": _georef_json(georeference),
        "products": len(infos),
        "classes": classes,
        "extent": _extent(located),
        "alignments": alignments,
    }
    return _frame(header)


def read_job(path: str, needs_georeference: bool, *, token: CancelToken | None = None) -> bytes:
    """The products of the IFC file at `path` in model metres, in the reply form. With `needs_georeference`
    (the import gives no insertion point) a file without a map conversion is refused before any product is
    tessellated. The thread path passes its `token`, which the tessellation checks between products."""
    from coypu_io_model import errors as model_errors
    from coypu_io_model.errors import ModelError
    from coypu_io_model.ifc_elements import DEFAULT_CLASSES, read_ifc_elements

    try:
        model = context_import.open_model(Path(path))
        schema = context_import.schema_of(model)
        georeference = context_import.georeference_of(model)
        if needs_georeference:
            check_placeable(georeference, None)
        containers = {info.global_id: info.container for info in context_import.products_of(model)}
        del model  # the tessellation opens the file again; one parse is held at a time
        skipped: list[str] = []
        try:
            elements = read_ifc_elements(
                Path(path),
                classes=DEFAULT_CLASSES,
                token=token,
                max_triangles=MAX_SOURCE_TRIANGLES,
                max_element_triangles=MAX_PRODUCT_TRIANGLES,
                skipped=skipped,
            )
        except ModelError as error:
            if error.key == model_errors.EMPTY:
                elements = ()
            elif error.key == model_errors.TOO_MANY_TRIANGLES:
                raise refuse("ifc.source_too_large", limit=MAX_SOURCE_TRIANGLES) from None
            elif error.key == model_errors.IFC_UNAVAILABLE:
                raise refuse("ifc.unavailable") from None
            elif error.key == model_errors.BUFFERS_TOO_LARGE:
                raise refuse(
                    "ifc.file_too_large",
                    name=Path(path).name,
                    size=int(error.args_map.get("size", 0)),
                    limit=int(error.args_map.get("limit", 0)),
                ) from None
            else:
                raise refuse("ifc.unreadable", name=Path(path).name) from None
    except MessageError as error:
        return _refused(error)
    rows: list[list[Any]] = []
    vertices: list[np.ndarray] = []
    triangles: list[np.ndarray] = []
    for element in elements:
        mesh = element.mesh
        rows.append(
            [
                element.guid,
                element.ifc_class,
                element.name[: context_import.MAX_TEXT_CHARS],
                list(containers.get(element.guid, ())),
                len(mesh.positions),
                len(mesh.indices),
            ]
        )
        vertices.append(np.ascontiguousarray(mesh.positions, dtype="<f8"))
        triangles.append(np.ascontiguousarray(mesh.indices, dtype="<i4"))
    header = {
        "kind": "read",
        "schema": schema,
        "georef": _georef_json(georeference),
        "products": rows,
        "skipped": len(skipped),
        "peak_bytes": peak_bytes() if token is None else None,
    }
    sections = tuple(memoryview(array.reshape(-1).view(np.uint8)) for array in (*vertices, *triangles))
    return _frame(header, sections)


# --- the checked reply --------------------------------------------------------------------------------------


def _expect(condition: bool) -> None:
    if not condition:
        raise ReplyRefused


def _finite(value: object) -> float:
    _expect(type(value) in (int, float) and math.isfinite(value))
    return float(value)


def _string(value: object, limit: int = context_import.MAX_TEXT_CHARS) -> str:
    _expect(type(value) is str and len(value) <= limit)
    return value


def _refuse_constant(text: str) -> None:
    raise ValueError(text)


def _georef_of(value: object) -> Georeference | None:
    if value is None:
        return None
    _expect(type(value) is dict and set(value) == set(_GEOREF_FIELDS))
    crs_name = value["crs_name"]
    optional = {name: value[name] for name in ("scale_y", "scale_z")}
    return Georeference(
        eastings=_finite(value["eastings"]),
        northings=_finite(value["northings"]),
        orthogonal_height=_finite(value["orthogonal_height"]),
        x_axis_abscissa=_finite(value["x_axis_abscissa"]),
        x_axis_ordinate=_finite(value["x_axis_ordinate"]),
        scale=_finite(value["scale"]),
        crs_name=None if crs_name is None else _string(crs_name),
        scale_y=None if optional["scale_y"] is None else _finite(optional["scale_y"]),
        scale_z=None if optional["scale_z"] is None else _finite(optional["scale_z"]),
    )


def _header(payload: bytes) -> tuple[dict[str, Any], int]:
    _expect(len(payload) >= _PRELUDE and payload[: len(_MAGIC)] == _MAGIC)
    (length,) = _LENGTH.unpack_from(payload, len(_MAGIC))
    _expect(length <= MAX_HEADER_BYTES and _PRELUDE + length <= len(payload))
    try:
        header = json.loads(
            payload[_PRELUDE : _PRELUDE + length].decode("utf-8"), parse_constant=_refuse_constant
        )
    except (ValueError, RecursionError):
        raise ReplyRefused from None
    _expect(type(header) is dict)
    return header, _PRELUDE + length


def _keyed_refusal(header: dict[str, Any]) -> MessageError:
    _expect(set(header) == {"kind", "key", "args"})
    key, args = header["key"], header["args"]
    _expect(type(key) is str and key in CHILD_KEYS and type(args) is dict)
    for name, value in args.items():
        _expect(type(name) is str and type(value) in (str, int, float))
        _expect(type(value) is not float or math.isfinite(value))
    try:
        return refuse(key, **args)
    except (KeyError, IndexError, ValueError):  # a template whose fields the arguments do not fill
        raise ReplyRefused from None


def _decode_inspect(header: dict[str, Any], end: int, size: int) -> InspectReply:
    keys = {"kind", "schema", "georef", "products", "classes", "extent", "alignments"}
    _expect(set(header) == keys and end == size)
    products, classes, extent = header["products"], header["classes"], header["extent"]
    _expect(type(products) is int and 0 <= products <= MAX_PRODUCTS and type(classes) is dict)
    alignments = header["alignments"]
    _expect(type(alignments) is int and alignments >= 0)
    counted: dict[str, int] = {}
    for name, count in classes.items():
        _expect(type(count) is int and count > 0)
        counted[_string(name)] = count
    _expect(sum(counted.values()) == products)
    box = None
    if extent is not None:
        _expect(type(extent) is list and len(extent) == 4)
        values = tuple(_finite(value) for value in extent)
        _expect(values[0] <= values[2] and values[1] <= values[3])
        box = (values[0], values[1], values[2], values[3])
    return InspectReply(
        _string(header["schema"], 64), _georef_of(header["georef"]), products, counted, box, alignments
    )


def _decode_read(header: dict[str, Any], view: memoryview, start: int) -> ReadReply:
    _expect(set(header) == {"kind", "schema", "georef", "products", "skipped", "peak_bytes"})
    rows, skipped, peak = header["products"], header["skipped"], header["peak_bytes"]
    _expect(type(rows) is list and len(rows) <= MAX_PRODUCTS and type(skipped) is int and skipped >= 0)
    _expect(peak is None or (type(peak) is int and peak >= 0))
    parsed: list[tuple[str, str, str, tuple[str, ...], int, int]] = []
    total_vertices = total_triangles = 0
    for row in rows:
        _expect(type(row) is list and len(row) == 6)
        global_id, ifc_class, name, container, vertices, triangles = row
        _expect(type(container) is list and len(container) <= context_import.MAX_CONTAINERS)
        _expect(type(vertices) is int and vertices > 0 and type(triangles) is int and triangles >= 0)
        _expect(triangles <= MAX_PRODUCT_TRIANGLES)
        parsed.append(
            (
                _string(global_id, 64),
                _string(ifc_class),
                _string(name),
                tuple(_string(item) for item in container),
                vertices,
                triangles,
            )
        )
        total_vertices += vertices
        total_triangles += triangles
    _expect(total_triangles <= MAX_SOURCE_TRIANGLES)
    vertex_bytes = 24 * total_vertices
    triangle_bytes = 12 * total_triangles
    _expect(start + vertex_bytes + triangle_bytes == len(view))
    all_vertices = np.frombuffer(view[start : start + vertex_bytes], dtype="<f8").reshape(-1, 3)
    all_triangles = np.frombuffer(view[start + vertex_bytes :], dtype="<i4").reshape(-1, 3)
    _expect(bool(np.isfinite(all_vertices).all()))
    products: list[ProductMesh] = []
    vertex_at = triangle_at = 0
    for global_id, ifc_class, name, container, vertices, triangles in parsed:
        own = all_triangles[triangle_at : triangle_at + triangles]
        _expect(triangles == 0 or (int(own.min()) >= 0 and int(own.max()) < vertices))
        products.append(
            ProductMesh(
                global_id,
                ifc_class,
                name,
                container,
                all_vertices[vertex_at : vertex_at + vertices].copy(),
                own.astype(np.int32),
            )
        )
        vertex_at += vertices
        triangle_at += triangles
    return ReadReply(
        _string(header["schema"], 64), _georef_of(header["georef"]), tuple(products), skipped, peak
    )


def decode_reply(payload: bytes, name: str) -> InspectReply | ReadReply:
    """The reply of `inspect_job` or `read_job` for the file `name`. Every length, type, count and index is
    checked before a value is built; a reply that fails one is refused with `ifc.child_reply`, and a keyed
    refusal of the child is raised as its own key."""
    try:
        _expect(type(payload) is bytes)
        header, start = _header(payload)
        kind = header.get("kind")
        if kind == "refused":
            raise _keyed_refusal(header)
        if kind == "inspect":
            return _decode_inspect(header, start, len(payload))
        _expect(kind == "read")
        return _decode_read(header, memoryview(payload), start)
    except ReplyRefused:
        raise refuse("ifc.child_reply", name=name) from None


def _run(target: str, path: Path, *args: Any) -> InspectReply | ReadReply:
    """`target(path, *args)`: in a child process for a file over `PROCESS_BYTES`, else in this thread under a
    parse token (a child of the job's, so a cancel reaches it). Both take the deadline of the file's size
    (`jobs.deadline_of`, T-251)."""
    from coypu_io_gis import jobs

    if not context_import.available():
        raise refuse("ifc.unavailable")
    path = Path(path)
    size = path.stat().st_size
    if size > context_import.MAX_CONTEXT_BYTES:
        raise refuse("ifc.file_too_large", name=path.name, size=size, limit=context_import.MAX_CONTEXT_BYTES)
    if size > PROCESS_BYTES:
        payload = jobs.run_job(target, (str(path), *args), jobs.deadline_of(size))
    else:
        module_name, _separator, attribute = target.partition(":")
        work = getattr(import_module(module_name), attribute)
        payload = work(str(path), *args, token=jobs.default_token(path.name, size))
    if not isinstance(payload, bytes):
        raise refuse("ifc.child_reply", name=path.name)
    return decode_reply(payload, path.name)


def _inspection(path: Path) -> InspectReply:
    """The inspection of `path`, once per content inside a parse scope: an import reuses its inspect's
    answer, and the inspect that an import makes first does not start a second child."""
    from coypu_io_gis.sources.registry import content_digest, in_parse_scope, parsed_once

    def inspect() -> InspectReply:
        reply = _run(INSPECT_TARGET, path)
        assert isinstance(reply, InspectReply)
        return reply

    if not in_parse_scope():
        return inspect()
    key = (FORMAT_ID, content_digest(path), path.stat().st_size, INSPECT_TARGET)
    return parsed_once(key, inspect)


# --- placement ----------------------------------------------------------------------------------------------


def check_placeable(georeference: Georeference | None, insertion_point: object) -> None:
    """Refuses a model that has no map conversion and is given no insertion point: it is never placed at the
    origin (contract 3). The child makes the check before it tessellates, and `place` makes it again."""
    if georeference is None and insertion_point is None:
        raise refuse("ifc.insertion_required")


def place(points: np.ndarray, georeference: Georeference | None, settings: ImportSettings) -> np.ndarray:
    """Model metres (n, 3) placed by the map conversion, or else by the insertion point and rotation of
    `settings` (contract 3)."""
    check_placeable(georeference, settings.insertion_point)
    if georeference is not None:
        return context_import.place_by_georeference(points, georeference)
    insertion = settings.insertion_point or (0.0, 0.0, 0.0)
    return context_import.place_by_insertion(points, insertion, settings.insertion_rotation_deg)


# --- the reader ---------------------------------------------------------------------------------------------


def _keyed(key: str, table: Mapping[str, str] = IFC_MESSAGES, **args: Any) -> MessageRef:
    from coypu_io_gis.sources.warned import warned_in  # the parent's only: a child needs no protocol

    return warned_in(table, key, **args)


class IfcReader:
    """Products of an IFC 2X3, 4 or 4.3 file as context models, one object per product keyed by its GlobalId.
    A file with a map conversion is placed by it; any other needs an insertion point and a rotation."""

    format_id = FORMAT_ID
    # What this reader makes of a file; bump it when that changes (T-181). 2: the products are kept (T-246),
    # so a project saved before reads its models once more and stores them.
    READING_VERSION = 2
    kinds = frozenset({SourceKind.MODELS})
    suffixes = (".ifc",)
    native_order = "EN"

    @staticmethod
    def available() -> bool:
        """Whether the optional ifcopenshell is installed; `import.formats` lists the reader either way."""
        return context_import.available()

    def sniff(self, path: Path) -> bool:
        try:
            with Path(path).open("rb") as handle:
                head = handle.read(_HEAD)
        except OSError:
            return False
        return head.lstrip().startswith(b"ISO-10303-21;") and _SNIFF.search(head) is not None

    def inspect(self, path: Path) -> InspectReport:
        from coypu_io_gis.sources.registry import InspectReport
        from coypu_io_gis.sources.warned import reported

        reply = _inspection(Path(path))
        largest = sorted(reply.classes.items(), key=lambda item: (-item[1], item[0]))[:SHOWN_CLASSES]
        counts = {"products": reply.products, **dict(largest)}
        if not reply.products and reply.alignments:
            counts[ALIGNMENTS_COUNT] = reply.alignments
        declared = None if reply.georeference is None else reply.georeference.declared_crs
        found: list[MessageRef] = []
        if reply.georeference is None:
            found.append(_keyed("ifc.no_map_conversion"))
        if reply.schema.upper().startswith("IFC2X3"):
            found.append(_keyed("ifc.ifc2x3_best_effort"))
        return InspectReport(
            format_id=FORMAT_ID,
            kind=SourceKind.MODELS,
            declared_crs=declared,
            extent=reply.extent,
            counts=counts,
            suggested=ImportSettings(horizontal_crs=declared),
            licence_hint=None,
            **reported(found),
            schema=reply.schema,
        )

    def read(
        self, path: Path, settings: ImportSettings, transform: CrsTransform, clip_polygon: object | None
    ) -> list[ImportedObject]:
        from coypu_io_gis.sources.registry import ImportedObject
        from coypu_io_gis.sources.runner import note

        reply = _run(READ_TARGET, Path(path), settings.insertion_point is None)
        assert isinstance(reply, ReadReply)
        if reply.skipped:
            note(_keyed("ifc.product_too_large", count=reply.skipped, limit=MAX_PRODUCT_TRIANGLES))
        if not reply.products:
            return []
        model = np.vstack([product.vertices for product in reply.products])
        placed = place(model, reply.georeference, settings)
        world = transform(placed)
        mirrored = _mirrors(transform, placed[0])
        objects: list[ImportedObject] = []
        keys: set[str] = set()
        at = 0
        for product in reply.products:
            vertices = world[at : at + len(product.vertices)]
            at += len(product.vertices)
            if product.global_id in keys:
                continue  # a GlobalId used twice: the first product keeps it
            keys.add(product.global_id)
            built = ContextProduct(
                key=product.global_id,
                ifc_class=product.ifc_class,
                name=product.name,
                container=product.container,
                vertices=vertices,
                triangles=product.triangles[:, ::-1] if mirrored else product.triangles,
                anchor=anchor_of(vertices),
            )
            if clip_polygon is not None and not _inside(clip_polygon, built.anchor):
                continue
            objects.append(ImportedObject(built.key, product_hash(built), built))
        undrawn = sum(1 for item in objects if item.payload.triangle_count > MAX_DRAWN_TRIANGLES)
        if undrawn:
            note(
                _keyed(
                    "context.product_frame_too_large",
                    MODEL_MESSAGES,
                    count=undrawn,
                    limit=MAX_DRAWN_TRIANGLES,
                )
            )
        return objects

    @staticmethod
    def object_ids(source_id: str, key: str) -> tuple[str, ...]:
        """The ids a product may take, in order of preference (contract 4): its expanded GlobalId, then the
        UUID version 5 of the source id and the GlobalId."""
        found: list[str] = []
        try:
            found.append(entity_id_of(key).hex)
        except ValueError:  # a key that is not the GlobalId of any UUID takes the second form
            pass
        found.append(uuid.uuid5(uuid.UUID(str(source_id)), key).hex)
        return tuple(found)


def _mirrors(transform: CrsTransform, at: np.ndarray) -> bool:
    """Whether `transform` mirrors the plan near `at` (an order of NE swaps the axes): the triangles are then
    reversed, so they stay counter-clockwise seen from outside."""
    probe = transform(np.asarray(at, dtype=np.float64) + np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], float))
    u, v = probe[1, :2] - probe[0, :2], probe[2, :2] - probe[0, :2]
    return bool(u[0] * v[1] - u[1] * v[0] < 0.0)


def _inside(clip_polygon: object, anchor: tuple[float, float]) -> bool:
    import shapely

    return bool(shapely.contains_xy(clip_polygon, anchor[0], anchor[1]))
