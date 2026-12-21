"""T-215 B (contracts 16 and 17, criteria 14, 15 and 17): `drawing.compose` through the feature map. The
answer comes from the cache when the sheet's key is current: a viewport edit on one sheet leaves its
neighbour cached, an undo finds the earlier answer, a design edit and a style change recompose. The
paper coordinates are the composed sheet's, the font is the package's file, dashes are cut into their
runs, and the cache keeps 64 compositions and cancels a sheet's earlier request. Timing follows the
budgets of ADR 0023 (`timing_budget`)."""

from __future__ import annotations

import hashlib
import time
from importlib import resources

import numpy as np

from coypu_drafting.compose import compose_sheet
from coypu_drafting.model import Path, Symbol, Text
from coypu_drafting.text import text_origin
from coypu_io_drawings.fonts import load_font_metrics
from coypu_kernel.cancel import CancelToken
from coypu_server.drawing_cache import Composition, DrawingCache
from coypu_server.drawing_context import composition_key, prepare
from coypu_server.drawing_views import compose_wire, dash_runs
from fixtures.synthetic.placement import bend_session
from test_document_edits import Wire
from timing_budget import assert_within_budget, measuring

ROUNDS = 7
ALIGNED_BUDGET_MS = 50.0
CACHED_BUDGET_MS = 20.0


async def _wire() -> tuple[Wire, str]:
    session, design_id = await bend_session()
    return Wire(session.project), design_id


async def _two_sheets(wire: Wire, design_id: str) -> tuple[str, str]:
    set_id = (await wire.ok("sheet_set.create", {"name": "Set A"}))["sheet_set_id"]
    plan = (
        await wire.ok(
            "sheet.create",
            {
                "sheet_set_id": set_id,
                "title": "Plan",
                "template": "a1_landscape",
                "style": "neutral",
            },
        )
    )["sheet_id"]
    legend = (
        await wire.ok(
            "sheet.create",
            {
                "sheet_set_id": set_id,
                "title": "Legend",
                "template": "a1_landscape",
                "style": "neutral",
            },
        )
    )["sheet_id"]
    await wire.ok(
        "viewport.add",
        {
            "sheet_id": plan,
            "viewport": {
                "kind": "plan",
                "rect": [20, 20, 380, 240],
                "scale_n": 500,
                "target": {
                    "kind": "alignment_range",
                    "alignment_id": design_id,
                    "s_from": 0.0,
                    "s_to": 3000.0,
                },
            },
        },
    )
    await wire.ok(
        "viewport.add",
        {
            "sheet_id": legend,
            "viewport": {
                "kind": "legend",
                "rect": [20, 20, 120, 60],
                "scale_n": 1,
            },
        },
    )
    return plan, legend


async def _compose(wire: Wire, sheet_id: str) -> tuple[dict, dict]:
    reply, blobs, _events = await wire.call("drawing.compose", {"sheet_id": sheet_id})
    assert reply.type == "res", reply.error
    return reply.result, blobs


async def test_a_viewport_edit_leaves_the_neighbouring_sheet_cached_and_an_undo_finds_the_earlier_answer():
    wire, design_id = await _wire()
    plan, legend = await _two_sheets(wire, design_id)
    first_plan, _ = await _compose(wire, plan)
    first_legend, _ = await _compose(wire, legend)
    assert first_plan["cached"] is False and first_legend["cached"] is False

    await wire.ok("viewport.set", {"sheet_id": plan, "viewport_id": "v1", "scale_n": 1000})

    legend_again, _ = await _compose(wire, legend)
    assert legend_again["cached"] is True
    assert legend_again["digest"] == first_legend["digest"]
    plan_edited, _ = await _compose(wire, plan)
    assert plan_edited["cached"] is False
    assert plan_edited["digest"] != first_plan["digest"]

    await wire.ok("history.undo")
    plan_undone, _ = await _compose(wire, plan)
    assert plan_undone["cached"] is True
    assert plan_undone["digest"] == first_plan["digest"]


async def test_a_design_edit_recomposes_both_sheets():
    wire, design_id = await _wire()
    plan, legend = await _two_sheets(wire, design_id)
    await _compose(wire, plan)
    await _compose(wire, legend)
    await wire.ok(
        "design.edit",
        {
            "design_id": design_id,
            "edit": {"kind": "set_radius", "index": 1, "radius": 1800.0},
        },
    )
    assert (await _compose(wire, plan))[0]["cached"] is False
    assert (await _compose(wire, legend))[0]["cached"] is False


async def test_a_style_change_recomposes_the_sheet():
    wire, design_id = await _wire()
    plan, _legend = await _two_sheets(wire, design_id)
    await _compose(wire, plan)
    await wire.ok("sheet.set", {"sheet_id": plan, "style": "neutral_cs"})
    assert (await _compose(wire, plan))[0]["cached"] is False


async def test_the_key_names_the_style_by_hash_even_when_the_row_text_is_the_same():
    wire, design_id = await _wire()
    plan, _legend = await _two_sheets(wire, design_id)
    prepared = prepare(wire.project, plan)
    row = wire.project.design[plan]
    record = prepared.sheet
    from coypu_document import sheet_rows

    stored = sheet_rows.sheet_of(row.data)
    other = stored.__class__(**{**stored.__dict__, "style": "f" * 64})
    layout = prepared.view._layout
    first = composition_key(row, stored, layout, prepared.key[5])
    second = composition_key(row, other, layout, prepared.key[5])
    assert first[3] != second[3]
    assert first != second
    assert record.number == stored.number


async def test_the_wire_answer_carries_the_composed_text_origins_and_the_package_font():
    wire, design_id = await _wire()
    plan, _legend = await _two_sheets(wire, design_id)
    prepared = prepare(wire.project, plan)
    metrics = load_font_metrics()
    composed = compose_sheet(prepared.view, prepared.sheet, prepared.definitions, metrics)
    result = compose_wire(prepared, None).result
    paper_texts = [item for item in composed.paper_items if isinstance(item, Text)]
    assert len(result["texts"]) == len(paper_texts)
    for wire_text, text in zip(result["texts"], paper_texts, strict=True):
        assert wire_text["text"] == text.text
        origin = text_origin(text, metrics)
        assert abs(wire_text["origin"][0] - origin[0]) <= 1e-9
        assert abs(wire_text["origin"][1] - origin[1]) <= 1e-9

    font_reply, font_blobs, _events = await wire.call("drawing.font", {"face": "regular"})
    assert font_reply.type == "res"
    package_file = resources.files("coypu_io_drawings") / "fonts" / "NotoSans-Regular.ttf"
    assert (
        hashlib.sha256(bytes(font_blobs["font"])).hexdigest()
        == hashlib.sha256(package_file.read_bytes()).hexdigest()
    )


async def test_the_paper_points_of_a_solid_path_are_the_composed_points_within_a_micrometre():
    wire, design_id = await _wire()
    plan, _legend = await _two_sheets(wire, design_id)
    prepared = prepare(wire.project, plan)
    composed = compose_sheet(prepared.view, prepared.sheet, prepared.definitions, load_font_metrics())
    layers = {layer.name: layer for layer in composed.layers}
    solid = [
        item
        for item in composed.paper_items
        if isinstance(item, Path)
        and (item.fill is None or item.fill.kind == "solid")
        and (item.pen or layers[item.layer].pen).linetype is None
    ]  # a solid fill is sent as a filled path and then its outline, which this list stands for (T-216 B)
    composition = compose_wire(prepared, None)
    result, points = composition.result, composition.blobs["points"]
    symbol_keys = {item.key for item in composed.paper_items if isinstance(item, Symbol)}
    starts = np.cumsum([0] + [entry["count"] for entry in result["paths"]])
    wire_paths = [
        (entry, int(start))
        for entry, start in zip(result["paths"], starts, strict=False)
        if entry["viewport"] is None and not entry["filled"] and entry["key"] not in symbol_keys
    ]
    assert len(wire_paths) == len(solid)
    for (entry, offset), path in zip(wire_paths, solid, strict=True):
        assert entry["count"] == len(path.points)
        block = points[offset : offset + entry["count"]]
        assert np.max(np.abs(block.astype(np.float64) - path.points)) <= 1e-3


def test_a_dashed_polyline_is_cut_into_its_on_runs_and_a_run_passes_a_corner():
    straight = np.array([[0.0, 0.0], [10.0, 0.0]])
    runs = dash_runs(straight, False, (2.0, -1.0))
    assert [round(float(np.sum(np.hypot(*np.diff(run, axis=0).T))), 9) for run in runs] == [
        2.0,
        2.0,
        2.0,
        1.0,
    ]

    corner = np.array([[0.0, 0.0], [5.0, 0.0], [5.0, 5.0]])
    (first, *_rest) = dash_runs(corner, False, (6.0, -1.0))
    assert np.allclose(first, [[0.0, 0.0], [5.0, 0.0], [5.0, 1.0]])


def test_the_cache_keeps_64_compositions_and_drops_the_least_recently_used():
    cache = DrawingCache()
    keys = [tuple(str(index) for _ in range(6)) for index in range(65)]
    for key in keys[:64]:
        cache.store(key, Composition({}, {}))
    assert cache.lookup(keys[0]) is not None
    cache.store(keys[64], Composition({}, {}))
    assert len(cache.compositions) == 64
    assert cache.lookup(keys[1]) is None
    assert cache.lookup(keys[0]) is not None


def test_a_newer_request_for_a_sheet_cancels_the_one_in_flight():
    cache = DrawingCache()
    older = CancelToken(label="older")
    newer = CancelToken(label="newer")
    cache.begin("sheet-1", older)
    cache.begin("sheet-1", newer)
    assert older.cancelled
    assert not newer.cancelled
    cache.end("sheet-1", newer)
    assert cache.running.get("sheet-1") is None


def test_the_rows_digest_is_computed_once_per_history_position():
    cache = DrawingCache()
    calls: list[int] = []

    def compute() -> str:
        calls.append(1)
        return "digest-1"

    assert cache.rows_digest((3, 0), "variant-1", compute) == "digest-1"
    assert cache.rows_digest((3, 0), "variant-1", compute) == "digest-1"
    assert len(calls) == 1


async def test_an_a1_sheet_with_a_title_block_and_a_legend_composes_within_the_budget():
    wire, _design_id = await _wire()
    set_id = (await wire.ok("sheet_set.create", {"name": "Budget"}))["sheet_set_id"]
    sheet = (
        await wire.ok(
            "sheet.create",
            {
                "sheet_set_id": set_id,
                "title": "Legend only",
                "template": "a1_landscape",
                "style": "neutral",
            },
        )
    )["sheet_id"]
    await wire.ok(
        "viewport.add",
        {
            "sheet_id": sheet,
            "viewport": {
                "kind": "legend",
                "rect": [20, 20, 120, 60],
                "scale_n": 1,
            },
        },
    )
    prepared = prepare(wire.project, sheet)
    compose_wire(prepared, None)
    samples: list[float] = []
    with measuring():
        for _ in range(ROUNDS):
            start = time.perf_counter()
            compose_wire(prepared, None)
            samples.append((time.perf_counter() - start) * 1000.0)
    assert_within_budget(samples, ALIGNED_BUDGET_MS, "drawing.compose of an A1 title block and legend")


async def test_a_cached_answer_is_within_the_cached_budget():
    wire, design_id = await _wire()
    plan, _legend = await _two_sheets(wire, design_id)
    await _compose(wire, plan)
    samples: list[float] = []
    with measuring():
        for _ in range(ROUNDS):
            start = time.perf_counter()
            result, _blobs = await _compose(wire, plan)
            samples.append((time.perf_counter() - start) * 1000.0)
            assert result["cached"] is True
    assert_within_budget(samples, CACHED_BUDGET_MS, "drawing.compose answered from the cache")


async def test_a_deleted_target_is_reported_and_the_sheet_still_composes_and_keeps_its_id(tmp_path):
    wire, design_id = await _wire()
    plan, _legend = await _two_sheets(wire, design_id)
    intact, _ = await _compose(wire, plan)
    assert [issue for issue in intact["issues"] if issue["key"] == "drawing.target_missing"] == []

    await wire.ok("design.delete", {"design_id": design_id})

    composed, _ = await _compose(wire, plan)
    english = f"viewport 'v1' names the design '{design_id}' the variant lacks"
    assert [issue for issue in composed["issues"] if issue["key"] == "drawing.target_missing"] == [
        {
            "key": "drawing.target_missing",
            "message": english,
            "args": {"id": design_id, "viewport": "v1"},
            "viewport_id": "v1",
        }
    ]
    exported = await wire.ok(
        "drawing.export", {"sheet_ids": [plan], "format": "svg", "path": str(tmp_path / "plan.svg")}
    )
    assert {"sheet_id": plan, "key": "drawing.target_missing", "message": english} in [
        {name: issue[name] for name in ("sheet_id", "key", "message")} for issue in exported["issues"]
    ]
    assert composed["paths"] and len(composed["digest"]) == 64
    sheet = await wire.ok("sheet.get", {"sheet_id": plan})
    assert sheet["viewports"][0]["target"]["alignment_id"] == design_id
