"""The drawing model (T-215 A, contracts A1 to A4 and A10): primitives, the transform, the composer and its
digest."""

from __future__ import annotations

import ast
import math
from dataclasses import replace
from pathlib import Path as FilePath

import numpy as np
import pytest

from coypu_drafting.annotate.labels import Candidate, LabelRequest
from coypu_drafting.compose import compose_sheet, digest_of
from coypu_drafting.model import (
    Fill,
    HatchPattern,
    LabelOverride,
    Layer,
    Linetype,
    Path,
    Pen,
    Symbol,
    Text,
    Viewport,
    ViewportFrame,
)
from coypu_drafting.text import text_origin
from coypu_drafting.transform import ViewTransform
from coypu_drafting.view import ViewContent, register_view, unregister_view, view_composer
from drafting_support import (
    StubView,
    definitions,
    legend_viewport,
    metrics,
    plan_viewport,
    revisions,
    sheet,
)

SRC = FilePath(__file__).resolve().parents[1] / "packages" / "drafting" / "src" / "coypu_drafting"


def _frame(rect=(100.0, 50.0, 200.0, 100.0), scale_n=1000, origin=(0.0, 0.0), rotation=0.0) -> ViewportFrame:
    return ViewportFrame(
        viewport_id="v",
        kind="plan",
        rect=rect,
        scale_n=scale_n,
        vertical_n=None,
        model_origin=origin,
        rotation_rad=rotation,
    )


# --- primitives (contracts A1 to A3)
# ---------------------------------------------------------------------------------


def test_pen_and_layer_reject_bad_values() -> None:
    with pytest.raises(ValueError):
        Pen(name="bad", width_mm=0.0, colour="#000000")
    with pytest.raises(ValueError):
        Pen(name="bad", width_mm=0.2, colour="black")
    with pytest.raises(ValueError):
        Layer(name="Bad Name", pen=Pen(name="p", width_mm=0.2, colour="#000000"))
    with pytest.raises(ValueError):
        Linetype(name="gap", dashes=(0.0,))


def test_path_points_are_read_only_float64() -> None:
    path = Path(np.array([[0, 0], [1, 1]]), closed=False, layer="track")
    assert path.points.dtype == np.float64
    assert not path.points.flags.writeable


def test_fill_and_text_validate_their_parts() -> None:
    pen = Pen(name="p", width_mm=0.2, colour="#000000")
    with pytest.raises(ValueError):
        Fill(kind="hatch", colour="#000000")
    hatch = HatchPattern(name="h", angle_deg=0.0, spacing_mm=1.0, cross=False, pen=pen)
    assert Fill(kind="hatch", colour="#000000", hatch=hatch).hatch is hatch
    with pytest.raises(ValueError):
        Text("x", (0.0, 0.0), 2.5, 0.0, "xx", "label", "regular", "annotation")


# --- transform (contract A4)
# ---------------------------------------------------------------------------------------


def test_model_to_paper_and_back_within_a_nanometre_up_to_fifty_kilometres() -> None:
    rng = np.random.default_rng(7)
    for rotation in (0.0, 0.7, math.pi, -2.1):
        transform = ViewTransform(_frame(rotation=rotation), 500, rotation, (12_000.0, -3_000.0))
        points = rng.uniform(-50_000.0, 50_000.0, size=(200, 2)) + np.array([12_000.0, -3_000.0])
        back = transform.to_model(transform.to_paper(points))
        assert np.max(np.abs(back - points)) < 1e-9


def test_a_thousand_metre_segment_is_a_thousand_millimetres_at_1_to_1000_in_any_rotation() -> None:
    for step in range(360):
        theta = math.radians(step)
        transform = ViewTransform(_frame(rotation=theta), 1000, theta, (5_000.0, 7_000.0))
        start = np.array([5_000.0, 7_000.0]) + np.array([100.0, 200.0])
        end = start + np.array([1_000.0 * math.cos(0.3), 1_000.0 * math.sin(0.3)])
        length = float(np.linalg.norm(transform.to_paper(end) - transform.to_paper(start)))
        assert abs(length - 1000.0) < 1e-9


def test_rotation_turns_counter_clockwise_about_the_model_origin() -> None:
    transform = ViewTransform(_frame(rotation=math.pi / 2), 1000, math.pi / 2, (0.0, 0.0))
    east = transform.to_paper(np.array([1000.0, 0.0]))
    assert np.allclose(east, transform.centre + np.array([0.0, 1000.0]), atol=1e-9)


# --- composition (contract A10)
# ---------------------------------------------------------------------------------------


class FakePlan:
    """A plan composer for the tests: two model paths of two statuses, a symbol, a label and a protected
    line."""

    def compose(self, view, viewport, ctx) -> ViewContent:
        centre = ctx.transform.centre
        new = Path(np.array([[0.0, 0.0], [100.0, 0.0]]), closed=False, layer="track", status="new", key="b")
        old = Path(
            np.array([[0.0, 10.0], [100.0, 10.0]]), closed=False, layer="track", status="existing", key="a"
        )
        mast = Symbol(
            name="mast", at=(centre[0], centre[1] + 20.0), scale=1.0, rotation_rad=0.0, layer="annotation"
        )
        request = LabelRequest(
            key="label.radius",
            viewport_id=viewport.id,
            text="R = 1500",
            role="label",
            face="regular",
            anchor=(centre[0], centre[1] - 10.0),
            candidates=(Candidate((0.0, 0.0), 0.0, "bl"), Candidate((0.0, 5.0), 0.0, "bl")),
            priority=1,
        )
        protected = np.array([[centre[0] - 40.0, centre[1] - 30.0], [centre[0] + 40.0, centre[1] - 30.0]])
        return ViewContent(
            model_items=(old, new),
            paper_items=(mast,),
            label_requests=(request,),
            protected=(protected,),
        )


@pytest.fixture
def fake_plan():
    previous = view_composer("plan")
    register_view("plan", FakePlan())
    try:
        yield
    finally:
        if previous is None:
            unregister_view("plan")
        else:
            register_view("plan", previous)


def _compose(viewports, fields=None, revision_rows=(), view=None):
    target = sheet(viewports=tuple(viewports), fields=fields, revision_rows=tuple(revision_rows))
    view = view or StubView([target])
    return compose_sheet(view, target, definitions(), metrics())


def test_a_composed_sheet_has_paper_frame_layers_and_the_viewport_kinds(fake_plan) -> None:
    composed = _compose([plan_viewport(), legend_viewport()])
    assert composed.paper == (841.0, 594.0)
    # The base map comes before every model layer, so the design is drawn over it (T-258).
    assert [layer.name for layer in composed.layers][:3] == ["frame", "title_block", "basemap"]
    assert len(composed.viewports) == 2
    assert composed.viewports[0].frame.viewport_id == "v2"
    assert composed.viewports[0].model_items and composed.viewports[0].model_bounds is not None
    texts = [item for item in composed.paper_items if isinstance(item, Text)]
    assert any(text.key == "label.radius" for text in texts)


def test_model_items_are_sorted_by_layer_then_key(fake_plan) -> None:
    composed = _compose([plan_viewport()])
    keys = [item.key for item in composed.viewports[0].model_items]
    assert keys == ["a", "b"]


def test_a_kind_without_a_composer_draws_its_frame_and_says_so(monkeypatch) -> None:
    from coypu_drafting import view as views

    monkeypatch.delitem(views._VIEWS, "schematic")  # every kind has a composer since T-218 B
    composed = _compose([replace(plan_viewport(), kind="schematic")])
    kinds = [issue.key for issue in composed.issues]
    assert "drawing.view_unavailable" in kinds
    assert composed.viewports[0].model_items == ()


def test_the_legend_lists_the_statuses_and_symbols_of_the_other_viewports(fake_plan) -> None:
    composed = _compose([plan_viewport(), legend_viewport()])
    legend_texts = [
        item.text for item in composed.paper_items if isinstance(item, Text) and item.layer == "legend"
    ]
    # Its heading, then the statuses, the layers drawn and the symbols (T-258).
    assert legend_texts == ["Legend", "Existing", "New", "Track", "Mast"]


def test_a_legend_that_does_not_fit_reports_it(fake_plan) -> None:
    tiny = legend_viewport(rect=(600.0, 200.0, 200.0, 12.0))
    composed = _compose([plan_viewport(), tiny])
    assert any(issue.key == "drawing.legend_full" for issue in composed.issues)


def test_composing_twice_gives_the_same_digest(fake_plan) -> None:
    first = _compose([plan_viewport(), legend_viewport()])
    second = _compose([plan_viewport(), legend_viewport()])
    assert first.digest == second.digest
    assert digest_of(first) == first.digest


def test_a_label_dropped_on_a_symbol_stays_there_and_the_sheet_lists_the_overlap(fake_plan) -> None:
    base = plan_viewport()
    free = _compose([base])
    assert not any(issue.key == "drawing.label_override_overlaps" for issue in free.issues)
    # The fake plan's mast stands 30 mm above the label's anchor.
    dropped = replace(base, label_overrides={"label.radius": LabelOverride(offset_mm=(0.0, 30.0))})
    composed = _compose([dropped])
    texts = [item for item in composed.paper_items if isinstance(item, Text)]
    (label,) = [text for text in texts if text.key == "label.radius"]
    origin = text_origin(label, metrics())
    assert label.label_anchor is not None
    assert abs(origin[0] - label.label_anchor[0]) <= 1e-9
    assert abs(origin[1] - (label.label_anchor[1] + 30.0)) <= 1e-9
    overlaps = [issue for issue in composed.issues if issue.key == "drawing.label_override_overlaps"]
    assert [(dict(issue.args), issue.viewport_id) for issue in overlaps] == [
        ({"text": "R = 1500", "viewport": "v2"}, "v2")
    ]
    assert composed.unplaced == ()


def test_reversing_the_insertion_order_of_every_mapping_keeps_the_digest(fake_plan) -> None:
    fields = {"drawn_by": "Alice", "checked_by": "Bob"}
    overrides = {
        "label.radius": LabelOverride(offset_mm=(1.0, 0.0)),
        "label.other": LabelOverride(hidden=True),
    }
    base = plan_viewport()

    def with_overrides(mapping):
        return Viewport(
            id=base.id,
            kind=base.kind,
            rect=base.rect,
            scale_n=base.scale_n,
            vertical_n=None,
            target=base.target,
            orientation=base.orientation,
            label_overrides=mapping,
        )

    one = _compose([with_overrides(overrides)], fields=fields)
    two = _compose(
        [with_overrides(dict(reversed(list(overrides.items()))))],
        fields=dict(reversed(list(fields.items()))),
    )
    assert one.digest == two.digest


def test_a_missing_glyph_gives_one_issue_per_sheet() -> None:
    missing = "\U0010fffd"
    composed = _compose([], fields={"drawn_by": missing * 3, "checked_by": missing})
    glyphs = [issue for issue in composed.issues if issue.key == "drawing.glyph_missing"]
    assert len(glyphs) == 1
    assert glyphs[0].args == {"codepoint": 0x10FFFD}


def test_the_revision_table_shows_the_newest_row_first() -> None:
    composed = _compose([], revision_rows=revisions(3))
    texts = [item.text for item in composed.paper_items if isinstance(item, Text)]
    assert texts.index("Change 3") < texts.index("Change 2") < texts.index("Change 1")


def test_the_drafting_package_imports_no_protocol_server_or_io_package() -> None:
    forbidden = ("coypu_protocol", "coypu_server", "coypu_io_", "coypu_document")
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                assert not name.startswith(forbidden), f"{path.name} imports {name}"
