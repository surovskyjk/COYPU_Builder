"""The stored products of a parse (T-181, F90): every payload type a reader yields, as bytes and back.

A project file is untrusted input, so nothing here uses `pickle`, `marshal` or `eval`. A product is

    MAGIC (8 bytes) | flags (1 byte) | raw length (8 bytes, little-endian) | data

where `data` is the raw form, compressed with zlib when the flag `ZLIB` is set. The raw form is

    header length (4 bytes, little-endian) | header (msgpack, a msgspec Struct) | arrays

The header lists each array by its dtype and shape. The arrays are little-endian, C-order bytes, laid end to
end in the header's order. A product holds payloads of one type: the terrain and imagery payloads one entry
each, and the context features, the base-map records (T-200) and the IFC model products (T-246) in columns,
so a source of many features is a few products.

Decoding checks, before anything is allocated: the raw length against what zlib can give from the data and
against `MAX_RAW_BYTES`; each dtype against the one its field takes, from a fixed set; each shape's rank and
its non-negative whole numbers; and that the arrays fill the bytes after the header exactly. A failed check
raises `ProductRefused`, and the caller reads the source again.
"""

from __future__ import annotations

import math
import struct
import zlib
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

import msgspec
import numpy as np

from coypu_document import codec as document_codec
from coypu_io_mesh.models import FAMILIES, family_of
from coypu_kernel.imagery import ImageryRaster
from coypu_kernel.messages import render
from coypu_kernel.terrain import TerrainGrid, TerrainPoints, TerrainTin
from coypu_model.basemap import BaseMapLayer, BaseMapPoint, BaseMapPolyline, BaseMapText
from coypu_model.context import MAX_ATTRIBUTES, ContextFeature, GeometryType
from coypu_model.context_models import ContextProduct
from coypu_model.message_keys import MESSAGES as MODEL_MESSAGES
from coypu_model.pointclouds import PointCloud
from coypu_model.realitymesh import RealityMesh

CODEC = 1
"""The version of this encoding, as a source's reading record names it."""
MAGIC = b"COYPUPR1"
ZLIB = 1
LEVEL = 1
"""The zlib level of a stored product: the fastest one (see the data contract for the trade-off)."""
MAX_RAW_BYTES = 1 << 30
"""The largest raw form a product may claim; a product's own size is bounded by SQLite's blob limit."""
BATCH_RAW_BYTES = 64 * 1024 * 1024
"""A product is closed once its arrays hold this many bytes, so an open can stop between products."""
BATCH_FEATURES = 50_000
ALLOWED_DTYPES = frozenset({"<f8", "<i4", "<i8", "|u1", "|b1"})
_PREFIX = struct.Struct("<8sBQ")
_HEADER_LENGTH = struct.Struct("<I")
_ZLIB_RATIO = 1032
"""The most a zlib stream expands its data, with slack: a raw length above this ratio is refused unread."""

TERRAIN_POINTS = "terrain-points"
TERRAIN_GRID = "terrain-grid"
TERRAIN_TIN = "terrain-tin"
IMAGERY_RASTER = "imagery-raster"
CONTEXT_FEATURES = "context-features"
BASEMAP_ITEMS = "basemap-items"
CONTEXT_PRODUCTS = "context-products"
POINT_CLOUD = "point-cloud"  # T-314: the record of a cloud; its points are never in a product
REALITY_MESH = "reality-mesh"  # T-319: the record of a mesh; its triangles are never in a product


class ProductRefused(ValueError):
    """A product that fails a check. The message is a plain sentence that names no content."""


class _Array(msgspec.Struct, array_like=True, frozen=True):
    dtype: str
    shape: list[int]


class _Objects(msgspec.Struct, tag_field="layout", tag="objects", frozen=True):
    """Terrain and imagery payloads: per payload, its key, its numbers and its arrays (None for an absent
    optional array), in the order its type's `_Layout` gives."""

    type: str
    keys: list[str]
    numbers: list[list[float]]
    arrays: list[list[_Array | None]]


class _Features(msgspec.Struct, tag_field="layout", tag="features", frozen=True):
    """Context features in columns: per feature its object key, its own key when that differs (else None),
    its subclass and attributes, and eight arrays for all of them (`_FEATURE_ARRAYS`)."""

    keys: list[str]
    names: list[str | None]
    subclass: list[str]
    attributes: list[dict[str, str | int | float | bool]]
    arrays: list[_Array]


class _BaseMap(msgspec.Struct, tag_field="layout", tag="basemap", frozen=True):
    """Base-map records in columns (T-200): per record its key, its type (`_BASEMAP_TYPES`), its layer (a
    layer record's own name), its colour, its text (a point's label or a text's string, else None) and its
    numbers (a text's height and rotation, else none), and two arrays for all of them: the vertices, (n, 3),
    and where each record's vertices start."""

    keys: list[str]
    types: list[int]
    layers: list[str]
    colours: list[list[int]]
    texts: list[str | None]
    numbers: list[list[float]]
    arrays: list[_Array]


class _Products(msgspec.Struct, tag_field="layout", tag="products", frozen=True):
    """IFC model products in columns (T-246): per product its object key, its own key (its GlobalId) when that
    differs (else None), its IFC class, its name, its containers (outermost first) and the material key of its
    class family (`coypu_io_mesh.models.FAMILIES`), and five arrays for all of them (`_PRODUCT_ARRAYS`): the
    vertices in float64 world coordinates, (n, 3), where each product's vertices start, the triangles, (m, 3),
    where each product's triangles start, and the anchors, (k, 2)."""

    keys: list[str]
    names: list[str | None]
    classes: list[str]
    labels: list[str]
    containers: list[list[str]]
    families: list[str]
    arrays: list[_Array]


_Header = _Objects | _Features | _BaseMap | _Products
_DECODER = msgspec.msgpack.Decoder(_Header)


@dataclass(frozen=True)
class _Field:
    name: str
    dtype: str
    ndim: int
    optional: bool = False


@dataclass(frozen=True)
class _Layout:
    cls: type
    numbers: tuple[str, ...]
    arrays: tuple[_Field, ...]


_LAYOUTS: dict[str, _Layout] = {
    TERRAIN_POINTS: _Layout(
        TerrainPoints, (), (_Field("points", "<f8", 2), _Field("classes", "|u1", 1, True))
    ),
    TERRAIN_GRID: _Layout(
        TerrainGrid, ("origin_e", "origin_n", "cell_e", "cell_n"), (_Field("heights", "<f8", 2),)
    ),
    TERRAIN_TIN: _Layout(TerrainTin, (), (_Field("points", "<f8", 2), _Field("triangles", "<i4", 2))),
    IMAGERY_RASTER: _Layout(
        ImageryRaster,
        ("origin_e", "origin_n", "cell_e", "cell_n", "native_resolution_m"),
        (_Field("rgb", "|u1", 3), _Field("valid", "|b1", 2)),
    ),
    POINT_CLOUD: _Layout(
        PointCloud,
        (
            "points",
            "min_e",
            "min_n",
            "min_h",
            "max_e",
            "max_n",
            "max_h",
            "colour",
            "intensity_low",
            "intensity_high",
        ),
        (
            _Field("tiles_key", "|u1", 1),
            _Field("class_codes", "|u1", 1),
            _Field("class_counts", "<i8", 1),
        ),
    ),
    REALITY_MESH: _Layout(
        RealityMesh,
        ("triangles", "min_e", "min_n", "min_h", "max_e", "max_n", "max_h"),
        (_Field("tiles_key", "|u1", 1), _Field("picture_sizes", "<i4", 2)),
    ),
}
_FEATURE_ARRAYS = (
    _Field("geometry", "|u1", 1),
    _Field("coords", "<f8", 2),
    _Field("coord_starts", "<i8", 1),
    _Field("parts", "<i4", 1),
    _Field("part_starts", "<i8", 1),
    _Field("polygons", "<i4", 1),
    _Field("polygon_starts", "<i8", 1),
    _Field("anchors", "<f8", 2),
)
_GEOMETRIES = (GeometryType.POINT, GeometryType.LINE, GeometryType.POLYGON)
_GEOMETRY_CODE = {geometry: code for code, geometry in enumerate(_GEOMETRIES)}
_BASEMAP_ARRAYS = (_Field("vertices", "<f8", 2), _Field("vertex_starts", "<i8", 1))
_BASEMAP_TYPES = (BaseMapLayer, BaseMapPolyline, BaseMapPoint, BaseMapText)
_BASEMAP_CODE = {cls: code for code, cls in enumerate(_BASEMAP_TYPES)}
_PRODUCT_ARRAYS = (
    _Field("vertices", "<f8", 2),
    _Field("vertex_starts", "<i8", 1),
    _Field("triangles", "<i4", 2),
    _Field("triangle_starts", "<i8", 1),
    _Field("anchors", "<f8", 2),
)
_FAMILY_KEYS = frozenset(material for _name, material in FAMILIES)
_COLUMNS = frozenset({CONTEXT_FEATURES, BASEMAP_ITEMS, CONTEXT_PRODUCTS})
PRODUCT_TYPES = frozenset({*_LAYOUTS, *_COLUMNS})


def payload_type(payload: object) -> str | None:
    """The product type of a payload, or None for a payload this codec does not keep."""
    for name, layout in _LAYOUTS.items():
        if type(payload) is layout.cls:
            return name
    if type(payload) is ContextFeature:
        return CONTEXT_FEATURES
    if type(payload) in _BASEMAP_CODE:
        return BASEMAP_ITEMS
    if type(payload) is ContextProduct:
        return CONTEXT_PRODUCTS
    return None


def family_key(ifc_class: str) -> str:
    """The material key of the class family an IFC class is drawn with (`coypu_io_mesh.models.FAMILIES`)."""
    return FAMILIES[family_of(ifc_class)][1]


def product_id(data: bytes) -> str:
    """The blob id of a product: the id of its bytes as a `|u1` array, by the document's content rule."""
    return document_codec.array_id(np.frombuffer(data, dtype=np.uint8))


# --- encoding ---------------------------------------------------------------------------------------------


def _array_bytes(arr: np.ndarray, field: _Field) -> tuple[_Array, bytes]:
    values = np.ascontiguousarray(arr, dtype=np.dtype(field.dtype))
    if values.ndim != field.ndim:
        raise ValueError(f"the array '{field.name}' has {values.ndim} dimensions, not {field.ndim}")
    return _Array(field.dtype, [int(n) for n in values.shape]), values.tobytes(order="C")


def _objects_raw(kind: str, items: Sequence[tuple[str, object]]) -> tuple[_Objects, list[bytes]]:
    layout = _LAYOUTS[kind]
    numbers: list[list[float]] = []
    arrays: list[list[_Array | None]] = []
    chunks: list[bytes] = []
    for _key, payload in items:
        numbers.append([float(getattr(payload, name)) for name in layout.numbers])
        specs: list[_Array | None] = []
        for field in layout.arrays:
            value = getattr(payload, field.name)
            if value is None and field.optional:
                specs.append(None)
                continue
            spec, data = _array_bytes(value, field)
            specs.append(spec)
            chunks.append(data)
        arrays.append(specs)
    header = _Objects(kind, [key for key, _payload in items], numbers, arrays)
    return header, chunks


def _starts(lengths: Sequence[int]) -> np.ndarray:
    starts = np.zeros(len(lengths) + 1, dtype=np.int64)
    np.cumsum(np.asarray(lengths, dtype=np.int64), out=starts[1:])
    return starts


def _features_raw(items: Sequence[tuple[str, object]]) -> tuple[_Features, list[bytes]]:
    features: list[ContextFeature] = [payload for _key, payload in items]  # type: ignore[misc]
    columns = {
        "geometry": np.array([_GEOMETRY_CODE[f.geometry] for f in features], dtype=np.uint8),
        "coords": np.concatenate([f.coords for f in features]).reshape(-1, 2),
        "coord_starts": _starts([len(f.coords) for f in features]),
        "parts": np.concatenate([f.parts for f in features]),
        "part_starts": _starts([len(f.parts) for f in features]),
        "polygons": np.concatenate([f.polygons for f in features]),
        "polygon_starts": _starts([len(f.polygons) for f in features]),
        "anchors": np.array([f.anchor for f in features], dtype=np.float64).reshape(-1, 2),
    }
    specs: list[_Array] = []
    chunks: list[bytes] = []
    for field in _FEATURE_ARRAYS:
        spec, data = _array_bytes(columns[field.name], field)
        specs.append(spec)
        chunks.append(data)
    header = _Features(
        keys=[key for key, _payload in items],
        names=[None if f.key == key else f.key for (key, _payload), f in zip(items, features, strict=True)],
        subclass=[f.subclass for f in features],
        attributes=[dict(f.attributes) for f in features],
        arrays=specs,
    )
    return header, chunks


def _basemap_vertices(payload: object) -> np.ndarray:
    if isinstance(payload, BaseMapPolyline):
        return payload.points
    if isinstance(payload, BaseMapPoint):
        return payload.point.reshape(1, 3)
    if isinstance(payload, BaseMapText):
        return payload.anchor.reshape(1, 3)
    return np.zeros((0, 3), dtype=np.float64)


def _basemap_raw(items: Sequence[tuple[str, object]]) -> tuple[_BaseMap, list[bytes]]:
    texts: list[str | None] = []
    numbers: list[list[float]] = []
    for _key, payload in items:
        if isinstance(payload, BaseMapText):
            texts.append(payload.text)
            numbers.append([float(payload.height_m), float(payload.rotation_deg)])
        else:
            texts.append(payload.label if isinstance(payload, BaseMapPoint) else None)
            numbers.append([])
    vertices = [_basemap_vertices(payload) for _key, payload in items]
    columns = {
        "vertices": np.concatenate(vertices).reshape(-1, 3),
        "vertex_starts": _starts([len(part) for part in vertices]),
    }
    specs: list[_Array] = []
    chunks: list[bytes] = []
    for field in _BASEMAP_ARRAYS:
        spec, data = _array_bytes(columns[field.name], field)
        specs.append(spec)
        chunks.append(data)
    header = _BaseMap(
        keys=[key for key, _payload in items],
        types=[_BASEMAP_CODE[type(payload)] for _key, payload in items],
        layers=[
            payload.name if isinstance(payload, BaseMapLayer) else payload.layer for _key, payload in items
        ],
        colours=[list(payload.colour) for _key, payload in items],
        texts=texts,
        numbers=numbers,
        arrays=specs,
    )
    return header, chunks


def _products_raw(items: Sequence[tuple[str, object]]) -> tuple[_Products, list[bytes]]:
    products: list[ContextProduct] = [payload for _key, payload in items]  # type: ignore[misc]
    columns = {
        "vertices": np.concatenate([p.vertices for p in products]).reshape(-1, 3),
        "vertex_starts": _starts([len(p.vertices) for p in products]),
        "triangles": np.concatenate([p.triangles for p in products]).reshape(-1, 3),
        "triangle_starts": _starts([len(p.triangles) for p in products]),
        "anchors": np.array([p.anchor for p in products], dtype=np.float64).reshape(-1, 2),
    }
    specs: list[_Array] = []
    chunks: list[bytes] = []
    for field in _PRODUCT_ARRAYS:
        spec, data = _array_bytes(columns[field.name], field)
        specs.append(spec)
        chunks.append(data)
    header = _Products(
        keys=[key for key, _payload in items],
        names=[None if p.key == key else p.key for (key, _payload), p in zip(items, products, strict=True)],
        classes=[p.ifc_class for p in products],
        labels=[p.name for p in products],
        containers=[list(p.container) for p in products],
        families=[family_key(p.ifc_class) for p in products],
        arrays=specs,
    )
    return header, chunks


def encode_product(kind: str, items: Sequence[tuple[str, object]], level: int = LEVEL) -> bytes:
    """One product of payloads of type `kind`, each with its object key. `level` 0 stores it uncompressed.
    Raises `TypeError` or `ValueError` for a payload the codec cannot keep (an attribute value of another
    type, an integer msgpack cannot hold)."""
    if kind == CONTEXT_FEATURES:
        header, chunks = _features_raw(items)
    elif kind == BASEMAP_ITEMS:
        header, chunks = _basemap_raw(items)
    elif kind == CONTEXT_PRODUCTS:
        header, chunks = _products_raw(items)
    elif kind in _LAYOUTS:
        header, chunks = _objects_raw(kind, items)
    else:
        raise ValueError(f"no product type '{kind}'")
    encoded = msgspec.msgpack.encode(header)
    raw = b"".join([_HEADER_LENGTH.pack(len(encoded)), encoded, *chunks])
    if level > 0:
        return _PREFIX.pack(MAGIC, ZLIB, len(raw)) + zlib.compress(raw, level)
    return _PREFIX.pack(MAGIC, 0, len(raw)) + raw


def _nbytes(payload: object, kind: str) -> int:
    if kind == CONTEXT_FEATURES:
        feature: ContextFeature = payload  # type: ignore[assignment]
        return int(feature.coords.nbytes + feature.parts.nbytes + feature.polygons.nbytes) + 64
    if kind == BASEMAP_ITEMS:
        return int(_basemap_vertices(payload).nbytes) + 64
    if kind == CONTEXT_PRODUCTS:
        product: ContextProduct = payload  # type: ignore[assignment]
        return int(product.vertices.nbytes + product.triangles.nbytes) + 64
    return sum(
        int(value.nbytes)
        for field in _LAYOUTS[kind].arrays
        if (value := getattr(payload, field.name)) is not None
    )


def batches(items: Sequence[tuple[str, object]]) -> Iterator[tuple[str, list[tuple[str, object]]]]:
    """The payloads grouped into products, in order: consecutive payloads of one type, closed at
    `BATCH_RAW_BYTES` of arrays (or `BATCH_FEATURES` features, base-map records or model products). Raises
    `ValueError` for a payload type the codec does not keep."""
    current: list[tuple[str, object]] = []
    kind: str | None = None
    size = 0
    for key, payload in items:
        found = payload_type(payload)
        if found is None:
            raise ValueError(f"a payload of type {type(payload).__name__} is not kept")
        full = size >= BATCH_RAW_BYTES or (found in _COLUMNS and len(current) >= BATCH_FEATURES)
        if current and (found != kind or full):
            yield kind, current  # type: ignore[misc]
            current, size = [], 0
        kind = found
        current.append((key, payload))
        size += _nbytes(payload, found)
    if current:
        yield kind, current  # type: ignore[misc]


# --- decoding ---------------------------------------------------------------------------------------------


def _raw_of(data: bytes) -> bytes:
    if len(data) < _PREFIX.size:
        raise ProductRefused("the product is shorter than its prefix")
    magic, flags, raw_length = _PREFIX.unpack_from(data)
    if magic != MAGIC or flags not in (0, ZLIB):
        raise ProductRefused("the product is not one this version reads")
    body = memoryview(data)[_PREFIX.size :]
    if raw_length > MAX_RAW_BYTES:
        raise ProductRefused("the product claims more bytes than a product may hold")
    if flags == 0:
        if raw_length != len(body):
            raise ProductRefused("the product's length is not the length it states")
        return bytes(body)
    if raw_length > len(body) * _ZLIB_RATIO + 64:
        raise ProductRefused("the product claims more bytes than its data can hold")
    stream = zlib.decompressobj()
    try:
        raw = stream.decompress(body, raw_length)
    except zlib.error:
        raise ProductRefused("the product's data is not a valid zlib stream") from None
    if len(raw) != raw_length or stream.unconsumed_tail or not stream.eof or stream.unused_data:
        raise ProductRefused("the product's length is not the length it states")
    return raw


def _checked_sizes(specs: Sequence[_Array | None], fields: Sequence[_Field], available: int) -> list[int]:
    """The byte count of each array, checked against its field and against the bytes there are, with Python
    integers, before any array is made."""
    if len(specs) != len(fields):
        raise ProductRefused("the product lists the wrong number of arrays")
    sizes: list[int] = []
    for spec, field in zip(specs, fields, strict=True):
        if spec is None:
            if not field.optional:
                raise ProductRefused("the product lacks an array its type needs")
            sizes.append(0)
            continue
        if spec.dtype not in ALLOWED_DTYPES or spec.dtype != field.dtype:
            raise ProductRefused("an array of the product has a dtype its field does not take")
        if len(spec.shape) != field.ndim or any(type(n) is not int or n < 0 for n in spec.shape):
            raise ProductRefused("an array of the product has a shape its field does not take")
        size = math.prod(spec.shape) * np.dtype(spec.dtype).itemsize
        if size > available:
            raise ProductRefused("an array of the product is larger than the product")
        sizes.append(size)
    return sizes


def _array(raw: bytes, offset: int, spec: _Array) -> np.ndarray:
    count = math.prod(spec.shape)
    if spec.dtype == "|b1":
        values = np.frombuffer(raw, dtype=np.uint8, count=count, offset=offset) != 0
        return values.reshape(spec.shape)
    values = np.frombuffer(raw, dtype=np.dtype(spec.dtype), count=count, offset=offset)
    return values.reshape(spec.shape).copy()


def _check_starts(starts: np.ndarray, length: int, count: int) -> None:
    if (
        len(starts) != count + 1
        or int(starts[0]) != 0
        or int(starts[-1]) != length
        or bool(np.any(np.diff(starts) < 0))
    ):
        raise ProductRefused("the product's column starts do not fit its columns")


def decode_product(data: bytes, kind: str) -> list[tuple[str, object]]:
    """The payloads of one product, with their object keys, in order. `kind` is the type its record states;
    the product must hold that type. Raises `ProductRefused` for any product that fails a check."""
    raw = _raw_of(data)
    if len(raw) < _HEADER_LENGTH.size:
        raise ProductRefused("the product is shorter than its header")
    (header_length,) = _HEADER_LENGTH.unpack_from(raw)
    start = _HEADER_LENGTH.size + header_length
    if start > len(raw):
        raise ProductRefused("the product's header is longer than the product")
    try:
        header = _DECODER.decode(memoryview(raw)[_HEADER_LENGTH.size : start])
    except (msgspec.DecodeError, msgspec.ValidationError):
        raise ProductRefused("the product's header is not valid") from None
    available = len(raw) - start
    try:
        if isinstance(header, _Features):
            if kind != CONTEXT_FEATURES:
                raise ProductRefused("the product holds another type than its record states")
            return _decode_features(header, raw, start, available)
        if isinstance(header, _BaseMap):
            if kind != BASEMAP_ITEMS:
                raise ProductRefused("the product holds another type than its record states")
            return _decode_basemap(header, raw, start, available)
        if isinstance(header, _Products):
            if kind != CONTEXT_PRODUCTS:
                raise ProductRefused(_refusal("reading.products_type"))
            return _decode_products(header, raw, start, available)
        if header.type != kind or kind not in _LAYOUTS:
            raise ProductRefused("the product holds another type than its record states")
        return _decode_objects(header, raw, start, available)
    except ProductRefused:
        raise
    except (ValueError, TypeError, IndexError, KeyError, OverflowError):
        raise ProductRefused("a payload of the product is not valid") from None


def _laid_out(
    groups: Sequence[tuple[Sequence[_Array | None], Sequence[_Field]]], start: int, available: int
) -> list[list[int]]:
    """Each array's offset, once the arrays are checked to fill the bytes after the header exactly."""
    sizes = [_checked_sizes(specs, fields, available) for specs, fields in groups]
    if sum(sum(group) for group in sizes) != available:
        raise ProductRefused("the product's arrays do not fill its bytes")
    offsets: list[list[int]] = []
    position = start
    for group in sizes:
        row: list[int] = []
        for size in group:
            row.append(position)
            position += size
        offsets.append(row)
    return offsets


def _decode_objects(header: _Objects, raw: bytes, start: int, available: int) -> list[tuple[str, object]]:
    layout = _LAYOUTS[header.type]
    count = len(header.keys)
    if len(header.numbers) != count or len(header.arrays) != count:
        raise ProductRefused("the product's lists do not have one entry per payload")
    if any(len(numbers) != len(layout.numbers) for numbers in header.numbers):
        raise ProductRefused("a payload of the product has the wrong count of numbers")
    offsets = _laid_out([(specs, layout.arrays) for specs in header.arrays], start, available)
    payloads: list[tuple[str, object]] = []
    for key, numbers, specs, places in zip(header.keys, header.numbers, header.arrays, offsets, strict=True):
        values: dict[str, object] = dict(zip(layout.numbers, numbers, strict=True))
        for field, spec, offset in zip(layout.arrays, specs, places, strict=True):
            values[field.name] = None if spec is None else _array(raw, offset, spec)
        payloads.append((key, layout.cls(**values)))
    return payloads


def _decode_features(header: _Features, raw: bytes, start: int, available: int) -> list[tuple[str, object]]:
    count = len(header.keys)
    if len(header.names) != count or len(header.subclass) != count or len(header.attributes) != count:
        raise ProductRefused("the product's lists do not have one entry per payload")
    (offsets,) = _laid_out([(header.arrays, _FEATURE_ARRAYS)], start, available)
    columns = {
        field.name: _array(raw, offset, spec)
        for field, spec, offset in zip(_FEATURE_ARRAYS, header.arrays, offsets, strict=True)
    }
    geometry, coords, anchors = columns["geometry"], columns["coords"], columns["anchors"]
    if len(geometry) != count or anchors.shape != (count, 2) or coords.shape[1:] != (2,):
        raise ProductRefused("the product's columns do not have one entry per payload")
    if bool(np.any(geometry >= len(_GEOMETRIES))):
        raise ProductRefused("a payload of the product has an unknown geometry")
    coord_starts, part_starts, polygon_starts = (
        columns["coord_starts"],
        columns["part_starts"],
        columns["polygon_starts"],
    )
    _check_starts(coord_starts, len(coords), count)
    _check_starts(part_starts, len(columns["parts"]), count)
    _check_starts(polygon_starts, len(columns["polygons"]), count)
    parts, polygons = columns["parts"], columns["polygons"]
    _check_features(geometry, coord_starts, parts, part_starts, polygons, polygon_starts, anchors)
    if any(len(attributes) > MAX_ATTRIBUTES for attributes in header.attributes):
        raise ProductRefused("a payload of the product is not valid")
    payloads: list[tuple[str, object]] = []
    geometries = [_GEOMETRIES[code] for code in geometry.tolist()]
    coord_at, part_at, polygon_at = coord_starts.tolist(), part_starts.tolist(), polygon_starts.tolist()
    anchor_list = anchors.tolist()
    for index, (key, name) in enumerate(zip(header.keys, header.names, strict=True)):
        feature = _feature(
            key if name is None else name,
            geometries[index],
            coords[coord_at[index] : coord_at[index + 1]],
            parts[part_at[index] : part_at[index + 1]],
            polygons[polygon_at[index] : polygon_at[index + 1]],
            header.attributes[index],
            (anchor_list[index][0], anchor_list[index][1]),
            header.subclass[index],
        )
        payloads.append((key, feature))
    return payloads


def _inside(starts: np.ndarray, length: int) -> np.ndarray:
    """The positions of `np.diff` of a column of `length` that fall within one feature, not across two."""
    inside = np.ones(max(length - 1, 0), dtype=bool)
    edges = starts[1:-1] - 1
    inside[edges[(edges >= 0) & (edges < length - 1)]] = False
    return inside


def _check_features(
    geometry: np.ndarray,
    coord_starts: np.ndarray,
    parts: np.ndarray,
    part_starts: np.ndarray,
    polygons: np.ndarray,
    polygon_starts: np.ndarray,
    anchors: np.ndarray,
) -> None:
    """The rules `ContextFeature` checks one feature at a time, for every feature of a product at once, so the
    features can be built without their per-feature check (T-181): non-empty coordinates; parts that start at
    0, increase strictly and start within the coordinates; polygons only for a polygon feature, which needs at
    least one, starting at 0, increasing strictly and starting within its parts; a finite anchor."""
    coord_counts = np.diff(coord_starts)
    part_counts = np.diff(part_starts)
    polygon_counts = np.diff(polygon_starts)
    polygon = geometry == _GEOMETRY_CODE[GeometryType.POLYGON]
    refused = (
        bool(np.any(coord_counts <= 0))
        or bool(np.any(part_counts <= 0))
        or bool(np.any(parts[part_starts[:-1]] != 0))
        or bool(np.any(np.diff(parts)[_inside(part_starts, len(parts))] <= 0))
        or bool(np.any(parts[part_starts[1:] - 1] >= coord_counts))
        or bool(np.any(polygon_counts[~polygon] != 0))
        or bool(np.any(polygon_counts[polygon] <= 0))
        or bool(np.any(polygons[polygon_starts[:-1][polygon]] != 0))
        or bool(np.any(np.diff(polygons)[_inside(polygon_starts, len(polygons))] <= 0))
        or bool(np.any(polygons[polygon_starts[1:][polygon] - 1] >= part_counts[polygon]))
        or not bool(np.isfinite(anchors).all())
    )
    if refused:
        raise ProductRefused("a payload of the product is not valid")


def _feature(key, geometry, coords, parts, polygons, attributes, anchor, subclass) -> ContextFeature:
    """A feature whose fields `_check_features` has checked, built without its per-feature check, which costs
    more than the rest of the decode for a source of many small features. The frozen dataclass keeps its
    fields in its `__dict__`, which is filled in one call."""
    feature = object.__new__(ContextFeature)
    feature.__dict__.update(
        key=key,
        geometry=geometry,
        coords=coords,
        parts=parts,
        polygons=polygons,
        attributes=attributes,
        anchor=anchor,
        subclass=subclass,
    )
    return feature


def _decode_basemap(header: _BaseMap, raw: bytes, start: int, available: int) -> list[tuple[str, object]]:
    """The base-map records of a product, each built through its own constructor, so its own checks run: the
    colour, the shape of its vertices, the length of its text, a text's height and rotation."""
    count = len(header.keys)
    lists = (header.types, header.layers, header.colours, header.texts, header.numbers)
    if any(len(column) != count for column in lists):
        raise ProductRefused("the product's lists do not have one entry per payload")
    (offsets,) = _laid_out([(header.arrays, _BASEMAP_ARRAYS)], start, available)
    vertices, starts = (
        _array(raw, offset, spec) for spec, offset in zip(header.arrays, offsets, strict=True)
    )
    if vertices.shape[1:] != (3,):
        raise ProductRefused("the product's columns do not have one entry per payload")
    _check_starts(starts, len(vertices), count)
    at = starts.tolist()
    payloads: list[tuple[str, object]] = []
    for index, key in enumerate(header.keys):
        code, layer, text, numbers = (
            header.types[index],
            header.layers[index],
            header.texts[index],
            header.numbers[index],
        )
        colour = tuple(header.colours[index])
        part = vertices[at[index] : at[index + 1]]
        single = len(part) == 1
        if code == 0 and not len(part) and text is None and not numbers:
            payload: object = BaseMapLayer(layer, colour)  # type: ignore[arg-type]
        elif code == 1 and text is None and not numbers:
            payload = BaseMapPolyline(layer, colour, part)  # type: ignore[arg-type]
        elif code == 2 and single and not numbers:
            payload = BaseMapPoint(layer, colour, part[0], text)  # type: ignore[arg-type]
        elif code == 3 and single and isinstance(text, str) and len(numbers) == 2:
            payload = BaseMapText(layer, colour, part[0], text, numbers[0], numbers[1])  # type: ignore[arg-type]
        else:
            raise ProductRefused("a payload of the product is not valid")
        payloads.append((key, payload))
    return payloads


def _refusal(key: str) -> str:
    """The sentence of a keyed refusal of a model product (T-246)."""
    return render(MODEL_MESSAGES, key, {})


def _decode_products(header: _Products, raw: bytes, start: int, available: int) -> list[tuple[str, object]]:
    """The model products of a product (T-246), each built through `ContextProduct`'s constructor, so its own
    checks run: the key, the texts and containers, finite vertices, triangles that index them and a finite
    anchor. Each product's material family must be the one its class takes now; a reading made under another
    family table is refused, and the source is read again."""
    count = len(header.keys)
    lists = (header.names, header.classes, header.labels, header.containers, header.families)
    if any(len(column) != count for column in lists):
        raise ProductRefused(_refusal("reading.products_lists"))
    (offsets,) = _laid_out([(header.arrays, _PRODUCT_ARRAYS)], start, available)
    columns = {
        field.name: _array(raw, offset, spec)
        for field, spec, offset in zip(_PRODUCT_ARRAYS, header.arrays, offsets, strict=True)
    }
    vertices, triangles, anchors = columns["vertices"], columns["triangles"], columns["anchors"]
    if vertices.shape[1:] != (3,) or triangles.shape[1:] != (3,) or anchors.shape != (count, 2):
        raise ProductRefused(_refusal("reading.products_columns"))
    vertex_starts, triangle_starts = columns["vertex_starts"], columns["triangle_starts"]
    _check_starts(vertex_starts, len(vertices), count)
    _check_starts(triangle_starts, len(triangles), count)
    vertex_at, triangle_at, anchor_list = vertex_starts.tolist(), triangle_starts.tolist(), anchors.tolist()
    payloads: list[tuple[str, object]] = []
    for index, (key, name) in enumerate(zip(header.keys, header.names, strict=True)):
        ifc_class = header.classes[index]
        if not isinstance(ifc_class, str) or header.families[index] != family_key(ifc_class):
            raise ProductRefused(_refusal("reading.products_family"))
        product = ContextProduct(
            key=key if name is None else name,
            ifc_class=ifc_class,
            name=header.labels[index],
            container=tuple(header.containers[index]),
            vertices=vertices[vertex_at[index] : vertex_at[index + 1]],
            triangles=triangles[triangle_at[index] : triangle_at[index + 1]],
            anchor=(anchor_list[index][0], anchor_list[index][1]),
        )
        payloads.append((key, product))
    return payloads
