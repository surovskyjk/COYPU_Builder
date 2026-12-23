"""T-203 criteria 4 to 7: the clash check, and span-local runs of both object checks. Two masts 0.2 m apart
whose boxes overlap clash; a mast and its own foundation, two objects touching within the tolerance, and boxes
separated only along an edge-cross axis do not. A span-local run gives the full run's issues on its span over
50 random spans and edits, and an edit 5 km away leaves the ids of the other issues as they were.
"""

from __future__ import annotations

import math
import random
from dataclasses import replace

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, TransitionSpec, evaluate_full
from coypu_design.checks import clash as clash_check
from coypu_design.checks import clearance as gauge_check
from coypu_design.checks import issue_id, restrict, run
from coypu_design.checks.issues import NotChecked
from coypu_design.checks.objects import (
    Box,
    BoxArrays,
    CheckObject,
    Planes,
    box_arrays,
    box_penetration,
    pair_spans,
    pairs_near,
)
from coypu_kernel.modes import Mode
from fixtures.synthetic.check_objects import boxed, example_pack, of, straight, upright, view

CLASH = clash_check.CHECK
GAUGE = gauge_check.CHECK
TOLERANCE = 0.01
TOLERANCE_LIMIT = clash_check.TOLERANCE


def _clashes(evaluations, objects):
    return of(run(view(evaluations, objects), example_pack()), CLASH)


# --- criterion 4: two masts ---------------------------------------------------------------------------------


def test_two_masts_0_2_m_apart_with_overlapping_boxes_give_one_clash_linked_to_both():
    ev = straight()
    a = upright("mast-a", ev.alignment, 500.0, 3.0)
    b = upright("mast-b", ev.alignment, 500.2, 3.0)
    (issue,) = _clashes({"d": ev}, [a, b])
    assert issue.objects == ("mast-a", "mast-b")
    assert issue.value == pytest.approx(0.1, abs=1e-9)  # 0.3 m wide, 0.2 m apart
    assert (issue.limit, issue.unit, issue.severity, issue.key) == (TOLERANCE, "m", "error", clash_check.KEY)
    assert issue.family == "clashes"
    assert (issue.args["design"], issue.args["a"], issue.args["b"]) == ("d", "mast-a", "mast-b")
    assert 500.0 <= issue.s_from <= issue.s_to <= 500.4
    assert issue.id == issue_id(CLASH, ["mast-a", "mast-b"], issue.s_from)


def test_a_mast_standing_in_a_platform_clashes_by_its_depth_in_the_platform_and_one_beside_it_does_not():
    from fixtures.synthetic.check_objects import curve, platform

    for ev in (straight(), curve(150.0)):
        s = 1000.0
        deck = platform("platform", "d", s - 50.0, s + 50.0, 1.6, height=0.5)
        inside = upright("mast-in", ev.alignment, s, 3.0, size=(0.3, 0.3, 6.0), base=-0.2)
        beside = upright("mast-out", ev.alignment, s, 4.65, size=(0.3, 0.3, 6.0), base=-0.2)
        (issue,) = _clashes({"d": ev}, [deck, inside, beside])
        assert set(issue.objects) == {"platform", "mast-in"}
        # the mast is 0.3 m wide and lies wholly within the platform's 3 m width, from 0.2 m below the top
        # of rail to above the platform's top at 0.5: its least way out is across, 0.3 m
        assert issue.value == pytest.approx(0.3, abs=0.02)
        assert s - 1.0 <= issue.s_from <= issue.s_to <= s + 1.0


def test_masts_far_apart_or_on_different_tracks_far_apart_do_not_clash():
    ev = straight()
    other = straight("e", n=50.0)
    objects = [
        upright("a", ev.alignment, 500.0, 3.0),
        upright("b", ev.alignment, 560.0, 3.0),
        upright("c", other.alignment, 500.0, 3.0),
    ]
    assert _clashes({"d": ev, "e": other}, objects) == []


def test_objects_near_no_track_clash_in_a_full_run_with_no_station_range():
    ev = straight()
    axes = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    a = boxed("a", (500.0, 200.0, 100.0), axes, (1.0, 1.0, 1.0))
    b = boxed("b", (501.5, 200.0, 100.0), axes, (1.0, 1.0, 1.0))
    (issue,) = _clashes({"d": ev}, [a, b])
    assert issue.objects == ("a", "b")
    assert (issue.s_from, issue.s_to) == (None, None)
    assert issue.value == pytest.approx(0.5, abs=1e-9)
    span = run(view({"d": ev}, [a, b]), example_pack(), span=[("d", 0.0, 2000.0)])
    assert of(span, CLASH) == []  # a live run has no station to put it at


# --- criterion 5: no clash where none is meant ------------------------------------------------------------


def test_a_mast_and_its_own_foundation_do_not_clash():
    ev = straight()
    mast = upright("mast", ev.alignment, 500.0, 3.0, group="assembly-1")
    foundation = upright(
        "foundation", ev.alignment, 500.0, 2.9, size=(0.8, 0.8, 1.5), base=-1.3, group="assembly-1"
    )
    assert _clashes({"d": ev}, [mast, foundation]) == []
    # the same two of different groups do clash: the group is what keeps them apart
    other = replace(foundation, group="assembly-2")
    (issue,) = _clashes({"d": ev}, [mast, other])
    assert issue.objects == ("foundation", "mast")


def test_objects_that_list_each_other_as_contacts_do_not_clash():
    ev = straight()
    mast = upright("mast", ev.alignment, 500.0, 3.0, contacts=("arm",))
    arm = upright("arm", ev.alignment, 500.0, 2.0, size=(0.2, 1.2, 0.2), base=5.0)
    assert _clashes({"d": ev}, [mast, arm]) == []
    assert len(_clashes({"d": ev}, [replace(mast, contacts=frozenset()), arm])) == 1


def test_two_objects_touching_within_the_tolerance_do_not_clash():
    ev = straight()
    a = upright("a", ev.alignment, 500.0, 3.0)
    within = upright("b", ev.alignment, 500.3 - TOLERANCE / 2.0, 3.0)  # 5 mm of overlap
    beyond = upright("b", ev.alignment, 500.3 - TOLERANCE * 2.0, 3.0)  # 20 mm of overlap
    assert _clashes({"d": ev}, [a, within]) == []
    (issue,) = _clashes({"d": ev}, [a, beyond])
    assert issue.value == pytest.approx(TOLERANCE * 2.0, abs=1e-9)


# --- criterion 6: rotated boxes --------------------------------------------------------------------------


def _edge_case(gap: float) -> tuple[BoxArrays, BoxArrays, tuple, tuple]:
    """Unit cubes, one turned 45 degrees about z and one 45 degrees about x, `gap` apart along y: every face
    axis of either sees them overlap, and only y (A's vertical edge crossed with B's edge along x) separates
    them."""
    r = math.sqrt(0.5)
    a_axes = ((r, r, 0.0), (-r, r, 0.0), (0.0, 0.0, 1.0))
    b_axes = ((1.0, 0.0, 0.0), (0.0, r, r), (0.0, -r, r))
    a_centre = (500.0, 2.0, 101.0)
    b_centre = (500.0, 2.0 + 2.0 * r + gap, 101.0)
    half = (0.5, 0.5, 0.5)
    from coypu_design.checks.objects import Box

    a = box_arrays([Box(a_centre, a_axes, half)])
    b = box_arrays([Box(b_centre, b_axes, half)])
    return a, b, (a_centre, a_axes, half), (b_centre, b_axes, half)


def test_boxes_turned_about_different_axes_and_apart_only_along_an_edge_cross_axis_do_not_clash():
    a, b, a_box, b_box = _edge_case(0.05)
    assert float(box_penetration(a, b)[0]) == pytest.approx(-0.05, abs=1e-9)
    # every face axis alone sees an overlap deeper than the tolerance
    assert float(box_penetration(a, b, edge_axes=False)[0]) > 0.3
    ev = straight()
    objects = [boxed("a", *a_box), boxed("b", *b_box)]
    assert _clashes({"d": ev}, objects) == []
    # moved together until they overlap along y by 0.05 m, they clash
    _a, _b, a_box, b_box = _edge_case(-0.05)
    (issue,) = _clashes({"d": ev}, [boxed("a", *a_box), boxed("b", *b_box)])
    assert issue.value == pytest.approx(0.05, abs=1e-9)


def _random_boxes(rng: np.random.Generator, count: int, spread: float) -> list[Box]:
    boxes = []
    for _ in range(count):
        q, _r = np.linalg.qr(rng.normal(size=(3, 3)))
        centre, half = rng.uniform(-spread, spread, 3), rng.uniform(0.05, 0.8, 3)
        boxes.append(Box(tuple(centre), tuple(map(tuple, q.T)), tuple(half)))
    return boxes


def test_leaving_out_boxes_whose_bounds_are_apart_changes_no_penetration():
    """`_box_pairs` tests only the box pairs whose bounds overlap (T-300's wires have many boxes): above the
    tolerance it gives what every box pair gives."""
    rng, tolerance = np.random.default_rng(300), 0.02
    objects = [
        CheckObject(f"o{k}", f"g{k}", "placed", "post", boxes=tuple(_random_boxes(rng, 1 + k % 8, 3.0)))
        for k in range(24)
    ]
    pairs = [(a, b) for i, a in enumerate(objects) for b in objects[i + 1 :]]
    every = []
    for a, b in pairs:
        ia, ib = np.meshgrid(np.arange(len(a.arrays)), np.arange(len(b.arrays)), indexing="ij")
        every.append(box_penetration(a.arrays.take(ia.ravel()), b.arrays.take(ib.ravel())).max())
    found = clash_check._box_pairs(pairs, tolerance)
    deep = np.array(every) > tolerance
    assert 20 < deep.sum() < len(pairs) - 20
    assert found[deep].tolist() == np.array(every)[deep].tolist()
    assert (found[~deep] <= tolerance).all()


def test_the_pairs_near_a_plane_are_every_pair_whose_plane_meets_the_box():
    rng = np.random.default_rng(301)
    arrays = box_arrays(_random_boxes(rng, 60, 5.0))
    normal = rng.normal(size=(40, 3))
    normal /= np.linalg.norm(normal, axis=1)[:, None]
    planes = Planes(rng.uniform(-5.0, 5.0, (40, 3)), normal, normal, normal)
    box, plane = (index.ravel() for index in np.meshgrid(np.arange(60), np.arange(40), indexing="ij"))
    meets = np.flatnonzero(pair_spans(arrays, planes, box, plane)[0])
    near = pairs_near(arrays, planes, box, plane)
    assert 0 < len(meets) <= len(near) < len(box)
    assert set(meets) <= set(near)


def test_the_separating_axis_test_agrees_with_sampled_points_on_random_boxes():
    rng = np.random.default_rng(203)
    for _ in range(200):
        boxes = []
        for _k in range(2):
            q, _r = np.linalg.qr(rng.normal(size=(3, 3)))
            centre = rng.uniform(-1.0, 1.0, 3)
            half = rng.uniform(0.1, 0.8, 3)
            boxes.append((centre, q.T, half))
        a = box_arrays([Box(tuple(boxes[0][0]), tuple(map(tuple, boxes[0][1])), tuple(boxes[0][2]))])
        b = box_arrays([Box(tuple(boxes[1][0]), tuple(map(tuple, boxes[1][1])), tuple(boxes[1][2]))])
        depth = float(box_penetration(a, b)[0])
        # a point of A's interior inside B proves an overlap; none in a dense sample with a clear gap is a
        # separation
        u = rng.uniform(-1.0, 1.0, (4000, 3))
        points = boxes[0][0] + (u * boxes[0][2]) @ boxes[0][1]
        local = (points - boxes[1][0]) @ boxes[1][1].T
        inside = np.all(np.abs(local) <= boxes[1][2], axis=1)
        if np.any(inside):
            assert depth > 0.0
        if depth < -1e-6:
            assert not np.any(inside)


def test_a_boxs_section_depth_in_one_pass_equals_the_cut_section_measured_alone():
    from coypu_design.checks.objects import Box, Planes, convex_depth, cut_box, section_depths

    rng = np.random.default_rng(2031)
    polygon = np.array([[-1.0, 0.0], [1.0, 0.0], [1.2, 0.8], [-0.6, 1.1]])
    boxes = []
    for _ in range(120):
        q, _r = np.linalg.qr(rng.normal(size=(3, 3)))
        boxes.append(
            Box(tuple(rng.uniform(-1.0, 1.0, 3)), tuple(map(tuple, q.T)), tuple(rng.uniform(0.1, 0.9, 3)))
        )
    arrays = box_arrays(boxes)
    count = len(boxes)
    normal = rng.normal(size=(count, 3))
    normal /= np.linalg.norm(normal, axis=1, keepdims=True)
    left = np.cross(normal, rng.normal(size=(count, 3)))
    left /= np.linalg.norm(left, axis=1, keepdims=True)
    planes = Planes(rng.uniform(-0.5, 0.5, (count, 3)), normal, left, np.cross(normal, left))
    index = np.arange(count)
    together = section_depths(arrays, planes, index, index, polygon)
    corners = arrays.corners()
    measured = 0
    for i in range(count):
        section = cut_box(corners[i], planes, i)
        if section is None or len(section) < 3:
            continue
        measured += 1
        assert together[i] == pytest.approx(convex_depth(section, polygon), abs=1e-9)
    assert measured > 60


# --- criterion 7: span-local runs equal the full run on their span --------------------------------------


def _long_design() -> AlignmentDesign:
    spiral = TransitionSpec("clothoid", 80.0)
    pis = (
        PI(0.0, 0.0, None),
        PI(2500.0, 0.0, 600.0, spiral, spiral),
        PI(2500.0 + 3000.0 * math.cos(0.3), 3000.0 * math.sin(0.3), 800.0, spiral, spiral),
        PI(2500.0 + 3000.0 * math.cos(0.3) + 3000.0, 3000.0 * math.sin(0.3), None),
    )
    return AlignmentDesign("d", "d", Mode.HEAVY_RAIL, 0.0, pis, (VPI(0.0, 100.0), VPI(1.0, 100.0)))


def _layout(alignment, rng: random.Random, every: float = 60.0) -> list:
    """Masts on both sides every `every` metres, a few of them too close, a few pairs too close together."""
    objects = []
    s = 30.0
    index = 0
    while s < alignment.station_end - 30.0:
        for side in (1.0, -1.0):
            face = side * rng.choice([3.0, 3.0, 3.0, 1.75, 1.9])
            objects.append(upright(f"m{index:04d}", alignment, s, face))
            index += 1
            if rng.random() < 0.1:
                objects.append(upright(f"m{index:04d}", alignment, s + 0.2, face))
                index += 1
        s += every
    return objects


def _object_issues(result):
    return [issue for issue in result.issues if issue.check in (GAUGE, CLASH)]


def test_span_local_runs_give_the_full_runs_issues_on_50_random_spans_and_edits():
    ev = evaluate_full(_long_design())
    rng = random.Random(7)
    objects = _layout(ev.alignment, rng)
    pack = example_pack()
    end = ev.alignment.station_end
    seen_gauge = seen_clash = 0
    for _ in range(50):
        index = rng.randrange(len(objects))
        s = rng.uniform(30.0, end - 30.0)
        moved = upright(objects[index].id, ev.alignment, s, rng.choice([1.8, -1.8, 3.0, -2.5]))
        objects[index] = moved
        if rng.random() < 0.3:  # a second one put right next to it
            other = rng.randrange(len(objects))
            objects[other] = upright(objects[other].id, ev.alignment, s + rng.uniform(-0.3, 0.3), 3.0)
        a = max(0.0, s - rng.uniform(0.0, 300.0))
        b = min(end, s + rng.uniform(0.0, 300.0))
        full = run(view({"d": ev}, objects), pack)
        span = [("d", a, b)]
        live = run(view({"d": ev}, objects), pack, span=span)
        expected = restrict(full, view({"d": ev}, objects), span)
        assert _object_issues(live) == [issue for issue in expected if issue.check in (GAUGE, CLASH)]
        seen_gauge += len(of(live, GAUGE))
        seen_clash += len(of(live, CLASH))
    assert seen_gauge > 0 and seen_clash > 0  # the spans did meet issues of both checks


def test_an_edit_5_km_away_keeps_the_ids_of_the_other_issues():
    ev = evaluate_full(_long_design())
    objects = _layout(ev.alignment, random.Random(11))
    pack = example_pack()
    before = _object_issues(run(view({"d": ev}, objects), pack))
    near = [issue for issue in before if issue.s_from is not None and issue.s_to < 1500.0]
    assert any(issue.check == GAUGE for issue in near) and any(issue.check == CLASH for issue in near)
    placed = view({"d": ev}, objects).objects
    far = next(i for i, obj in enumerate(placed) if "d" in obj.stations and obj.stations["d"][0] > 6500.0)
    objects[far] = upright(objects[far].id, ev.alignment, placed[far].stations["d"][0] + 1.0, 1.8)
    after = _object_issues(run(view({"d": ev}, objects), pack))
    assert [issue for issue in after if issue.s_from is not None and issue.s_to < 1500.0] == near


# --- a missing limit, and nothing to check ----------------------------------------------------------------


def test_a_pack_without_clash_tolerance_reports_the_clash_check_as_not_checked():
    from coypu_design.rules import load_pack
    from fixtures.synthetic.check_objects import example_text

    ev = straight()
    pack = load_pack(example_text().replace("  clash.tolerance: 0.01 m\n", ""))
    a = upright("mast-a", ev.alignment, 500.0, 3.0)
    b = upright("mast-b", ev.alignment, 500.2, 3.0)
    result = run(view({"d": ev}, [a, b]), pack)
    assert of(result, CLASH) == []
    assert NotChecked(CLASH, TOLERANCE_LIMIT) in result.not_checked


def test_a_document_without_objects_misses_no_object_limit():
    from coypu_design.rules import load_pack
    from fixtures.synthetic.check_objects import example_text

    ev = straight()
    text = example_text()
    for line in ("  clash.tolerance: 0.01 m\n", "  clearance.min: 0.1 m\n"):
        assert line in text
        text = text.replace(line, "")
    result = run(view({"d": ev}, []), load_pack(text))
    assert {check for check, *_rest in result.not_checked} & {CLASH, GAUGE} == set()
