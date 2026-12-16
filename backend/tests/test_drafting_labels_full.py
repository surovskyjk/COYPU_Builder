"""T-216 B, label placement completed (contract B8; criteria 10, 11 and 18).

- The candidates: eight point positions in order, and line positions turned to read from the left or from
  below, the preferred side first, then shifted along the path.
- The overlap test is the separating-axis test on the rotated boxes: two turned labels whose bounding boxes
  meet but whose boxes do not are both placed at their first candidates.
- A label with a leader and no free candidate is placed 3, 6 or 9 mm away with a leader that crosses no
  protected path. Duplicate keys assert.
- Criterion 10 on 200 seeded synthetic sheets and on Kralupy plan sheets at 1:1000 and 1:500: no two label
  boxes overlap, no label box or leader crosses a protected path, every label lies in its frame, and a second
  run gives the same placement.
- Criterion 18 (and 11): an A1 plan sheet at 1:1000 over 1 km of double track with its corridor, two turnouts
  and 50 labelled objects composes through `drawing.compose` within 2 s, with at most 5 % of its labels
  unplaced. The split between content, annotation and placement is printed.
"""

from __future__ import annotations

import math
import time

import numpy as np
import pytest

from annotation_support import (
    LABEL_PREFIXES,
    AnnotationView,
    bend_design,
    check_placement,
    compose,
    labelled_object,
    neutral_style,
    one_sheet,
    placed_labels,
    plan_track,
    plan_vp,
    sat_overlap,
)
from coypu_document import migrations
from coypu_drafting import compose as compose_module
from coypu_drafting.annotate.candidates import Candidate, line_candidates, point_candidates
from coypu_drafting.annotate.labels import (
    LEADER_DISTANCES_MM,
    LabelRequest,
    overlaps,
    place_labels,
)
from coypu_drafting.compose import compose_sheet
from coypu_drafting.model import Path, ViewportFrame
from coypu_drafting.text import text_box
from coypu_drafting.views.plan import PlanComposer
from coypu_server import handlers
from coypu_server.drawing_context import prepare
from coypu_server.placement_scene import alignment_of
from drafting_support import metrics
from test_document_edits import Wire
from test_drawing_plan_kralupy import BOLLARD_TEXT, _full_plan, _stations_box, _world_at, _write_terrain
from timing_budget import assert_median_within_budget, measuring

FRAME = ViewportFrame(
    viewport_id="v1",
    kind="plan",
    rect=(0.0, 0.0, 200.0, 200.0),
    scale_n=1000,
    vertical_n=None,
    model_origin=(0.0, 0.0),
    rotation_rad=0.0,
    space="crs",
)


def _request(key: str, anchor, candidates, *, leader: bool = False, priority: int = 0, text: str = "LABEL"):
    return LabelRequest(
        key=key,
        viewport_id="v1",
        text=text,
        role="label",
        face="regular",
        anchor=anchor,
        candidates=tuple(candidates),
        priority=priority,
        leader=leader,
    )


# --- the candidates ------------------------------------------------------------------------------------


def test_point_candidates_are_the_eight_directions_in_order_ne_nw_se_sw_e_w_n_s():
    found = point_candidates((10.0, 20.0), 1.5)
    assert [c.offset_mm for c in found] == [
        (1.5, 1.5),
        (-1.5, 1.5),
        (1.5, -1.5),
        (-1.5, -1.5),
        (1.5, 0.0),
        (-1.5, 0.0),
        (0.0, 1.5),
        (0.0, -1.5),
    ]
    assert [c.justify for c in found] == ["bl", "br", "tl", "tr", "ml", "mr", "bc", "tc"]
    assert all(c.rotation_rad == 0.0 for c in found)


@pytest.mark.parametrize("heading_deg", [0.0, 30.0, 89.0, 90.0, 91.0, 135.0, 180.0, -60.0, -90.0, -179.0])
def test_line_candidates_read_from_the_left_or_below_with_the_preferred_side_first_then_shifts(heading_deg):
    heading = math.radians(heading_deg)
    direction = np.array([math.cos(heading), math.sin(heading)])
    path = np.array([[50.0, 50.0], [50.0, 50.0] + 100.0 * direction])
    found = line_candidates(path, 50.0, "left", 2.0, 5.0)
    assert len(found) == 2 * 7
    for candidate in found:
        assert -math.pi / 2.0 < candidate.rotation_rad <= math.pi / 2.0 + 1e-12
        assert math.isclose(abs(math.sin(candidate.rotation_rad - heading)), 0.0, abs_tol=1e-12)
    left = np.array([-direction[1], direction[0]])
    first, second = np.array(found[0].offset_mm), np.array(found[1].offset_mm)
    assert np.allclose(first, 2.0 * left, atol=1e-12)
    assert np.allclose(second, -2.0 * left, atol=1e-12)
    shifts = [float(np.array(c.offset_mm) @ direction) for c in found[::2]]
    assert np.allclose(shifts, [0.0, 5.0, -5.0, 10.0, -10.0, 15.0, -15.0], atol=1e-9)


def test_line_candidates_leave_out_a_shift_beyond_the_path_ends():
    path = np.array([[0.0, 0.0], [12.0, 0.0]])
    found = line_candidates(path, 1.0, "right", 1.0, 5.0)
    shifts = sorted({round(c.offset_mm[0], 9) for c in found})
    assert shifts == [0.0, 5.0, 10.0]


# --- the overlap test is on the rotated boxes (mutant: an overlap test on unrotated boxes) ---------------


def test_two_turned_labels_whose_bounding_boxes_meet_but_boxes_do_not_both_take_their_first_candidate():
    style = neutral_style()
    font = metrics()
    turn = math.radians(45.0)
    turned = Candidate((0.0, 0.0), turn, "bl")
    fallback = Candidate((0.0, -60.0), 0.0, "bl")
    first = _request("a", (100.0, 100.0), [turned, fallback], text="LONG TURNED LABEL")
    alone = place_labels([first], [], {"v1": FRAME}, font, style)
    box = np.array(text_box(alone.texts[0], font))
    normal = np.array([-math.sin(turn), math.cos(turn)])
    span = float(np.ptp(box @ normal))
    shifted = np.array(first.anchor) + (span + 0.3) * normal
    second = _request(
        "b", (float(shifted[0]), float(shifted[1])), [turned, fallback], text="LONG TURNED LABEL"
    )
    other = np.array(text_box(place_labels([second], [], {"v1": FRAME}, font, style).texts[0], font))
    bounds_meet = np.all(np.minimum(box.max(0), other.max(0)) > np.maximum(box.min(0), other.min(0)))
    assert bounds_meet, "the case needs bounding boxes that meet"
    assert not sat_overlap(box, other)
    both = place_labels([first, second], [], {"v1": FRAME}, font, style)
    assert [t.key for t in both.texts] == ["a", "b"]
    assert [t.anchor for t in both.texts] == [first.anchor, second.anchor]
    assert not both.unplaced


def test_the_library_overlap_agrees_with_the_tests_own_separating_axis_test_on_seeded_turned_boxes():
    rng = np.random.default_rng(216)
    for _ in range(2000):
        boxes = []
        for _side in range(2):
            centre = rng.uniform(0.0, 20.0, 2)
            width, height = rng.uniform(1.0, 10.0), rng.uniform(0.5, 4.0)
            angle = rng.uniform(-math.pi, math.pi)
            local = np.array([[0, 0], [width, 0], [width, height], [0, height]]) - [width / 2, height / 2]
            rot = np.array([[math.cos(angle), -math.sin(angle)], [math.sin(angle), math.cos(angle)]])
            boxes.append(centre + local @ rot.T)
        assert overlaps(boxes[0], boxes[1]) == sat_overlap(boxes[0], boxes[1])


# --- leaders and keys ------------------------------------------------------------------------------------


def test_a_label_with_a_leader_and_no_free_candidate_is_placed_off_its_anchor_with_a_clear_leader():
    style = neutral_style()
    font = metrics()
    anchor = (100.0, 100.0)
    blockers = [np.array([[96.0, 96.0], [104.0, 96.0], [104.0, 104.0], [96.0, 104.0]])]
    protected = {"v1": [np.array([[80.0, 100.0], [120.0, 100.0]])]}
    request = _request("lead", anchor, point_candidates(anchor, 1.0), leader=True)
    placed = place_labels([request], blockers, {"v1": FRAME}, font, style, protected=protected)
    assert len(placed.texts) == 1 and not placed.unplaced
    assert len(placed.leaders) == 1
    start, corner, key = placed.leaders[0]
    assert key == "lead" and start == anchor
    offset = np.array(placed.texts[0].anchor) - np.array(anchor)
    assert any(
        math.isclose(float(np.hypot(*offset)), distance, abs_tol=1e-9) for distance in LEADER_DISTANCES_MM
    )
    line = np.array([start, corner])
    assert not sat_overlap(line, protected["v1"][0])
    box = np.array(text_box(placed.texts[0], font))
    assert not sat_overlap(box, blockers[0])
    assert not sat_overlap(box, protected["v1"][0])


def test_a_label_without_a_leader_is_unplaced_when_no_candidate_is_free():
    style = neutral_style()
    anchor = (100.0, 100.0)
    blockers = [np.array([[60.0, 60.0], [140.0, 60.0], [140.0, 140.0], [60.0, 140.0]])]
    request = _request("none", anchor, point_candidates(anchor, 1.0))
    placed = place_labels([request], blockers, {"v1": FRAME}, metrics(), style)
    assert not placed.texts and [u.key for u in placed.unplaced] == ["none"]


def test_duplicate_label_keys_assert():
    request = _request("same", (50.0, 50.0), point_candidates((50.0, 50.0), 1.0))
    with pytest.raises(AssertionError):
        place_labels([request, request], [], {"v1": FRAME}, metrics(), neutral_style())


# --- criterion 10 on 200 seeded synthetic sheets ------------------------------------------------------


def _seeded_sheet(seed: int):
    rng = np.random.default_rng(seed)
    radius = float(rng.uniform(150.0, 900.0))
    deflection = float(rng.uniform(15.0, 70.0)) * (1.0 if rng.random() < 0.5 else -1.0)
    transition = float(rng.choice([0.0, 40.0, 80.0]))
    design, evaluation = bend_design(
        radius=radius,
        deflection_deg=deflection,
        transition_m=transition,
        leg_m=900.0,
        station_start=float(rng.choice([0.0, 12400.0])),
    )
    alignment = evaluation.alignment
    s0 = float(alignment.horizontal.station_start)
    length = float(alignment.horizontal.station_end) - s0
    span = float(rng.uniform(150.0, 300.0))
    start = s0 + float(rng.uniform(0.25, 0.75)) * (length - span)
    scale = int(rng.choice([500, 1000]))
    objects = []
    for index in range(int(rng.integers(2, 12))):
        s = start + float(rng.uniform(0.0, span))
        y = float(rng.uniform(-25.0, 25.0))
        point = alignment.horizontal.point(np.array([s]))[0]
        heading = float(alignment.horizontal.heading(np.array([s]))[0])
        position = (float(point[0] - y * math.sin(heading)), float(point[1] + y * math.cos(heading)))
        objects.append(labelled_object(f"o{index:02d}", position, name=f"M{index}"))
    view = AnnotationView([plan_track(evaluation)], objects=objects)
    width = span * 1000.0 / scale + 60.0
    viewport = plan_vp(
        s_from=start, s_to=start + span, rect=(30.0, 160.0, min(width, 780.0), 400.0), scale_n=scale
    )
    return view, one_sheet((viewport,))


def test_criterion_10_holds_on_200_seeded_synthetic_sheets_and_a_second_run_places_the_same():
    style = neutral_style()
    checked = 0
    for seed in range(200):
        view, sheet = _seeded_sheet(seed)
        first = compose(view, sheet)
        checked += check_placement(first, style)
        if seed % 20 == 0:
            again = compose(view, sheet)
            assert again.digest == first.digest
            assert [t.anchor for t in placed_labels(again)] == [t.anchor for t in placed_labels(first)]
    assert checked > 400


def test_a_composed_sheet_draws_each_placed_leader_on_the_annotation_layer():
    view, sheet = _seeded_sheet(3)
    composed = compose(view, sheet)
    leaders = [
        item
        for item in composed.paper_items
        if isinstance(item, Path) and (item.key or "").endswith(":leader")
    ]
    keys = {t.key for t in placed_labels(composed)}
    for leader in leaders:
        assert leader.layer == "annotation"
        assert leader.key[: -len(":leader")] in keys


# --- criterion 10 on Kralupy plan sheets at 1:1000 and 1:500 -------------------------------------------

LABELLED_TEXT = BOLLARD_TEXT.replace("name: bollard\n", "name: labelled_bollard\n", 1).replace(
    "licence: CC0-1.0\n",
    'drawing:\n  plan_symbol: mast\n  layer: object\n  label: "{name}"\nlicence: CC0-1.0\n',
    1,
)


async def _plan_sheet(wire, set_id: str, design_id: str, s_from: float, s_to: float, scale_n: int) -> str:
    sheet_id = (
        await wire.ok(
            "sheet.create",
            {
                "sheet_set_id": set_id,
                "title": f"Plan 1:{scale_n}",
                "template": "a1_landscape",
                "style": "neutral",
            },
        )
    )["sheet_id"]
    await wire.ok(
        "viewport.add",
        {
            "sheet_id": sheet_id,
            "viewport": {
                "kind": "plan",
                "rect": [25, 150, 800, 430],
                "scale_n": scale_n,
                "target": {
                    "kind": "alignment_range",
                    "alignment_id": design_id,
                    "s_from": s_from,
                    "s_to": s_to,
                },
                "orientation": "along_alignment",
            },
        },
    )
    return sheet_id


async def test_criterion_10_holds_on_kralupy_plan_sheets_at_1_1000_and_1_500(tmp_path):
    wire, sheet = await _full_plan(tmp_path)
    design_id = next(
        row.id for row in wire.project.design.values() if row.kind == migrations.ALIGNMENT_DESIGN_KIND
    )
    alignment = alignment_of(wire.project, design_id)
    s0 = float(alignment.horizontal.station_start)
    await wire.ok("catalogue.import", {"text": LABELLED_TEXT})
    for index, s in enumerate(np.arange(s0 + 40.0, s0 + 700.0, 55.0)):
        offset = 6.0 if index % 2 == 0 else -6.0
        placement = _world_at(alignment, s, offset)
        await wire.ok(
            "object.place", {"ref": "labelled_bollard", "placement": placement, "name": f"B{index:02d}"}
        )
    set_id = next(row.id for row in wire.project.design.values() if row.kind == "sheet_set")
    detail = await _plan_sheet(wire, set_id, design_id, s0 + 100.0, s0 + 450.0, 500)
    style = neutral_style()
    for sheet_id in (sheet, detail):
        reply, _blobs, _events = await wire.call("drawing.compose", {"sheet_id": sheet_id})
        assert reply.type == "res", reply.error
        terrain = await handlers._ensure_terrain(wire.session, wire.project)
        index = await handlers._context_index(wire.session, wire.project, wire.project.context_cache())
        prepared = prepare(wire.project, sheet_id, terrain=terrain, context=index)
        first = compose_sheet(prepared.view, prepared.sheet, prepared.definitions, metrics())
        assert check_placement(first, style) >= 8
        objects = [t for t in placed_labels(first) if (t.key or "").startswith("object:")]
        assert objects, "the labelled objects are labelled"
        second = compose_sheet(prepared.view, prepared.sheet, prepared.definitions, metrics())
        assert second.digest == first.digest


# --- criterion 18 and 11: the A1 budget sheet, end to end through `drawing.compose` ---------------------

BUDGET_MS = 2000.0
SAMPLES = 5
UNPLACED_SHARE = 0.05
BUDGET_ORIGIN = (-742000.0, -1041000.0)
BUDGET_DEFLECTION_DEG = 100.0
BUDGET_RADIUS_M = 350.0
BUDGET_LEG_M = 700.0
BUDGET_RANGE = (90.0, 1090.0)
"""1 km of the bend: its chord-aligned extent is about 787 by 274 m, so it fits the frame at 1:1000."""


def _budget_pis() -> list[dict]:
    e0, n0 = BUDGET_ORIGIN
    turn = math.radians(BUDGET_DEFLECTION_DEG)
    transition = {"kind": "clothoid", "length": 60.0}
    return [
        {"e": e0, "n": n0},
        {"e": e0 + BUDGET_LEG_M, "n": n0, "radius": BUDGET_RADIUS_M, "entry": transition, "exit": transition},
        {
            "e": e0 + BUDGET_LEG_M + BUDGET_LEG_M * math.cos(turn),
            "n": n0 + BUDGET_LEG_M * math.sin(turn),
        },
    ]


async def _budget_sheet(tmp_path) -> tuple[Wire, str]:
    """An A1 plan sheet at 1:1000 over 1 km of double track (a parallel at 4.5 m) with its corridor (a
    section every 5 m on a synthetic terrain), two turnouts and 50 labelled objects."""
    wire = Wire()
    e0, n0 = BUDGET_ORIGIN
    await wire.ok(
        "project.new", {"crs": "EPSG:5514", "base_point": {"easting": e0, "northing": n0, "height": 200.0}}
    )
    created = await wire.ok(
        "design.create",
        {
            "name": "Budget",
            "pis": _budget_pis(),
            "vpis": [{"station": 0.0, "height": 200.0}, {"station": 1100.0, "height": 200.0}],
        },
    )
    design_id = created["design_id"]
    alignment = alignment_of(wire.project, design_id)
    s_from, s_to = BUDGET_RANGE
    box = _stations_box(alignment, s_from, s_to)
    await wire.ok(
        "import.run",
        {
            "path": str(_write_terrain(tmp_path / "ground.las", box)),
            "kind": "terrain",
            "settings": {"horizontal_crs": "EPSG:5514"},
        },
    )
    await wire.ok(
        "design.add_parallel",
        {"reference_id": design_id, "side": 1, "rule": {"d": 4.5}},
    )
    assigned = False
    for item in (await wire.ok("section.list"))["sections"]:
        region = {
            "station_from": float(alignment.horizontal.station_start),
            "station_to": float(alignment.horizontal.station_end),
            "section_ref": item["section_ref"],
        }
        reply, _, _ = await wire.call("section.assign", {"design_id": design_id, "regions": [region]})
        if reply.type == "res":
            assigned = True
            break
    assert assigned, "no section of the catalogue can be assigned to the budget design"
    await wire.ok("corridor.build", {"design_id": design_id, "spacing_m": 5.0})
    turnouts = 0
    for family in (await wire.ok("junction.families"))["families"]:
        if turnouts == 2:
            break
        station = (150.0, 1010.0)[turnouts]
        reply, _, _ = await wire.call(
            "junction.place", {"family": family["name"], "placement": {"main": design_id, "station": station}}
        )
        if reply.type == "res":
            turnouts += 1
    assert turnouts == 2, "two turnouts could not be placed on the budget design"
    await wire.ok("catalogue.import", {"text": LABELLED_TEXT})
    for index in range(50):
        s = s_from + 10.0 + 19.6 * index
        offset = 30.0 if index % 2 == 0 else -30.0
        placement = _world_at(alignment, s, offset, height=200.0)
        await wire.ok(
            "object.place", {"ref": "labelled_bollard", "placement": placement, "name": f"M{index:02d}"}
        )
    set_id = (await wire.ok("sheet_set.create", {"name": "Budget"}))["sheet_set_id"]
    sheet_id = await _plan_sheet(wire, set_id, design_id, s_from, s_to, 1000)
    return wire, sheet_id


def _timed(target, name: str, store: dict[str, float]):
    def wrapper(*args, **kwargs):
        start = time.perf_counter()
        try:
            return target(*args, **kwargs)
        finally:
            store[name] = store.get(name, 0.0) + (time.perf_counter() - start) * 1000.0

    return wrapper


async def test_the_a1_budget_sheet_composes_through_the_server_within_2_s_with_at_most_5_percent_unplaced(
    tmp_path, monkeypatch
):
    wire, sheet_id = await _budget_sheet(tmp_path)
    reply, _blobs, _events = await wire.call("drawing.compose", {"sheet_id": sheet_id})
    assert reply.type == "res", reply.error
    result = reply.result
    assert not [issue for issue in result["issues"] if issue["key"] == "drawing.viewport_overflow"]
    labels = [text for text in result["texts"] if text["key"] and text["key"].startswith(LABEL_PREFIXES)]
    unplaced = result["unplaced"]
    share = len(unplaced) / (len(labels) + len(unplaced))
    print(f"labels placed {len(labels)}, unplaced {len(unplaced)} ({share:.1%})")
    assert (
        len([t for t in labels if t["key"].startswith("object:")])
        + len([u for u in unplaced if u["key"].startswith("object:")])
        == 50
    )
    assert share <= UNPLACED_SHARE, unplaced
    terrain = await handlers._ensure_terrain(wire.session, wire.project)
    index = await handlers._context_index(wire.session, wire.project, wire.project.context_cache())
    prepared = prepare(wire.project, sheet_id, terrain=terrain, context=index)
    composed = compose_sheet(prepared.view, prepared.sheet, prepared.definitions, metrics())
    assert check_placement(composed, neutral_style()) == len(labels)

    samples: list[float] = []
    with measuring():
        for _ in range(SAMPLES):
            wire.project.drawings.compositions.clear()
            start = time.perf_counter()
            reply, _blobs, _events = await wire.call("drawing.compose", {"sheet_id": sheet_id})
            samples.append((time.perf_counter() - start) * 1000.0)
            assert reply.type == "res" and reply.result["cached"] is False

    split: dict[str, float] = {}
    monkeypatch.setattr(PlanComposer, "compose", _timed(PlanComposer.compose, "content", split))
    monkeypatch.setattr(PlanComposer, "_annotation", _timed(PlanComposer._annotation, "annotation", split))
    monkeypatch.setattr(
        compose_module, "place_labels", _timed(compose_module.place_labels, "placement", split)
    )
    wire.project.drawings.compositions.clear()
    reply, _blobs, _events = await wire.call("drawing.compose", {"sheet_id": sheet_id})
    assert reply.type == "res"
    content = split["content"] - split["annotation"]
    print(
        f"split: content {content:.0f} ms, annotation {split['annotation']:.0f} ms, "
        f"placement {split['placement']:.0f} ms"
    )
    assert_median_within_budget(
        samples, BUDGET_MS, "drawing.compose of the A1 plan sheet with its annotation"
    )
