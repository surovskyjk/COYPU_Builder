"""The parse cache (T-163 contract 5, F81): an import reuses the parse its inspect made, a file that changed
on disk
is parsed again, and the cache holds at most two parses and 512 MiB by estimate, dropping them after ten
minutes."""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from coypu_io_gis import jobs
from coypu_io_gis.sources import registry
from coypu_io_gis.sources.registry import ParseCache, parse_nbytes, parse_scope
from coypu_io_gis.vector import packed

TARGET = "coypu_io_gis.vector.geojson:parse_file"


@dataclass(frozen=True)
class _Packed:
    positions: np.ndarray
    records: bytes


@dataclass(frozen=True)
class _Parsed:
    packed: _Packed


def _parsed(megabytes: float = 0.001) -> _Parsed:
    count = int(megabytes * 1024 * 1024) // 8
    return _Parsed(_Packed(np.zeros(count, dtype=np.float64), b""))


def _counting_runner(monkeypatch) -> list[int]:
    """Replaces the child-or-thread parse with a stub that counts its calls and returns a parse of 1 KiB."""
    calls: list[int] = []

    def run(target, path, limit_bytes=None, label=None, token=None):
        calls.append(1)
        return _parsed(megabytes=1 / 1024)

    monkeypatch.setattr(jobs, "run_parse", run)
    return calls


def _write(path: Path, text: str) -> None:
    path.write_bytes(text.encode("utf-8"))


def test_a_second_scope_with_the_same_cache_reuses_the_parse(tmp_path, monkeypatch):
    source = tmp_path / "source.geojson"
    _write(source, '{"type": "FeatureCollection", "features": []}')
    calls = _counting_runner(monkeypatch)
    cache = ParseCache()
    with parse_scope(cache):
        packed.parse_once("geojson", source, TARGET)
    with parse_scope(cache):
        packed.parse_once("geojson", source, TARGET)
    assert len(calls) == 1


def test_a_file_whose_bytes_change_is_parsed_again_at_the_same_size_and_mtime(tmp_path, monkeypatch):
    # the reviewer's staleness: the same size and the same mtime_ns, different bytes (T-163 contract 5)
    source = tmp_path / "source.geojson"
    _write(source, "x" * 40)
    before = source.stat()
    calls = _counting_runner(monkeypatch)
    cache = ParseCache()
    with parse_scope(cache):
        packed.parse_once("geojson", source, TARGET)
    _write(source, "y" * 40)
    assert source.stat().st_size == before.st_size
    os.utime(source, ns=(before.st_atime_ns, before.st_mtime_ns))
    with parse_scope(cache):
        packed.parse_once("geojson", source, TARGET)
    assert len(calls) == 2


def test_the_same_bytes_under_another_path_are_one_parse(tmp_path, monkeypatch):
    first = tmp_path / "first.geojson"
    second = tmp_path / "second" / "copy.geojson"
    second.parent.mkdir()
    _write(first, '{"type": "FeatureCollection", "features": []}')
    _write(second, '{"type": "FeatureCollection", "features": []}')
    calls = _counting_runner(monkeypatch)
    cache = ParseCache()
    with parse_scope(cache):
        packed.parse_once("geojson", first, TARGET)
    with parse_scope(cache):
        packed.parse_once("geojson", second, TARGET)
    assert len(calls) == 1


def test_a_touched_file_with_the_same_bytes_is_not_parsed_again(tmp_path, monkeypatch):
    # the key is the content, so a later mtime with the same bytes is the same parse (the choice of T-163 A,
    # F81)
    source = tmp_path / "source.geojson"
    _write(source, '{"type": "FeatureCollection", "features": []}')
    calls = _counting_runner(monkeypatch)
    cache = ParseCache()
    with parse_scope(cache):
        packed.parse_once("geojson", source, TARGET)
    before = source.stat()
    os.utime(source, ns=(before.st_atime_ns, before.st_mtime_ns + 1_000_000_000))
    with parse_scope(cache):
        packed.parse_once("geojson", source, TARGET)
    assert len(calls) == 1


def test_a_different_byte_limit_is_a_different_parse(tmp_path, monkeypatch):
    source = tmp_path / "source.geojson"
    _write(source, '{"type": "FeatureCollection", "features": []}')
    calls = _counting_runner(monkeypatch)
    cache = ParseCache()
    with parse_scope(cache):
        packed.parse_once("geojson", source, TARGET, 10**9)
        packed.parse_once("geojson", source, TARGET, 10**8)
    assert len(calls) == 2


def test_inspect_then_import_with_a_store_parses_once(tmp_path, monkeypatch):
    # the server's own calls (coypu_server/handlers.py): inspect_source, then run_import with a project store,
    # so the import reads a uuid-named working copy of the file (F81)
    from coypu_document.store import ProjectStore
    from coypu_io_gis.sources.runner import inspect_source, run_import
    from coypu_io_gis.vector import geojson, register_vector_readers
    from coypu_kernel.crs import ProjectCRS
    from coypu_model.sources import ImportSettings, SourceKind

    register_vector_readers()
    source = tmp_path / "buildings.geojson"
    _write(source, _buildings_geojson(40))
    real = geojson.parse_file
    calls: list[Path] = []

    def counting(path, *args, **kwargs):
        calls.append(Path(path))
        return real(path, *args, **kwargs)

    monkeypatch.setattr(geojson, "parse_file", counting)
    inspect_source(source, None, SourceKind.BUILDINGS)
    assert len(calls) == 1
    store = ProjectStore.create()
    run_import(
        source,
        SourceKind.BUILDINGS,
        ImportSettings(horizontal_crs="EPSG:4326"),
        ProjectCRS("EPSG:5514"),
        {},
        store=store,
    )
    assert len(calls) == 1, [str(path) for path in calls]


_OSM_BUILDING = """<?xml version="1.0" encoding="UTF-8"?>
<osm version="0.6">
 <node id="1" lat="50.10" lon="14.40"/>
 <node id="2" lat="50.10" lon="14.401"/>
 <node id="3" lat="50.101" lon="14.401"/>
 <node id="4" lat="50.101" lon="14.40"/>
 <way id="10">
  <nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="4"/><nd ref="1"/>
  <tag k="building" v="yes"/>
 </way>
</osm>
"""


def test_osm_inspect_then_import_parses_once(tmp_path, monkeypatch):
    from coypu_document.store import ProjectStore
    from coypu_io_gis.sources.runner import inspect_source, run_import
    from coypu_io_gis.vector import osm_xml, register_vector_readers
    from coypu_kernel.crs import ProjectCRS
    from coypu_model.sources import ImportSettings, SourceKind

    register_vector_readers()
    source = tmp_path / "snapshot.osm"
    _write(source, _OSM_BUILDING)
    real = osm_xml._parse_document
    calls: list[Path] = []

    def counting(path, kind, token=None):
        calls.append(Path(path))
        return real(path, kind, token)

    monkeypatch.setattr(osm_xml, "_parse_document", counting)
    inspect_source(source, None, SourceKind.BUILDINGS)
    store = ProjectStore.create()
    outcome = run_import(
        source,
        SourceKind.BUILDINGS,
        ImportSettings(horizontal_crs="EPSG:4326"),
        ProjectCRS("EPSG:5514"),
        {},
        store=store,
    )
    assert len(calls) == 1, [str(path) for path in calls]
    assert outcome.dataset.kind is SourceKind.BUILDINGS


def _buildings_geojson(count: int) -> str:
    features = []
    for index in range(count):
        x, y = 14.40 + index * 1e-4, 50.10
        ring = [[x, y], [x + 5e-5, y], [x + 5e-5, y + 5e-5], [x, y + 5e-5], [x, y]]
        features.append(
            {
                "type": "Feature",
                "properties": {"building": "yes"},
                "geometry": {"type": "Polygon", "coordinates": [ring]},
            }
        )
    return json.dumps({"type": "FeatureCollection", "features": features})


def test_a_different_parse_target_is_a_different_parse(tmp_path, monkeypatch):
    source = tmp_path / "source.geojson"
    _write(source, '{"type": "FeatureCollection", "features": []}')
    calls = _counting_runner(monkeypatch)
    cache = ParseCache()
    with parse_scope(cache):
        packed.parse_once("geojson", source, TARGET)
        packed.parse_once("geojson", source, "coypu_io_gis.vector.cityjson:parse_file")
    assert len(calls) == 2


def test_a_scope_without_a_cache_parses_every_time(tmp_path, monkeypatch):
    source = tmp_path / "source.geojson"
    _write(source, '{"type": "FeatureCollection", "features": []}')
    calls = _counting_runner(monkeypatch)
    with parse_scope(None):
        packed.parse_once("geojson", source, TARGET)
    with parse_scope(None):
        packed.parse_once("geojson", source, TARGET)
    assert len(calls) == 2


def test_the_cache_keeps_at_most_two_entries_and_evicts_the_least_recently_used():
    cache = ParseCache(entries=2, max_bytes=10**9, ttl_s=600.0)
    cache.offer(("a",), _parsed())
    cache.offer(("b",), _parsed())
    assert cache.get(("a",)) is not registry._MISS  # touching "a" makes "b" the least recent
    cache.offer(("c",), _parsed())
    assert len(cache) == 2
    assert cache.get(("b",)) is registry._MISS
    assert cache.get(("a",)) is not registry._MISS
    assert cache.get(("c",)) is not registry._MISS


def test_the_cache_keeps_at_most_its_byte_limit_by_estimate():
    one = _parsed(megabytes=1.0)
    limit = parse_nbytes(one) * 2
    cache = ParseCache(entries=10, max_bytes=limit, ttl_s=600.0)
    for key in ("a", "b", "c"):
        cache.offer((key,), _parsed(megabytes=1.0))
    assert len(cache) == 2
    assert cache.nbytes <= limit


def test_a_parse_larger_than_the_byte_limit_is_not_kept():
    cache = ParseCache(entries=2, max_bytes=1024, ttl_s=600.0)
    cache.offer(("big",), _parsed(megabytes=1.0))
    assert len(cache) == 0


def test_an_import_drops_the_parse_it_used(tmp_path, monkeypatch):
    source = tmp_path / "source.geojson"
    _write(source, '{"type": "FeatureCollection", "features": []}')
    calls = _counting_runner(monkeypatch)
    cache = ParseCache()
    with parse_scope(cache):
        packed.parse_once("geojson", source, TARGET)
    assert len(cache) == 1
    with parse_scope(cache, consume=True):
        packed.parse_once("geojson", source, TARGET)
    assert len(cache) == 0
    with parse_scope(cache):
        packed.parse_once("geojson", source, TARGET)
    assert len(calls) == 2


def test_an_offer_drops_the_entries_past_the_ttl_without_a_lookup():
    cache = ParseCache(entries=5, max_bytes=10**9, ttl_s=0.05)
    cache.offer(("a",), _parsed())
    time.sleep(0.1)
    cache.offer(("b",), _parsed())
    assert len(cache) == 1
    assert cache.nbytes == parse_nbytes(_parsed())


def test_a_value_without_an_estimate_is_never_kept():
    cache = ParseCache()
    cache.offer(("plain",), object())
    assert len(cache) == 0


def test_a_parse_older_than_the_ttl_is_dropped_when_next_looked_for():
    cache = ParseCache(ttl_s=0.01)
    cache.offer(("a",), _parsed())
    time.sleep(0.05)
    assert cache.get(("a",)) is registry._MISS
    assert len(cache) == 0


def test_parse_nbytes_counts_the_arrays_and_the_records_blob():
    value = _Parsed(_Packed(np.zeros(100, dtype=np.float64), b"x" * 50))
    assert parse_nbytes(value) == 100 * 8 + 50
    assert parse_nbytes(object()) is None


def test_concurrent_offers_keep_the_limits():
    cache = ParseCache(entries=2, max_bytes=10**9, ttl_s=600.0)

    def offer(start: int) -> None:
        for index in range(start, start + 50):
            cache.offer((index,), _parsed())

    threads = [threading.Thread(target=offer, args=(start,)) for start in range(0, 400, 50)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(cache) <= 2
    assert cache.nbytes <= 2 * parse_nbytes(_parsed())


# --- shapefile and GeoPackage parses keyed on content (T-163, round 2, item 1) --------------------


def _areas_shapefile(path: Path, x: float) -> Path:
    import shapefile as pyshp

    writer = pyshp.Writer(str(path.with_suffix("")), shapeType=pyshp.POLYGON)
    writer.field("name", "C", size=8)
    writer.poly([[(x, 50.0), (x + 0.01, 50.0), (x + 0.01, 50.01), (x, 50.01), (x, 50.0)]])
    writer.record("a")
    writer.close()
    return path


def _areas_geopackage(path: Path, x: float) -> Path:
    import shapely

    from fixtures.synthetic.vector import write_gpkg

    polygon = shapely.Polygon([(x, 50.0), (x + 0.01, 50.0), (x + 0.01, 50.01), (x, 50.01)])
    return write_gpkg(path, {"survey": [(polygon, {"name": "a"})]}, srs_id=4326)


def _same_size_and_mtime(path: Path, new: bytes) -> None:
    before = path.stat()
    path.write_bytes(new)
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    after = path.stat()
    assert (after.st_size, after.st_mtime_ns) == (before.st_size, before.st_mtime_ns)


def _count_calls(monkeypatch, module, name: str) -> list[tuple]:
    calls: list[tuple] = []
    real = getattr(module, name)

    def counting(*args, **kwargs):
        calls.append(args)
        return real(*args, **kwargs)

    monkeypatch.setattr(module, name, counting)
    return calls


def test_a_shapefile_whose_bytes_change_at_the_same_size_and_mtime_is_parsed_again(tmp_path, monkeypatch):
    from coypu_io_gis.sources.runner import inspect_source
    from coypu_io_gis.vector import register_vector_readers
    from coypu_io_gis.vector import shapefile as shapefile_module
    from coypu_model.sources import SourceKind

    register_vector_readers()
    calls = _count_calls(monkeypatch, shapefile_module, "_parse_document")
    path = _areas_shapefile(tmp_path / "areas.shp", 14.4)
    other = _areas_shapefile(tmp_path / "other.shp", 15.4)
    first = inspect_source([path], None, SourceKind.BUILDINGS)[1]
    assert len(calls) == 1
    _same_size_and_mtime(path, other.read_bytes())
    second = inspect_source([path], None, SourceKind.BUILDINGS)[1]
    assert len(calls) == 2  # the new bytes were parsed, not the cached ones
    assert second.extent != first.extent


def test_a_gpkg_whose_bytes_change_at_the_same_size_and_mtime_is_parsed_again(tmp_path, monkeypatch):
    from coypu_io_gis.sources.runner import inspect_source
    from coypu_io_gis.vector import geopackage as gpkg_module
    from coypu_io_gis.vector import register_vector_readers
    from coypu_model.sources import SourceKind

    register_vector_readers()
    calls = _count_calls(monkeypatch, gpkg_module, "_read_layer")
    path = _areas_geopackage(tmp_path / "areas.gpkg", 14.4)
    other = _areas_geopackage(tmp_path / "other.gpkg", 15.4)
    first = inspect_source([path], None, SourceKind.BUILDINGS)[1]
    assert len(calls) == 1
    _same_size_and_mtime(path, other.read_bytes())
    second = inspect_source([path], None, SourceKind.BUILDINGS)[1]
    assert len(calls) == 2
    assert second.extent != first.extent


def test_a_shapefile_inspected_then_imported_with_a_store_is_parsed_once(tmp_path, monkeypatch):
    from coypu_document.store import ProjectStore
    from coypu_io_gis.sources.runner import inspect_source, run_import
    from coypu_io_gis.vector import register_vector_readers
    from coypu_io_gis.vector import shapefile as shapefile_module
    from coypu_kernel.crs import ProjectCRS
    from coypu_model.sources import ImportSettings, SourceKind

    register_vector_readers()
    calls = _count_calls(monkeypatch, shapefile_module, "_parse_document")
    path = _areas_shapefile(tmp_path / "areas.shp", 14.4)
    inspect_source([path], None, SourceKind.BUILDINGS)
    assert len(calls) == 1
    run_import(
        path,
        SourceKind.BUILDINGS,
        ImportSettings(horizontal_crs="EPSG:4326"),
        ProjectCRS("EPSG:5514"),
        {},
        store=ProjectStore.create(),
    )
    assert len(calls) == 1, [str(args[0]) for args in calls]


def test_a_gpkg_inspected_then_imported_with_a_store_is_parsed_once(tmp_path, monkeypatch):
    from coypu_document.store import ProjectStore
    from coypu_io_gis.sources.runner import inspect_source, run_import
    from coypu_io_gis.vector import geopackage as gpkg_module
    from coypu_io_gis.vector import register_vector_readers
    from coypu_kernel.crs import ProjectCRS
    from coypu_model.sources import ImportSettings, SourceKind

    register_vector_readers()
    calls = _count_calls(monkeypatch, gpkg_module, "_read_layer")
    path = _areas_geopackage(tmp_path / "areas.gpkg", 14.4)
    inspect_source([path], None, SourceKind.BUILDINGS)
    assert len(calls) == 1
    run_import(
        path,
        SourceKind.BUILDINGS,
        ImportSettings(horizontal_crs="EPSG:4326"),
        ProjectCRS("EPSG:5514"),
        {},
        store=ProjectStore.create(),
    )
    assert len(calls) == 1, [str(args[0]) for args in calls]
