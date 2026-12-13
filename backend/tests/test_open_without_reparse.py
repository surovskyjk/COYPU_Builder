"""The open of a saved project without re-parse (T-181, F90), and the parse's own memo of the OSM XML reader
(T-163 contract 6).

An import keeps its parse's products in the project file beside a reading record: the reader, its reading
version, the stored files' SHA-256, the import options and the codec. An open whose record matches loads the
payloads from the products and parses nothing; any mismatch, and any product that fails a check, reads the
source again and says why. The tests count the parses by wrapping the two functions an open reads a source
with, and compare an open from products with a forced re-read of the same file.

The services are the loopback fakes of the provider tests, the data is synthetic, and no request leaves the
machine."""

# The pytest fixtures imported from the provider test modules are passed by name: F811 is expected here.
# ruff: noqa: F811
from __future__ import annotations

import dataclasses
import gc
import hashlib
import json
import shutil
import sqlite3
import struct
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import ezdxf
import msgspec
import numpy as np
import pytest

from coypu_document import coypub
from coypu_io_gis.providers import clip_to_query
from coypu_io_gis.sources import payload_codec as pc
from coypu_io_gis.sources import runner
from coypu_io_gis.vector import dxf, osm_xml
from coypu_io_gis.vector.geojson import GeoJsonReader
from coypu_kernel.cancel import CancelToken
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.terrain import TerrainGrid, TerrainPoints, TerrainTin
from coypu_model.basemap import BaseMapPolyline
from coypu_model.context import ContextFeature, GeometryType
from coypu_model.sources import ImportSettings, ObjectRecord, SourceKind
from coypu_server import handlers
from fixtures.synthetic.project_wire import FIXTURES, LAS_BOX, _write_las
from fixtures.synthetic.terrain import sample_irregular
from test_context_changes import _three_houses
from test_document_edits import Wire
from test_dxf_basemap import write_drawing
from test_imagery import write_bands
from test_payload_codec import assert_same_payload
from test_project_sources import _write_tif, isolated_providers  # noqa: F401 (autouse: a private cache)
from test_provider_buildings import _place_four, buildings, gml_server  # noqa: F401 (the loopback WFS)
from test_provider_overpass import _cell_box, _inset_clip, _kralupy_cell, overpass  # noqa: F401
from test_provider_snapshots import BUILDINGS_PARAMS
from test_provider_snapshots_round2 import ZABAGED_PARAMS
from test_provider_wfs import wfs_server  # noqa: F401 (the loopback WFS of ZABAGED)
from test_provider_zabaged import zabaged  # noqa: F401 (fixture)
from test_terrain_readers import LOCAL_BBOX, grid_tin, landxml_text

KRALUPY_XML = FIXTURES / "kralupy" / "kralupy_neratovice_092.xml"
HOUSES = "houses.geojson"

# --- the parse's own memo (T-163 contract 6) ----------------------------------------------------------------


def test_the_classes_probe_runs_once_per_distinct_tag_set(monkeypatch):
    real = osm_xml._probe_classes
    probes: list[tuple] = []

    def counting(attributes, geometry):
        probes.append((tuple(attributes.items()), geometry))
        return real(attributes, geometry)

    monkeypatch.setattr(osm_xml, "_probe_classes", counting)
    osm_xml._classes_memo.cache_clear()
    highway = {"highway": "residential"}
    building = {"building": "yes"}
    results = []
    for _ in range(2000):
        results.append(osm_xml._classes(highway, GeometryType.LINE))
        results.append(osm_xml._classes(building, GeometryType.POLYGON))
    assert len(probes) == 2
    assert results[0] == real(highway, GeometryType.LINE)
    assert results[1] == real(building, GeometryType.POLYGON)


def test_values_of_different_types_are_different_tag_sets(monkeypatch):
    real = osm_xml._probe_classes
    probes: list[tuple] = []

    def counting(attributes, geometry):
        probes.append((tuple(attributes.items()), geometry))
        return real(attributes, geometry)

    monkeypatch.setattr(osm_xml, "_probe_classes", counting)
    osm_xml._classes_memo.cache_clear()
    osm_xml._classes({"layer": 1}, GeometryType.LINE)
    osm_xml._classes({"layer": True}, GeometryType.LINE)
    osm_xml._classes({"layer": "1"}, GeometryType.LINE)
    assert len(probes) == 3


# --- the object rows of a large source are read without the general decode ----------------------------------


def _object_row(key: str, guid: str, digest: str) -> str:
    """The `data` of the row the writer writes for one object record."""
    record = ObjectRecord(key=key, id=guid, content_hash=digest)
    [(_table, columns, values)] = coypub.source_object_images("s", SimpleNamespace(objects=(record,)))
    return values[columns.index("data")]


@pytest.mark.parametrize(
    "key",
    ["way/1", "node/42", 'a"quote', "back\\slash", "tab\there", "line\nbreak", "zaĺžluťoučký", "", "x" * 600],
)
def test_an_object_row_reads_to_the_record_the_general_decode_gives(key):
    text = _object_row(key, "5a05e5ee5194478790dbfd5474c37550", "e0" * 32)
    general = coypub.codec.decode(ObjectRecord, json.loads(text))
    plain = coypub._plain_object_record(text)
    assert plain in (None, general)
    if not any(char in key for char in '"\\\t\n'):
        assert plain == general  # the writer's own rows of plain strings take the fast path


@pytest.mark.parametrize(
    "text",
    [
        '{"$type": "ObjectRecord", "key": "a", "id": "b", "content_hash": "c", "x": 1}',
        '{"$type": "ObjectRecord", "key": "a", "id": "b"}',
        '{"$type": "Other", "key": "a", "id": "b", "content_hash": "c"}',
        '{"$type": "ObjectRecord", "key": 1, "id": "b", "content_hash": "c"}',
        '{"$type": "ObjectRecord", "key": "a", "id": "b", "content_hash": "c"} ',
        '{"$type": "ObjectRecord", "key": "a\\u0041", "id": "b", "content_hash": "c"}',
        '{"$type": "ObjectRecord", "key": "a\x01", "id": "b", "content_hash": "c"}',
        '[{"$type": "ObjectRecord", "key": "a", "id": "b", "content_hash": "c"}]',
    ],
)
def test_any_other_object_row_is_left_to_the_general_decode(text):
    assert coypub._plain_object_record(text) is None


# --- helpers ------------------------------------------------------------------------------------------------


@pytest.fixture
def parses(monkeypatch) -> list[str]:
    """The parses an open (or an import) runs: each call of the two functions `_reopen_source` reads a
    source with, by name. A test clears the list before the open it counts."""
    counted: list[str] = []
    for name in ("run_import", "run_snapshot_import"):
        real = getattr(handlers, name)

        def counting(*args, _real=real, _name=name, **kwargs):
            counted.append(_name)
            return _real(*args, **kwargs)

        monkeypatch.setattr(handlers, name, counting)
    return counted


async def _new() -> Wire:
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    return wire


def _file_params(path: Path, kind: str, **extra: Any) -> dict[str, Any]:
    return {"path": str(path), "kind": kind, "settings": {"horizontal_crs": "EPSG:5514"}, **extra}


async def _saved(wire: Wire, target: Path) -> Path:
    await wire.ok("project.save", {"path": str(target)})
    return target


async def _timed_open(saved: Path, name: str) -> tuple[Wire, dict[str, Any], float]:
    """`_open`, and the seconds `project.open` took (the copy of the file is not timed)."""
    copy = saved.with_name(name)
    shutil.copyfile(saved, copy)
    wire = Wire()
    started = time.perf_counter()
    opened = await wire.ok("project.open", {"path": str(copy)})
    return wire, opened, time.perf_counter() - started


async def _open(saved: Path, name: str) -> tuple[Wire, dict[str, Any]]:
    """An open of a copy of `saved` in a session of its own, so no lock of another session is met."""
    copy = saved.with_name(name)
    shutil.copyfile(saved, copy)
    wire = Wire()
    opened = await wire.ok("project.open", {"path": str(copy)})
    return wire, opened


def _payloads_of(wire: Wire) -> dict[str, dict[str, object]]:
    return {source_id: dict(entry.payloads) for source_id, entry in wire.project.sources.items()}


def _assert_same_payloads(a: dict[str, dict[str, object]], b: dict[str, dict[str, object]]) -> None:
    assert a.keys() == b.keys()
    for source_id in a:
        assert a[source_id].keys() == b[source_id].keys(), "the GUIDs differ"
        assert a[source_id], "a source with no payloads proves nothing"
        for object_id, payload in a[source_id].items():
            assert_same_payload(payload, b[source_id][object_id], f"{source_id}/{object_id}")


def _terrain_extent(wire: Wire) -> tuple[float, float, float, float]:
    lows, highs = [], []
    for entry in wire.project.sources.values():
        for payload in entry.payloads.values():
            if isinstance(payload, TerrainGrid):
                min_e, min_n, max_e, max_n = payload.bounds
                lows.append((min_e, min_n))
                highs.append((max_e, max_n))
            elif isinstance(payload, (TerrainPoints, TerrainTin)):
                lows.append(tuple(payload.points[:, :2].min(axis=0)))
                highs.append(tuple(payload.points[:, :2].max(axis=0)))
    low, high = np.min(lows, axis=0), np.max(highs, axis=0)
    return float(low[0]), float(low[1]), float(high[0]), float(high[1])


async def _terrain_samples(wire: Wire) -> bytes | None:
    """The stack's height and source at a lattice over the terrain payloads, as bytes (NaN included)."""
    if not any(entry.dataset.kind == SourceKind.TERRAIN for entry in wire.project.sources.values()):
        return None
    cache = await handlers._ensure_terrain(wire.session, wire.project)
    min_e, min_n, max_e, max_n = _terrain_extent(wire)
    east, north = np.meshgrid(np.linspace(min_e, max_e, 141), np.linspace(min_n, max_n, 181))
    heights, index = cache.stack.heights_and_source(east, north)
    assert np.isfinite(heights).sum() > 100, "samples where no terrain is prove nothing"
    return heights.tobytes() + index.tobytes()


async def _context(wire: Wire) -> list[tuple[Any, ...]]:
    """Every context tile as the client receives it: its listing, its reply and its blobs' bytes."""
    listed = await wire.ok("context.tiles", {})
    tiles = []
    for tile in sorted(listed["tiles"], key=lambda t: (t["kind"], t["tx"], t["ty"])):
        place = {"kind": tile["kind"], "tx": tile["tx"], "ty": tile["ty"]}
        reply, blobs, _events = await wire.call("context.tile", place)
        assert reply.type == "res", reply.error
        tiles.append((tile, reply.result, {name: np.asarray(v).tobytes() for name, v in blobs.items()}))
    return tiles


async def _assert_open_from_products_is_a_reread(
    importer: Wire, target: Path, monkeypatch, parses: list[str], *, context: bool
) -> tuple[Wire, dict[str, Any]]:
    """Acceptance 2: the open of `target` parses nothing, and gives what a forced re-read of it gives: the
    payloads (and the import's own), the source listing, the terrain samples and the context tiles."""
    parses.clear()
    loaded, opened = await _open(target, "loaded.coypub")
    assert parses == [], "an open from stored products parses nothing"
    with monkeypatch.context() as forced:
        forced.setattr(handlers, "stored_payloads", lambda *args, **kwargs: (None, None))
        reread, again = await _open(target, "reread.coypub")
    assert len(parses) == len(importer.project.sources), "the forced open reads each source"
    assert opened["warnings"] == again["warnings"] == []
    assert await loaded.ok("source.list") == await reread.ok("source.list")
    _assert_same_payloads(_payloads_of(loaded), _payloads_of(reread))
    _assert_same_payloads(_payloads_of(loaded), _payloads_of(importer))
    assert await _terrain_samples(loaded) == await _terrain_samples(reread)
    tiles, again_tiles = await _context(loaded), await _context(reread)
    for (listing, reply, blobs), (listing_again, reply_again, blobs_again) in zip(
        tiles, again_tiles, strict=True
    ):
        # the digest covers the entries' generations, which count within a session, so two opens differ there
        assert {**listing, "digest": None} == {**listing_again, "digest": None}
        assert reply == reply_again
        assert blobs.keys() == blobs_again.keys()
        for name in blobs:
            assert blobs[name] == blobs_again[name], name
    assert bool(tiles) == context
    return loaded, opened


# --- the file kinds -----------------------------------------------------------------------------------------


def _las(tmp_path: Path) -> tuple[Path, str]:
    return _write_las(tmp_path / "cloud.las", sample_irregular(LAS_BOX, 25.0, seed=11)), "terrain"


def _geotiff(tmp_path: Path) -> tuple[Path, str]:
    return _write_tif(tmp_path / "grid.tif", nodata=-9999.0), "terrain"  # a corner of nodata: NaN holes


def _landxml(tmp_path: Path) -> tuple[Path, str]:
    text = landxml_text([{"name": "ground", **grid_tin(LOCAL_BBOX, 50.0)}])
    path = tmp_path / "ground.xml"
    path.write_bytes(text.encode("utf-8"))
    return path, "terrain"


def _imagery(tmp_path: Path) -> tuple[Path, str]:
    rgb = np.random.default_rng(4).integers(0, 256, size=(48, 64, 3)).astype(np.uint8)
    bands = [rgb[..., k] for k in range(3)]
    return write_bands(tmp_path / "photo.tif", bands, -746_900.0, -1_024_400.0, 2.0), "imagery"


def _houses(tmp_path: Path) -> tuple[Path, str]:
    return _three_houses(tmp_path, HOUSES, (8.0, 9.0, 10.0)), "buildings"


FILE_KINDS: dict[str, Callable[[Path], tuple[Path, str]]] = {
    "las": _las,
    "geotiff": _geotiff,
    "landxml": _landxml,
    "imagery": _imagery,
    "geojson": _houses,
}


@pytest.mark.parametrize("kind", FILE_KINDS)
async def test_a_file_source_opens_from_its_products_as_a_forced_reread_opens_it(
    kind, tmp_path, monkeypatch, parses
):
    wire = await _new()
    path, source_kind = FILE_KINDS[kind](tmp_path)
    imported = await wire.ok("import.run", _file_params(path, source_kind))
    entry = wire.project.sources[imported["source_id"]]
    assert entry.reading is not None and entry.reading.products, "the import keeps its parse's products"
    target = await _saved(wire, tmp_path / "project.coypub")
    await _assert_open_from_products_is_a_reread(
        wire, target, monkeypatch, parses, context=source_kind == "buildings"
    )


async def test_three_terrain_sources_give_the_same_stack_from_products_as_from_a_reread(
    tmp_path, monkeypatch, parses
):
    wire = await _new()
    for make in (_las, _geotiff, _landxml):
        path, kind = make(tmp_path)
        await wire.ok("import.run", _file_params(path, kind))
    target = await _saved(wire, tmp_path / "terrain.coypub")
    await _assert_open_from_products_is_a_reread(wire, target, monkeypatch, parses, context=False)


def _dxf_survey(tmp_path: Path) -> Path:
    """A DXF survey of 400 points on a plane, in Křovák negative tokens (T-183 Part B)."""
    doc = ezdxf.new("R2013")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    for i in range(20):
        for j in range(20):
            e, n = -746_900.0 + 10.0 * i, -1_024_400.0 + 10.0 * j
            msp.add_point((e, n, 200.0 + 0.01 * i - 0.02 * j), dxfattribs={"layer": "SURVEY"})
    path = tmp_path / "survey.dxf"
    doc.saveas(path)
    return path


async def test_a_dxf_survey_opens_from_its_products_as_a_forced_reread_opens_it(
    tmp_path, monkeypatch, parses
):
    """T-183 under T-181: a survey read as terrain keeps its points as products, so a project holding it opens
    without parsing the DXF again."""
    wire = await _new()
    imported = await wire.ok("import.run", _file_params(_dxf_survey(tmp_path), "terrain", format_id="dxf"))
    entry = wire.project.sources[imported["source_id"]]
    assert entry.reading is not None and entry.reading.products, "the import keeps its parse's products"
    target = await _saved(wire, tmp_path / "survey.coypub")
    await _assert_open_from_products_is_a_reread(wire, target, monkeypatch, parses, context=False)


async def _base_map_project(tmp_path: Path) -> tuple[Wire, Path, Path]:
    wire = await _new()
    path = tmp_path / "map.dxf"
    lines = [((-746_900.0, -1_024_400.0, 0.0), (-746_800.0, -1_024_300.0, 0.0))]
    write_drawing(path, lines, texts=[((-746_850.0, -1_024_350.0, 0.0), "Kralupy")])
    imported = await wire.ok("import.run", _file_params(path, "basemap"))
    entry = wire.project.sources[imported["source_id"]]
    assert entry.reading is not None and entry.reading.products, "the import keeps its parse's products"
    return wire, await _saved(wire, tmp_path / "map.coypub"), path


async def test_a_dxf_base_map_opens_from_its_products_without_parsing_the_drawing(
    tmp_path, parses, monkeypatch
):
    """T-200 item 4: a base map keeps its records as products, keyed by its file's SHA-256, so a reopen of an
    unchanged drawing parses nothing; hiding a layer, a display setting, keeps the parse."""
    drawings: list[str] = []
    real = dxf._recover

    def counting(*args, **kwargs):
        drawings.append("parse")
        return real(*args, **kwargs)

    monkeypatch.setattr(dxf, "_recover", counting)
    wire, target, _path = await _base_map_project(tmp_path)
    assert drawings == ["parse"]  # the spy sees the parse ezdxf makes
    parses.clear()
    drawings.clear()
    loaded, opened = await _open(target, "loaded.coypub")
    assert (parses, drawings, opened["warnings"]) == ([], [], [])
    _assert_same_payloads(_payloads_of(loaded), _payloads_of(wire))
    (source_id,) = loaded.project.sources
    await loaded.ok("source.update", {"source_id": source_id, "hidden_layers": ["ROADS"]})
    hidden = await _saved(loaded, tmp_path / "hidden.coypub")
    _reopened, opened = await _open(hidden, "hidden-loaded.coypub")
    assert (parses, drawings, opened["warnings"]) == ([], [], [])


def test_the_dxf_reader_reads_height_attribute_and_leaves_the_base_maps_display_settings_unread():
    """T-200 item 4: a survey block's height comes from `height_attribute`, so a change of it is a change of
    the options and the survey is read again; a base map's display settings are never read, so a change of
    one keeps the parse. Every other reader keeps the runner's list."""
    unread = runner.unread_settings(dxf.DxfReader())
    base = ImportSettings(horizontal_crs="EPSG:5514")

    def options(**changes: Any) -> dict[str, Any]:
        settings = dataclasses.replace(base, **changes)
        crs = ProjectCRS("EPSG:5514")
        return runner.reading_options(SourceKind.TERRAIN, settings, crs, None, None, None, unread)

    assert options(height_attribute="HEIGHT") != options()
    for change in ({"hidden_layers": ("ROADS",)}, {"height_mode": "flat"}, {"flat_height_m": 3.0}):
        assert options(**change) == options(), change
    assert runner.unread_settings(GeoJsonReader()) == runner.UNREAD_SETTINGS
    assert "height_attribute" in runner.UNREAD_SETTINGS


async def test_a_changed_dxf_base_map_is_parsed_once_and_then_opens_from_its_new_products(tmp_path, parses):
    wire, target, _path = await _base_map_project(tmp_path)
    edited_dir = tmp_path / "edited"
    edited_dir.mkdir()
    edited = edited_dir / "map.dxf"
    write_drawing(edited, [((-746_900.0, -1_024_400.0, 0.0), (-746_700.0, -1_024_200.0, 0.0))])
    body = edited.read_bytes()
    digest = hashlib.sha256(body).hexdigest()
    source_id, data = _source_data(target)
    _rows(target, "INSERT INTO file_body (sha256, size, data) VALUES (?, ?, ?)", (digest, len(body), body))
    _rows(
        target,
        "UPDATE source_file SET sha256 = ?, size = ?, body = ? WHERE source_id = ?",
        (digest, len(body), digest, source_id),
    )
    data["dataset"]["origin"]["sha256"] = [digest]
    _set_source_data(target, source_id, data)
    parses.clear()
    reopened, opened = await _open(target, "reopened.coypub")
    assert parses == ["run_import"]
    assert _read_again(_name_of(wire), runner.FILES_CHANGED) in opened["warnings"]
    lines = [p for p in _payloads_of(reopened)[source_id].values() if isinstance(p, BaseMapPolyline)]
    assert [line.points[-1, :2].tolist() for line in lines] == [[-746_700.0, -1_024_200.0]]
    again = await _saved(reopened, tmp_path / "again.coypub")
    parses.clear()
    _third, opened = await _open(again, "third.coypub")
    assert (parses, opened["warnings"]) == ([], [])


async def test_a_project_saved_after_an_open_from_products_opens_from_them_again(tmp_path, parses):
    wire = await _new()
    await wire.ok("import.run", _file_params(*_houses(tmp_path)))
    target = await _saved(wire, tmp_path / "first.coypub")
    loaded, _opened = await _open(target, "loaded.coypub")
    again = await _saved(loaded, tmp_path / "second.coypub")
    (entry,) = loaded.project.sources.values()
    assert entry.reading is not None and not entry.reading.products  # the working copy holds the bytes
    assert set(entry.reading.product_ids()) <= _blob_ids(again)
    parses.clear()
    reopened, opened = await _open(again, "third.coypub")
    assert parses == [] and opened["warnings"] == []
    _assert_same_payloads(_payloads_of(reopened), _payloads_of(wire))


# --- the snapshot kinds -------------------------------------------------------------------------------------


async def test_an_overpass_snapshot_opens_from_its_products_as_a_forced_reread_opens_it(
    tmp_path, monkeypatch, parses, overpass
):
    base, script, _sleeps = overpass
    clip = _inset_clip(_cell_box(*_kralupy_cell()))
    body = _osm_body(clip, 4000)  # a few buildings inside the clip
    script.answer = lambda data: (200, body, {"Content-Type": "application/osm3s+xml"})
    params = {
        "provider": "osm-overpass",
        "query": {"clip": clip_to_query(clip), "endpoint": f"{base}/api/interpreter"},
        "kind": "buildings",
        "settings": {},  # the answer declares its own CRS
    }
    wire = await _new()
    imported = await wire.ok("import.run", params)
    assert imported["added"] > 0, imported.get("warnings")
    target = await _saved(wire, tmp_path / "overpass.coypub")
    await _assert_open_from_products_is_a_reread(wire, target, monkeypatch, parses, context=True)


async def test_a_buildings_snapshot_opens_from_its_products_as_a_forced_reread_opens_it(
    tmp_path, monkeypatch, parses, buildings
):
    _place_four(buildings)
    wire = await _new()
    await wire.ok("import.run", BUILDINGS_PARAMS)
    target = await _saved(wire, tmp_path / "buildings.coypub")
    await _assert_open_from_products_is_a_reread(wire, target, monkeypatch, parses, context=True)


async def test_a_zabaged_snapshot_opens_from_its_products_as_a_forced_reread_opens_it(
    tmp_path, monkeypatch, parses, zabaged
):
    wire = await _new()
    await wire.ok("import.run", ZABAGED_PARAMS)
    target = await _saved(wire, tmp_path / "zabaged.coypub")
    await _assert_open_from_products_is_a_reread(wire, target, monkeypatch, parses, context=True)


# --- acceptance 4: each mismatch reads the source again and says why ----------------------------------------


def _rows(path: Path, sql: str, params: tuple = ()) -> list[tuple]:
    with closing(sqlite3.connect(path)) as conn:
        rows = conn.execute(sql, params).fetchall()
        conn.commit()
        return rows


def _blob_ids(path: Path) -> set[str]:
    return {row[0] for row in _rows(path, "SELECT id FROM blob")}


def _source_data(path: Path) -> tuple[str, dict[str, Any]]:
    ((source_id, text),) = _rows(path, "SELECT id, data FROM source_dataset")
    return source_id, json.loads(text)


def _set_source_data(path: Path, source_id: str, data: dict[str, Any]) -> None:
    _rows(path, "UPDATE source_dataset SET data = ? WHERE id = ?", (json.dumps(data), source_id))


def _edit_reading(path: Path, edit: Callable[[dict[str, Any]], None]) -> None:
    source_id, data = _source_data(path)
    edit(data)
    _set_source_data(path, source_id, data)


async def _houses_project(tmp_path: Path, heights=(8.0, 9.0, 10.0)) -> tuple[Wire, Path]:
    wire = await _new()
    await wire.ok("import.run", _file_params(_three_houses(tmp_path, HOUSES, heights), "buildings"))
    return wire, await _saved(wire, tmp_path / "houses.coypub")


def _name_of(wire: Wire) -> str:
    """The name of the one source of `wire`'s project, as its import named it."""
    (entry,) = wire.project.sources.values()
    return entry.dataset.name


def _read_again(name: str, reason: str) -> str:
    return runner.READ_AGAIN_WARNING.format(name=name, reason=reason)


async def _assert_read_again(importer: Wire, target: Path, parses: list[str], reason: str) -> Wire:
    """The open of `target` reads its one source again, says why, and gives the payloads of the import."""
    parses.clear()
    opened_wire, opened = await _open(target, "reopened.coypub")
    assert parses == ["run_import"], "the source is read again"
    assert opened["warnings"] == [_read_again(_name_of(importer), reason)]
    _assert_same_payloads(_payloads_of(opened_wire), _payloads_of(importer))
    return opened_wire


async def test_a_bumped_reading_version_of_the_reader_reads_again(tmp_path, monkeypatch, parses):
    wire, target = await _houses_project(tmp_path)
    monkeypatch.setattr(GeoJsonReader, "READING_VERSION", GeoJsonReader.READING_VERSION + 1)
    await _assert_read_again(wire, target, parses, runner.VERSION_CHANGED)


async def test_a_bumped_reading_version_of_the_runner_reads_again(tmp_path, monkeypatch, parses):
    wire, target = await _houses_project(tmp_path)
    monkeypatch.setattr(runner, "READING_VERSION", runner.READING_VERSION + 1)
    await _assert_read_again(wire, target, parses, runner.VERSION_CHANGED)


async def test_another_proj_version_is_changed_options_and_reads_again(tmp_path, monkeypatch, parses):
    import pyproj

    wire, target = await _houses_project(tmp_path)
    monkeypatch.setattr(pyproj, "proj_version_str", "0.0.1")
    await _assert_read_again(wire, target, parses, runner.OPTIONS_CHANGED)


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda r: r["options"]["settings"].update(coordinate_order="NE"), runner.OPTIONS_CHANGED),
        (lambda r: r["options"].update(crs="EPSG:32633"), runner.OPTIONS_CHANGED),
        (lambda r: r["options"].update(clip="0" * 64), runner.OPTIONS_CHANGED),
        (lambda r: r.update(reader="geopackage"), runner.READER_CHANGED),
        (lambda r: r.update(reading_version="1.0"), runner.VERSION_CHANGED),
        (lambda r: r.update(files=["0" * 64]), runner.FILES_CHANGED),
        (lambda r: r.update(codec=2), runner.READING_UNKNOWN),
        (lambda r: r.update(codec="1"), runner.READING_UNKNOWN),
        (lambda r: r.pop("codec"), runner.READING_UNKNOWN),
        (lambda r: r.update(products="none"), runner.READING_DAMAGED),
        (lambda r: r["products"][0].update(type="terrain-grid"), runner.READING_DAMAGED),
        (lambda r: r["products"].append(dict(r["products"][0])), runner.READING_DAMAGED),
        (lambda r: r.update(products=[]), runner.READING_DAMAGED),
    ],
    ids=[
        "setting",
        "crs",
        "clip",
        "reader",
        "version",
        "files",
        "codec",
        "codec-text",
        "no-codec",
        "products-not-a-list",
        "product-of-another-type",
        "product-twice",
        "no-products",
    ],
)
async def test_an_edited_reading_record_reads_again_and_says_why(tmp_path, parses, change, reason):
    wire, target = await _houses_project(tmp_path)
    _edit_reading(target, lambda data: change(data["reading"]))
    await _assert_read_again(wire, target, parses, reason)


@pytest.mark.parametrize("value", ["removed", "not-an-object"])
async def test_a_removed_reading_key_reads_again_and_says_why(tmp_path, parses, value):
    wire, target = await _houses_project(tmp_path)
    if value == "removed":
        _edit_reading(target, lambda data: data.pop("reading"))
    else:
        _edit_reading(target, lambda data: data.update(reading=[1, 2]))
    reopened = await _assert_read_again(wire, target, parses, runner.NO_READING)
    (entry,) = reopened.project.sources.values()
    assert entry.reading is not None and entry.reading.products  # the re-read made a new reading
    again = await _saved(reopened, tmp_path / "saved-again.coypub")
    parses.clear()
    _wire, opened = await _open(again, "third.coypub")
    assert parses == [] and opened["warnings"] == []  # and the next save keeps it


async def test_an_edited_stored_file_reads_again_and_gives_the_edited_data(tmp_path, parses):
    wire, target = await _houses_project(tmp_path)
    edited_dir = tmp_path / "edited"
    edited_dir.mkdir()
    body = _three_houses(edited_dir, HOUSES, (21.0, 22.0, 23.0)).read_bytes()
    digest = hashlib.sha256(body).hexdigest()
    source_id, data = _source_data(target)
    ((old,),) = _rows(target, "SELECT sha256 FROM source_file WHERE source_id = ?", (source_id,))
    _rows(target, "INSERT INTO file_body (sha256, size, data) VALUES (?, ?, ?)", (digest, len(body), body))
    _rows(
        target,
        "UPDATE source_file SET sha256 = ?, size = ?, body = ? WHERE source_id = ?",
        (digest, len(body), digest, source_id),
    )
    assert data["dataset"]["origin"]["sha256"] == [old]
    data["dataset"]["origin"]["sha256"] = [digest]
    _set_source_data(target, source_id, data)
    parses.clear()
    reopened, opened = await _open(target, "reopened.coypub")
    assert parses == ["run_import"]
    assert _read_again(_name_of(wire), runner.FILES_CHANGED) in opened["warnings"]
    heights = sorted(p.attributes["height"] for p in next(iter(_payloads_of(reopened).values())).values())
    assert heights == [21.0, 22.0, 23.0]


def _first_product(path: Path) -> tuple[str, dict[str, Any], bytes]:
    source_id, data = _source_data(path)
    blob = data["reading"]["products"][0]["blob"]
    ((stored,),) = _rows(path, "SELECT data FROM blob WHERE id = ?", (blob,))
    return source_id, data, bytes(stored)


def _put_first_product(path: Path, product: bytes, *, same_id: bool = False) -> None:
    """Stores `product` as the source's first product: under its own content id, named by the record, or
    (`same_id`) in place of the old bytes under the old id."""
    source_id, data, _old = _first_product(path)
    entry = data["reading"]["products"][0]
    shape = json.dumps([len(product)])
    if same_id:
        _rows(path, "UPDATE blob SET data = ?, shape = ? WHERE id = ?", (product, shape, entry["blob"]))
        return
    blob = pc.product_id(product)
    _rows(path, "INSERT INTO blob (id, dtype, shape, data) VALUES (?, '|u1', ?, ?)", (blob, shape, product))
    entry["blob"] = blob
    _set_source_data(path, source_id, data)


def _forged(product: bytes, change: Callable[[pc._Features], pc._Features]) -> bytes:
    """`product` with its header changed and its arrays as they were, stored uncompressed."""
    raw = pc._raw_of(product)
    (length,) = struct.unpack_from("<I", raw)
    header = change(msgspec.msgpack.decode(raw[4 : 4 + length], type=pc._Features))
    encoded = msgspec.msgpack.encode(header)
    forged = struct.pack("<I", len(encoded)) + encoded + raw[4 + length :]
    return struct.pack("<8sBQ", pc.MAGIC, 0, len(forged)) + forged


def _coords_as(dtype: str | None = None, shape: list[int] | None = None):
    def change(header: pc._Features) -> pc._Features:
        arrays = list(header.arrays)
        old = arrays[1]  # the coordinates
        arrays[1] = pc._Array(old.dtype if dtype is None else dtype, old.shape if shape is None else shape)
        return msgspec.structs.replace(header, arrays=arrays)

    return change


@pytest.mark.parametrize(
    "damage",
    ["truncated-same-id", "truncated", "wrong-dtype", "wrong-shape", "missing", "not-a-product"],
)
async def test_a_damaged_product_reads_its_source_again_and_says_why(tmp_path, parses, damage):
    wire, target = await _houses_project(tmp_path)
    _source_id, _data, product = _first_product(target)
    if damage == "truncated-same-id":
        _put_first_product(target, product[:-7], same_id=True)
    elif damage == "truncated":
        _put_first_product(target, product[: len(product) // 2])
    elif damage == "wrong-dtype":
        _put_first_product(target, _forged(product, _coords_as(dtype="<i4")))
    elif damage == "wrong-shape":
        _put_first_product(target, _forged(product, _coords_as(shape=[2, 2])))
    elif damage == "missing":
        _rows(target, "DELETE FROM blob WHERE id = ?", (pc.product_id(product),))
    else:
        _put_first_product(target, b"not a product")
    await _assert_read_again(wire, target, parses, runner.READING_DAMAGED)


def test_a_product_decoded_with_a_shape_its_bytes_do_not_have_is_refused():
    """The forged header of the test above is refused by the decoder itself, not only by the open."""
    data = pc.encode_product(pc.CONTEXT_FEATURES, [("way/1", _one_house())])
    with pytest.raises(pc.ProductRefused):
        pc.decode_product(_forged(data, _coords_as(shape=[2, 2])), pc.CONTEXT_FEATURES)
    ((_key, feature),) = pc.decode_product(_forged(data, lambda header: header), pc.CONTEXT_FEATURES)
    assert feature.coords.shape == (5, 2)  # the unchanged header decodes, with the coordinates' own shape


def _one_house() -> ContextFeature:
    ring = np.array([[0.0, 0.0], [5.0, 0.0], [5.0, 5.0], [0.0, 5.0], [0.0, 0.0]])
    first = np.array([0], np.int32)
    return ContextFeature("way/1", GeometryType.POLYGON, ring, first, first, {}, (2.5, 2.5), "")


# --- acceptance 5: a hostile product is refused before any allocation ---------------------------------------


@pytest.mark.parametrize(
    "hostile",
    [_coords_as(shape=[2**40, 2**20]), _coords_as(dtype="<c16"), _coords_as(dtype="|O")],
    ids=["huge-shape", "disallowed-dtype", "object-dtype"],
)
async def test_a_hostile_product_is_refused_before_any_array_is_made_and_its_source_reads_again(
    tmp_path, monkeypatch, parses, hostile
):
    made: list[str] = []
    real = pc._array

    def counting(*args, **kwargs):
        made.append("array")
        return real(*args, **kwargs)

    monkeypatch.setattr(pc, "_array", counting)
    wire, target = await _houses_project(tmp_path)
    await _open(target, "control.coypub")
    assert made, "the counter sees the arrays of a sound product"
    made.clear()
    _source_id, _data, product = _first_product(target)
    _put_first_product(target, _forged(product, hostile))
    await _assert_read_again(wire, target, parses, runner.READING_DAMAGED)
    assert made == [], "an array was made from the hostile product"


# --- the size limit -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("limit", ["ratio", "total"])
async def test_products_over_the_limit_are_not_kept_and_the_import_says_why(
    tmp_path, monkeypatch, parses, limit
):
    if limit == "ratio":
        monkeypatch.setattr(runner, "PRODUCTS_RATIO", 0)
    else:
        monkeypatch.setattr(runner, "PRODUCTS_MAX_BYTES", 16)
    wire = await _new()
    imported = await wire.ok("import.run", _file_params(*_houses(tmp_path)))
    reason = runner.TOO_LARGE_REASON.format(ratio=runner.PRODUCTS_RATIO, limit="2 GiB")
    note = runner.NOT_KEPT_WARNING.format(name=_name_of(wire), reason=reason)
    assert note in imported["warnings"]
    assert wire.project.sources[imported["source_id"]].reading is None
    target = await _saved(wire, tmp_path / "large.coypub")
    _source_id, data = _source_data(target)
    assert "reading" not in data
    parses.clear()
    reopened, opened = await _open(target, "reopened.coypub")
    assert parses == ["run_import"]
    assert opened["warnings"] == []  # the import's own note already says why it is read on each open
    (entry,) = reopened.project.sources.values()
    assert note in entry.warnings  # kept from the import


# --- acceptance 6: a re-import's undo restores the reading and its products ---------------------------------


def _row_reading(path: Path, source_id: str) -> Any:
    ((text,),) = _rows(path, "SELECT data FROM source_dataset WHERE id = ?", (source_id,))
    return json.loads(text).get("reading")


def _blob(path: Path, blob_id: str) -> bytes | None:
    rows = _rows(path, "SELECT data FROM blob WHERE id = ?", (blob_id,))
    return bytes(rows[0][0]) if rows else None


async def test_an_undone_reimport_restores_the_reading_and_products_and_the_next_open_uses_them(
    tmp_path, parses
):
    wire = await _new()
    first = await wire.ok("import.run", _file_params(*_houses(tmp_path)))
    source_id = first["source_id"]
    working = wire.project.working.path
    before = wire.project.sources[source_id].reading
    assert before is not None and before.products
    row_before = _row_reading(working, source_id)
    assert row_before == json.loads(before.text)
    for blob_id, data in before.products.items():
        assert _blob(working, blob_id) == data
    payloads_before = _payloads_of(wire)

    newer = tmp_path / "newer"
    newer.mkdir()
    path = _three_houses(newer, HOUSES, (11.0, 12.0, 13.0))
    await wire.ok("import.run", _file_params(path, "buildings", reimport_of=source_id))
    after = wire.project.sources[source_id].reading
    assert after is not None and after.text != before.text
    assert _row_reading(working, source_id) == json.loads(after.text)
    for blob_id, data in after.products.items():
        assert _blob(working, blob_id) == data

    await wire.ok("history.undo")
    restored = wire.project.sources[source_id].reading
    assert restored is not None and restored.text == before.text
    assert _row_reading(working, source_id) == row_before
    for blob_id, data in before.products.items():
        assert _blob(working, blob_id) == data  # byte-identical
    _assert_same_payloads(_payloads_of(wire), payloads_before)

    target = await _saved(wire, tmp_path / "undone.coypub")
    parses.clear()
    reopened, opened = await _open(target, "reopened.coypub")
    assert parses == [] and opened["warnings"] == []
    _assert_same_payloads(_payloads_of(reopened), payloads_before)
    assert set(after.product_ids()) <= _blob_ids(target), "the redo entry still names the newer products"

    await wire.ok("history.redo")
    assert wire.project.sources[source_id].reading.text == after.text
    redone = await _saved(wire, tmp_path / "redone.coypub")
    parses.clear()
    reopened, opened = await _open(redone, "redone-open.coypub")
    assert parses == [] and opened["warnings"] == []
    heights = sorted(p.attributes["height"] for p in next(iter(_payloads_of(reopened).values())).values())
    assert heights == [11.0, 12.0, 13.0]


async def test_a_save_after_an_undone_import_and_a_new_command_sweeps_its_products(tmp_path):
    wire = await _new()
    imported = await wire.ok("import.run", _file_params(*_houses(tmp_path)))
    products = set(wire.project.sources[imported["source_id"]].reading.product_ids())
    assert products
    await wire.ok("history.undo")
    kept = await _saved(wire, tmp_path / "undone.coypub")
    assert products <= _blob_ids(kept), "the redo entry names them, so a save keeps them"
    await wire.ok("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})  # drops the redo entry
    swept = await _saved(wire, tmp_path / "swept.coypub")
    assert not products & _blob_ids(swept)


# --- cancellation -------------------------------------------------------------------------------------------


class _CancelAt(CancelToken):
    """A token that cancels itself at its `at`-th check."""

    def __init__(self, at: int) -> None:
        super().__init__(label="open")
        self.at = at
        self.checks = 0

    def check(self) -> None:
        self.checks += 1
        if self.checks >= self.at:
            self.cancel()
        super().check()


@pytest.mark.parametrize(("at", "decoded"), [(1, 0), (2, 0), (3, 1), (4, 2)])
async def test_an_open_stays_cancellable_before_a_source_and_between_its_products(
    tmp_path, monkeypatch, at, decoded
):
    monkeypatch.setattr(pc, "BATCH_FEATURES", 1)  # one product per house: three products
    wire, target = await _houses_project(tmp_path)
    assert len(json.loads(next(iter(wire.project.sources.values())).reading.text)["products"]) == 3
    counting = _CancelAt(at)
    real_reopen = handlers._reopen_source

    def with_the_counting_token(*args, token: CancelToken | None = None, **kwargs):
        assert token is not None, "the open hands each source its job's token (T-163 Part B)"
        return real_reopen(*args, token=counting, **kwargs)

    monkeypatch.setattr(handlers, "_reopen_source", with_the_counting_token)
    seen: list[str] = []
    real = pc.decode_product
    monkeypatch.setattr(pc, "decode_product", lambda *args: seen.append("product") or real(*args))
    copy = target.with_name("cancelled.coypub")
    shutil.copyfile(target, copy)
    reply, _blobs, _events = await Wire().call("project.open", {"path": str(copy)})
    assert reply.type == "err", "a cancelled open does not open"
    assert len(seen) == decoded  # check 1 is before the source, check k + 1 before its product k


# --- acceptance 3: the 50 MB Overpass snapshot --------------------------------------------------------------


def _osm_body(clip, target_bytes: int) -> bytes:
    """An Overpass answer of at least `target_bytes`: a lattice of small tagged building ways in `clip`."""
    crs = ProjectCRS("EPSG:5514")
    spacing = 5.5
    columns = int((clip.max_e - clip.min_e - 10.0) / spacing)
    rows = int((clip.max_n - clip.min_n - 10.0) / spacing)
    e0 = clip.min_e + 5.0 + np.arange(columns) * spacing
    n0 = clip.min_n + 5.0 + np.arange(rows) * spacing
    east, north = (a.ravel() for a in np.meshgrid(e0, n0))
    corners = [(0.0, 0.0), (3.0, 0.0), (3.0, 3.0), (0.0, 3.0)]
    lon_lat = [crs.to_crs("EPSG:4326", east + de, north + dn) for de, dn in corners]
    parts = ['<?xml version="1.0" encoding="UTF-8"?>\n<osm version="0.6" generator="Overpass API test">\n']
    size = len(parts[0])
    for index in range(len(east)):
        node = 4 * index + 1
        text = "".join(
            f'<node id="{node + k}" lat="{float(lon_lat[k][1][index]):.7f}"'
            f' lon="{float(lon_lat[k][0][index]):.7f}"/>\n'
            for k in range(4)
        )
        text += (
            f'<way id="{index + 1}"><nd ref="{node}"/><nd ref="{node + 1}"/><nd ref="{node + 2}"/>'
            f'<nd ref="{node + 3}"/><nd ref="{node}"/><tag k="building" v="yes"/>'
            f'<tag k="building:levels" v="{index % 5 + 1}"/><tag k="addr:housenumber" v="{index}"/></way>\n'
        )
        parts.append(text)
        size += len(text)
        if size >= target_bytes:
            break
    parts.append("</osm>\n")
    body = "".join(parts).encode("utf-8")
    assert len(body) >= target_bytes, "the clip is too small for the body"
    return body


@pytest.mark.slow
async def test_a_50_mb_overpass_snapshot_opens_from_its_products_in_under_5_s(
    tmp_path, monkeypatch, parses, overpass
):
    base, script, _sleeps = overpass
    clip = _inset_clip(_cell_box(*_kralupy_cell()))
    body = _osm_body(clip, 50 * 1000 * 1000)
    script.answer = lambda data: (200, body, {"Content-Type": "application/osm3s+xml"})
    params = {
        "provider": "osm-overpass",
        "query": {"clip": clip_to_query(clip), "endpoint": f"{base}/api/interpreter"},
        "kind": "buildings",
        "settings": {},  # the answer declares its own CRS
    }
    wire = await _new()
    started = time.perf_counter()
    imported = await wire.ok("import.run", params)
    import_s = time.perf_counter() - started
    entry = wire.project.sources[imported["source_id"]]
    assert entry.reading is not None and entry.reading.products, imported["warnings"]
    started = time.perf_counter()
    target = await _saved(wire, tmp_path / "overpass-50mb.coypub")
    save_s = time.perf_counter() - started
    stored = sum(len(data) for data in entry.reading.products.values())
    count = len(entry.payloads)

    items = [(record.key, entry.payloads[record.id]) for record in entry.dataset.objects]
    levels = []
    for level in (0, 1, 6):
        started = time.perf_counter()
        encoded = [pc.encode_product(kind, batch, level) for kind, batch in pc.batches(items)]
        encode_s = time.perf_counter() - started
        started = time.perf_counter()
        for (kind, _batch), data in zip(pc.batches(items), encoded, strict=True):
            pc.decode_product(data, kind)
        decode_s = time.perf_counter() - started
        levels.append((level, sum(len(data) for data in encoded), encode_s, decode_s))
    del wire, entry, imported, items, encoded  # timed as an application that holds no other project
    gc.collect()

    parses.clear()
    loaded, opened, products_s = await _timed_open(target, "loaded.coypub")
    assert parses == [] and opened["warnings"] == []

    with monkeypatch.context() as forced:
        forced.setattr(handlers, "stored_payloads", lambda *args, **kwargs: (None, None))
        reread, _again, reread_s = await _timed_open(target, "reread.coypub")
    assert parses == ["run_snapshot_import"]
    _assert_same_payloads(_payloads_of(loaded), _payloads_of(reread))
    print(
        f"\nT-181 50 MB Overpass snapshot: body {len(body) / 1e6:.1f} MB, {count} objects;"
        f" import {import_s:.1f} s; save {save_s:.2f} s; stored products {stored / 1e6:.1f} MB at level"
        f" {pc.LEVEL}; file {target.stat().st_size / 1e6:.1f} MB; open from products {products_s:.2f} s;"
        f" open with a re-read {reread_s:.1f} s"
    )
    for level, size, encode_s, decode_s in levels:
        print(f"  zlib level {level}: {size / 1e6:.1f} MB, encode {encode_s:.2f} s, decode {decode_s:.2f} s")
    assert products_s < 5.0, f"the open from products took {products_s:.1f} s"
