"""A signal, a board or a post whose place lies along a platform never stands on it (T-317, F480): behind a
platform narrower than 6 m, beyond the nearer end of a wider one, and the run says which."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest

from coypu_design.systems.engine import (
    Beside,
    OffsetRange,
    PlatformSpan,
    RoleShape,
    RuleSpec,
    TrackRange,
    run_rule,
)
from coypu_server.inproc import InProcessSession
from coypu_server.placement_scene import objects_of
from station_of_rules import new_session, place, track
from test_rule_layouts_pack import PORTAL_ROLES, SPACING, _inputs, _layout, _portal_run, _straight
from test_rules_pass_their_checks import HEAVY, of_role, placed_issues, turnout, two_tracks

STRIP_M = 0.8
"""The pack's safe strip along a platform's edge."""


@pytest.fixture
def session():
    found = new_session("cz_rail")
    yield found
    found.close()


def platform(session: InProcessSession, design: str, s_from: float, s_to: float, side: int, width: float):
    inputs = {"tracks": [{"design": design, "s_from": s_from, "s_to": s_to}], "side": side}
    spec = {"kind": "rule", "rule": "cz_platform", "inputs": inputs}
    params = {"kind": "rule", "ref": "", "spec": spec, "parameters": {"width": width}}
    assert session.call("generator.create", params)["created"] == 1


def foot(record) -> np.ndarray:
    """A square of 0.3 m about an object's place, in the stations and offsets of its track: smaller than any
    signal or board, so a foot that touches a platform is a real overlap."""
    s, y = record.placement.s, record.placement.y
    return np.array([(s + a, y + b) for a in (-0.15, 0.15) for b in (-0.15, 0.15)])


def on_a_platform(session: InProcessSession, design: str) -> list[str]:
    """The slots of `design` along the track whose foot is on one of its own platforms."""
    placed = [record for _row, record in objects_of(session.project)]
    found = []
    for platform in (r for r in placed if (r.slot or "").startswith("platform@")):
        if platform.placement.alignment_id != design:
            continue
        values = platform.parameter_map()
        way = 1.0 if math.cos(platform.placement.heading_offset) > 0.0 else -1.0
        stations = sorted((platform.placement.s, platform.placement.s + way * values["length"]))
        across = sorted((platform.placement.y, platform.placement.y + way * values["width"]))
        for record in placed:
            if (record.slot or "").split("@")[0] not in (
                "signal",
                "speed",
                "warning",
                "gradient",
                "kilometre",
            ):
                continue
            if record.placement.alignment_id != design:
                continue
            points = foot(record)
            inside = (points[:, 0] > stations[0]) & (points[:, 0] < stations[1])
            inside &= (points[:, 1] > across[0]) & (points[:, 1] < across[1])
            if inside.any():
                found.append(record.slot)
    return found


def reports(run: dict) -> dict[str, str]:
    return {item["slot"]: item["key"] for item in run["moved"]}


def test_a_signal_along_a_narrow_platform_stands_behind_its_rear_edge(session):
    only = track(session, "Track", HEAVY, 0.0, 500.0, 100.0)
    turnout(session, only, 450.0)
    place(session, "cz_signals_main", [(only, 60.0, 640.0)], -1)
    ((slot, (s, y, _values)),) = of_role(session, "signal", only).items()
    session.call("history.undo", {})
    place(session, "cz_platform", [(only, s - 40.0, s + 30.0)], -1)
    run = place(session, "cz_signals_main", [(only, 60.0, 640.0)], -1)
    ((after, behind, _values),) = of_role(session, "signal", only).values()
    assert after == pytest.approx(s)
    assert -behind == pytest.approx(1.69 + 3.0 + 0.3, abs=2e-3)  # the rear edge and half the signal's head
    assert -y < 3.0
    assert reports(run) == {slot: "rule.behind_platform"}
    assert on_a_platform(session, only) == []
    assert [issue for issue in placed_issues(session) if issue[1] == "signal"] == []


def test_a_signal_along_a_wide_platform_stands_beyond_its_nearer_end(session):
    only = track(session, "Track", HEAVY, 0.0, 500.0, 100.0)
    turnout(session, only, 450.0)
    place(session, "cz_signals_main", [(only, 60.0, 640.0)], -1)
    ((slot, (s, y, _values)),) = of_role(session, "signal", only).items()
    session.call("history.undo", {})
    platform(session, only, s - 40.0, s + 30.0, -1, 6.0)
    run = place(session, "cz_signals_main", [(only, 60.0, 640.0)], -1)
    ((after, across, _values),) = of_role(session, "signal", only).values()
    assert 30.5 < after - s < 32.0
    assert across == pytest.approx(y, abs=1e-3)
    assert reports(run) == {slot: "rule.platform_end"}
    ((report),) = run["moved"]
    assert report["args"]["station"] == pytest.approx(after)
    assert on_a_platform(session, only) == []


@pytest.mark.parametrize("width", [3.0, 7.5])
def test_no_board_of_a_line_stands_on_a_platform(session, width):
    only = track(session, "Track", HEAVY, 0.0, 500.0, 100.0)
    for side in (1, -1):
        platform(session, only, 780.0, 860.0, side, width)
    place(session, "cz_line_signs", [(only, 0.0, 1200.0)], 1, station_name="Sample")
    boards = [
        record.placement
        for _row, record in objects_of(session.project)
        if (record.slot or "").split("@")[0] in ("speed", "gradient")
    ]
    assert len(boards) >= 3
    assert on_a_platform(session, only) == []
    # two boards that both went to one end do not stand in each other
    places = sorted((anchor.s, anchor.y) for anchor in boards)
    for (s0, y0), (s1, y1) in zip(places[:-1], places[1:], strict=True):
        assert s1 - s0 > 0.4 or abs(y1 - y0) > 0.4


def test_an_island_platform_of_the_next_track_is_kept_free_too(session):
    """The platform of track 2 between the tracks: its rear edge faces track 1, so a signal of track 1 on that
    side goes to the platform's end."""
    left, right = two_tracks(session, HEAVY, 5.0, 500.0, 100.0)
    turnout(session, left, 450.0)
    place(session, "cz_signals_main", [(left, 60.0, 640.0)], -1)
    ((_slot, (s, _y, _values)),) = of_role(session, "signal", left).items()
    session.call("history.undo", {})
    platform(session, right, s - 40.0, s + 30.0, 1, 6.5)
    run = place(session, "cz_signals_main", [(left, 60.0, 640.0)], -1)
    ((after, _across, _values),) = of_role(session, "signal", left).values()
    assert list(reports(run).values()) == ["rule.platform_end"]
    assert 30.5 < after - s < 32.0


def test_a_platform_made_after_the_boards_moves_them(session):
    only = track(session, "Track", HEAVY, 0.0, 500.0, 100.0)
    place(session, "cz_line_signs", [(only, 0.0, 1200.0)], 1, station_name="Sample")
    place(session, "cz_platform", [(only, 780.0, 860.0)], 1)
    assert on_a_platform(session, only) == []


def _portal_inputs(second: float):
    alignments = {"a": _straight("a"), "b": _straight("b", second)}
    spec = RuleSpec("r", (TrackRange("a", 0.0, 600.0), TrackRange("b", 0.0, 600.0)))
    return _inputs(spec, alignments, roles=PORTAL_ROLES)


def _portals(run) -> list[tuple[float, dict]]:
    return sorted(
        (item.placement.s, dict(item.parameters))
        for key, item in run.slots.items()
        if key.startswith("portal@")
    )


@pytest.mark.parametrize("second", [SPACING, -SPACING])
def test_a_portals_masts_clear_the_outermost_track_of_their_side(second):
    """F482: a platform on the outer side of the second track, and the free space of both tracks: each mast is
    measured from the outermost track of its side, as a mast of its own is."""
    plain = dict(_portals(_portal_run(second)))
    out = 1.0 if second > 0.0 else -1.0
    inputs = _portal_inputs(second)
    along = PlatformSpan("b", 100.0, 300.0, out * 1.7, out * 4.7, 0.55)
    mast = RoleShape("track", -0.2, 0.2, -0.2, 0.2, (-0.2, 0.2, -0.2, 0.2), (-0.2, 0.2, -0.2, 0.2, 0.0, 6.0))
    beside = Beside(half_width=3.5, height=6.0, platforms=(along,), tracks=inputs.alignments)
    run = run_rule(_layout("pack_portal_rule"), replace(inputs, beside=beside, shapes={"mast": mast}))
    outer, inner = ("left_y", "right_y") if out > 0.0 else ("right_y", "left_y")
    portals = _portals(run)
    assert [s for s, _values in portals] == list(plain)
    on = [abs(values[outer] - second) for s, values in portals if 100.0 < s < 300.0]
    off = [abs(values[outer] - second) for s, values in portals if not 99.0 < s < 301.0]
    assert on and on == pytest.approx([4.9] * len(on))  # behind the platform, half the mast further
    assert off and off == pytest.approx([3.7] * len(off), abs=1e-3)  # the free space and half the mast
    assert [abs(v[inner]) for _s, v in portals] == pytest.approx([3.7] * len(portals), abs=1e-3)
    assert max(abs(values[outer] - second) for values in plain.values()) < 3.7
    # a distance the user gave stays as given
    ranged = replace(inputs.spec, offsets=(OffsetRange("a", 0.0, 600.0, 3.0),))
    given = run_rule(
        _layout("pack_portal_rule"), replace(inputs, spec=ranged, beside=beside, shapes={"mast": mast})
    )
    assert {round(abs(v[inner]), 9) for _s, v in _portals(given)} == {3.0}
