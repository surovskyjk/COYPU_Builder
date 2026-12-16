"""T-216 B, curve data on a plan (contract B10; criterion 13): R and A are the bands' rows, and the key-point
ticks lie at the element boundaries."""

from __future__ import annotations

import math

import numpy as np
import pytest

from annotation_support import (
    AnnotationView,
    bend_design,
    compose,
    neutral_style,
    one_sheet,
    plan_track,
    plan_vp,
)
from coypu_design.alignment.bands import compute_bands
from coypu_drafting.annotate.curves import curve_annotation, key_points
from coypu_drafting.formats import format_chainage, style_label
from coypu_drafting.transform import ViewTransform
from coypu_drafting.views.plan import plan_frame
from drafting_support import definitions

S_FROM, S_TO = 300.0, 1000.0


def _annotation(evaluation, *, style=None, with_evaluation=True, transition_kind=None):
    view = AnnotationView([plan_track(evaluation, with_evaluation=with_evaluation)])
    viewport = plan_vp(s_from=S_FROM, s_to=S_TO)
    frame, _issues = plan_frame(view, viewport)
    transform = ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)
    used = style or neutral_style()
    return transform, curve_annotation(
        evaluation.alignment,
        evaluation if with_evaluation else None,
        (),
        S_FROM,
        S_TO,
        transform,
        used,
        "v1",
        1435.0,
    )


@pytest.fixture(scope="module")
def bend():
    return bend_design(radius=400.0, deflection_deg=30.0, transition_m=60.0, leg_m=600.0)


def test_the_arc_and_transition_labels_read_the_bands_rows(bend):
    _design, evaluation = bend
    _transform, annotation = _annotation(evaluation)
    rows = compute_bands(evaluation.alignment, evaluation, S_FROM, S_TO).horizontal
    style = neutral_style()
    texts = {
        request.key: request.text
        for request in annotation.label_requests
        if request.key.startswith("element:")
    }
    arcs = [row for row in rows if row.kind == "arc"]
    clothoids = [row for row in rows if row.kind == "clothoid"]
    assert len(arcs) == 1 and len(clothoids) == 2
    assert arcs[0].radius == 400.0
    for row in arcs:
        expected = style_label(
            style.labels, "label.arc", {"radius": row.radius, "length": row.s1 - row.s0}, style.number_formats
        )
        assert texts[f"element:v1:{round(row.s0 * 1000.0)}"] == expected
        assert expected.startswith("R = 400,")
    for row in clothoids:
        assert row.a is not None and math.isclose(row.a, math.sqrt(400.0 * 60.0), rel_tol=1e-12)
        expected = style_label(
            style.labels, "label.transition", {"a": row.a, "length": row.s1 - row.s0}, style.number_formats
        )
        assert texts[f"element:v1:{round(row.s0 * 1000.0)}"] == expected


def test_the_key_point_ticks_lie_at_the_element_boundaries_and_name_their_kinds(bend):
    _design, evaluation = bend
    alignment = evaluation.alignment
    transform, annotation = _annotation(evaluation)
    boundaries = [float(s) for s in alignment.horizontal.stations[1:-1] if S_FROM <= s <= S_TO]
    ticks = {item.key: item for item in annotation.paper_items if item.key.startswith("key_point:")}
    assert len(ticks) == len(boundaries) == 4
    for station in boundaries:
        tick = ticks[f"key_point:v1:{round(station * 1000.0)}"]
        middle = transform.to_model(tick.points.mean(axis=0))
        kernel = np.asarray(alignment.horizontal.point(np.array([station])))[0]
        assert np.max(np.abs(middle - kernel)) <= 1e-9
    kinds = [
        point.kind
        for point in key_points(compute_bands(alignment, evaluation, S_FROM, S_TO).horizontal, S_FROM, S_TO)
    ]
    assert kinds == ["ts", "sc", "cs", "st"]
    formats = neutral_style().number_formats
    texts = [request.text for request in annotation.label_requests if request.key.startswith("key_point:")]
    assert texts == [
        f"{kind.upper()} {format_chainage(station, formats)}"
        for kind, station in zip(kinds, boundaries, strict=True)
    ]
    assert all(
        request.leader for request in annotation.label_requests if request.key.startswith("key_point:")
    )


def test_the_kind_names_are_the_styles_so_a_translated_style_names_them_in_its_language(bend):
    _design, evaluation = bend
    catalogue = definitions()
    czech = catalogue.style(catalogue.builtin["neutral_cs"])
    _transform, annotation = _annotation(evaluation, style=czech)
    texts = [request.text for request in annotation.label_requests if request.key.startswith("key_point:")]
    assert [text.split(" ")[0] for text in texts] == ["ZP", "ZO", "KO", "KP"]


def test_a_track_without_an_evaluation_reads_its_rows_from_its_elements(bend):
    _design, evaluation = bend
    _transform, with_design = _annotation(evaluation)
    _transform, without = _annotation(evaluation, with_evaluation=False)
    radius = [r.text for r in without.label_requests if r.key.startswith("element:")]
    assert any(text.startswith("R = 400,") for text in radius)
    assert [r.key for r in without.label_requests if r.key.startswith("key_point:")] == [
        r.key for r in with_design.label_requests if r.key.startswith("key_point:")
    ]


def test_a_bloss_transition_without_a_parameter_is_labelled_with_its_length():
    from dataclasses import replace

    from coypu_design.alignment.alignment_design import TransitionSpec, evaluate_full

    design, _evaluation = bend_design(radius=500.0, transition_m=80.0)
    pis = list(design.pis)
    pis[1] = replace(pis[1], entry=TransitionSpec("bloss", 80.0), exit=TransitionSpec("bloss", 80.0))
    evaluation = evaluate_full(replace(design, pis=tuple(pis)))
    _transform, annotation = _annotation(evaluation)
    texts = [r.text for r in annotation.label_requests if r.key.startswith("element:")]
    assert texts.count("L = 80.00") == 2


def test_a_composed_sheet_places_curve_data(bend):
    _design, evaluation = bend
    view = AnnotationView([plan_track(evaluation)])
    composed = compose(view, one_sheet((plan_vp(s_from=S_FROM, s_to=S_TO),)))
    keys = [getattr(item, "key", None) or "" for item in composed.paper_items]
    assert any(key.startswith("element:v1:") for key in keys)
    assert sum(key.startswith("key_point:v1:") for key in keys) >= 4
