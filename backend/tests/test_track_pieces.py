"""T-224 A, contract 1: the pieces of a track for the IFC export.

A piece is a chunk of a gap-free span, at most 250 m, and at least 25 m unless the whole span is shorter than
25 m.
"""

from __future__ import annotations

import pytest

from coypu_io_mesh.track import PIECE_CHUNK_M, PIECE_MIN_M, chunk_span, gap_free_spans, track_pieces

LENGTHS = [PIECE_MIN_M + 7.3 * k for k in range(200)] + [250.0, 250.5, 500.0, 510.0, 1234.5]


@pytest.mark.parametrize("length", LENGTHS)
def test_every_piece_is_at_most_250_and_at_least_25_metres_and_they_tile_the_span(length):
    spans = chunk_span(0.0, length)
    assert spans[0][0] == 0.0
    assert spans[-1][1] == pytest.approx(length, abs=1e-12)
    for (_a, b), (c, _d) in zip(spans, spans[1:], strict=False):
        assert b == pytest.approx(c, abs=1e-12)
    for a, b in spans:
        assert b - a <= PIECE_CHUNK_M + 1e-9
        assert b - a >= PIECE_MIN_M - 1e-9


def test_a_track_shorter_than_25_metres_is_one_piece():
    assert chunk_span(0.0, 10.0) == ((0.0, 10.0),)
    assert chunk_span(0.0, 24.9) == ((0.0, 24.9),)


def test_a_remainder_under_25_metres_is_not_its_own_piece():
    # A naive 250 m chunking gives (0, 250), (250, 260): a 10 m piece. The last two chunks are cut in halves
    # instead.
    assert chunk_span(0.0, 260.0) == ((0.0, 130.0), (130.0, 260.0))
    assert chunk_span(0.0, 510.0) == ((0.0, 250.0), (250.0, 380.0), (380.0, 510.0))


def test_a_remainder_of_25_metres_keeps_its_own_chunk():
    assert chunk_span(0.0, 275.0) == ((0.0, 250.0), (250.0, 275.0))


def test_gap_free_spans_end_where_a_blocked_range_starts():
    assert gap_free_spans(0.0, 1000.0, [(300.0, 400.0)]) == ((0.0, 300.0), (400.0, 1000.0))


def test_the_pieces_of_a_track_carry_region_span_and_chunk_keys():
    pieces = track_pieces(0.0, 1000.0, blocked=[(300.0, 400.0)])
    assert [piece.key for piece in pieces] == ["0.0.0", "0.0.1", "0.1.0", "0.1.1", "0.1.2"]
    assert [(piece.lo, piece.hi) for piece in pieces] == [
        (0.0, 250.0),
        (250.0, 300.0),
        (400.0, 650.0),
        (650.0, 900.0),
        (900.0, 1000.0),
    ]


def test_regions_split_the_pieces_and_keep_their_index():
    pieces = track_pieces(0.0, 1000.0, regions=[(0.0, 400.0), (400.0, 1000.0)])
    assert {piece.region for piece in pieces} == {0, 1}
    assert [(piece.lo, piece.hi) for piece in pieces if piece.region == 1] == [
        (400.0, 650.0),
        (650.0, 900.0),
        (900.0, 1000.0),
    ]


def test_the_pieces_cover_the_track_less_the_blocked_ranges():
    pieces = track_pieces(0.0, 1000.0, blocked=[(300.0, 400.0), (700.0, 720.0)])
    assert sum(piece.hi - piece.lo for piece in pieces) == pytest.approx(1000.0 - 100.0 - 20.0, abs=1e-9)
