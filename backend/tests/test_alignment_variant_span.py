"""T-206 part A: the span of a variant change (ADR 0015 §6). `variant_span` applies the span rule of an edit
to two evaluated designs that may share no edit history: one PI moved gives the edit's own span, an unchanged
or renamed design gives None, and the span is never the whole design."""

from dataclasses import replace

import pytest

from coypu_design.alignment.alignment_design import evaluate_full, variant_span
from coypu_design.alignment.edits import move_pi, move_vpi
from test_design_edits import _long_design


def _moved(design, index: int, east: float, north: float):
    pi = design.pis[index]
    return move_pi(design, index, pi.e + east, pi.n + north, evaluate_full(design))


@pytest.mark.parametrize(
    ("index", "east", "north"),
    [(6, 30.0, -15.0), (1, 10.0, 0.0), (11, -20.0, 5.0), (3, 0.0, 40.0)],
)
def test_one_pi_moved_in_one_variant_gives_the_edited_span(index, east, north):
    design = _long_design()
    base = evaluate_full(design)
    edit = _moved(design, index, east, north)
    span = variant_span(base, evaluate_full(edit.design))
    assert span is not None
    assert span.before == pytest.approx(edit.span.before, abs=1e-9)
    assert span.after == pytest.approx(edit.span.after, abs=1e-9)
    assert span.delta == pytest.approx(edit.span.delta, abs=1e-9)


def test_a_moved_vpi_gives_the_edited_span():
    design = _long_design()
    base = evaluate_full(design)
    edit = move_vpi(design, 1, station=6500.0, height=4.0, base=base)
    span = variant_span(base, evaluate_full(edit.design))
    assert span is not None
    assert span.before == pytest.approx(edit.span.before, abs=1e-9)
    assert span.after == pytest.approx(edit.span.after, abs=1e-9)


def test_the_span_is_the_changed_part_and_not_the_whole_design():
    design = _long_design()
    base = evaluate_full(design)
    span = variant_span(base, evaluate_full(_moved(design, 1, 10.0, 0.0).design))
    assert span is not None
    assert span.before[0] == base.alignment.station_start
    far = variant_span(base, evaluate_full(_moved(design, 6, 30.0, -15.0).design))
    assert far is not None and far.before[0] > base.alignment.station_start + 1000.0
    assert span.before[1] < base.alignment.station_end - 1000.0
    assert span.after[1] - span.after[0] < base.alignment.length


def test_a_renamed_design_with_the_same_geometry_gives_none():
    design = _long_design()
    base = evaluate_full(design)
    assert variant_span(base, evaluate_full(replace(design, name="renamed"))) is None
    assert variant_span(base, evaluate_full(design)) is None


def test_a_changed_design_whose_geometry_is_unchanged_still_spans_its_change_in_height():
    design = _long_design()
    base = evaluate_full(design)
    edit = move_vpi(design, 1, station=6500.0, height=9.0, base=base)
    span = variant_span(base, evaluate_full(edit.design))
    assert span is not None
    assert span.delta == 0.0
    assert span.before[0] <= 6500.0 <= span.before[1]
