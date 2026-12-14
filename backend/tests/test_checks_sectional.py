"""T-203 Part B, the gauge outline in the cross-section's plane (`checks.sectional`).

The outline is the mode's gauge widened as the gauge check widens it, and mapped through the station's frame,
so a canted curve tilts it and a straight does not. An object's cut at the station is flagged infringing
exactly when the gauge check would flag it."""

from __future__ import annotations

import numpy as np
import pytest

from coypu_design.checks import StaticView
from coypu_design.checks.registry import Context, packs_by_mode
from coypu_design.checks.sectional import gauge_section
from fixtures.synthetic.check_objects import ARC_STATION, curve, example_pack, straight, upright, view

OUTLINE_HALF = 1.7  # the example outline's half width where it is widest
TRACK_HEIGHT = 100.0  # the straight's elevation (its VPIs are at 100 m)
WIDENING_R300 = 0.1  # min(0.3 m, 30 m * 1 m / R) at R 300 m, the example pack's widening


def _context(evaluations, objects=()):
    the_view: StaticView = view(evaluations, list(objects))
    return Context(the_view, packs_by_mode(example_pack()), None)


def test_a_straight_outline_is_symmetric_and_lies_on_the_track_height():
    ev = straight()
    found = gauge_section(_context({"d": ev}), "d", 500.0)
    points = np.asarray(found.outline)
    assert points[:, 0].max() == pytest.approx(OUTLINE_HALF, abs=1e-6)
    assert points[:, 0].min() == pytest.approx(-OUTLINE_HALF, abs=1e-6)
    assert points[:, 1].min() == pytest.approx(TRACK_HEIGHT + 0.1, abs=1e-6)  # the outline's foot 0.1 m up
    assert found.cuts == ()


def test_a_canted_curve_tilts_the_outline_and_a_flat_one_is_its_own_frame():
    flat = np.asarray(gauge_section(_context({"d": curve(0.0)}), "d", ARC_STATION).outline)
    tilted = np.asarray(gauge_section(_context({"d": curve(150.0)}), "d", ARC_STATION).outline)
    assert flat[:, 0].max() == pytest.approx(
        OUTLINE_HALF + WIDENING_R300, abs=1e-6
    )  # unrolled: track-frame offsets
    assert abs(float(tilted[:, 0].max()) - float(flat[:, 0].max())) > 0.01  # the cant moves the offsets


def test_a_mast_inside_the_outline_is_a_cut_flagged_infringing():
    ev = curve(150.0)
    mast = upright("m", ev.alignment, ARC_STATION, 2.1)  # inside the canted outline (the gauge check's case)
    found = gauge_section(_context({"d": ev}, [mast]), "d", ARC_STATION)
    (cut,) = found.cuts
    assert cut.id == "m"
    assert cut.infringes is True
    assert len(cut.polygon) >= 3


def test_a_mast_clear_of_the_outline_is_a_cut_not_flagged():
    ev = straight()
    mast = upright("m", ev.alignment, 500.0, 5.0)
    (cut,) = gauge_section(_context({"d": ev}, [mast]), "d", 500.0).cuts
    assert cut.infringes is False


def test_no_outline_without_a_pack_for_the_mode():
    ev = straight()
    context = Context(view({"d": ev}, []), {}, None)
    assert gauge_section(context, "d", 500.0).outline == ()
