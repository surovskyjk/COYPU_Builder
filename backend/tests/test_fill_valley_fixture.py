"""T-262 contract 6: the synthetic valley surface gives the Kralupy track a fill, and its file is the one its
generator writes.

The generator (`fixtures/synthetic/fill_valley.py`) is run again and its text compared with the committed
file byte for byte. Through the protocol, the Kralupy design with the double-track section on that surface is
in fill on both sides at a station on the valley's floor and in cut on the coarse surface beyond it, which is
what `corridor_pick_1280` needs to find a fill slope.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from test_corridor_sweep import kralupy_double_track
from test_document_edits import Wire

SYNTHETIC = Path(__file__).parent / "fixtures" / "synthetic"
FIXTURE = SYNTHETIC / "fill_valley_tin.xml"
REPO = Path(__file__).resolve().parents[2]
SCENARIO = REPO / "client" / "tools" / "capture" / "scenarios" / "corridor_pick_1280.json"


def generator():
    spec = importlib.util.spec_from_file_location("fill_valley", SYNTHETIC / "fill_valley.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(spec.name, module)
    spec.loader.exec_module(module)
    return module


def test_the_valley_surface_is_what_its_generator_writes_with_lf_and_under_100_kb():
    data = FIXTURE.read_bytes()
    assert generator().text().encode("utf-8") == data
    assert b"\r" not in data and len(data) < 100_000
    assert b"Not survey data" in data


def test_the_pick_capture_imports_the_valley_surface():
    assert "backend/tests/fixtures/synthetic/fill_valley_tin.xml" in SCENARIO.read_text(encoding="utf-8")


@pytest.mark.parametrize(("station", "kinds"), [(15100.0, ("fill", "fill")), (16300.0, ("cut", "cut"))])
async def test_on_the_valley_floor_the_kralupy_track_is_in_fill_and_beyond_it_in_cut(station, kinds):
    wire = Wire()
    design = await kralupy_double_track(wire.ok)
    settings = {"horizontal_crs": "EPSG:5514"}
    await wire.ok("import.run", {"path": str(FIXTURE), "kind": "terrain", "settings": settings})
    section = await wire.ok("corridor.section", {"design_id": design, "station": station})
    assert tuple(section["daylight_kind"]) == kinds
    if kinds[0] == "fill":
        assert section["fill_area"] > 50.0 and section["cut_area"] == pytest.approx(0.0, abs=1e-9)
