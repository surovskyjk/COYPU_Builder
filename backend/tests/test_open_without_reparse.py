"""The OSM XML reader classifies each distinct tag set once (T-163 contract 6, the part that does not need
T-166): a
file repeats a few tag sets many thousand times, and the probe that classifies a tag set runs once per set.
The
open of a saved project without re-parse (F90) is T-166's; this test covers only the parse's own memo."""

from __future__ import annotations

from coypu_io_gis.vector import osm_xml
from coypu_model.context import GeometryType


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
