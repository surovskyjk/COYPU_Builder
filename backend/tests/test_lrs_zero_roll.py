"""A zero cant has a +0.0 roll, so frames over a range and frames over the whole alignment agree
bit for bit (T-174 round 2).

The roll is -sign(κ)·asin(0): on a curve with κ > 0 that is -0.0, so a span evaluated from one side
of a boundary station and the whole table from the other could hold different zeros. `lrs.frames`
adds 0.0, which makes every zero roll +0.0.
"""

import numpy as np

from coypu_kernel.lrs import frames

_WINDOW_M = 3000.0


def test_a_zero_cant_roll_is_plus_zero_on_the_curves_and_the_straights(kralupy):
    aln = kralupy.alignment
    s = np.arange(aln.station_start, aln.station_start + _WINDOW_M, 1.0)
    roll = frames(aln, s).roll
    assert not np.any((roll == 0.0) & np.signbit(roll))


def test_a_range_and_the_whole_alignment_give_byte_identical_rolls_at_zero_cant(kralupy):
    aln = kralupy.alignment
    whole_s = np.arange(aln.station_start, aln.station_start + _WINDOW_M, 1.0)
    inside = (whole_s >= aln.station_start + 1000.0) & (whole_s <= aln.station_start + 1500.0)
    whole = frames(aln, whole_s).roll
    span = frames(aln, whole_s[inside]).roll
    assert span.tobytes() == whole[inside].tobytes()
