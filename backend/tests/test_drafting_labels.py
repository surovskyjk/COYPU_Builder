"""Label placement (T-215 A, contract A11): the separating-axis test, the candidate order, obstacles,
overrides and determinism over seeded requests."""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from coypu_drafting.annotate.labels import (
    Candidate,
    LabelRequest,
    apply_overrides,
    inside,
    overlaps,
    place_labels,
)
from coypu_drafting.model import LabelOverride, ViewportFrame
from coypu_drafting.text import text_box, text_origin
from drafting_support import definitions, metrics

RECT = (20.0, 20.0, 400.0, 250.0)
ROLE = "label"


def _box(x: float, y: float, w: float, h: float) -> np.ndarray:
    return np.array([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], dtype=np.float64)


def _frame(identifier: str = "v1", rect: tuple = RECT) -> ViewportFrame:
    return ViewportFrame(
        viewport_id=identifier,
        kind="plan",
        rect=rect,
        scale_n=1000,
        vertical_n=None,
        model_origin=(0.0, 0.0),
        rotation_rad=0.0,
    )


def _style():
    return definitions().style(definitions().builtin["neutral"])


def _request(
    key: str,
    anchor: tuple[float, float],
    candidates,
    *,
    priority: int = 0,
    viewport: str = "v1",
    text: str = "Label",
) -> LabelRequest:
    return LabelRequest(
        key=key,
        viewport_id=viewport,
        text=text,
        role=ROLE,
        face="regular",
        anchor=anchor,
        candidates=tuple(candidates),
        priority=priority,
    )


# --- overlap and inside (the separating-axis test)
# ---------------------------------------------------------------------


def test_two_separated_boxes_do_not_overlap_and_touching_or_crossing_ones_do() -> None:
    assert not overlaps(_box(0, 0, 10, 5), _box(20, 0, 10, 5))
    assert overlaps(_box(0, 0, 10, 5), _box(5, 2, 10, 5))
    assert overlaps(_box(0, 0, 10, 10), _box(2, 2, 2, 2))


def test_a_rotated_box_is_separated_by_its_own_axis() -> None:
    diamond = np.array([(10.0, 0.0), (20.0, 10.0), (10.0, 20.0), (0.0, 10.0)])
    corner = _box(16.0, 16.0, 4.0, 4.0)
    assert not overlaps(diamond, corner)
    assert overlaps(diamond, _box(8.0, 8.0, 4.0, 4.0))


def test_inside_needs_every_corner_in_the_frame() -> None:
    assert inside(_box(30, 30, 20, 5), RECT)
    assert not inside(_box(15, 30, 20, 5), RECT)
    assert inside(_box(RECT[0], RECT[1], 1.0, 1.0), RECT)


# --- placement
# ------------------------------------------------------------------------------------------------------


def test_the_first_candidate_is_taken_when_it_fits() -> None:
    request = _request(
        "a", (100.0, 100.0), [Candidate((0.0, 0.0), 0.0, "bl"), Candidate((0.0, 5.0), 0.0, "bl")]
    )
    placement = place_labels([request], [], {"v1": _frame()}, metrics(), _style())
    assert len(placement.texts) == 1
    assert placement.texts[0].anchor == (100.0, 100.0)
    assert placement.leaders == ()


def test_a_label_whose_first_candidate_collides_takes_its_next_candidate() -> None:
    first = _request("a", (100.0, 100.0), [Candidate((0.0, 0.0), 0.0, "bl")], priority=0, text="AAAA")
    second = _request(
        "b",
        (100.0, 100.0),
        [Candidate((0.0, 0.0), 0.0, "bl"), Candidate((0.0, 12.0), 0.0, "bl")],
        priority=1,
        text="BBBB",
    )
    placement = place_labels([second, first], [], {"v1": _frame()}, metrics(), _style())
    boxes = [np.array(text_box(text, metrics())) for text in placement.texts]
    assert len(boxes) == 2
    assert not overlaps(boxes[0], boxes[1])
    second_text = next(text for text in placement.texts if text.key == "b")
    assert second_text.anchor == (100.0, 112.0)
    assert [item.key for item in placement.unplaced] == []


def test_a_label_with_no_fitting_candidate_is_unplaced_and_says_so() -> None:
    blocker = _request("a", (100.0, 100.0), [Candidate((0.0, 0.0), 0.0, "bl")], text="AAAA")
    stuck = _request("b", (100.0, 100.0), [Candidate((0.0, 0.0), 0.0, "bl")], priority=1, text="BBBB")
    placement = place_labels([blocker, stuck], [], {"v1": _frame()}, metrics(), _style())
    assert [item.key for item in placement.unplaced] == ["b"]


def test_a_candidate_outside_the_frame_is_skipped() -> None:
    edge = _request(
        "a",
        (RECT[0] + 5.0, RECT[1] + 5.0),
        [Candidate((-50.0, 0.0), 0.0, "bl"), Candidate((0.0, 0.0), 0.0, "bl")],
    )
    placement = place_labels([edge], [], {"v1": _frame()}, metrics(), _style())
    assert placement.texts and placement.texts[0].anchor == (RECT[0] + 5.0, RECT[1] + 5.0)


def test_an_obstacle_blocks_a_candidate() -> None:
    request = _request(
        "a", (100.0, 100.0), [Candidate((0.0, 0.0), 0.0, "bl"), Candidate((0.0, 12.0), 0.0, "bl")]
    )
    obstacle = _box(95.0, 95.0, 20.0, 5.0)
    placement = place_labels([request], [obstacle], {"v1": _frame()}, metrics(), _style())
    assert placement.texts[0].anchor == (100.0, 112.0)


def test_an_offset_candidate_is_drawn_with_a_leader() -> None:
    request = LabelRequest(
        key="a",
        viewport_id="v1",
        text="Label",
        role=ROLE,
        face="regular",
        anchor=(100.0, 100.0),
        candidates=(Candidate((5.0, 5.0), 0.0, "bl"),),
        leader=True,
    )
    placement = place_labels([request], [], {"v1": _frame()}, metrics(), _style())
    assert len(placement.leaders) == 1


def test_a_candidates_leader_from_starts_its_leader_beyond_a_protected_path() -> None:
    """T-253: a candidate's `leader_from` moves its leader's start off the anchor, so a label across a
    protected path from its anchor is placed with a leader that does not cross the path."""
    protected = {"v1": [np.array([(50.0, 95.0), (150.0, 95.0)])]}
    below = Candidate((0.0, -20.0), 0.0, "tl")

    def placed(candidate: Candidate):
        request = LabelRequest(
            key="a",
            viewport_id="v1",
            text="Label",
            role=ROLE,
            face="regular",
            anchor=(100.0, 100.0),
            candidates=(candidate,),
            leader=True,
        )
        return place_labels([request], [], {"v1": _frame()}, metrics(), _style(), protected=protected)

    without = placed(below)
    assert without.texts[0].anchor != (100.0, 80.0)  # its leader would cross the path: another place
    started = placed(Candidate((0.0, -20.0), 0.0, "tl", (0.0, -10.0)))
    assert started.texts[0].anchor == (100.0, 80.0)
    assert started.texts[0].label_anchor == (100.0, 100.0)
    ((start, corner, key),) = started.leaders
    assert start == (100.0, 90.0) and key == "a"
    assert corner[1] < start[1] < 95.0  # from beyond the path, away from it


def test_seeded_requests_in_three_frames_place_inside_and_deterministically() -> None:
    rng = np.random.default_rng(20261215)
    frames = {
        "v1": _frame("v1", (20.0, 20.0, 400.0, 250.0)),
        "v2": _frame("v2", (460.0, 20.0, 300.0, 180.0)),
        "v3": _frame("v3", (20.0, 300.0, 740.0, 120.0)),
    }
    names = sorted(frames)
    requests = []
    for index in range(500):
        viewport = names[index % 3]
        x, y, width, height = frames[viewport].rect
        anchor = (float(rng.uniform(x, x + width)), float(rng.uniform(y, y + height)))
        candidates = tuple(
            Candidate((float(rng.uniform(-6, 6)), float(rng.uniform(-6, 6))), 0.0, "bl") for _ in range(3)
        )
        requests.append(
            LabelRequest(
                key=f"k{index:03d}",
                viewport_id=viewport,
                text=f"L{index}",
                role=ROLE,
                face="regular",
                anchor=anchor,
                candidates=candidates,
                priority=int(rng.integers(0, 3)),
                hidden=index % 11 == 0,
            )
        )
    first = place_labels(requests, [], frames, metrics(), _style())
    second = place_labels(list(reversed(requests)), [], frames, metrics(), _style())
    assert first == second
    hidden_count = sum(1 for request in requests if request.hidden)
    assert len(first.texts) + len(first.unplaced) + len(first.hidden) == len(requests)
    assert len(first.hidden) == hidden_count
    owner = {request.key: request.viewport_id for request in requests}
    boxes = []
    for text in first.texts:
        box = np.array(text_box(text, metrics()))
        assert inside(box, frames[owner[text.key]].rect, epsilon=1e-9), text.key
        boxes.append(box)
    assert len(boxes) > 0
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            assert not overlaps(boxes[i], boxes[j], epsilon=1e-9)


# --- overrides
# -------------------------------------------------------------------------------------------------------


def test_an_override_hides_a_label_and_it_is_counted_not_drawn() -> None:
    request = _request("label.radius", (100.0, 100.0), [Candidate((0.0, 0.0), 0.0, "bl")])
    hidden = apply_overrides([request], {"label.radius": LabelOverride(hidden=True)})
    placement = place_labels(hidden, [], {"v1": _frame()}, metrics(), _style())
    assert placement.texts == ()
    assert placement.hidden == ("label.radius",)


def test_an_override_offset_is_tried_before_the_original_candidates() -> None:
    request = LabelRequest(
        key="label.radius",
        viewport_id="v1",
        text="Label",
        role=ROLE,
        face="regular",
        anchor=(100.0, 100.0),
        candidates=(Candidate((0.0, 0.0), 0.0, "bl"),),
        leader=True,
    )
    moved = apply_overrides([request], {"label.radius": LabelOverride(offset_mm=(3.0, 4.0))})
    assert moved[0].candidates[0].offset_mm == (3.0, 4.0)
    placement = place_labels(moved, [], {"v1": _frame()}, metrics(), _style())
    assert len(placement.leaders) == 1


def test_an_override_offset_runs_to_the_baseline_start_whatever_the_candidate_justifies() -> None:
    request = _request("label.radius", (100.0, 100.0), [Candidate((2.0, 2.0), 0.0, "mr")], text="R = 300")
    moved = apply_overrides(
        [request], {"label.radius": LabelOverride(offset_mm=(7.25, -3.5), rotation_rad=0.4)}
    )
    placement = place_labels(moved, [], {"v1": _frame()}, metrics(), _style())
    (text,) = placement.texts
    origin = text_origin(text, metrics())
    assert abs(origin[0] - 107.25) <= 1e-9
    assert abs(origin[1] - 96.5) <= 1e-9
    assert text.rotation_rad == 0.4
    assert text.label_anchor == (100.0, 100.0)
    assert placement.issues == ()


def test_an_override_without_a_rotation_keeps_the_labels_own_rotation() -> None:
    """F393: a label moved by hand reads along its track as before; an override's own rotation wins."""
    request = _request("label.radius", (100.0, 100.0), [Candidate((0.0, 2.0), 0.4, "bc")], text="R = 300")
    for override, rotation in (
        (LabelOverride(offset_mm=(3.0, 4.0)), 0.4),
        (LabelOverride(offset_mm=(3.0, 4.0), rotation_rad=0.0), 0.0),
    ):
        moved = apply_overrides([request], {"label.radius": override})
        (text,) = place_labels(moved, [], {"v1": _frame()}, metrics(), _style()).texts
        assert text.rotation_rad == rotation


def test_an_overridden_label_stays_at_its_override_over_an_obstacle_and_the_sheet_lists_it() -> None:
    dropped = _request("label.radius", (100.0, 100.0), [Candidate((0.0, 0.0), 0.0, "tl")], text="R = 300")
    other = _request(
        "label.a", (140.0, 140.0), [Candidate((-31.0, -37.5), 0.0, "bl"), Candidate((5.0, 5.0), 0.0, "bl")]
    )
    gone = _request("label.gone", (60.0, 60.0), [Candidate((0.0, 0.0), 0.0, "bl")])
    requests = apply_overrides(
        [other, dropped, gone],
        {
            "label.radius": LabelOverride(offset_mm=(3.0, 2.0)),
            "label.gone": LabelOverride(offset_mm=(1.0, 1.0), hidden=True),
        },
    )
    obstacle = _box(102.0, 101.0, 4.0, 4.0)
    placement = place_labels(requests, [obstacle], {"v1": _frame()}, metrics(), _style())
    by_key = {text.key: text for text in placement.texts}
    origin = text_origin(by_key["label.radius"], metrics())
    assert abs(origin[0] - 103.0) <= 1e-9 and abs(origin[1] - 102.0) <= 1e-9
    assert overlaps(np.array(text_box(by_key["label.radius"], metrics())), obstacle)
    assert [(issue.key, dict(issue.args), issue.viewport_id) for issue in placement.issues] == [
        ("drawing.label_override_overlaps", {"text": "R = 300", "viewport": "v1"}, "v1")
    ]
    # The other label avoids the overridden one: its first candidate, clear of the obstacle, is passed over.
    first = np.array([(109.0, 101.0), (116.0, 101.0), (116.0, 105.0), (109.0, 105.0)])
    assert not overlaps(first, obstacle)
    assert overlaps(first, np.array(text_box(by_key["label.radius"], metrics())))
    assert by_key["label.a"].anchor == (145.0, 145.0)
    assert placement.unplaced == ()
    assert placement.hidden == ("label.gone",)
    assert "label.gone" not in by_key


def test_an_overridden_label_placed_free_lists_no_issue() -> None:
    request = _request("label.radius", (100.0, 100.0), [Candidate((0.0, 0.0), 0.0, "bl")])
    moved = apply_overrides([request], {"label.radius": LabelOverride(offset_mm=(0.0, 30.0))})
    placement = place_labels(moved, [_box(90.0, 90.0, 20.0, 5.0)], {"v1": _frame()}, metrics(), _style())
    assert len(placement.texts) == 1
    assert placement.issues == ()


# --- the marks of the sheet (T-294, F424)
# ---------------------------------------------------------------------


def _segment_hits(placement, line: np.ndarray) -> bool:
    """Whether a placed text or a leader crosses `line`."""
    segments = [np.array(pair) for pair in zip(line[:-1], line[1:], strict=True)]
    shapes = [np.array(text_box(text, metrics())) for text in placement.texts]
    shapes += [np.array([start, end]) for start, end, _key in placement.leaders]
    return any(overlaps(shape, segment) for shape in shapes for segment in segments)


def test_a_label_moves_off_a_line_of_a_mark_to_its_next_candidate() -> None:
    request = _request(
        "label.a", (100.0, 100.0), [Candidate((1.0, 1.0), 0.0, "bl"), Candidate((1.0, -1.0), 0.0, "tl")]
    )
    line = np.array([(95.0, 102.0), (130.0, 102.0)])
    free = place_labels([request], [], {"v1": _frame()}, metrics(), _style())
    assert free.texts[0].justify == "bl" and _segment_hits(free, line)
    moved = place_labels([request], [], {"v1": _frame()}, metrics(), _style(), marks=[line])
    assert moved.texts[0].justify == "tl" and not _segment_hits(moved, line)
    assert moved.issues == ()


def test_a_labels_leader_does_not_cross_a_line_of_a_mark() -> None:
    request = replace(_request("label.a", (100.0, 100.0), [Candidate((0.0, 9.0), 0.0, "bc")]), leader=True)
    line = np.array([(80.0, 104.0), (120.0, 104.0)])
    free = place_labels([request], [], {"v1": _frame()}, metrics(), _style())
    assert len(free.leaders) == 1 and _segment_hits(free, line)
    moved = place_labels([request], [], {"v1": _frame()}, metrics(), _style(), marks=[line])
    assert len(moved.texts) == 1 and not _segment_hits(moved, line)


def test_a_label_with_no_place_clear_of_the_marks_keeps_its_old_one_and_the_sheet_lists_it() -> None:
    candidates = [Candidate((1.0, 1.0), 0.0, "bl"), Candidate((1.0, -1.0), 0.0, "tl")]
    blocker = _request("label.0", (100.0, 100.0), [Candidate((1.0, 1.0), 0.0, "bl")], priority=-1)
    request = _request("label.a", (100.0, 100.0), candidates, text="R = 300")
    lines = [np.array([(95.0, 98.0), (130.0, 98.0)])]
    old = place_labels([blocker, request], [], {"v1": _frame()}, metrics(), _style())
    kept = place_labels([request, blocker], [], {"v1": _frame()}, metrics(), _style(), marks=lines)
    assert kept.texts == old.texts and kept.unplaced == ()
    assert [(issue.key, dict(issue.args), issue.viewport_id) for issue in kept.issues] == [
        ("drawing.label_crosses_mark", {"text": "R = 300", "viewport": "v1"}, "v1")
    ]


def test_a_label_may_lie_inside_a_cloud() -> None:
    request = _request("label.a", (100.0, 100.0), [Candidate((1.0, 1.0), 0.0, "bl")])
    cloud = np.array([(80.0, 80.0), (140.0, 80.0), (140.0, 130.0), (80.0, 130.0), (80.0, 80.0)])
    placement = place_labels([request], [], {"v1": _frame()}, metrics(), _style(), marks=[cloud])
    assert placement.texts[0].anchor == (101.0, 101.0) and placement.issues == ()
