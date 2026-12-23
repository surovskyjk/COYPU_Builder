"""The table view and the key plan of T-284 (contracts 2 and 3; acceptance 1 and 2): every value of an element
table against the closed formulas, the columns a viewport chooses, a table that runs on and one that does not
fit, and the key plan's frames against the ranges of the plan viewports. All values are synthetic."""

from __future__ import annotations

import ast
import math
import pathlib
import re
from dataclasses import replace

import numpy as np
import pytest

from annotation_support import (
    AnnotationView,
    bend_design,
    compose,
    definitions,
    neutral_style,
    one_sheet,
    plan_track,
    plan_vp,
)
from coypu_design.alignment.alignment_design import CurveCant, evaluate_full
from coypu_drafting.formats import LABEL_FIELDS
from coypu_drafting.model import AlignmentRange, Angle, NoTarget, Path, Text, Viewport
from coypu_drafting.tables import COLUMNS, SOURCES, columns_of
from coypu_drafting.view import PlanTrack, SheetInfo
from coypu_drafting.views.key_plan import fitting_scale, sheet_frames

RADIUS, SPIRAL, LEG, TURN, CANT = 400.0, 60.0, 600.0, math.radians(30.0), 100.0
START, ORIGIN = 1000.0, (1000.0, 2000.0)


def table_vp(source: str, *, rect=(30.0, 160.0, 400.0, 200.0), target=None, **options) -> Viewport:
    return Viewport(
        id="t1",
        kind="table",
        rect=rect,
        scale_n=1,
        vertical_n=None,
        target=target if target is not None else NoTarget(),
        orientation=Angle(0.0),
        options={"source": source, **options},
    )


@pytest.fixture(scope="module")
def track() -> PlanTrack:
    design, _evaluation = bend_design(station_start=START, origin=ORIGIN)
    return plan_track(evaluate_full(replace(design, cant=(CurveCant(pi_index=1, cant_mm=CANT),))))


def spiral_end() -> tuple[float, float]:
    """The clothoid's end (x along its tangent, y) by the Fresnel integrals, summed to machine accuracy."""
    nodes, weights = np.polynomial.legendre.leggauss(40)
    s = SPIRAL * (nodes + 1.0) / 2.0
    angle = s * s / (2.0 * RADIUS * SPIRAL)
    return float(np.sum(weights * np.cos(angle)) * SPIRAL / 2.0), float(
        np.sum(weights * np.sin(angle)) * SPIRAL / 2.0
    )


def formulas() -> list[dict]:
    """The line, transition, arc, transition, line by the closed formulas of a symmetrical curve."""
    x, y = spiral_end()
    theta = SPIRAL / (2.0 * RADIUS)
    shift, back = y - RADIUS * (1.0 - math.cos(theta)), x - RADIUS * math.sin(theta)
    tangent = (RADIUS + shift) * math.tan(TURN / 2.0) + back
    arc = RADIUS * TURN - SPIRAL
    lengths = [LEG - tangent, SPIRAL, arc, SPIRAL, LEG - tangent]
    stations = [START, *(START + np.cumsum(lengths))]
    e0, n0 = ORIGIN
    ts = (e0 + LEG - tangent, n0)
    sc = (ts[0] + x, ts[1] + y)
    # The far transition mirrors the near one: x back along the leaving tangent, y to its inner side.
    st = (e0 + LEG + tangent * math.cos(TURN), n0 + tangent * math.sin(TURN))
    cs = (
        st[0] - x * math.cos(TURN) - y * math.sin(TURN),
        st[1] - x * math.sin(TURN) + y * math.cos(TURN),
    )
    points = [ORIGIN, ts, sc, cs, st]
    names = ["Straight", "Clothoid", "Arc", "Clothoid", "Straight"]
    cants = ["0", f"0 – {CANT:.0f}", f"{CANT:.0f}", f"{CANT:.0f} – 0", "0"]
    a = math.sqrt(RADIUS * SPIRAL)
    return [
        {
            "number": str(index + 1),
            "element": names[index],
            "station_from": stations[index],
            "station_to": stations[index + 1],
            "length": lengths[index],
            "radius": RADIUS if index in (1, 2, 3) else None,
            "hand": "Left" if index in (1, 2, 3) else "",
            "cant": cants[index],
            "parameter": a if index in (1, 3) else None,
            "easting": points[index][0],
            "northing": points[index][1],
        }
        for index in range(5)
    ]


def cells(composed, viewport_id: str = "t1") -> dict[int, dict[str, str]]:
    """The texts of a table by row and column, as the exports write them."""
    found: dict[int, dict[str, str]] = {}
    for item in composed.paper_items:
        match = isinstance(item, Text) and re.fullmatch(rf"table:{viewport_id}:(\d+):(\w+)", item.key or "")
        if match:
            found.setdefault(int(match[1]), {})[match[2]] = item.text
    return found


def number(text: str, kind: str) -> float:
    if kind == "chainage":
        km, metres = re.fullmatch(r"km (\d+)\.(\d+)", text).groups()
        return (float(km) + float(f"0.{metres}")) * 1000.0
    return float(text)


def codes(composed) -> list[str]:
    return [issue.key for issue in composed.issues]


def test_every_value_of_the_element_table_is_that_of_the_closed_formulas(track):
    viewport = table_vp("alignment_elements", target=AlignmentRange("trk", START, START + 2000.0))
    composed = compose(AnnotationView([track]), one_sheet((viewport,)))
    found, expected = cells(composed), formulas()
    assert sorted(found) == list(range(5))
    tolerance = {"chainage": 0.00051, "length": 0.0051, "radius": 0.51, "coordinate": 0.00051}
    for index, row in enumerate(expected):
        for name, kind in COLUMNS["alignment_elements"]:
            text = found[index].get(name, "")
            if isinstance(row[name], str):
                assert text == row[name], (index, name)
            elif row[name] is None:
                assert text == "", (index, name)
            else:
                assert number(text, kind) == pytest.approx(row[name], abs=tolerance[kind]), (index, name)
    assert not [key for key in codes(composed) if key.startswith("drawing.table")]


def test_the_columns_are_the_chosen_ones_in_their_order_and_an_unknown_one_is_named(track):
    viewport = table_vp(
        "alignment_elements",
        target=AlignmentRange("trk", START, START + 2000.0),
        columns="length, element,nonsense,length",
    )
    composed = compose(AnnotationView([track]), one_sheet((viewport,)))
    first = [
        item for item in composed.paper_items if isinstance(item, Text) and item.key == "table:t1:0:element"
    ]
    second = [
        item for item in composed.paper_items if isinstance(item, Text) and item.key == "table:t1:0:length"
    ]
    assert set(cells(composed)[0]) == {"length", "element"}
    assert second[0].anchor[0] < first[0].anchor[0]
    assert "drawing.table_column" in codes(composed)
    assert columns_of("sheets", "")[0] == columns_of("sheets", None)[0]


def test_a_range_lists_the_elements_it_meets_with_the_numbers_they_have_in_the_alignment(track):
    rows = formulas()
    middle = (rows[2]["station_from"] + rows[2]["station_to"]) / 2.0
    viewport = table_vp("alignment_elements", target=AlignmentRange("trk", middle - 1.0, middle + 1.0))
    composed = compose(AnnotationView([track]), one_sheet((viewport,)))
    assert [row["number"] for row in cells(composed).values()] == ["3"]


class RowsView(AnnotationView):
    """A stub document whose junction table has `count` rows."""

    def __init__(self, count: int) -> None:
        super().__init__([])
        self.count = count

    def table_records(self, source, level):
        return tuple(
            {"name": f"Object {index + 1}", "type": "Post", "track": None, "offset": 2.5}
            for index in range(self.count)
        )


def _rows_sheet(count: int, rect):
    return compose(RowsView(count), one_sheet((table_vp("objects", rect=rect, columns="number,name"),)))


def test_a_table_that_does_not_fit_counts_the_rows_it_leaves_out_and_says_so_on_the_sheet():
    composed = _rows_sheet(50, (30.0, 160.0, 40.0, 60.0))
    shown = cells(composed)
    issue = next(issue for issue in composed.issues if issue.key == "drawing.table_overflow")
    assert issue.args == {"rows": 50 - len(shown), "count": 50}
    assert 0 < len(shown) < 50 and sorted(shown) == list(range(len(shown)))
    notes = [
        item.text
        for item in composed.paper_items
        if isinstance(item, Text) and item.key == "table:t1:left_out"
    ]
    assert notes == [f"… {50 - len(shown)} more rows"]
    low = min(
        item.anchor[1]
        for item in composed.paper_items
        if isinstance(item, Text) and "table:t1" in (item.key or "")
    )
    assert low > 160.0


def test_a_table_runs_on_beside_itself_with_its_heads_repeated():
    narrow = cells(_rows_sheet(20, (30.0, 160.0, 40.0, 60.0)))
    composed = _rows_sheet(20, (30.0, 160.0, 200.0, 60.0))
    assert len(narrow) < 20
    assert len(cells(composed)) == 20 and "drawing.table_overflow" not in codes(composed)
    heads = [
        item
        for item in composed.paper_items
        if isinstance(item, Text) and re.match("table:t1:head:.*:name", item.key or "")
    ]
    assert len(heads) >= 2 and len({item.anchor[0] for item in heads}) == len(heads)
    assert len({item.anchor[1] for item in heads}) == 1
    first = next(
        item for item in composed.paper_items if isinstance(item, Text) and item.key == "table:t1:0:name"
    )
    last = next(
        item for item in composed.paper_items if isinstance(item, Text) and item.key == "table:t1:19:name"
    )
    assert last.anchor[0] > first.anchor[0]


def test_a_table_that_fits_exactly_leaves_no_row_out():
    shown = len(cells(_rows_sheet(50, (30.0, 160.0, 40.0, 60.0))))
    composed = _rows_sheet(shown + 1, (30.0, 160.0, 40.0, 60.0))
    assert len(cells(composed)) == shown + 1 and "drawing.table_overflow" not in codes(composed)


def test_a_table_too_wide_cuts_its_long_texts_and_counts_them():
    composed = compose(
        RowsView(3),
        one_sheet((table_vp("objects", rect=(30.0, 160.0, 42.0, 60.0), columns="number,name,type,offset"),)),
    )
    texts = [
        item
        for item in composed.paper_items
        if isinstance(item, (Text, Path)) and "table:t1" in (item.key or "")
    ]
    right = max(
        float(np.max(item.points[:, 0])) if isinstance(item, Path) else item.anchor[0] for item in texts
    )
    assert right <= 72.0 + 1e-6
    assert "drawing.table_cut" in codes(composed)


def test_every_source_has_its_heading_and_its_column_heads_in_both_languages():
    catalogue = definitions()
    for name in ("neutral", "neutral_cs"):
        labels = catalogue.style(catalogue.builtin[name]).labels
        for source in SOURCES:
            for key in (f"table.title.{source}", *(f"table.{column}" for column, _kind in COLUMNS[source])):
                assert key in labels and key in LABEL_FIELDS, (name, key)


def test_a_table_without_a_track_or_a_source_says_what_it_needs(track):
    view = AnnotationView([track])
    assert "drawing.table_target" in codes(compose(view, one_sheet((table_vp("key_points"),))))
    assert "drawing.table_source" in codes(compose(view, one_sheet((table_vp("nothing"),))))


# --- the key plan --------------------------------------------------------------------------------------


class KeyView(AnnotationView):
    """A stub document whose set holds plan sheets: sheet `n` with the viewports given."""

    def __init__(self, tracks, plans) -> None:
        super().__init__(tracks)
        infos = tuple(
            SheetInfo(
                f"s{index}",
                index,
                f"Plan {index}",
                index,
                (),
                scales=((viewport.scale_n, None),),
                paper="A3",
                revision="B",
                date="2026-01-02",
                plans=(viewport,),
            )
            for index, viewport in enumerate(plans, start=1)
        )
        self._layout = replace(self._layout, sheets=infos)


def key_plan_vp(rect=(500.0, 160.0, 250.0, 200.0)) -> Viewport:
    return replace(table_vp("", rect=rect), id="k1", kind="key_plan", options={})


def test_the_key_plans_frames_are_the_plan_viewports_ranges(track):
    """On the first straight a plan sheet's frame is its range in length and its height at its scale; the key
    plan draws the same rectangle at its own scale."""
    plans = [
        plan_vp("v1", s_from=START, s_to=START + 200.0, rect=(20.0, 145.0, 400.0, 100.0), scale_n=500),
        plan_vp(
            "v1", s_from=START + 200.0, s_to=START + 400.0, rect=(20.0, 145.0, 400.0, 100.0), scale_n=500
        ),
        plan_vp(
            "v2", s_from=START + 200.0, s_to=START + 400.0, rect=(20.0, 145.0, 400.0, 100.0), scale_n=500
        ),
    ]
    view = KeyView([track], plans)
    frames = sheet_frames(view, view.set_layout(""))
    assert [frame.labels for frame in frames] == [("1",), ("2", "3")]
    for frame, start in zip(frames, (0.0, 200.0), strict=True):
        e0, n0 = ORIGIN[0] + start, ORIGIN[1]
        expected = [(e0, n0 - 25.0), (e0 + 200.0, n0 - 25.0), (e0 + 200.0, n0 + 25.0), (e0, n0 + 25.0)]
        assert frame.corners == pytest.approx(np.array(expected), abs=1e-6)

    composed = compose(view, one_sheet((key_plan_vp(),)))
    drawn = {
        item.key: item.points
        for item in composed.paper_items
        if isinstance(item, Path) and (item.key or "").startswith("key_plan:k1:frame:")
    }
    assert set(drawn) == {"key_plan:k1:frame:1", "key_plan:k1:frame:2, 3"}
    scale = next(
        item.text
        for item in composed.paper_items
        if isinstance(item, Text) and item.key == "key_plan:k1:scale"
    )
    n = int(scale.removeprefix("1:"))
    assert n == 2000  # 400 m in 238 mm: 1:1681, and the next preferred scale
    first = drawn["key_plan:k1:frame:1"]
    assert first[1] - first[0] == pytest.approx((200.0 * 1000.0 / n, 0.0), abs=1e-9)
    assert first[3] - first[0] == pytest.approx((0.0, 50.0 * 1000.0 / n), abs=1e-9)
    numbers = [
        item.text
        for item in composed.paper_items
        if isinstance(item, Text) and ":number:" in (item.key or "")
    ]
    assert numbers == ["1", "2, 3"]


def test_the_sheet_list_reads_the_sets_layout(track):
    view = KeyView([track], [plan_vp(scale_n=500), plan_vp(scale_n=1000)])
    rows = cells(compose(view, one_sheet((table_vp("sheets"),))))
    assert rows[1] == {
        "code": "2",
        "title": "Plan 2",
        "scale": "1:1000",
        "paper": "A3",
        "revision": "B",
        "date": "2026-01-02",
    }
    renamed = replace(view._layout.sheets[1], title="Renamed")
    view._layout = replace(view._layout, sheets=(view._layout.sheets[0], renamed))
    assert cells(compose(view, one_sheet((table_vp("sheets"),))))[1]["title"] == "Renamed"


def test_a_preferred_scale_is_the_next_1_2_or_5():
    assert [fitting_scale(n) for n in (1.0, 1.5, 500.0, 501.0, 2000.1, 9999.0)] == [
        1,
        2,
        500,
        1000,
        5000,
        10000,
    ]


def test_a_table_adds_nothing_to_the_legend(track):
    viewport = table_vp("alignment_elements", target=AlignmentRange("trk", START, START + 2000.0))
    composed = compose(AnnotationView([track]), one_sheet((viewport, key_plan_vp())))
    assert composed.legend.layers == ()
    assert neutral_style().text_roles["table"].height_mm == 2.5


def test_the_client_offers_the_sources_and_columns_the_composer_knows():
    script = pathlib.Path(__file__).parents[2] / "client/addons/coypu_sheets/table_options_panel.gd"
    listed = re.search(r"^const COLUMNS := (\{.*?^\})", script.read_text(encoding="utf-8"), re.M | re.S)
    assert listed is not None
    offered = ast.literal_eval(listed.group(1))
    assert offered == {source: [name for name, _kind in COLUMNS[source]] for source in SOURCES}
