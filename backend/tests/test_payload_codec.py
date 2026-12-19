"""The payload codec of T-181 (F90): every payload type a reader yields round-trips through a stored product
exactly, and a hostile product is refused by its dtype and its size before any array is made.

A project file is untrusted input. The codec uses no pickle, marshal or eval, and every check here runs on
bytes a test builds by hand, as a crafted file would hold them."""

from __future__ import annotations

import ast
import dataclasses
import struct
import zlib
from pathlib import Path

import msgspec
import numpy as np
import pytest

from coypu_io_gis.sources import payload_codec as pc
from coypu_kernel.imagery import ImageryRaster
from coypu_kernel.terrain import TerrainGrid, TerrainPoints, TerrainTin
from coypu_model.basemap import BaseMapLayer, BaseMapPoint, BaseMapPolyline, BaseMapText
from coypu_model.context import ContextFeature, GeometryType

# --- payloads ---------------------------------------------------------------------------------------------


def _special_floats() -> np.ndarray:
    """Values whose bits a careless codec changes: signed zero, infinities, a NaN with a payload, the largest
    and the smallest finite doubles, and a subnormal."""
    nan_with_payload = np.frombuffer(struct.pack("<Q", 0x7FF8_0000_DEAD_BEEF), dtype="<f8")[0]
    values = [-0.0, np.inf, -np.inf, nan_with_payload, np.finfo(np.float64).max, -np.finfo(np.float64).max]
    values += [np.finfo(np.float64).tiny, 5e-324, 178.123456789012345]
    return np.array(values, dtype=np.float64)


def _points() -> TerrainPoints:
    rng = np.random.default_rng(3)
    points = rng.normal(size=(257, 3)) * 1000.0 + np.array([-746500.0, -1025000.0, 180.0])
    points[:3, 2] = [-0.0, 1e300, -1e-300]
    return TerrainPoints(points, rng.integers(0, 256, size=257).astype(np.uint8))


def _grid_with_holes() -> TerrainGrid:
    heights = np.linspace(150.0, 210.0, 7 * 11).reshape(7, 11)
    heights[2:4, 3:6] = np.nan  # a hole of nodata
    heights[0, 0] = np.nan
    heights[6, :] = np.nan  # a row outside the clip
    heights[5, :9] = _special_floats()
    return TerrainGrid(-746900.0, -1024460.0, 0.5, 0.25, heights)


def _tin() -> TerrainTin:
    points = np.array([[0.0, 0.0, 1.0], [10.0, 0.0, 2.0], [10.0, 10.0, 3.0], [0.0, 10.0, -0.0]])
    triangles = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int32)
    return TerrainTin(points, triangles)


def _raster() -> ImageryRaster:
    rng = np.random.default_rng(5)
    rgb = rng.integers(0, 256, size=(9, 13, 3)).astype(np.uint8)
    valid = rng.random((9, 13)) > 0.3
    return ImageryRaster(-746900.0, -1024460.0, 0.5, 0.5, rgb, valid, 0.25)


def _polygon(key: str, east: float, holes: int = 1) -> ContextFeature:
    exterior = [[east, 0.0], [east + 20.0, 0.0], [east + 20.0, 20.0], [east, 20.0]]
    rings = [exterior] + [
        [[east + 2.0 + 5 * h, 2.0], [east + 4.0 + 5 * h, 2.0], [east + 4.0 + 5 * h, 4.0]]
        for h in range(holes)
    ]
    coords = np.array([point for ring in rings for point in ring], dtype=np.float64)
    parts = np.cumsum([0] + [len(ring) for ring in rings[:-1]]).astype(np.int32)
    attributes = {"building": "yes", "levels": 3, "height": 9.5, "historic": True, "name": "Dům č. 1"}
    attributes["big"] = 2**62
    attributes["nan"] = float("nan")
    polygons = np.array([0], np.int32)
    return ContextFeature(
        key, GeometryType.POLYGON, coords, parts, polygons, attributes, (east + 10.0, 10.0), "house"
    )


def _multipolygon() -> ContextFeature:
    first = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0]]
    second = [[5.0, 5.0], [6.0, 5.0], [6.0, 6.0], [5.0, 6.0]]
    hole = [[5.2, 5.2], [5.4, 5.2], [5.4, 5.4]]
    coords = np.array(first + second + hole)
    parts, polygons = np.array([0, 3, 7], np.int32), np.array([0, 1], np.int32)
    return ContextFeature("relation/7", GeometryType.POLYGON, coords, parts, polygons, {}, (0.5, 0.5), "")


def _line() -> ContextFeature:
    coords = np.array([[0.0, 0.0], [5.0, 5.0], [10.0, 0.0], [20.0, -0.0]])
    parts, polygons = np.array([0, 2], np.int32), np.zeros(0, np.int32)
    return ContextFeature(
        "way/9", GeometryType.LINE, coords, parts, polygons, {"waterway": "river"}, (5.0, 5.0), "river"
    )


def _point() -> ContextFeature:
    coords, parts, polygons = np.array([[1.5, -2.5]]), np.array([0], np.int32), np.zeros(0, np.int32)
    attributes = {"natural": "tree", "height": 12}
    return ContextFeature(
        "node/1", GeometryType.POINT, coords, parts, polygons, attributes, (1.5, -2.5), "tree"
    )


def _features() -> list[tuple[str, object]]:
    renamed = dataclasses.replace(_point(), key="node/1-own-key")  # an object key that is not the feature's
    return [
        ("way/1", _polygon("way/1", 0.0, holes=0)),
        ("way/2", _polygon("way/2", 100.0, holes=2)),
        ("relation/7", _multipolygon()),
        ("way/9", _line()),
        ("node/1", renamed),
    ]


def _basemap() -> list[tuple[str, object]]:
    """Every base-map record type, a label and its absence, a text in a non-ASCII script, a closed line."""
    ring = np.array([[0.0, 0.0, 0.0], [5.0, 0.0, 0.25], [5.0, 5.0, -1e-300], [0.0, 0.0, 0.0]])
    return [
        ("1A", BaseMapPolyline("ROADS", (255, 0, 0), ring)),
        ("1B", BaseMapPoint("POINTS", (0, 128, 255), np.array([1.5, -2.5, 300.125]), "P 12")),
        ("1C", BaseMapPoint("POINTS", (0, 0, 0), np.array([3.0, 4.0, 0.0]), None)),
        (
            "1D",
            BaseMapText(
                "NAMES", (10, 20, 30), np.array([7.0, 8.0, 9.0]), "Kralupy nad Vltavou č. 7", 2.5, -30.0
            ),
        ),
        ("layer/ROADS", BaseMapLayer("ROADS", (255, 0, 0))),
    ]


# --- comparison -------------------------------------------------------------------------------------------


def _same_value(a: object, b: object, where: str) -> None:
    if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
        assert isinstance(a, np.ndarray) and isinstance(b, np.ndarray), where
        assert a.dtype == b.dtype, f"{where}: dtype {a.dtype} != {b.dtype}"
        assert a.shape == b.shape, f"{where}: shape {a.shape} != {b.shape}"
        assert a.tobytes() == b.tobytes(), f"{where}: the bits differ"
        return
    if isinstance(a, float) and isinstance(b, float) and np.isnan(a):
        assert np.isnan(b), where
        return
    if isinstance(a, dict):
        assert isinstance(b, dict) and list(a) == list(b), where
        for key in a:
            _same_value(a[key], b[key], f"{where}.{key}")
            assert type(a[key]) is type(b[key]), f"{where}.{key}: {type(a[key])} != {type(b[key])}"
        return
    assert a == b, f"{where}: {a!r} != {b!r}"


def assert_same_payload(a: object, b: object, where: str = "payload") -> None:
    """Two payloads are equal field by field, their arrays bit for bit with dtype and shape."""
    assert type(a) is type(b), where
    for field in dataclasses.fields(a):  # type: ignore[arg-type]
        _same_value(getattr(a, field.name), getattr(b, field.name), f"{where}.{field.name}")


def _round_trip(items: list[tuple[str, object]], level: int = pc.LEVEL) -> list[tuple[str, object]]:
    decoded: list[tuple[str, object]] = []
    for kind, batch in pc.batches(items):
        decoded += pc.decode_product(pc.encode_product(kind, batch, level), kind)
    return decoded


def _assert_round_trip(items: list[tuple[str, object]], level: int = pc.LEVEL) -> None:
    decoded = _round_trip(items, level)
    assert [key for key, _ in decoded] == [key for key, _ in items]
    for (key, original), (_key, again) in zip(items, decoded, strict=True):
        assert_same_payload(original, again, key)


# --- acceptance 1: every payload type round-trips exactly --------------------------------------------------


@pytest.mark.parametrize("level", [0, pc.LEVEL, 9])
def test_every_payload_type_round_trips_bit_for_bit(level):
    items: list[tuple[str, object]] = [
        ("cloud", _points()),
        ("grid", _grid_with_holes()),
        ("tin", _tin()),
        ("image", _raster()),
        *_features(),
        *_basemap(),
    ]
    _assert_round_trip(items, level)


def test_empty_arrays_round_trip():
    empty_cloud = TerrainPoints(np.zeros((0, 3)), np.zeros(0, np.uint8))
    no_classes = TerrainPoints(np.zeros((0, 3)), None)
    empty_tin = TerrainTin(np.zeros((0, 3)), np.zeros((0, 3), np.int32))
    empty_grid = TerrainGrid(0.0, 0.0, 1.0, 1.0, np.zeros((0, 5)))
    items: list[tuple[str, object]] = [
        ("a", empty_cloud),
        ("b", no_classes),
        ("c", empty_tin),
        ("d", empty_grid),
        ("e", _point()),  # a feature with no polygons: an empty column
        ("f", _line()),
    ]
    _assert_round_trip(items)
    ((_key, again),) = _round_trip([("b", no_classes)])
    assert again.classes is None  # an absent optional array stays absent, not empty


def test_the_largest_dtype_round_trips_at_its_extremes():
    """Eight bytes is the widest dtype a product holds (`<f8`, `<i8`): its extreme values keep their bits."""
    grid = TerrainGrid(-1e308, 1e308, 5e-324, 1.7976931348623157e308, _special_floats().reshape(3, 3))
    _assert_round_trip([("grid", grid)])
    raw = pc.encode_product(pc.TERRAIN_GRID, [("grid", grid)], 0)
    assert "<f8" in raw.decode("latin-1")  # the header names the dtype


def test_a_two_dimensional_grid_with_nan_holes_keeps_each_hole_where_it_was():
    grid = _grid_with_holes()
    ((_key, again),) = pc.decode_product(pc.encode_product(pc.TERRAIN_GRID, [("g", grid)]), pc.TERRAIN_GRID)
    assert np.array_equal(np.isnan(again.heights), np.isnan(grid.heights))
    assert again.heights.shape == (7, 11)
    assert again.heights.flags.writeable  # an array of its own, not a view of the product's bytes


def test_many_features_span_several_products_and_come_back_in_order(monkeypatch):
    monkeypatch.setattr(pc, "BATCH_FEATURES", 7)
    items = [(f"way/{n}", _polygon(f"way/{n}", 30.0 * n, holes=n % 3)) for n in range(30)]
    batched = list(pc.batches(items))
    assert len(batched) == 5 and all(kind == pc.CONTEXT_FEATURES for kind, _ in batched)
    _assert_round_trip(items)


def test_a_change_of_type_starts_a_new_product():
    items: list[tuple[str, object]] = [
        ("g1", _grid_with_holes()),
        ("p", _points()),
        ("g2", _grid_with_holes()),
    ]
    assert [kind for kind, _ in pc.batches(items)] == [pc.TERRAIN_GRID, pc.TERRAIN_POINTS, pc.TERRAIN_GRID]


def test_base_map_records_of_every_type_are_one_product_of_their_own():
    items = [*_basemap(), ("cloud", _points()), *_basemap()]
    assert [(kind, len(batch)) for kind, batch in pc.batches(items)] == [
        (pc.BASEMAP_ITEMS, 5),
        (pc.TERRAIN_POINTS, 1),
        (pc.BASEMAP_ITEMS, 5),
    ]
    assert pc.BASEMAP_ITEMS in pc.PRODUCT_TYPES


def _basemap_header(data: bytes) -> tuple[msgspec.Struct, bytes]:
    raw = data[struct.calcsize("<8sBQ") :]
    (length,) = struct.unpack_from("<I", raw)
    return msgspec.msgpack.decode(raw[4 : 4 + length], type=pc._BaseMap), raw[4 + length :]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda h: msgspec.structs.replace(h, types=[9, *h.types[1:]]), "not valid"),
        (lambda h: msgspec.structs.replace(h, types=[2, *h.types[1:]]), "not valid"),  # a point of 4 vertices
        (lambda h: msgspec.structs.replace(h, colours=[[256, 0, 0], *h.colours[1:]]), "not valid"),
        (lambda h: msgspec.structs.replace(h, numbers=[[1.0], *h.numbers[1:]]), "not valid"),
        (lambda h: msgspec.structs.replace(h, texts=h.texts[:-1]), "one entry per payload"),
    ],
    ids=["unknown-type", "type-of-another-shape", "colour", "numbers", "short-list"],
)
def test_a_base_map_record_that_breaks_its_rules_is_refused(change, message):
    header, body = _basemap_header(pc.encode_product(pc.BASEMAP_ITEMS, _basemap(), 0))
    assert len(pc.decode_product(_product(header, body), pc.BASEMAP_ITEMS)) == 5
    with pytest.raises(pc.ProductRefused, match=message):
        pc.decode_product(_product(change(header), body), pc.BASEMAP_ITEMS)
    with pytest.raises(pc.ProductRefused, match="another type"):
        pc.decode_product(_product(header, body), pc.CONTEXT_FEATURES)


def test_a_payload_the_codec_does_not_keep_is_named():
    with pytest.raises(ValueError, match="not kept"):
        list(pc.batches([("x", object())]))
    assert pc.payload_type(object()) is None


def test_the_product_id_is_the_documents_content_id_of_its_bytes():
    data = pc.encode_product(pc.TERRAIN_TIN, [("t", _tin())])
    assert pc.product_id(data).startswith("arr:")
    assert pc.product_id(data) == pc.product_id(bytes(data))
    assert pc.product_id(data) != pc.product_id(data + b"\0")


# --- hostile products: refused by dtype and size before any allocation ------------------------------------


def _product(header: msgspec.Struct, body: bytes, *, compress: bool = False, raw_length: int | None = None):
    encoded = msgspec.msgpack.encode(header)
    raw = struct.pack("<I", len(encoded)) + encoded + body
    if compress:
        data = zlib.compress(raw, 1)
        return struct.pack("<8sBQ", pc.MAGIC, pc.ZLIB, len(raw) if raw_length is None else raw_length) + data
    return struct.pack("<8sBQ", pc.MAGIC, 0, len(raw) if raw_length is None else raw_length) + raw


def _grid_header(dtype: str = "<f8", shape: list[int] | None = None) -> msgspec.Struct:
    spec = pc._Array(dtype, [2, 2] if shape is None else shape)
    return pc._Objects(pc.TERRAIN_GRID, ["g"], [[0.0, 0.0, 1.0, 1.0]], [[spec]])


@pytest.fixture
def no_allocation(monkeypatch):
    """Fails the test when the decoder makes an array: a refusal must come first."""
    made: list[str] = []

    def refuse(*args, **kwargs):
        made.append("array")
        raise AssertionError("an array was made before the product was refused")

    monkeypatch.setattr(pc, "_array", refuse)
    return made


def test_a_hand_built_product_of_the_right_form_is_read():
    # the helper builds what the encoder builds, so the refusals below test the checks, not the helper
    body = np.arange(4.0).tobytes()
    ((_key, grid),) = pc.decode_product(_product(_grid_header(), body), pc.TERRAIN_GRID)
    assert grid.heights.tolist() == [[0.0, 1.0], [2.0, 3.0]]


def test_a_product_claiming_a_huge_shape_is_refused_before_any_allocation(no_allocation):
    huge = _product(_grid_header(shape=[2**40, 2**20]), np.arange(4.0).tobytes())
    with pytest.raises(pc.ProductRefused, match="larger than the product"):
        pc.decode_product(huge, pc.TERRAIN_GRID)
    assert no_allocation == []


def test_a_shape_that_does_not_fill_the_bytes_is_refused_before_any_allocation(no_allocation):
    short = _product(_grid_header(shape=[1, 2]), np.arange(4.0).tobytes())  # 16 of the 32 bytes
    with pytest.raises(pc.ProductRefused, match="do not fill"):
        pc.decode_product(short, pc.TERRAIN_GRID)
    assert no_allocation == []


@pytest.mark.parametrize("dtype", ["|O", "<U8", "<f4", ">f8", "<c16", "V8", "<i8", "garbage"])
def test_a_disallowed_or_object_dtype_is_refused_before_any_allocation(no_allocation, dtype):
    product = _product(_grid_header(dtype=dtype), np.arange(4.0).tobytes())
    with pytest.raises(pc.ProductRefused, match="dtype"):
        pc.decode_product(product, pc.TERRAIN_GRID)
    assert no_allocation == []


def test_an_object_dtype_in_a_feature_column_is_refused_before_any_allocation(no_allocation):
    data = pc.encode_product(pc.CONTEXT_FEATURES, _features(), 0)
    raw = data[struct.calcsize("<8sBQ") :]
    (length,) = struct.unpack_from("<I", raw)
    header = msgspec.msgpack.decode(raw[4 : 4 + length], type=pc._Features)
    arrays = list(header.arrays)
    arrays[1] = pc._Array("|O", arrays[1].shape)  # the coordinates, as pointers to objects
    forged = _product(msgspec.structs.replace(header, arrays=arrays), raw[4 + length :])
    with pytest.raises(pc.ProductRefused, match="dtype"):
        pc.decode_product(forged, pc.CONTEXT_FEATURES)
    assert no_allocation == []


def test_a_compressed_product_claiming_a_huge_length_is_refused_before_it_is_inflated(monkeypatch):
    def inflate(*args, **kwargs):
        raise AssertionError("the product was inflated before its length was checked")

    monkeypatch.setattr(pc.zlib, "decompressobj", inflate)
    claim = _product(_grid_header(), np.arange(4.0).tobytes(), compress=True, raw_length=pc.MAX_RAW_BYTES)
    with pytest.raises(pc.ProductRefused, match="more bytes"):
        pc.decode_product(claim, pc.TERRAIN_GRID)
    over = _product(_grid_header(), np.arange(4.0).tobytes(), compress=True, raw_length=pc.MAX_RAW_BYTES + 1)
    with pytest.raises(pc.ProductRefused, match="more bytes"):
        pc.decode_product(over, pc.TERRAIN_GRID)


def test_a_compressed_product_whose_stream_is_longer_than_it_states_is_refused():
    short_claim = _product(_grid_header(), np.arange(4.0).tobytes(), compress=True, raw_length=10)
    with pytest.raises(pc.ProductRefused, match="length"):
        pc.decode_product(short_claim, pc.TERRAIN_GRID)


def test_a_truncated_product_is_refused():
    data = pc.encode_product(pc.TERRAIN_POINTS, [("p", _points())])
    for cut in (len(data) - 1, len(data) // 2, 20, 10, 0):
        with pytest.raises(pc.ProductRefused):
            pc.decode_product(data[:cut], pc.TERRAIN_POINTS)
    raw = pc.encode_product(pc.TERRAIN_POINTS, [("p", _points())], 0)
    with pytest.raises(pc.ProductRefused):
        pc.decode_product(raw[:-8], pc.TERRAIN_POINTS)


def test_a_product_of_another_type_than_its_record_states_is_refused():
    data = pc.encode_product(pc.TERRAIN_TIN, [("t", _tin())])
    with pytest.raises(pc.ProductRefused, match="another type"):
        pc.decode_product(data, pc.TERRAIN_GRID)
    features = pc.encode_product(pc.CONTEXT_FEATURES, _features())
    with pytest.raises(pc.ProductRefused, match="another type"):
        pc.decode_product(features, pc.TERRAIN_GRID)


def test_a_product_with_another_magic_or_flag_is_refused():
    data = bytearray(pc.encode_product(pc.TERRAIN_TIN, [("t", _tin())]))
    data[0:8] = b"NOTOURS!"
    with pytest.raises(pc.ProductRefused, match="not one this version reads"):
        pc.decode_product(bytes(data), pc.TERRAIN_TIN)
    flagged = bytearray(pc.encode_product(pc.TERRAIN_TIN, [("t", _tin())]))
    flagged[8] = 7
    with pytest.raises(pc.ProductRefused, match="not one this version reads"):
        pc.decode_product(bytes(flagged), pc.TERRAIN_TIN)


def test_a_header_that_is_not_the_codecs_form_is_refused():
    raw = struct.pack("<I", 3) + b"\xc1\xc1\xc1"
    with pytest.raises(pc.ProductRefused, match="header is not valid"):
        pc.decode_product(struct.pack("<8sBQ", pc.MAGIC, 0, len(raw)) + raw, pc.TERRAIN_TIN)
    long_header = struct.pack("<I", 10**6) + b"\x80"
    with pytest.raises(pc.ProductRefused, match="header is longer"):
        pc.decode_product(struct.pack("<8sBQ", pc.MAGIC, 0, len(long_header)) + long_header, pc.TERRAIN_TIN)


def test_column_starts_that_do_not_fit_their_columns_are_refused():
    data = pc.encode_product(pc.CONTEXT_FEATURES, _features(), 0)
    raw = data[struct.calcsize("<8sBQ") :]
    (length,) = struct.unpack_from("<I", raw)
    header = msgspec.msgpack.decode(raw[4 : 4 + length], type=pc._Features)
    body = bytearray(raw[4 + length :])
    sizes = [int(np.prod(a.shape)) * np.dtype(a.dtype).itemsize for a in header.arrays]
    start = sum(sizes[:2])  # the coordinate starts follow the geometry codes and the coordinates
    starts = np.frombuffer(bytes(body[start : start + sizes[2]]), dtype="<i8").copy()
    starts[2] = starts[1] - 1  # a feature that starts before the one before it
    body[start : start + sizes[2]] = starts.tobytes()
    with pytest.raises(pc.ProductRefused, match="column starts"):
        pc.decode_product(_product(header, bytes(body)), pc.CONTEXT_FEATURES)


def test_a_payload_that_breaks_its_own_rules_is_refused_by_its_constructor():
    """A TIN whose triangle names a point it does not have: the shape checks pass, the payload's do not."""
    points = pc._Array("<f8", [3, 3])
    triangles = pc._Array("<i4", [1, 3])
    header = pc._Objects(pc.TERRAIN_TIN, ["t"], [[]], [[points, triangles]])
    body = np.zeros((3, 3)).tobytes() + np.array([[0, 1, 9]], dtype="<i4").tobytes()
    with pytest.raises(pc.ProductRefused, match="not valid"):
        pc.decode_product(_product(header, body), pc.TERRAIN_TIN)


def test_an_unknown_geometry_code_is_refused():
    data = pc.encode_product(pc.CONTEXT_FEATURES, [("node/1", _point())], 0)
    raw = data[struct.calcsize("<8sBQ") :]
    (length,) = struct.unpack_from("<I", raw)
    body = bytearray(raw[4 + length :])
    body[0] = 9  # the first byte after the header is the first geometry code
    forged = struct.pack("<8sBQ", pc.MAGIC, 0, len(raw)) + raw[: 4 + length] + bytes(body)
    with pytest.raises(pc.ProductRefused, match="unknown geometry"):
        pc.decode_product(forged, pc.CONTEXT_FEATURES)


def test_the_codec_module_uses_no_pickle_marshal_or_eval():
    tree = ast.parse(Path(pc.__file__).read_bytes().decode("utf-8"))
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    imported |= {
        node.module.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    }
    called = {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    keywords = {node.arg for node in ast.walk(tree) if isinstance(node, ast.keyword)}
    assert not imported & {"pickle", "marshal", "shelve", "dill", "cloudpickle"}
    assert not called & {"eval", "exec", "compile", "__import__"}
    assert "allow_pickle" not in keywords
    assert imported == {
        "__future__",
        "math",
        "struct",
        "zlib",
        "collections",
        "dataclasses",
        "msgspec",
        "numpy",
        "coypu_document",
        "coypu_io_mesh",  # T-246: the class families of a model product (a pure workspace package)
        "coypu_kernel",
        "coypu_model",
    }


# --- features built without their per-feature check: the codec checks the same rules for all at once -----


def _starts(lengths: list[int]) -> np.ndarray:
    return np.concatenate([[0], np.cumsum(lengths, dtype=np.int64)]).astype("<i8")


_COLUMN_DTYPES = ["|u1", "<f8", "<i8", "<i4", "<i8", "<i4", "<i8", "<f8"]
_CODES = {GeometryType.POINT: 0, GeometryType.LINE: 1, GeometryType.POLYGON: 2}


def _columns(features: list[dict]) -> bytes:
    """An uncompressed feature product built from raw columns, so a test can store what no `ContextFeature`
    would accept. Each feature: geometry, coords, parts, polygons, anchor and attributes."""
    coords = [np.asarray(f["coords"], dtype="<f8").reshape(-1, 2) for f in features]
    columns = [
        np.array([_CODES[f["geometry"]] for f in features], dtype="|u1"),
        np.concatenate(coords),
        _starts([len(c) for c in coords]),
        np.concatenate([np.asarray(f["parts"], dtype="<i4") for f in features]),
        _starts([len(f["parts"]) for f in features]),
        np.concatenate([np.asarray(f["polygons"], dtype="<i4") for f in features]),
        _starts([len(f["polygons"]) for f in features]),
        np.array([f["anchor"] for f in features], dtype="<f8").reshape(-1, 2),
    ]
    typed = [np.ascontiguousarray(c, dtype=d) for d, c in zip(_COLUMN_DTYPES, columns, strict=True)]
    header = pc._Features(
        keys=[f"k{n}" for n in range(len(features))],
        names=[None] * len(features),
        subclass=[""] * len(features),
        attributes=[f.get("attributes", {}) for f in features],
        arrays=[pc._Array(d, list(c.shape)) for d, c in zip(_COLUMN_DTYPES, typed, strict=True)],
    )
    return _product(header, b"".join(c.tobytes() for c in typed))


SQUARE = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]
GOOD = {
    "line": {
        "geometry": GeometryType.LINE,
        "coords": SQUARE,
        "parts": [0, 2],
        "polygons": [],
        "anchor": (0, 0),
    },
    "polygon": {
        "geometry": GeometryType.POLYGON,
        "coords": SQUARE + SQUARE,
        "parts": [0, 4],
        "polygons": [0, 1],
        "anchor": (0.5, 0.5),
    },
    "point": {
        "geometry": GeometryType.POINT,
        "coords": [[2.0, 3.0]],
        "parts": [0],
        "polygons": [],
        "anchor": (2, 3),
    },
}
BROKEN = {
    "no-coordinates": {**GOOD["point"], "coords": []},
    "no-parts": {**GOOD["line"], "parts": []},
    "parts-not-from-0": {**GOOD["line"], "parts": [1]},
    "parts-not-increasing": {**GOOD["line"], "parts": [0, 2, 2]},
    "part-beyond-coords": {**GOOD["line"], "parts": [0, 4]},
    "line-with-polygons": {**GOOD["line"], "polygons": [0]},
    "polygon-without-polygons": {**GOOD["polygon"], "polygons": []},
    "polygons-not-from-0": {**GOOD["polygon"], "polygons": [1]},
    "polygons-not-increasing": {**GOOD["polygon"], "polygons": [0, 0]},
    "polygon-beyond-parts": {**GOOD["polygon"], "polygons": [0, 2]},
    "nan-anchor": {**GOOD["line"], "anchor": (float("nan"), 0.0)},
    "too-many-attributes": {**GOOD["point"], "attributes": {f"a{n}": n for n in range(33)}},
}


def _construct(f: dict) -> ContextFeature:
    return ContextFeature(
        "k",
        f["geometry"],
        np.asarray(f["coords"], dtype=np.float64).reshape(-1, 2),
        np.asarray(f["parts"], dtype=np.int32),
        np.asarray(f["polygons"], dtype=np.int32),
        f.get("attributes", {}),
        (float(f["anchor"][0]), float(f["anchor"][1])),
    )


@pytest.mark.parametrize("defect", BROKEN)
@pytest.mark.parametrize("place", ["alone", "between-good-ones"])
def test_a_feature_its_constructor_refuses_is_refused_by_the_codec(defect, place):
    broken = BROKEN[defect]
    with pytest.raises(ValueError):
        _construct(broken)  # the rule the codec checks for all features at once is the constructor's
    features = [broken] if place == "alone" else [GOOD["polygon"], broken, GOOD["line"]]
    with pytest.raises(pc.ProductRefused):
        pc.decode_product(_columns(features), pc.CONTEXT_FEATURES)


def test_features_the_constructor_accepts_decode_across_every_boundary():
    """Each column restarts at 0 for each feature, and a feature with no polygons may sit anywhere: the checks
    that run over all features at once never compare across two features."""
    order = ["line", "polygon", "point", "polygon", "line", "point", "polygon"]
    features = [GOOD[name] for name in order]
    decoded = pc.decode_product(_columns(features), pc.CONTEXT_FEATURES)
    for (key, feature), source in zip(decoded, features, strict=True):
        assert_same_payload(feature, dataclasses.replace(_construct(source), key=key), key)
