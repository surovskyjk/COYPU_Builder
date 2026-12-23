"""Revision clouds, detail callouts and notes on a sheet (T-284, contract 4; acceptance 3): they are rows of
the sheet with undo, drawn in every export, and a callout to a deleted sheet is an issue."""

from __future__ import annotations

import math
import re
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path as FilePath
from typing import Any

import ezdxf
import numpy as np
import pytest

from annotation_support import (
    AnnotationView,
    bend_design,
    check_placement,
    compose,
    leaders,
    neutral_style,
    one_sheet,
    placed_labels,
    plan_track,
    plan_vp,
    sat_overlap,
)
from coypu_document import sheet_rows
from coypu_drafting.annotate.marks import cloud_points
from coypu_drafting.model import Mark, Path, Text
from coypu_drafting.text import text_box
from coypu_server.drawing_context import sheet_of_row
from coypu_server.inproc import InProcessError, InProcessSession
from drafting_support import metrics, revisions, sheet
from test_scenario_1 import _inflated, _page_texts

CLOUD = {"id": "m1", "kind": "cloud", "rect": [100.0, 200.0, 60.0, 30.0], "at": [165.0, 235.0], "text": "A"}
CALLOUT = {
    "id": "m2",
    "kind": "callout",
    "rect": [250.0, 200.0, 40.0, 20.0],
    "at": [320.0, 240.0],
    "shape": "circle",
}
NOTE = {
    "id": "m3",
    "kind": "note",
    "point": [60.0, 180.0],
    "at": [80.0, 170.0],
    "text": "Keep clear\nof cables",
}
LEGEND = {"kind": "legend", "rect": [20, 145, 390, 142], "scale_n": 1}


def of_mark(composed, mark: str, kind) -> list:
    return [
        item
        for item in composed.paper_items
        if isinstance(item, kind) and (item.key or "").startswith(f"mark:{mark}:")
    ]


def drawn(*marks: Mark, **kwargs):
    item = replace(one_sheet((), revision_rows=revisions(2), **kwargs), marks=marks)
    return compose(AnnotationView([], sheets=[item, sheet(sheet_id="other", number=12)]), item)


def test_a_cloud_goes_round_its_rectangle_with_the_revision_in_a_triangle():
    rect = (100.0, 200.0, 60.0, 30.0)
    points = cloud_points(rect)
    assert np.array_equal(points[0], points[-1])
    # Every arc bulges outward: the outline never enters the rectangle, and reaches beyond all four sides.
    inside = (points > (100.0 + 1e-9, 200.0 + 1e-9)) & (points < (160.0 - 1e-9, 230.0 - 1e-9))
    assert not np.any(np.all(inside, axis=1))
    low, high = points.min(axis=0), points.max(axis=0)
    assert np.all(low < (99.0, 199.0)) and np.all(high > (161.0, 231.0))
    composed = drawn(Mark("m1", "cloud", (165.0, 235.0), rect=rect))
    texts = of_mark(composed, "m1", Text)
    assert [text.text for text in texts] == ["2"]  # the sheet's latest revision
    triangle = next(path for path in of_mark(composed, "m1", Path) if path.key == "mark:m1:triangle")
    sides = np.hypot(*(np.roll(triangle.points, -1, axis=0) - triangle.points).T)
    assert sides == pytest.approx([sides[0]] * 3)
    assert not composed.issues or "drawing.mark_revision" not in [i.key for i in composed.issues]


def test_a_cloud_of_a_revision_the_sheet_does_not_hold_is_an_issue():
    composed = drawn(Mark("m1", "cloud", (165.0, 235.0), rect=(100.0, 200.0, 60.0, 30.0), text="Z"))
    assert "drawing.mark_revision" in [issue.key for issue in composed.issues]


def test_a_callout_names_a_detail_of_another_sheet_as_1_12():
    base = Mark("m2", "callout", (320.0, 240.0), rect=(250.0, 200.0, 40.0, 20.0), text="1")
    composed = drawn(replace(base, target_sheet="other"))
    assert [text.text for text in of_mark(composed, "m2", Text)] == ["1 / 12"]
    same = drawn(replace(base, target_sheet="sheet1"))
    assert [text.text for text in of_mark(same, "m2", Text)] == ["1"]
    plain = drawn(replace(base, text="", target_sheet="other"))
    assert [text.text for text in of_mark(plain, "m2", Text)] == ["12"]
    gone = drawn(replace(base, target_sheet="deleted"))
    assert "drawing.callout_target_missing" in [issue.key for issue in gone.issues]
    assert [text.text for text in of_mark(gone, "m2", Text)] == ["1 ?"]
    lost = drawn(replace(base, target_sheet="other", target_viewport="v9"))
    assert "drawing.callout_target_missing" in [issue.key for issue in lost.issues]


@pytest.mark.parametrize("shape", ["rect", "circle"])
def test_a_callouts_leader_ends_on_its_shape(shape):
    rect = (250.0, 200.0, 40.0, 20.0)
    mark = Mark("m2", "callout", (330.0, 260.0), rect=rect, text="1", shape=shape)
    leader = next(path for path in of_mark(drawn(mark), "m2", Path) if path.key == "mark:m2:leader")
    end, centre = leader.points[-1], np.array([270.0, 210.0])
    if shape == "circle":
        assert np.hypot(*(end - centre)) == pytest.approx(20.0)
    else:
        assert max(abs(end - centre) / (20.0, 10.0)) == pytest.approx(1.0)


def test_a_note_has_a_line_for_each_of_its_lines_and_an_arrow_at_its_point():
    composed = drawn(Mark("m3", "note", (80.0, 170.0), point=(60.0, 180.0), text="Keep clear\nof cables"))
    texts = of_mark(composed, "m3", Text)
    assert [text.text for text in texts] == ["Keep clear", "of cables"]
    assert texts[1].anchor[1] < texts[0].anchor[1]
    arrow = next(path for path in of_mark(composed, "m3", Path) if path.key == "mark:m3:arrow")
    assert arrow.points[0] == pytest.approx((60.0, 180.0))


def _crossed(composed) -> set[str]:
    """The keys of the labels whose text or leader crosses a line of a mark, by the test's own overlap."""
    lines = [
        item.points
        for item in composed.paper_items
        if isinstance(item, Path) and (item.key or "").startswith("mark:") and not item.closed
    ]
    shapes = [(label.key, np.array(text_box(label, metrics()))) for label in placed_labels(composed)]
    shapes += [
        (path.key.removesuffix(":leader"), path.points)
        for path in leaders(composed)
        if not path.key.startswith("mark:")
    ]
    return {
        key
        for key, shape in shapes
        for line in lines
        for index in range(len(line) - 1)
        if sat_overlap(shape, line[index : index + 2])
    }


def test_the_labels_of_a_plan_avoid_a_cloud_a_callout_and_a_note():
    """F424: marks set over the labels of a plan move those labels, and the sheet stays as well placed."""
    _design, evaluation = bend_design()
    view = AnnotationView([plan_track(evaluation)])
    plain = one_sheet((plan_vp(),), revision_rows=revisions(2))
    before = compose(view, plain)
    anchors = {
        label.key: np.array(text_box(label, metrics())).mean(axis=0) for label in placed_labels(before)
    }
    first, second, third = [anchors[key] for key in sorted(anchors)[:3]]
    marks = (
        Mark("m1", "cloud", (700.0, 520.0), rect=(first[0], first[1] - 15.0, 60.0, 30.0)),
        Mark("m2", "callout", (650.0, 200.0), rect=(second[0], second[1] - 10.0, 40.0, 20.0), text="1"),
        Mark("m3", "note", (120.0, 200.0), point=(float(third[0]), float(third[1])), text="Check"),
    )
    marked = compose(view, replace(plain, marks=marks))
    lines_over_before = replace(
        before,
        paper_items=(*before.paper_items, *(i for m in marks for i in of_mark(marked, m.id, Path))),
    )
    crossed = _crossed(marked)
    assert len(crossed) < len(_crossed(lines_over_before)), "the marks lie over labels that can move"
    listed = [issue.args["text"] for issue in marked.issues if issue.key == "drawing.label_crosses_mark"]
    assert sorted(listed) == sorted(label.text for label in placed_labels(marked) if label.key in crossed)
    assert len(placed_labels(marked)) == len(placed_labels(before))
    assert len(marked.unplaced) == len(before.unplaced)
    unmarked = replace(
        marked,
        paper_items=tuple(
            item for item in marked.paper_items if not (getattr(item, "key", None) or "").startswith("mark:")
        ),
    )
    assert check_placement(unmarked, neutral_style()) == len(placed_labels(before))
    assert compose(view, replace(plain, marks=marks)).digest == marked.digest


def _line_through_text(composed) -> set[tuple[str, str]]:
    """The pairs (mark of a text, mark of a line across it), of two different marks."""
    texts = [t for t in composed.paper_items if isinstance(t, Text) and (t.key or "").startswith("mark:")]
    lines = [p for p in composed.paper_items if isinstance(p, Path) and (p.key or "").startswith("mark:")]
    return {
        (text.key.split(":")[1], line.key.split(":")[1])
        for text in texts
        for line in lines
        if not line.closed and text.key.split(":")[1] != line.key.split(":")[1]
        for index in range(len(line.points) - 1)
        if sat_overlap(np.array(text_box(text, metrics())), line.points[index : index + 2])
    }


def test_a_marks_text_avoids_the_lines_of_the_other_marks():
    """T-305: a note put on a cloud's edge and one put on a callout's leader are drawn beside it."""
    cloud = Mark("m1", "cloud", (240.0, 160.0), rect=(100.0, 100.0, 120.0, 60.0), text="A")
    callout = Mark("m2", "callout", (400.0, 300.0), rect=(300.0, 200.0, 40.0, 20.0), text="1")
    on_edge = Mark("m3", "note", (150.0, 101.0), point=(150.0, 60.0), text="Check")
    leader = next(p for p in of_mark(drawn(callout), "m2", Path) if p.key == "mark:m2:leader").points
    middle = tuple(float(v) for v in (leader[1] + leader[2]) / 2.0)
    on_leader = Mark("m4", "note", (middle[0] - 5.0, middle[1]), point=(420.0, 180.0), text="Drain")
    composed = drawn(cloud, callout, on_edge, on_leader)
    assert _line_through_text(composed) == set()
    for mark in (on_edge, on_leader):
        alone = of_mark(drawn(mark), mark.id, Text)[0]
        beside = of_mark(composed, mark.id, Text)[0]
        assert alone.anchor == mark.at  # by itself it stands where it was put
        assert 0.0 < math.dist(beside.anchor, mark.at) <= 16.0 * math.sqrt(2.0) + 1e-9
        tip = next(p for p in of_mark(composed, mark.id, Path) if p.key == f"mark:{mark.id}:leader")
        assert tuple(tip.points[-1]) == mark.point  # its leader still ends at its point
    inside = Mark("m5", "note", (140.0, 130.0), point=(150.0, 120.0), text="In")
    assert of_mark(drawn(cloud, inside), "m5", Text)[0].anchor == inside.at


def test_a_sheet_without_marks_keeps_the_text_it_had():
    record = sheet_rows.SheetRecord("s", 0, 1, "T", "t" * 64, "u" * 64)
    assert "marks" not in sheet_rows.sheet_text(record)
    marked = replace(record, marks=sheet_rows.marks_of([CLOUD, CALLOUT, NOTE]))
    assert sheet_rows.sheet_of(sheet_rows.sheet_text(marked)) == marked


# --- the document ---------------------------------------------------------------------------------------


@pytest.fixture
def project() -> Iterator[tuple[InProcessSession, str, list[str]]]:
    session = InProcessSession()
    try:
        session.new_project(crs="EPSG:5514")
        set_id = session.call("sheet_set.create", {"name": "Marked"})["sheet_set_id"]
        ids = []
        for index in range(2):
            made = session.call(
                "sheet.create",
                {
                    "sheet_set_id": set_id,
                    "title": f"Sheet {index + 1}",
                    "template": "a3_landscape",
                    "style": "neutral",
                },
            )["sheet_id"]
            session.call("viewport.add", {"sheet_id": made, "viewport": LEGEND})
            ids.append(made)
        session.settle()
        yield session, set_id, ids
    finally:
        session.close()


def _marks(session: InProcessSession, sheet_id: str) -> list[dict[str, Any]]:
    return session.call("sheet.get", {"sheet_id": sheet_id})["marks"]


def _set(session: InProcessSession, sheet_id: str, marks: list[dict[str, Any]]) -> None:
    session.call("sheet.set", {"sheet_id": sheet_id, "marks": marks})


def _codes(session: InProcessSession, sheet_id: str) -> list[str]:
    return [i["key"] for i in session.call("drawing.compose", {"sheet_id": sheet_id})["issues"]]


def test_marks_are_added_moved_and_deleted_and_undone(project):
    session, _set_id, (first, _second) = project
    before = sheet_of_row(session.project, first)[0].data
    _set(session, first, [CLOUD, NOTE])
    assert [mark["id"] for mark in _marks(session, first)] == ["m1", "m3"]
    moved = {**CLOUD, "rect": [110.0, 200.0, 60.0, 30.0], "at": [175.0, 235.0]}
    _set(session, first, [moved, NOTE])
    assert _marks(session, first)[0]["rect"] == [110.0, 200.0, 60.0, 30.0]
    _set(session, first, [NOTE])
    assert [mark["id"] for mark in _marks(session, first)] == ["m3"]
    for expected in ([110.0, 100.0]), ([100.0]):
        session.call("history.undo", {})
        assert _marks(session, first)[0]["rect"][0] == expected[0]
    session.call("history.undo", {})
    assert sheet_of_row(session.project, first)[0].data == before
    session.call("history.redo", {})
    assert len(_marks(session, first)) == 2


@pytest.mark.parametrize(
    "wrong",
    [
        {**CLOUD, "kind": "balloon"},
        {**CLOUD, "rect": None},
        {**CLOUD, "rect": [0.0, 0.0, 0.0, 10.0]},
        {**NOTE, "point": None},
        {**CALLOUT, "shape": "star"},
        {**NOTE, "text": "x" * 501},
    ],
)
def test_a_mark_that_is_not_one_is_refused(project, wrong):
    session, _set_id, (first, _second) = project
    with pytest.raises(InProcessError) as caught:
        _set(session, first, [wrong])
    assert caught.value.key == "sheet.row_shape"
    assert _marks(session, first) == []


def test_a_callout_to_a_deleted_sheet_is_an_issue(project):
    session, _set_id, (first, second) = project
    _set(session, first, [{**CALLOUT, "text": "1", "target_sheet": second, "target_viewport": "v1"}])
    assert "drawing.callout_target_missing" not in _codes(session, first)
    session.call("sheet.delete", {"sheet_id": second})
    assert "drawing.callout_target_missing" in _codes(session, first)


def test_a_variant_copy_names_the_copied_target(project):
    session, _set_id, (first, second) = project
    _set(session, first, [{**CALLOUT, "target_sheet": second}])
    made = session.call("variant.create", {"name": "Copy"})
    rows = [
        row for row in session.project.design.values() if row.kind == "sheet" and row.variant_id == made["id"]
    ]
    ids = {row.id for row in rows}
    targets = [m.target_sheet for row in rows for m in sheet_rows.sheet_of(row.data).marks]
    assert len(targets) == 1 and targets[0] in ids and targets[0] != second


def test_the_marks_and_a_table_are_in_every_export(project, tmp_path: FilePath):
    pytest.importorskip("reportlab")
    session, _set_id, (first, second) = project
    session.call(
        "sheet.set",
        {"sheet_id": first, "revisions": [{"rev": "A", "date": "2026-01-02"}]},
    )
    _set(session, first, [CLOUD, {**CALLOUT, "text": "7", "target_sheet": second}, NOTE])
    table = {"kind": "table", "rect": [20, 60, 200, 60], "scale_n": 1, "options": {"source": "sheets"}}
    session.call("viewport.add", {"sheet_id": first, "viewport": table})
    wanted = {"A", "7 / 2", "Keep clear", "of cables", "List of sheets", "Sheet 2"}
    for suffix in ("dxf", "svg", "pdf"):
        target = tmp_path / f"marks.{suffix}"
        params = {"sheet_ids": [first], "format": suffix, "path": str(target), "time": "2026-12-19T10:00:00"}
        session.call("drawing.export", params)
        if suffix == "dxf":
            document = ezdxf.readfile(target)
            layout = next(item for item in document.layouts if item.name != "Model")
            found = {entity.dxf.text for entity in layout.query("TEXT")}
        elif suffix == "svg":
            found = set(re.findall(r">([^<>\n]+)</text>", target.read_text(encoding="utf-8")))
        else:
            document = _inflated(target.read_bytes())
            found = set(_page_texts(document, document.pages[0]))
        assert wanted <= found, (suffix, wanted - found)
    target = tmp_path / "marks.png"
    plain = {"sheet_ids": [second], "format": "png", "path": str(tmp_path / "plain.png"), "dpi": 150}
    session.call("drawing.export", {**plain, "sheet_ids": [first], "path": str(target)})
    with pytest.importorskip("PIL.Image").open(target) as picture:
        assert picture.size == (2480, 1754)  # A3 at 150 dpi
        # The corner of the cloud's triangle: 9 mm wide about (165, 235), its base 2.6 mm below.
        row, column = round((297.0 - 232.4) / 25.4 * 150), round(165.0 / 25.4 * 150)
        window = picture.convert("L").crop((column - 20, row - 3, column + 20, row + 4))
        assert window.getextrema()[0] < 64
