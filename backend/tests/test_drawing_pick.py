"""T-216 B: `drawing.pick` (contract B15; criterion 17) through its handler, on a synthetic bend (EPSG:5514).

- A pick at a key point's paper position answers `key_point` and a track anchor at the key point's station.
- A pick in empty space answers a world anchor that maps back to the click.
- Within the radius a vertex is taken before a line; a pick without `snap` keeps the click.
- A pick reads the cached composition only: before a compose, and after an edit, it is refused.
- A non-plan viewport, an unknown viewport or sheet and a bad radius are refused.
"""

from __future__ import annotations

import math

import numpy as np

from coypu_drafting.model import Path
from coypu_drafting.transform import ViewTransform
from coypu_server.drawing_context import composition_key_of
from coypu_server.placement_scene import alignment_of
from fixtures.synthetic.placement import bend_session
from test_document_edits import Wire

RECT = (30.0, 150.0, 780.0, 420.0)
S_FROM, S_TO = 500.0, 1300.0


async def _scene(*, compose: bool = True) -> tuple[Wire, str, str, str]:
    session, design_id = await bend_session()
    wire = Wire(session.project)
    set_id = (await wire.ok("sheet_set.create", {"name": "Pick"}))["sheet_set_id"]
    sheets = []
    for title in ("Plan", "Legend"):
        sheets.append(
            (
                await wire.ok(
                    "sheet.create",
                    {"sheet_set_id": set_id, "title": title, "template": "a1_landscape", "style": "neutral"},
                )
            )["sheet_id"]
        )
    plan, legend = sheets
    await wire.ok(
        "viewport.add",
        {
            "sheet_id": plan,
            "viewport": {
                "kind": "plan",
                "rect": list(RECT),
                "scale_n": 1000,
                "target": {
                    "kind": "alignment_range",
                    "alignment_id": design_id,
                    "s_from": S_FROM,
                    "s_to": S_TO,
                },
                "orientation": "along_alignment",
            },
        },
    )
    await wire.ok(
        "viewport.add",
        {"sheet_id": legend, "viewport": {"kind": "legend", "rect": [20, 20, 120, 60], "scale_n": 1}},
    )
    if compose:
        for sheet in (plan, legend):
            await wire.ok("drawing.compose", {"sheet_id": sheet})
    return wire, design_id, plan, legend


def _composed(wire: Wire, sheet_id: str):
    """The composed sheet the server cached, which the pick snaps to, and its viewport's transform."""
    composed = wire.project.drawings.lookup(composition_key_of(wire.project, sheet_id)).sheet
    frame = composed.viewports[0].frame
    return composed, ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)


async def test_a_pick_at_a_key_point_answers_key_point_and_a_track_anchor_at_its_station():
    wire, design_id, plan, _legend = await _scene()
    composed, _transform = _composed(wire, plan)
    alignment = alignment_of(wire.project, design_id)
    boundaries = [float(s) for s in alignment.horizontal.stations[1:-1] if S_FROM <= s <= S_TO]
    assert boundaries, "the range holds element boundaries"
    ticks = {
        item.key: item
        for item in composed.paper_items
        if isinstance(item, Path) and (item.key or "").startswith("key_point:v1:")
    }
    for station in boundaries:
        tick = ticks[f"key_point:v1:{round(station * 1000.0)}"]
        middle = tick.points.mean(axis=0)
        click = middle + np.array([0.4, -0.3])
        result = await wire.ok(
            "drawing.pick",
            {"sheet_id": plan, "viewport_id": "v1", "x_mm": float(click[0]), "y_mm": float(click[1])},
        )
        assert result["snapped"] == "key_point"
        assert np.max(np.abs(np.array(result["paper"]) - middle)) <= 1e-9
        anchor = result["anchor"]
        assert anchor["kind"] == "track" and anchor["track_id"] == design_id
        assert abs(anchor["s"] - station) <= 1e-6
        assert abs(anchor["y"]) <= 1e-6


async def test_a_pick_in_empty_space_answers_a_world_anchor_that_maps_back_to_the_click():
    wire, _design_id, plan, _legend = await _scene()
    composed, transform = _composed(wire, plan)
    alignment = alignment_of(wire.project, _design_id)
    axis = transform.to_paper(
        np.asarray(alignment.horizontal.point(np.linspace(0.0, alignment.station_end, 4000)))
    )
    x, y, width, height = RECT
    candidates = [
        np.array(p)
        for p in (
            (x + 3.0, y + 3.0),
            (x + width - 3.0, y + 3.0),
            (x + 3.0, y + height - 3.0),
            (x + width - 3.0, y + height - 3.0),
        )
    ]
    click = max(candidates, key=lambda point: float(np.min(np.hypot(*(axis - point).T))))
    assert float(np.min(np.hypot(*(axis - click).T))) > 25.0
    result = await wire.ok(
        "drawing.pick",
        {"sheet_id": plan, "viewport_id": "v1", "x_mm": float(click[0]), "y_mm": float(click[1])},
    )
    assert result["snapped"] == "none"
    anchor = result["anchor"]
    assert anchor["kind"] == "world"
    back = transform.to_paper(np.array([anchor["e"], anchor["n"]]))
    assert np.max(np.abs(back - click)) <= 1e-6


async def test_a_vertex_is_taken_before_a_line_and_a_pick_without_snap_keeps_the_click():
    wire, design_id, plan, _legend = await _scene()
    composed, transform = _composed(wire, plan)
    axis_paths = [
        transform.to_paper(item.points)
        for item in composed.viewports[0].model_items
        if isinstance(item, Path) and item.layer == "track.axis"
    ]
    points = max(axis_paths, key=len)
    lengths = np.hypot(*np.diff(points, axis=0).T)
    index = int(np.argmax(lengths))
    assert lengths[index] > 2.0
    start, end = points[index], points[index + 1]
    direction = (end - start) / lengths[index]
    normal = np.array([-direction[1], direction[0]])

    near_vertex = start + 0.3 * direction + 0.2 * normal
    result = await wire.ok(
        "drawing.pick",
        {"sheet_id": plan, "viewport_id": "v1", "x_mm": float(near_vertex[0]), "y_mm": float(near_vertex[1])},
    )
    assert result["snapped"] in ("vertex", "key_point")
    if result["snapped"] == "vertex":
        assert np.max(np.abs(np.array(result["paper"]) - start)) <= 1e-9

    middle = (start + end) / 2.0 + 0.2 * normal
    result = await wire.ok(
        "drawing.pick",
        {
            "sheet_id": plan,
            "viewport_id": "v1",
            "x_mm": float(middle[0]),
            "y_mm": float(middle[1]),
            "radius_mm": 0.5,
        },
    )
    assert result["snapped"] == "line"
    on_line = np.array(result["paper"])
    assert abs(float((on_line - start) @ normal)) <= 1e-9
    assert result["anchor"]["kind"] == "track" and result["anchor"]["track_id"] == design_id

    result = await wire.ok(
        "drawing.pick",
        {
            "sheet_id": plan,
            "viewport_id": "v1",
            "x_mm": float(middle[0]),
            "y_mm": float(middle[1]),
            "snap": False,
        },
    )
    assert result["snapped"] == "none"
    assert np.max(np.abs(np.array(result["paper"]) - middle)) <= 1e-12
    assert abs(abs(result["anchor"]["y"]) - 0.2) <= 1e-3
    assert math.isfinite(result["anchor"]["s"])


async def test_a_pick_reads_the_cache_only_refused_before_a_compose_answered_after_and_refused_after_edits():
    wire, design_id, plan, _legend = await _scene(compose=False)
    point = {"sheet_id": plan, "viewport_id": "v1", "x_mm": 400.0, "y_mm": 300.0}
    message = await wire.refused("drawing.pick", point, code="E_NOT_FOUND")
    assert "must be composed" in message
    assert not wire.project.drawings.compositions, "a refused pick composes nothing"

    await wire.ok("drawing.compose", {"sheet_id": plan})
    before = composition_key_of(wire.project, plan)
    answered = await wire.ok("drawing.pick", point)
    assert answered["anchor"]["kind"] in ("track", "world")
    assert len(wire.project.drawings.compositions) == 1

    edit = {"kind": "set_radius", "index": 1, "radius": 1800.0}
    await wire.ok("design.edit", {"design_id": design_id, "edit": edit})
    after = composition_key_of(wire.project, plan)
    assert after[-1] != before[-1], "the edit changes the rows digest (the content key)"
    await wire.refused("drawing.pick", point, code="E_NOT_FOUND")
    assert len(wire.project.drawings.compositions) == 1, "a refused pick composes nothing"

    await wire.ok("drawing.compose", {"sheet_id": plan})
    await wire.ok("drawing.pick", point)


async def test_a_pick_is_refused_on_a_non_plan_viewport_an_unknown_viewport_or_sheet_and_a_bad_radius():
    wire, _design_id, plan, legend = await _scene()
    message = await wire.refused(
        "drawing.pick", {"sheet_id": legend, "viewport_id": "v1", "x_mm": 1.0, "y_mm": 1.0}
    )
    assert "legend" in message
    await wire.refused(
        "drawing.pick", {"sheet_id": plan, "viewport_id": "v9", "x_mm": 1.0, "y_mm": 1.0}, code="E_NOT_FOUND"
    )
    await wire.refused(
        "drawing.pick",
        {"sheet_id": "missing", "viewport_id": "v1", "x_mm": 1.0, "y_mm": 1.0},
        code="E_NOT_FOUND",
    )
    await wire.refused(
        "drawing.pick", {"sheet_id": plan, "viewport_id": "v1", "x_mm": 1.0, "y_mm": 1.0, "radius_mm": 0.0}
    )
