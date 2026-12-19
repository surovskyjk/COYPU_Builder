"""T-246 contract 2: an IFC context source keeps its products in the project file, so a project holding a
model opens without reading the IFC file again.

`payload_codec` encodes a `ContextProduct` in full (its object key, its GlobalId, class, name and containers,
its anchor, its triangles in float64 world coordinates and its material family), and the IFC reader's reading
version rose by one, so a project saved before reads its models once more and stores them. The IFC files are
the synthetic fixtures of `tools/make_ifc_fixtures.py`; a probe counts the reader's calls of ifcopenshell.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import struct
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any

import msgspec
import numpy as np
import pytest

from coypu_io_gis.models import ifc_reader
from coypu_io_gis.sources import payload_codec as pc
from coypu_io_gis.sources import runner
from coypu_io_mesh import models as mesh_models
from coypu_kernel.crs import ProjectCRS
from coypu_model.context_models import ContextProduct
from coypu_model.sources import ImportSettings, SourceKind
from test_document_edits import Wire
from test_payload_codec import assert_same_payload

pytest.importorskip("ifcopenshell")

FIXTURES_IFC = Path(__file__).parent / "fixtures" / "ifc"
BRIDGE = FIXTURES_IFC / "context_ifc43_bridge.ifc"
GEOREF = FIXTURES_IFC / "context_ifc4_georef.ifc"
SETTINGS = {"horizontal_crs": "EPSG:5514"}


@pytest.fixture
def reads(monkeypatch) -> list[str]:
    """Every call the IFC reader makes of its work (an inspection or a read), by the target it runs."""
    counted: list[str] = []
    real = ifc_reader._run

    def counting(target, path, *args):
        counted.append(target)
        return real(target, path, *args)

    monkeypatch.setattr(ifc_reader, "_run", counting)
    return counted


def _product(key: str = "2O2Fr$t4X7Zf8NOew3FLOH", **changes: Any) -> ContextProduct:
    values: dict[str, Any] = {
        "key": key,
        "ifc_class": "IfcWall",
        "name": "Wall",
        "container": ("Site", "Building"),
        "vertices": np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]),
        "triangles": np.array([[0, 1, 2], [0, 3, 1]], dtype=np.int32),
        "anchor": (0.5, 0.5),
    }
    values.update(changes)
    return ContextProduct(**values)


def _round_trip(items: list[tuple[str, object]], level: int = pc.LEVEL) -> list[tuple[str, object]]:
    decoded: list[tuple[str, object]] = []
    for kind, batch in pc.batches(items):
        decoded += pc.decode_product(pc.encode_product(kind, batch, level), kind)
    return decoded


def _header(product: bytes) -> tuple[pc._Products, bytes]:
    raw = pc._raw_of(product)
    (length,) = struct.unpack_from("<I", raw)
    return msgspec.msgpack.decode(raw[4 : 4 + length], type=pc._Products), raw[4 + length :]


def _forged(product: bytes, change: Callable[[dict[str, Any]], None]) -> bytes:
    """`product` with its header changed as a plain mapping and its arrays as they were, uncompressed."""
    header, arrays = _header(product)
    fields = msgspec.to_builtins(header)
    change(fields)
    encoded = msgspec.msgpack.encode(fields)
    raw = struct.pack("<I", len(encoded)) + encoded + arrays
    return pc._PREFIX.pack(pc.MAGIC, 0, len(raw)) + raw


# --- the codec ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("level", [0, pc.LEVEL, 9])
def test_a_context_product_round_trips_in_full_with_its_arrays_bit_identical(level):
    odd = _product(
        "other-key",
        ifc_class="IfcRailing",
        name="Žluťoučký kůň",
        container=(),
        vertices=np.array([[-743200.123456789, -1043500.987654321, 231.0000001], [1e-300, -0.0, 5e15]] * 2),
        triangles=np.zeros((0, 3), dtype=np.int32),
        anchor=(-743200.123456789, -1043500.5),
    )
    items: list[tuple[str, object]] = [("2O2Fr$t4X7Zf8NOew3FLOH", _product()), ("object-key", odd)]
    decoded = _round_trip(items, level)
    assert [key for key, _payload in decoded] == ["2O2Fr$t4X7Zf8NOew3FLOH", "object-key"]
    for (key, original), (_key, again) in zip(items, decoded, strict=True):
        assert_same_payload(original, again, key)
    assert decoded[1][1].key == "other-key"  # its own key, kept although the object key differs


def test_the_bridge_fixtures_products_round_trip_and_keep_their_family_in_the_stored_header():
    outcome = runner.run_import(
        BRIDGE.resolve(), SourceKind.MODELS, ImportSettings(**SETTINGS), ProjectCRS("EPSG:5514"), {}
    )
    items = [(record.key, outcome.payloads[record.id]) for record in outcome.dataset.objects]
    assert len(items) == 10
    ((kind, batch),) = list(pc.batches(items))
    assert kind == pc.CONTEXT_PRODUCTS
    data = pc.encode_product(kind, batch)
    header, _arrays = _header(data)
    assert header.families == [
        mesh_models.FAMILIES[mesh_models.family_of(product.ifc_class)][1] for _key, product in items
    ]
    assert {"ifc_slab", "ifc_column", "ifc_railing"} <= set(header.families)
    assert header.containers[0] == list(items[0][1].container)
    for (key, original), (_key, again) in zip(items, pc.decode_product(data, kind), strict=True):
        assert_same_payload(original, again, key)


def test_a_model_product_is_a_payload_the_codec_keeps_and_its_products_close_at_the_column_cap(monkeypatch):
    assert pc.payload_type(_product()) == pc.CONTEXT_PRODUCTS
    monkeypatch.setattr(pc, "BATCH_FEATURES", 3)
    items: list[tuple[str, object]] = [(f"key-{index}", _product(f"key-{index}")) for index in range(7)]
    assert [len(batch) for _kind, batch in pc.batches(items)] == [3, 3, 1]
    decoded = _round_trip(items)
    assert [key for key, _payload in decoded] == [key for key, _payload in items]


@pytest.mark.parametrize(
    "change",
    [
        lambda h: h.update(families=["ifc_slab", *h["families"][1:]]),  # a wall drawn as a slab
        lambda h: h.update(families=["ifc_unknown", *h["families"][1:]]),
        lambda h: h.pop("families"),
        lambda h: h.update(families=h["families"][:-1]),
        lambda h: h.update(classes=h["classes"][:-1]),
        lambda h: h.update(names=[*h["names"], None]),
        lambda h: h.update(labels=["x" * 300, *h["labels"][1:]]),  # a name longer than a product's text
        lambda h: h.update(keys=["", *h["keys"][1:]]),  # an empty key, with no own key to stand in
        lambda h: h["arrays"][1].__setitem__(1, [2]),  # the vertex starts no longer fit the vertices
    ],
    ids=[
        "another-family",
        "unknown-family",
        "no-family",
        "a-family-short",
        "a-class-short",
        "a-name-too-many",
        "name-too-long",
        "empty-key",
        "starts-misfit",
    ],
)
def test_a_product_header_that_breaks_a_rule_is_refused(change):
    data = pc.encode_product(pc.CONTEXT_PRODUCTS, [("a", _product("a")), ("b", _product("b"))])
    pc.decode_product(_forged(data, lambda header: None), pc.CONTEXT_PRODUCTS)  # the forgery itself reads
    with pytest.raises(pc.ProductRefused):
        pc.decode_product(_forged(data, change), pc.CONTEXT_PRODUCTS)


def test_a_triangle_naming_a_vertex_of_another_product_is_refused():
    data = pc.encode_product(pc.CONTEXT_PRODUCTS, [("a", _product("a")), ("b", _product("b"))])
    header, arrays = _header(data)
    vertex_bytes = 8 * 3 * 8  # both products' four vertices
    starts_bytes = 3 * 8
    at = vertex_bytes + starts_bytes
    triangles = np.frombuffer(arrays[at : at + 4 * 12], dtype="<i4").copy()
    triangles[0] = 5  # the first product has four vertices
    forged_arrays = arrays[:at] + triangles.tobytes() + arrays[at + 4 * 12 :]
    encoded = msgspec.msgpack.encode(header)
    raw = struct.pack("<I", len(encoded)) + encoded + forged_arrays
    with pytest.raises(pc.ProductRefused):
        pc.decode_product(pc._PREFIX.pack(pc.MAGIC, 0, len(raw)) + raw, pc.CONTEXT_PRODUCTS)


def test_a_product_of_models_is_refused_where_its_record_states_features():
    data = pc.encode_product(pc.CONTEXT_PRODUCTS, [("a", _product("a"))])
    with pytest.raises(pc.ProductRefused):
        pc.decode_product(data, pc.CONTEXT_FEATURES)


# --- the open without a read (acceptance 2) ----------------------------------------------------------------


async def _imported(path: Path) -> Wire:
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    await wire.ok("import.run", {"kind": "models", "path": str(path), "settings": dict(SETTINGS)})
    return wire


async def _save(wire: Wire, target: Path) -> Path:
    await wire.ok("project.save", {"path": str(target)})
    return target


async def _open(saved: Path, name: str) -> tuple[Wire, dict[str, Any]]:
    """An open of a copy of `saved` in a session of its own, so no lock of another session is met."""
    copy = saved.with_name(name)
    shutil.copyfile(saved, copy)
    wire = Wire()
    return wire, await wire.ok("project.open", {"path": str(copy)})


def _products_of(wire: Wire) -> dict[str, ContextProduct]:
    (entry,) = wire.project.sources.values()
    return dict(entry.payloads)


def _assert_same_products(a: Wire, b: Wire) -> None:
    first, second = _products_of(a), _products_of(b)
    assert first.keys() == second.keys() and len(first) >= 5
    for object_id, product in first.items():
        assert isinstance(product, ContextProduct)
        assert_same_payload(product, second[object_id], object_id)


def _rows(path: Path, sql: str, params: tuple = ()) -> list[tuple]:
    with closing(sqlite3.connect(path)) as conn:
        rows = conn.execute(sql, params).fetchall()
        conn.commit()
        return rows


def _edit_source(path: Path, edit: Callable[[dict[str, Any]], None]) -> None:
    ((source_id, text),) = _rows(path, "SELECT id, data FROM source_dataset")
    data = json.loads(text)
    edit(data)
    _rows(path, "UPDATE source_dataset SET data = ? WHERE id = ?", (json.dumps(data), source_id))


def _name(wire: Wire) -> str:
    (entry,) = wire.project.sources.values()
    return entry.dataset.name


@pytest.mark.parametrize("fixture", [BRIDGE, GEOREF], ids=["bridge", "georef"])
async def test_a_saved_model_opens_from_its_products_without_reading_the_ifc_file(tmp_path, reads, fixture):
    imported = await _imported(fixture)
    assert reads == [ifc_reader.INSPECT_TARGET, ifc_reader.READ_TARGET]
    (entry,) = imported.project.sources.values()
    assert entry.reading is not None and entry.reading.products, "the import keeps its products"
    record = json.loads(entry.reading.text)
    assert record["reading_version"] == f"{runner.READING_VERSION}.{ifc_reader.IfcReader.READING_VERSION}"
    assert {product["type"] for product in record["products"]} == {pc.CONTEXT_PRODUCTS}
    target = await _save(imported, tmp_path / "model.coypub")
    reads.clear()
    loaded, opened = await _open(target, "loaded.coypub")
    assert reads == [], "an open from stored products calls no IFC reader"
    assert opened["warnings"] == []
    _assert_same_products(loaded, imported)
    tiles = await loaded.ok("context.tiles", {"kind": "models"})
    again = await imported.ok("context.tiles", {"kind": "models"})
    assert [(t["tx"], t["ty"], t["features"]) for t in tiles["tiles"]] == [
        (t["tx"], t["ty"], t["features"]) for t in again["tiles"]
    ]


def test_the_ifc_readers_reading_version_rose_to_2():
    assert ifc_reader.IfcReader.READING_VERSION == 2


@pytest.mark.parametrize("saved_as", ["previous-version", "no-reading"])
async def test_a_project_saved_before_reads_its_model_once_then_opens_without_reading_it(
    tmp_path, reads, saved_as
):
    imported = await _imported(BRIDGE)
    target = await _save(imported, tmp_path / "model.coypub")
    if saved_as == "previous-version":
        previous = f"{runner.READING_VERSION}.1"
        _edit_source(target, lambda data: data["reading"].update(reading_version=previous))
        reason = runner.VERSION_CHANGED
    else:  # before T-246 an IFC source kept no reading at all: its products had no type the codec knew
        _edit_source(target, lambda data: data.pop("reading"))
        reason = runner.NO_READING
    reads.clear()
    reopened, opened = await _open(target, "reopened.coypub")
    assert reads == [ifc_reader.INSPECT_TARGET, ifc_reader.READ_TARGET], "the model is read once"
    assert opened["warnings"] == [runner.READ_AGAIN_WARNING.format(name=_name(imported), reason=reason)]
    _assert_same_products(reopened, imported)
    again = await _save(reopened, tmp_path / "again.coypub")
    reads.clear()
    third, opened = await _open(again, "third.coypub")
    assert reads == [] and opened["warnings"] == []
    _assert_same_products(third, imported)


async def test_a_damaged_product_reads_the_model_again(tmp_path, reads):
    imported = await _imported(BRIDGE)
    target = await _save(imported, tmp_path / "model.coypub")
    ((text,),) = _rows(target, "SELECT data FROM source_dataset")
    blob = json.loads(text)["reading"]["products"][0]["blob"]
    ((stored,),) = _rows(target, "SELECT data FROM blob WHERE id = ?", (blob,))
    forged = _forged(bytes(stored), lambda h: h.update(families=["ifc_other", *h["families"][1:]]))
    shape = json.dumps([len(forged)])
    _rows(target, "UPDATE blob SET data = ?, shape = ? WHERE id = ?", (forged, shape, blob))
    reads.clear()
    reopened, opened = await _open(target, "reopened.coypub")
    assert reads == [ifc_reader.INSPECT_TARGET, ifc_reader.READ_TARGET]
    assert any(runner.READING_DAMAGED in warning for warning in opened["warnings"])
    _assert_same_products(reopened, imported)
