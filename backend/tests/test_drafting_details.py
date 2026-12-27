"""The detail view and its callouts (T-218 B, contracts B7, B8 and B10; acceptance criteria 7 and 11).

A 1:200 detail of a turnout on a curve draws the points its 1:1000 parent draws for every key they share, and
the bearers the parent's scale hides. The parent's callout is the detail's model box through the parent's
transform, and names the detail's sheet when that is another one. On the server, a parent recomposes when a
detail is added to its set, and a section sheet of a variant that is not active reads that variant's
clearances and its sweep, and its second compose is a cache hit (F194)."""

from __future__ import annotations

import math

import numpy as np

from coypu_design.junctions.components import Bearer, JunctionComponents, RailLine
from coypu_document.design_tables import copy_id
from coypu_drafting.compose import compose_sheet
from coypu_drafting.model import (
    AlignmentRange,
    Angle,
    ComposedSheet,
    NoTarget,
    Path,
    Sheet,
    Stations,
    Text,
    Viewport,
    WorldBox,
)
from coypu_drafting.transform import ViewTransform
from coypu_drafting.view import PlanJunction, SetLayout, SheetInfo, ViewportInfo
from coypu_drafting.views import detail as detail_view
from coypu_io_drawings.fonts import load_font_metrics
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_server import handlers
from coypu_server.drawing_context import prepare
from drafting_support import definitions, metrics, sheet
from fixtures.synthetic.placement import bend_session
from test_document_edits import Wire
from test_drafting_cross_sections import _kralupy_sections, _section_sheet, _stations_dto
from test_drafting_plan import PlanView, track

TURNOUT_AT = 250.0
BOX_HALF = (30.0, 20.0)
PARENT = "v1"
DETAIL = "v2"


def track_point_xy(alignment: Alignment, station: float) -> tuple[float, float]:
    point = np.asarray(alignment.horizontal.point(np.array([station], dtype=np.float64)), dtype=np.float64)[0]
    return float(point[0]), float(point[1])


def curve() -> Alignment:
    return Alignment.flat(
        HorizontalAlignment((CircularArc(1000.0, 2000.0, 0.0, 600.0, 1.0 / 400.0),), station_start=0.0)
    )


def turnout(main: Alignment) -> PlanJunction:
    rail = np.column_stack([np.linspace(TURNOUT_AT, TURNOUT_AT + 30.0, 31), np.linspace(0.7175, 2.5, 31)])
    bearers = tuple(
        Bearer(s=TURNOUT_AT + 0.6 * k, y_centre=0.4, length=2.6, width=0.24, angle_rad=0.0) for k in range(40)
    )
    components = JunctionComponents(
        rails=(RailLine(role="stock", track="main", points=rail),),
        bearers=bearers,
        crossing_points=(),
        noses=(),
    )
    return PlanJunction(
        id="j1", lineage="lin", status="new", stage="stage1", main=main, components=components
    )


def box_around(alignment: Alignment, station: float) -> WorldBox:
    e, n = track_point_xy(alignment, station)
    return WorldBox(e - BOX_HALF[0], n - BOX_HALF[1], e + BOX_HALF[0], n + BOX_HALF[1])


def parent_viewport() -> Viewport:
    return Viewport(
        id=PARENT,
        kind="plan",
        rect=(20.0, 20.0, 450.0, 300.0),
        scale_n=1000,
        vertical_n=None,
        target=AlignmentRange("trk", 50.0, 450.0),
        orientation="along_alignment",
    )


def detail_viewport(target, *, parent: str | None = f"sheet1/{PARENT}", base: str | None = None) -> Viewport:
    options: dict = {"label": "A"}
    if parent is not None:
        options["parent"] = parent
    if base is not None:
        options["base"] = base
    return Viewport(
        id=DETAIL,
        kind="detail",
        rect=(500.0, 300.0, 320.0, 220.0),
        scale_n=200,
        vertical_n=None,
        target=target,
        orientation=Angle(0.0),
        options=options,
    )


class DetailView(PlanView):
    """The plan stub with a set layout that lists its sheets' detail viewports by parent."""

    def __init__(self, sheets: tuple[Sheet, ...], **members) -> None:
        super().__init__(**members)
        infos, details = [], []
        for index, item in enumerate(sheets, start=1):
            viewports = tuple(ViewportInfo(v.id, v.kind, None, None) for v in item.viewports)
            infos.append(SheetInfo(item.id, item.number, item.title, index, viewports))
            for viewport in item.viewports:
                found = detail_view.detail_info(item.id, item.number, viewport)
                if found is not None:
                    details.append(found)
        self._set = SetLayout("set1", "Set one", {}, tuple(infos), details=tuple(details))

    def set_layout(self, sheet_set_id: str) -> SetLayout:
        return self._set


def _scene(*, other_sheet: bool = False, target=None) -> tuple[DetailView, Sheet, Sheet | None]:
    main = curve()
    detail = detail_viewport(target if target is not None else box_around(main, TURNOUT_AT + 10.0))
    if other_sheet:
        parent_sheet = sheet(viewports=(parent_viewport(),))
        detail_sheet = sheet(viewports=(detail,), sheet_id="sheet2", number=2, title="Details")
        sheets = (parent_sheet, detail_sheet)
    else:
        parent_sheet = sheet(viewports=(parent_viewport(), detail))
        detail_sheet = None
        sheets = (parent_sheet,)
    view = DetailView(sheets, tracks=(track(main),), junctions=(turnout(main),))
    return view, parent_sheet, detail_sheet


def _compose(view, the_sheet: Sheet) -> ComposedSheet:
    return compose_sheet(view, the_sheet, definitions(), metrics())


def _by_key(items) -> dict[str, Path]:
    return {item.key: item for item in items if isinstance(item, Path) and item.key}


def _transform(composed: ComposedSheet, index: int) -> ViewTransform:
    frame = composed.viewports[index].frame
    return ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)


# --- criterion 7: details --------------------------------------------------------------------------------


def test_a_1_200_detail_draws_its_1_1000_parents_points_for_every_shared_key_plus_the_bearers():
    view, the_sheet, _ = _scene()
    composed = _compose(view, the_sheet)
    parent, detail = composed.viewports
    assert parent.frame.scale_n == 1000 and detail.frame.scale_n == 200
    parent_items, detail_items = _by_key(parent.model_items), _by_key(detail.model_items)
    shared = sorted(set(parent_items) & set(detail_items))
    layers = {detail_items[key].layer for key in shared}
    assert {"track.axis", "track.rail"} <= layers and any(
        layer.startswith("junction.rail") for layer in layers
    )
    for key in shared:
        assert np.array_equal(parent_items[key].points, detail_items[key].points), key
    assert not [item for item in parent.model_items if item.layer == "junction.bearer"]
    bearers = [item for item in detail.model_items if item.layer == "junction.bearer"]
    assert len(bearers) == 40
    assert not [
        issue for issue in composed.issues if issue.key.startswith(("drawing.detail", "drawing.callout"))
    ]


def test_the_detail_title_names_its_label_and_scale_above_its_frame():
    view, the_sheet, _ = _scene()
    composed = _compose(view, the_sheet)
    (title,) = [i for i in composed.paper_items if isinstance(i, Text) and i.key == f"detail_title:{DETAIL}"]
    assert title.text == "Detail A  1:200"
    x, y, w, h = detail_viewport(None).rect
    assert title.justify == "bc" and title.anchor[1] > y + h and abs(title.anchor[0] - (x + w / 2.0)) < 1e-12


def test_the_callout_is_the_details_model_box_through_the_parents_transform_within_a_nanometre():
    view, the_sheet, _ = _scene()
    composed = _compose(view, the_sheet)
    box = box_around(curve(), TURNOUT_AT + 10.0)
    corners = np.array([[box.e0, box.n0], [box.e1, box.n0], [box.e1, box.n1], [box.e0, box.n1]])
    expected = _transform(composed, 0).to_paper(corners)
    (outline,) = [
        p
        for p in composed.paper_items
        if isinstance(p, Path) and p.key == f"callout:{PARENT}:sheet1:{DETAIL}"
    ]
    assert outline.layer == "annotation.callout" and len(outline.points) == 5
    assert np.max(np.abs(outline.points[:4] - expected)) <= 1e-9
    assert np.array_equal(outline.points[4], outline.points[0])
    (label,) = [
        i for i in composed.paper_items if isinstance(i, Text) and i.key == f"callout_label:{PARENT}:{DETAIL}"
    ]
    assert label.text == "A"


def test_a_detail_on_another_sheet_is_named_with_that_sheets_number():
    view, parent_sheet, detail_sheet = _scene(other_sheet=True)
    composed = _compose(view, parent_sheet)
    (label,) = [
        i for i in composed.paper_items if isinstance(i, Text) and i.key == f"callout_label:{PARENT}:{DETAIL}"
    ]
    assert label.text == "A, sheet 2"
    assert detail_sheet is not None
    on_its_own = _compose(view, detail_sheet)
    assert not [p for p in on_its_own.paper_items if (p.key or "").startswith("callout")]


def test_a_section_detail_is_a_cut_line_across_the_track_at_its_station_with_two_arrows():
    station = 300.0
    view, parent_sheet, _ = _scene(other_sheet=True, target=Stations("trk", (station,)))
    composed = _compose(view, parent_sheet)
    paths = _by_key(composed.paper_items)
    key = f"callout:{PARENT}:sheet2:{DETAIL}"
    line = paths[key].points
    transform = _transform(composed, 0)
    centre = transform.to_paper(np.array(track_point_xy(curve(), station)))
    assert np.max(np.abs((line[0] + line[1]) / 2.0 - centre)) <= 1e-9
    heading = float(curve().horizontal.heading(np.array([station]))[0])
    point = np.array(track_point_xy(curve(), station))
    along = transform.to_paper(point + np.array([math.cos(heading), math.sin(heading)])) - centre
    across = line[0] - line[1]
    assert abs(float(np.dot(across, along))) <= 1e-9 * np.linalg.norm(along) * np.linalg.norm(across)
    for index in (0, 1):
        arrow = paths[f"{key}:arrow:{index}"]
        tip = arrow.points[0]
        assert arrow.fill is not None and float(np.dot(tip - line[index], along)) > 0.0
    (label,) = [
        i for i in composed.paper_items if isinstance(i, Text) and i.key == f"callout_label:{PARENT}:{DETAIL}"
    ]
    assert label.text == "A, sheet 2"


def test_a_detail_on_a_viewport_without_a_plan_frame_reports_that_it_cannot_be_called_out():
    legend = Viewport(
        id=PARENT,
        kind="legend",
        rect=(20.0, 20.0, 200.0, 100.0),
        scale_n=1,
        vertical_n=None,
        target=NoTarget(),
        orientation=Angle(0.0),
    )
    detail = detail_viewport(box_around(curve(), TURNOUT_AT), parent=f"sheet1/{PARENT}")
    parent_sheet = sheet(viewports=(legend,))
    detail_sheet = sheet(viewports=(detail,), sheet_id="sheet2", number=2)
    view = DetailView((parent_sheet, detail_sheet), tracks=(track(curve()),))
    composed = _compose(view, parent_sheet)
    assert [(i.key, i.args) for i in composed.issues if i.key == "drawing.callout_unavailable"] == [
        ("drawing.callout_unavailable", {"label": "A", "kind": "legend"})
    ]


def test_detail_options_read_the_parent_as_a_mapping_or_as_text_and_default_the_base_by_target():
    box = WorldBox(0.0, 0.0, 10.0, 10.0)
    text = detail_view.detail_options(detail_viewport(box, parent="s1/v9"))
    assert (text.base, text.label, text.parent) == ("plan", "A", ("s1", "v9"))
    mapping = detail_viewport(box, parent=None)
    mapping = Viewport(**{**mapping.__dict__, "options": {"parent": {"sheet_id": "s1", "viewport_id": "v9"}}})
    assert detail_view.detail_options(mapping).parent == ("s1", "v9")
    assert detail_view.detail_options(mapping).label == DETAIL
    section = detail_viewport(Stations("trk", (5.0,)), parent=None)
    assert detail_view.detail_options(section).base == "cross_section"
    assert detail_view.detail_info("s", 1, section) is None


# --- contract B8 on the server: a parent recomposes when a detail is added ------------------------------


async def test_a_parent_sheet_recomposes_when_a_detail_naming_it_is_added_to_its_set():
    session, design_id = await bend_session()
    wire = Wire(session.project)
    set_id = (await wire.ok("sheet_set.create", {"name": "Set"}))["sheet_set_id"]
    params = {"sheet_set_id": set_id, "title": "Plan", "template": "a1_landscape", "style": "neutral"}
    plan = (await wire.ok("sheet.create", params))["sheet_id"]
    target = {"kind": "alignment_range", "alignment_id": design_id, "s_from": 0.0, "s_to": 300.0}
    viewport = {"kind": "plan", "rect": [20, 20, 380, 240], "scale_n": 1000, "target": target}
    parent = (await wire.ok("viewport.add", {"sheet_id": plan, "viewport": viewport}))["viewport_id"]
    first = await wire.ok("drawing.compose", {"sheet_id": plan})
    assert (await wire.ok("drawing.compose", {"sheet_id": plan}))["cached"] is True
    others = (await wire.ok("sheet.create", {**params, "title": "Details"}))["sheet_id"]
    e, n = track_point_xy(_alignment(wire, design_id), 150.0)
    detail = {
        "kind": "detail",
        "rect": [20, 20, 300, 200],
        "scale_n": 200,
        "target": {"kind": "world_box", "e0": e - 30.0, "n0": n - 20.0, "e1": e + 30.0, "n1": n + 20.0},
        "options": {"label": "A", "parent": f"{plan}/{parent}"},
    }
    await wire.ok("viewport.add", {"sheet_id": others, "viewport": detail})
    again = await wire.ok("drawing.compose", {"sheet_id": plan})
    assert again["cached"] is False and again["digest"] != first["digest"]
    detail_composed = await wire.ok("drawing.compose", {"sheet_id": others})
    assert not [i for i in detail_composed["issues"] if i["key"].startswith("drawing.detail")]


def _alignment(wire: Wire, design_id: str) -> Alignment:
    from coypu_server.sections import alignment_by_id

    found = alignment_by_id(wire.project, design_id)
    assert found is not None
    return found


# --- criterion 11: a section sheet of another variant (F194) --------------------------------------------


async def test_a_section_sheet_of_another_variant_reads_its_clearances_and_sweep_and_is_then_cached(
    monkeypatch,
):
    wire, reference, start, _end = await _kralupy_sections(monkeypatch)
    base_variant = wire.project.active_variant_id()
    variant = (await wire.ok("variant.create", {"name": "With a bridge"}))["id"]
    copied = copy_id(variant, reference)
    await wire.ok("variant.activate", {"id": variant})
    s0 = math.ceil(start)
    bridge = {
        "alignment_id": copied,
        "s_from": s0 + 500.0,
        "s_to": s0 + 600.0,
        "family": "bridge_beam_spans_max30",
    }
    await wire.ok("structure.place", bridge)
    await wire.ok("corridor.build", {"design_id": copied, "spacing_m": 20.0, "uniform": True})
    station = s0 + 550.0
    sheet_id = await _section_sheet(wire, _stations_dto(copied, (station,), scale_n=200))
    await wire.ok("variant.activate", {"id": base_variant})
    assert wire.project.active_variant_id() != variant

    terrain = await handlers._ensure_terrain(wire.session, wire.project)
    prepared = prepare(wire.project, sheet_id, terrain=terrain)
    track = prepared.view.section_track(copied)
    assert track is not None
    assert any(c.station_from <= station <= c.station_to for c in track.design.structures)
    assert track.cached and tuple(track.cached) == tuple(wire.project.corridors[copied].corridor.sections)
    composed = compose_sheet(prepared.view, prepared.sheet, prepared.definitions, load_font_metrics())
    flagged = [
        i for i in composed.paper_items if isinstance(i, Text) and (i.key or "").startswith("xsec_flag:")
    ]
    assert flagged and all(i.text.startswith("Bridge ") for i in flagged)

    first = await wire.ok("drawing.compose", {"sheet_id": sheet_id})
    second = await wire.ok("drawing.compose", {"sheet_id": sheet_id})
    assert first["cached"] is False and second["cached"] is True and second["digest"] == first["digest"]
    assert first["digest"] == composed.digest
