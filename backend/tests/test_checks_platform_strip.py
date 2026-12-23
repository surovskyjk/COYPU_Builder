"""What stands on a platform (T-304): it is held to the platform's safe strip instead of the free space beside
the track, and a platform of the pack's height is held to its own distance instead of the gauge outline."""

from __future__ import annotations

import pytest

from fixtures.synthetic.check_objects import platform, upright
from test_checks_building import HEAVY, MM, bend, found, line, one, view_of

EDGE, TOP = HEAVY["platform.edge_offset_m"], HEAVY["platform.height_above_rail_m"]
STRIP = HEAVY["platform.safe_strip.min"]


def _standing(face: float, *, base: float = TOP, height: float = 2.4, ev=None, s: float = 500.0):
    ev = ev or line()
    size = (0.3, 0.3, height)
    objects = (
        platform("p", "d", 450.0, 550.0, EDGE, TOP),
        upright("m", ev.alignment, s, face, size=size, base=base),
    )
    return view_of(ev, objects=objects)


@pytest.mark.parametrize("curved", [False, True])
def test_the_safe_strip_along_the_edge(curved):
    ev, s = (bend(600.0), 1000.0) if curved else (line(), 500.0)
    objects = (platform("p", "d", s - 50.0, s + 50.0, EDGE, TOP),)

    def view(face: float):
        mast = upright("m", ev.alignment, s, face, size=(0.3, 0.3, 2.4), base=TOP)
        return view_of(ev, objects=(*objects, mast))

    slack = 0.0001 if curved else 0.0  # the straight face beside the curved edge
    assert found(view(EDGE + STRIP + slack), "platform.safe_strip") == []
    issue = one(view(EDGE + STRIP - MM), "platform.safe_strip", "warning")
    assert issue.value == pytest.approx(STRIP - MM, abs=2e-4) and issue.limit == STRIP
    assert issue.objects == ("m", "d") and issue.args["at"] == pytest.approx(s, abs=0.2)


def test_what_stands_on_a_platform_is_not_beside_the_track():
    assert found(_standing(EDGE + 1.0), "free_space.obstacle") == []
    # the same mast with its foot under the surface, or beyond the platform's end, stands beside the track
    for view in (_standing(2.4, base=-0.5), _standing(2.4, s=560.0)):
        assert len(found(view, "free_space.obstacle")) == 1
        assert found(view, "platform.safe_strip") == []


def test_what_lies_flat_on_the_strip_belongs_there():
    assert found(_standing(EDGE + 0.1, height=0.02), "platform.safe_strip") == []


@pytest.mark.parametrize(("over", "count"), [(0.0, 0), (0.2, 1)])
def test_only_a_platform_of_the_packs_height_is_left_out_of_the_gauge(over, count):
    view = view_of(line(), objects=(platform("p", "d", 450.0, 550.0, EDGE, TOP + over),))
    assert len(found(view, "clearance.gauge")) == count
