"""T-282 criterion 3 on the sheets: a plan, a cross-section and a wiring scheme composed from the synthetic
bend with a trench, a cabinet, four signals and a loop of two lamps."""

from __future__ import annotations

import numpy as np
import pytest

from coypu_drafting.model import Path, Symbol, Text
from coypu_drafting.view import PlanCable
from coypu_drafting.views.cables import beside
from coypu_server.drawing_context import composition_key_of
from fixtures.synthetic.placement import ok
from test_cable_commands import fed_session
from test_corridor_sweep import Ground, use_ground

# the plan samples the ground's grid through this member, which the stub of the sweep tests has no need of
Ground.heights = lambda self, e, n: self.heights_and_source(e, n)[0]


async def composed(monkeypatch, *, cables: bool = True, style: str = "neutral"):
    use_ground(monkeypatch, lambda e, n: np.full(np.shape(e), 199.3))
    session, design_id, route, cabinet, _signals, lamps = await fed_session()
    sections = (await ok(session, "section.list"))["sections"]
    ref = next(s["section_ref"] for s in sections if s["name"] == "heavy_rail_ballasted_single")
    region = {"station_from": 0.0, "station_to": 1000.0, "section_ref": ref}
    await ok(session, "section.assign", {"design_id": design_id, "regions": [region]})
    if cables:
        rule = {"cabinet_id": cabinet, "route_id": route, "system": "signalling", "role": "signal"}
        await ok(session, "cable.connect", {**rule, "type": "12 x 1.5", "cores": 12})
        loop = {"cabinet_id": cabinet, "route_id": route, "system": "lighting", "mode": "loop"}
        await ok(session, "cable.connect", {**loop, "object_ids": lamps})
    set_id = (await ok(session, "sheet_set.create", {"name": "Cables"}))["sheet_set_id"]
    params = {"sheet_set_id": set_id, "title": "Cables", "template": "a1_landscape", "style": style}
    sheet_id = (await ok(session, "sheet.create", params))["sheet_id"]
    along = {"kind": "alignment_range", "alignment_id": design_id, "s_from": 80.0, "s_to": 620.0}
    at = {"kind": "stations", "alignment_id": design_id, "stations": [350.0]}
    views = [
        {"kind": "plan", "rect": [30, 400, 700, 150], "scale_n": 1000, "target": along},
        {"kind": "cross_section", "rect": [30, 200, 300, 190], "scale_n": 50, "target": at},
        {"kind": "wiring_scheme", "rect": [340, 60, 390, 330], "scale_n": 1, "target": {"kind": "none"}},
    ]
    for view in views:
        await ok(session, "viewport.add", {"sheet_id": sheet_id, "viewport": view})
    await ok(session, "drawing.compose", {"sheet_id": sheet_id})
    held = session.project.drawings.lookup(composition_key_of(session.project, sheet_id))
    assert held is not None and held.sheet is not None
    return held.sheet


def items_of(sheet, index: int) -> list:
    """What viewport `index` draws: its model items, and the sheet's items inside its frame."""
    viewport = sheet.viewports[index]
    x, y, w, h = viewport.frame.rect

    def inside(item) -> bool:
        if isinstance(item, Path):
            points = item.points
        else:
            points = np.array([item.anchor if isinstance(item, Text) else getattr(item, "at", (-1.0, -1.0))])
        low, high = points.min(axis=0), points.max(axis=0)
        return bool(low[0] >= x and low[1] >= y and high[0] <= x + w and high[1] <= y + h)

    return [*viewport.model_items, *(item for item in sheet.paper_items if inside(item))]


def paths(sheet, index: int, layer: str) -> list[Path]:
    return [item for item in items_of(sheet, index) if isinstance(item, Path) and item.layer == layer]


def symbols(sheet, index: int) -> list[str]:
    items = [item for item in items_of(sheet, index) if isinstance(item, Symbol)]
    return [item.name for item in items if not (item.key or "").startswith("legend:")]


def texts(sheet) -> list[str]:
    return [item.text for item in sheet.paper_items if isinstance(item, Text)]


async def test_the_plan_the_section_and_the_scheme_show_the_cables(monkeypatch):
    sheet = await composed(monkeypatch)
    plan, section, scheme = 0, 1, 2
    assert paths(sheet, plan, "cable.signalling") and paths(sheet, plan, "cable.lighting")
    assert not paths(sheet, plan, "cable.route")
    lines = [paths(sheet, plan, f"cable.{name}")[0].points for name in ("lighting", "signalling")]
    assert lines[0][0, 1] - lines[1][0, 1] == pytest.approx(0.8)  # 0.8 mm apart at 1:1000, in metres
    rings = paths(sheet, section, "cable.route")
    assert len(rings) == 3 and all(ring.closed for ring in rings)  # the trench, its sand and its tiles
    assert len(paths(sheet, section, "cable.tape")) == 1
    # to the third and the fourth signal, and two of the loop: from the first lamp on, and back
    assert (
        len(paths(sheet, section, "cable.signalling")) == 2
        and len(paths(sheet, section, "cable.lighting")) == 2
    )
    assert all(ring.fill is not None for ring in paths(sheet, section, "cable.signalling"))

    assert (
        len(paths(sheet, scheme, "cable.signalling")) == 4
        and len(paths(sheet, scheme, "cable.lighting")) == 3
    )
    assert len(paths(sheet, scheme, "wiring.box")) == 1
    assert sorted(symbols(sheet, scheme)) == ["wiring.lamp"] * 2 + ["wiring.signal"] * 4
    written = texts(sheet)
    assert "W1 12 x 1.5, 12 cores, 109.20 m" in written
    assert "Signalling" in written and "Lighting" in written and "Feeding cabinet 100" in written
    assert not [text for text in written if "_" in text]  # T-291: titles, not the names of library items
    assert "R1: Signalling, 4×" in written and "R1: Lighting, 2×" in written
    assert {"cable.signalling", "cable.lighting"} <= set(sheet.legend.layers)
    assert not [issue for issue in sheet.issues if issue.key.startswith("drawing.wiring")]
    for line in paths(sheet, scheme, "cable.signalling"):
        steps = np.diff(line.points, axis=0)
        assert np.all(np.min(np.abs(steps), axis=1) < 1e-9)  # orthogonal


async def test_a_route_with_no_cable_is_drawn_as_a_route_and_the_scheme_says_it_is_empty(monkeypatch):
    sheet = await composed(monkeypatch, cables=False, style="neutral_cs")
    plan, scheme = 0, 2
    assert paths(sheet, plan, "cable.route")
    assert not symbols(sheet, scheme) and not paths(sheet, scheme, "wiring.box")
    assert "drawing.wiring_empty" in [issue.key for issue in sheet.issues]


@pytest.mark.parametrize("size", [[340, 60, 90, 330], [340, 60, 390, 40]])
async def test_a_scheme_too_large_for_its_viewport_says_so_and_stays_inside(monkeypatch, size):
    use_ground(monkeypatch, lambda e, n: np.full(np.shape(e), 199.3))
    session, _design, route, cabinet, _signals, _lamps = await fed_session()
    rule = {"cabinet_id": cabinet, "route_id": route, "system": "signalling", "role": "signal"}
    await ok(session, "cable.connect", rule)
    set_id = (await ok(session, "sheet_set.create", {"name": "Cables"}))["sheet_set_id"]
    params = {"sheet_set_id": set_id, "title": "C", "template": "a1_landscape", "style": "neutral"}
    sheet_id = (await ok(session, "sheet.create", params))["sheet_id"]
    view = {"kind": "wiring_scheme", "rect": size, "scale_n": 1, "target": {"kind": "none"}}
    await ok(session, "viewport.add", {"sheet_id": sheet_id, "viewport": view})
    await ok(session, "drawing.compose", {"sheet_id": sheet_id})
    sheet = session.project.drawings.lookup(composition_key_of(session.project, sheet_id)).sheet
    assert "drawing.wiring_crowded" in [issue.key for issue in sheet.issues]
    x, y, w, h = size
    lines = [
        item for item in sheet.paper_items if isinstance(item, Path) and item.layer == "cable.signalling"
    ]
    for line in lines:
        assert line.points[:, 0].min() >= x and line.points[:, 0].max() <= x + w + 1e-6
        assert line.points[:, 1].min() >= y and line.points[:, 1].max() <= y + h + 1e-6


def test_the_lines_of_a_routes_systems_lie_beside_each_other_round_a_corner():
    line = np.array([[0.0, 0.0], [10.0, 0.0], [10.0, 0.0], [10.0, -10.0]])
    chainage = np.array([0.0, 10.0, 10.0, 20.0])
    row = {"route_id": "r", "lineage": "r", "name": "R1", "status": "new", "stage": None}
    cables = tuple(PlanCable(**row, system=name, line=line, chainage=chainage) for name in ("a", "b"))
    left, right = (np.asarray(cable.line) for cable in beside(cables, 1000.0))
    assert left == pytest.approx(np.array([[0.0, 0.4], [10.4, 0.4], [10.4, -10.0]]))
    assert right == pytest.approx(np.array([[0.0, -0.4], [9.6, -0.4], [9.6, -10.0]]))
    alone = beside(cables[:1], 1000.0)[0].line
    assert np.array_equal(alone, line[[0, 1, 3]])
