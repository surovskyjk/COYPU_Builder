"""T-292, contracts 2 and 3: what is meant to stand on the track, and two bays of a railing that share a post.

An item says `on_track: true`; its object is not held against the track its anchor names, and still is against
a neighbour track."""

from __future__ import annotations

import math

import numpy as np
import pytest

from coypu_design.checks import run
from coypu_design.checks.clash import CLASH
from coypu_design.checks.clearance import GAUGE
from coypu_design.checks.objects import Box, CheckObject, SweptProfile
from coypu_design.checks.registry import Context, packs_by_mode
from coypu_design.checks.sectional import gauge_section
from fixtures.synthetic.check_objects import example_pack, of, straight, view
from fixtures.synthetic.placement import bend_session, ok
from fixtures.synthetic.systems import activate


def _stop(on_track):
    ev = straight()
    at = ev.alignment.horizontal.point(np.array([500.0]))[0]
    height = float(ev.alignment.vertical.elevation(np.array([500.0]))[0])
    box = Box((float(at[0]), float(at[1]), height + 0.8), np.eye(3), (1.2, 1.2, 0.8))
    return ev, CheckObject("stop", "g", "placed", "equipment", boxes=(box,), on_track=on_track)


def test_an_object_that_stands_on_its_track_is_not_held_against_it_and_still_against_a_neighbour():
    ev, stop = _stop("d")
    assert of(run(view({"d": ev}, [_stop(None)[1]]), example_pack()), GAUGE.id)
    assert not of(run(view({"d": ev}, [stop]), example_pack()), GAUGE.id)
    (issue,) = of(run(view({"d": ev, "e": ev}, [stop]), example_pack()), GAUGE.id)
    assert issue.objects == ("stop", "e")


def test_its_cut_in_a_cross_section_infringes_only_a_neighbour_track():
    ev, stop = _stop("d")
    ctx = Context(view({"d": ev, "e": ev}, [stop]), packs_by_mode(example_pack()), None, None, {})
    assert [cut.infringes for cut in gauge_section(ctx, "d", 500.0).cuts] == [False]
    assert [cut.infringes for cut in gauge_section(ctx, "e", 500.0).cuts] == [True]


@pytest.mark.parametrize(
    ("category", "carried", "clashes"), [("bridge", "d", 0), ("bridge", "e", 1), ("tunnel", "d", 1)]
)
def test_it_does_not_clash_with_the_bridge_that_carries_its_track(category, carried, clashes):
    ev, stop = _stop("d")
    deck = SweptProfile(carried, 400.0, 600.0, ((-3.0, -1.0), (3.0, -1.0), (3.0, 0.3), (-3.0, 0.3)))
    structure = CheckObject("deck", "h", "structure", category, profile=deck)
    found = of(run(view({"d": ev, "e": ev}, [stop, structure]), example_pack()), CLASH.id)
    assert len(found) == clashes


async def _placed(session, ref, design_id, **at):
    placement = {"kind": "lrs", "alignment_id": design_id, "s": 230.0, "y": 0.0, **at}
    return await ok(session, "object.place", {"ref": ref, "placement": placement})


def _issues(reply, check):
    return [issue for issue in reply["checks"]["issues_in_span"] if issue["check"] == check]


@pytest.mark.parametrize(
    "ref",
    ["buffer_stop_fixed", "buffer_stop_friction", "wheel_stop", "crossing_deck", "crossing_deck_rubber"],
)
async def test_the_items_that_belong_on_the_track_raise_no_gauge_issue_there(ref):
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    assert not _issues(await _placed(session, ref, design_id), GAUGE.id)


async def test_a_buffer_stop_beside_its_track_is_held_against_it():
    """Anchored 2 m off the axis it stands beside the track its anchor names, not on it."""
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    (issue,) = _issues(await _placed(session, "buffer_stop_fixed", design_id, y=2.0), GAUGE.id)
    assert issue["value"] < 0.0
    assert _issues(await _placed(session, "signal_post", design_id, s=300.0), GAUGE.id)


@pytest.mark.parametrize("pitch", [2.0, 1.95])
@pytest.mark.parametrize("heading", [0.0, math.pi])
async def test_two_bays_of_a_railing_share_a_post_and_do_not_clash(pitch, heading):
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    replies = [
        await _placed(session, "railing", design_id, s=230.0 + k * pitch, y=5.0, heading_offset=heading)
        for k in range(3)
    ]
    assert not [issue for reply in replies for issue in _issues(reply, CLASH.id)]
    deeper = await _placed(session, "railing", design_id, s=231.0, y=5.0, heading_offset=heading)
    assert _issues(deeper, CLASH.id)
