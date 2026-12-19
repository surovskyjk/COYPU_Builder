"""T-248 contract 5 (F195): a plan sheet composed before `corridor.build` is not served from the cache after
it. The plan draws the corridor's feature lines from the build, so the second composition must show them.
Synthetic data only: a line design, a built-in section and a flat analytic ground."""

from __future__ import annotations

import numpy as np

from coypu_server import handlers
from test_corridor_sweep import Ground, flat
from test_document_edits import Wire
from test_sections import line_design


class _PlanGround(Ground):
    """The analytic ground with the `heights` a plan's contours read as well."""

    def heights(self, e, n) -> np.ndarray:
        return self.heights_and_source(e, n)[0]


def _use_flat_ground(monkeypatch) -> None:
    async def ensure(session, project):
        cache = project.terrain_cache()
        cache.stack = _PlanGround(flat)
        return cache

    monkeypatch.setattr(handlers, "_ensure_terrain", ensure)


async def _plan_sheet(wire: Wire, design_id: str, start: float, end: float) -> str:
    set_id = (await wire.ok("sheet_set.create", {"name": "Set A"}))["sheet_set_id"]
    sheet = (
        await wire.ok(
            "sheet.create",
            {"sheet_set_id": set_id, "title": "Plan", "template": "a1_landscape", "style": "neutral"},
        )
    )["sheet_id"]
    target = {"kind": "alignment_range", "alignment_id": design_id, "s_from": start, "s_to": end}
    viewport = {"kind": "plan", "rect": [20, 20, 780, 560], "scale_n": 5000, "target": target}
    await wire.ok("viewport.add", {"sheet_id": sheet, "viewport": viewport})
    return sheet


async def _compose(wire: Wire, sheet_id: str) -> dict:
    reply, _blobs, _events = await wire.call("drawing.compose", {"sheet_id": sheet_id})
    assert reply.type == "res", reply.error
    return reply.result


def _corridor_layers(result: dict) -> set[str]:
    return {path["layer"] for path in result["paths"] if path["layer"].startswith("corridor.")}


async def test_a_plan_composed_before_the_corridor_build_shows_its_feature_lines_after_it(monkeypatch):
    _use_flat_ground(monkeypatch)
    wire = Wire()
    design_id, start, end = await line_design(wire)
    listed = (await wire.ok("section.list"))["sections"]
    section = next(s["section_ref"] for s in listed if s["name"] == "heavy_rail_ballasted_single")
    region = {"station_from": start, "station_to": end, "section_ref": section}
    await wire.ok("section.assign", {"design_id": design_id, "regions": [region]})
    sheet = await _plan_sheet(wire, design_id, start, end)

    before = await _compose(wire, sheet)
    assert before["cached"] is False
    assert _corridor_layers(before) == set()
    assert await _compose(wire, sheet) == {**before, "cached": True}

    await wire.ok("corridor.build", {"design_id": design_id, "spacing_m": 5.0})

    after = await _compose(wire, sheet)
    assert after["cached"] is False
    assert after["content_key"] != before["content_key"]
    assert _corridor_layers(after), sorted({path["layer"] for path in after["paths"]})
    again = await _compose(wire, sheet)
    assert again["cached"] is True
    assert again["digest"] == after["digest"]
