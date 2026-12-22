"""T-262 contract 7, criterion 9: a corridor a hair longer than a chunk ends in no empty chunk (F316).

A fresh chunk plan cuts every 250 m from the first section. A corridor 250.0000001 m long has its last
station within 1e-6 m of the 250 m grid station, so the two are one station and the remainder past 250 m holds
no pair of sections: before the fix its second chunk had no triangle, as the track's had before F279.
"""

from __future__ import annotations

import pytest

from coypu_design.sections.surfaces import DEFAULT_CHUNK_LENGTH_M, chunk_count, fresh_plan, surface_chunks
from coypu_design.sections.sweep import sweep
from test_section_daylight_sides import EDGE_H, design_of
from test_section_fill_break import ONE_SLOPE


def corridor_of(length: float, spacing_m: float = 1.0):
    return sweep(design_of(ONE_SLOPE, EDGE_H - 3.0, length=length), spacing_m=spacing_m)


@pytest.mark.parametrize("hair", [1e-7, 5e-7, 1e-9])
def test_a_corridor_a_hair_longer_than_a_chunk_has_one_chunk_and_every_chunk_has_triangles(hair):
    corridor = corridor_of(DEFAULT_CHUNK_LENGTH_M + hair)
    sections = corridor.sections
    assert sections[-1].station - sections[0].station > DEFAULT_CHUNK_LENGTH_M
    assert chunk_count(sections) == 1
    plan = fresh_plan(sections)
    assert plan.keys == (0,)
    assert plan.bounds == (sections[0].station, sections[-1].station)
    for code in ("top", "formation"):
        chunks = surface_chunks(sections, code, plan=corridor.chunks)
        assert len(chunks) == 1
        assert all(len(chunk.indices) > 0 for chunk in chunks), code


@pytest.mark.parametrize(
    ("length", "count"), [(250.6, 2), (500.0, 2), (501.0, 3), (100.0, 1), (750.0000001, 3)]
)
def test_a_remainder_that_holds_a_pair_of_sections_keeps_its_chunk(length, count):
    corridor = corridor_of(length)
    assert chunk_count(corridor.sections) == count
    for chunk in surface_chunks(corridor.sections, "top", plan=corridor.chunks):
        assert len(chunk.indices) > 0, (length, chunk.chunk_index)


def test_a_coarse_corridor_folds_a_short_tail_only_when_it_holds_no_pair():
    # at 5 m the last pair (250, 252) has its middle past 250 m: the second chunk holds it
    corridor = corridor_of(252.0, spacing_m=5.0)
    assert chunk_count(corridor.sections) == 2
    assert all(len(c.indices) > 0 for c in surface_chunks(corridor.sections, "top", plan=corridor.chunks))
