"""An attached drawing beneath a plan (T-283, contract 2, acceptance 2): the chosen layers, the colours and
the weight in the composed sheet, and in its DXF, PDF and SVG."""

from __future__ import annotations

import json

import ezdxf
import pytest

from coypu_drafting.compose import compose_sheet
from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.model import Path as DrawingPath
from coypu_drafting.model import Text
from coypu_drafting.underlay import WEIGHT_RANGE, drawing_layer, paper_colour, underlay_of
from coypu_io_drawings.fonts import load_font_metrics
from coypu_server import handlers
from coypu_server.drawing_context import prepare
from fixtures.synthetic.placement import bend_session
from test_document_edits import Wire
from test_dxf_attach import attach, write_drawing

PLAN, SKETCH, NAMES = (drawing_layer(name) for name in ("PLAN", "SKETCH", "NAMES"))


async def sheet_with(tmp_path, **options) -> tuple[Wire, str, str]:
    session, design_id = await bend_session()
    path = tmp_path / "survey.dxf"
    write_drawing(path)
    source_id = await attach(session, path)
    wire = Wire(session.project)
    set_id = (await wire.ok("sheet_set.create", {"name": "Set"}))["sheet_set_id"]
    sheet = {"sheet_set_id": set_id, "title": "Plan", "template": "a3_landscape", "style": "neutral"}
    sheet_id = (await wire.ok("sheet.create", sheet))["sheet_id"]
    held = {
        key: json.dumps({source_id: value}) if key == "basemap_layers" and isinstance(value, list) else value
        for key, value in options.items()
    }
    viewport = {
        "kind": "plan",
        "rect": [20, 20, 380, 200],
        "scale_n": 1000,
        "target": {"kind": "alignment_range", "alignment_id": design_id, "s_from": 0.0, "s_to": 250.0},
        "options": {"basemap_records": source_id, **held},
    }
    await wire.ok("viewport.add", {"sheet_id": sheet_id, "viewport": viewport})
    return wire, sheet_id, source_id


async def composed(wire: Wire, sheet_id: str):
    terrain = await handlers._ensure_terrain(wire.session, wire.project)
    index = await handlers._context_index(wire.session, wire.project, wire.project.context_cache())
    prepared = prepare(wire.project, sheet_id, terrain=terrain, context=index)
    return compose_sheet(prepared.view, prepared.sheet, prepared.definitions, load_font_metrics())


def underlay_items(sheet) -> list[DrawingPath]:
    return [item for item in sheet.viewports[0].model_items if item.layer.startswith("basemap.dxf.")]


async def test_a_drawing_is_drawn_whole_beneath_the_track_on_layers_of_its_own(tmp_path):
    wire, sheet_id, _source = await sheet_with(tmp_path)
    sheet = await composed(wire, sheet_id)
    items = sheet.viewports[0].model_items
    assert {item.layer for item in underlay_items(sheet)} == {PLAN, SKETCH}  # DIMENSIONS lies off the plan
    assert all(item.pen is None for item in underlay_items(sheet))
    last = max(index for index, item in enumerate(items) if item.layer.startswith("basemap."))
    first = min(index for index, item in enumerate(items) if item.layer.startswith("track"))
    assert last < first
    assert [item.text for item in sheet.paper_items if isinstance(item, Text) and item.layer == NAMES] == [
        "A"
    ]
    own = [layer for layer in sheet.layers if layer.name.startswith("basemap.dxf.")]
    assert {layer.name for layer in own} == {PLAN, SKETCH, NAMES}
    assert {layer.label for layer in own} == {"PLAN", "SKETCH", "NAMES"}


async def test_only_the_chosen_layers_are_drawn_in_the_sheet_and_its_three_exports(tmp_path):
    wire, sheet_id, _source = await sheet_with(
        tmp_path, basemap_layers=["PLAN"], basemap_colours="own", basemap_weight=2.0
    )
    sheet = await composed(wire, sheet_id)
    (line,) = underlay_items(sheet)
    base = next(layer for layer in sheet.layers if layer.name == "basemap")
    assert line.layer == PLAN
    assert (line.pen.colour, line.pen.width_mm) == ("#ff0000", pytest.approx(2.0 * base.pen.width_mm))
    assert [layer.name for layer in sheet.layers if layer.name.startswith("basemap.dxf.")] == [PLAN]
    for fmt in ("dxf", "pdf", "svg"):
        path = tmp_path / f"sheet.{fmt}"
        await wire.ok("drawing.export", {"sheet_ids": [sheet_id], "format": fmt, "path": str(path)})
        if fmt == "dxf":
            doc = ezdxf.readfile(path)
            entities = [
                entity
                for block in (doc.modelspace(), *doc.blocks)
                for entity in block
                if entity.dxf.layer.startswith("basemap.dxf.")
            ]
            assert {entity.dxf.layer for entity in entities} == {PLAN}
            assert {entity.rgb for entity in entities} == {(255, 0, 0)}
            assert SKETCH not in doc.layers
        elif fmt == "svg":
            text = path.read_text(encoding="utf-8")
            assert PLAN in text and "#ff0000" in text.lower() and SKETCH not in text
        else:
            data = path.read_bytes()
            assert data.startswith(b"%PDF") and b"PLAN" in data and b"SKETCH" not in data


async def test_a_bad_option_is_named_and_the_sheet_is_drawn(tmp_path):
    wire, sheet_id, _source = await sheet_with(tmp_path, basemap_layers="{broken")
    sheet = await composed(wire, sheet_id)
    assert {item.layer for item in underlay_items(sheet)} == {PLAN, SKETCH}
    (issue,) = [issue for issue in sheet.issues if issue.key == "drawing.basemap_options"]
    assert issue.args == {"option": "basemap_layers"}


def test_the_options_are_read_with_their_limits():
    assert underlay_of({}) == underlay_of({"basemap_colours": "grey", "basemap_weight": 1})
    assert underlay_of({"basemap_weight": 100.0}).weight == WEIGHT_RANGE[1]
    for name, value in (
        ("basemap_layers", '["PLAN"]'),
        ("basemap_layers", '{"a": "PLAN"}'),
        ("basemap_colours", "pink"),
        ("basemap_weight", float("nan")),
        ("basemap_weight", "2"),
    ):
        assert underlay_of({name: value}).unreadable == name
    style = DrawingStyle.__new__(DrawingStyle)
    assert underlay_of({"basemap_colours": "own"}).pen(style, "basemap.parcels", "#ff0000") is None


def test_a_drawing_layer_name_is_a_sheet_layer_and_two_names_do_not_meet():
    assert drawing_layer("PLAN") == "basemap.dxf.plan"
    assert drawing_layer("Náspy") == "basemap.dxf.naspy"
    assert drawing_layer("A B") != drawing_layer("A_B") != drawing_layer("A/B") != drawing_layer("A B")
    assert len(drawing_layer("x" * 300)) <= 64
    assert paper_colour((255, 255, 255)) == "#000000" and paper_colour((255, 0, 1)) == "#ff0001"
