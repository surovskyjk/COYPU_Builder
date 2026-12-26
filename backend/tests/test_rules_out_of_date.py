"""A rule whose surroundings changed since it ran says so with the reason, and one command runs every such
rule again in one undo step (T-317, F482)."""

from __future__ import annotations

import pytest

from coypu_document import placement_rows
from coypu_protocol.messages import ErrorCode
from coypu_server import rule_generators
from coypu_server.inproc import InProcessSession
from coypu_server.placement_scene import objects_of
from station_of_rules import new_session, place, track
from test_rules_pass_their_checks import HEAVY, of_role, turnout


@pytest.fixture
def session():
    found = new_session("cz_rail")
    yield found
    found.close()


def outdated(session: InProcessSession) -> dict[str, tuple[str, ...]]:
    """The reasons of each rule that is out of date, by the rule's name."""
    listed = session.call("object.list", {})["generators"]
    return {item["name"]: tuple(item["outdated"]) for item in listed if item["outdated"]}


def signal(session: InProcessSession, design: str) -> tuple[float, float]:
    ((s, y, _values),) = of_role(session, "signal", design).values()
    return s, y


def a_line_with_signals(session: InProcessSession, side: int = -1) -> str:
    only = track(session, "Track", HEAVY, 0.0, 500.0, 100.0)
    turnout(session, only, 450.0)
    place(session, "cz_signals_main", [(only, 60.0, 640.0)], side)
    assert outdated(session) == {}
    return only


def test_a_track_added_beside_a_signal_marks_its_rule_and_the_rerun_moves_it(session):
    only = a_line_with_signals(session)
    s, y = signal(session, only)
    track(session, "New track", HEAVY, -4.5, 500.0, 100.0)  # the signal at 2.9 m stands in its free space
    assert outdated(session) == {"cz_signals_main": ("track",)}
    assert signal(session, only) == (s, y)  # nothing moves by itself
    before = len(session.call("history.list", {})["entries"])
    ((ran),) = session.call("generator.rerun_outdated", {})["ran"]
    assert (ran["name"], ran["reasons"], ran["updated"], ran["refused"]) == (
        "cz_signals_main",
        ["track"],
        1,
        "",
    )
    assert signal(session, only)[1] == pytest.approx(-y, abs=1e-2)  # to the free side of its own track
    assert outdated(session) == {}
    assert len(session.call("history.list", {})["entries"]) == before + 1
    session.call("history.undo", {})
    assert signal(session, only) == (s, y)
    assert outdated(session) == {"cz_signals_main": ("track",)}


def test_a_track_far_away_or_of_another_mode_marks_nothing(session):
    a_line_with_signals(session)
    track(session, "Far", HEAVY, 60.0, 500.0, 100.0)
    track(session, "Tram", "light_rail_tram", -4.5, 500.0, 50.0)
    assert outdated(session) == {}


def test_a_platform_made_after_the_signals_marks_their_rule(session):
    only = a_line_with_signals(session)
    s, _y = signal(session, only)
    place(session, "cz_platform", [(only, s - 40.0, s + 30.0)], -1)
    assert outdated(session) == {"cz_signals_main": ("platform",)}
    session.call("generator.rerun_outdated", {})
    assert signal(session, only)[1] == pytest.approx(-(1.69 + 3.0 + 0.3), abs=2e-3)
    assert outdated(session) == {}


def test_one_command_runs_every_outdated_rule_in_one_undo_step(session):
    """Signals and masts that avoid objects; a bridge and a track added afterwards."""
    only = a_line_with_signals(session)
    place(session, "cz_catenary", [(only, 60.0, 640.0)], 1, avoid=True)
    place(session, "cz_catenary", [(only, 660.0, 840.0)], 1)  # avoids nothing, so a bridge is nothing to it
    s = sorted(at for at, _y, _values in of_role(session, "mast", only).values())[3]
    params = {"alignment_id": only, "s_from": s - 12.0, "s_to": s + 12.0, "family": "bridge_beam_spans_max30"}
    session.call("structure.place", params)
    track(session, "New track", HEAVY, -4.5, 500.0, 100.0)
    listed = session.call("object.list", {})["generators"]
    assert sorted(tuple(item["outdated"]) for item in listed) == [(), ("structure",), ("track",)]
    kept = {row.id: record.placement for row, record in objects_of(session.project)}
    ran = session.call("generator.rerun_outdated", {})["ran"]
    assert sorted(item["reasons"][0] for item in ran) == ["structure", "track"]
    assert outdated(session) == {}
    masts = [at for at, _y, _values in of_role(session, "mast", only).values()]
    assert not any(s - 12.9 < at < s + 12.9 for at in masts)
    session.call("history.undo", {})
    assert {row.id: record.placement for row, record in objects_of(session.project)} == kept
    assert len(outdated(session)) == 2


def test_with_nothing_out_of_date_the_command_writes_nothing(session):
    a_line_with_signals(session)
    before = session.call("history.list", {})["entries"]
    assert session.call("generator.rerun_outdated", {})["ran"] == []
    assert session.call("history.list", {})["entries"] == before


def test_a_rule_that_refuses_its_rerun_says_so_and_stays_out_of_date(session, monkeypatch):
    only = a_line_with_signals(session)
    track(session, "New track", HEAVY, -4.5, 500.0, 100.0)

    def refuse(*_args, **_named):
        raise rule_generators.refused(ErrorCode.BAD_PARAMS, "rule.inputs", "the inputs are incomplete")

    monkeypatch.setattr(rule_generators, "run_of", refuse)
    ((ran),) = session.call("generator.rerun_outdated", {})["ran"]
    assert ran["refused"] == "rule.inputs" and ran["updated"] == 0
    assert signal(session, only)[1] < 0.0
    assert outdated(session) == {"cz_signals_main": ("track",)}


def test_a_copied_variant_and_a_reopened_project_are_as_up_to_date_as_before(session, tmp_path):
    only = a_line_with_signals(session)
    place(session, "cz_platform", [(only, 200.0, 260.0)], 1)
    session.call("generator.rerun_outdated", {})
    session.call("variant.create", {"name": "Copy"})
    assert outdated(session) == {}
    session.save_as(str(tmp_path / "p.coypub"))
    session.open_project(str(tmp_path / "p.coypub"))
    assert outdated(session) == {}


def test_a_row_written_before_holds_no_digest_and_is_never_out_of_date(session):
    a_line_with_signals(session)
    (row,) = [item for item in session.project.design.values() if item.kind == placement_rows.GENERATOR_KIND]
    record = placement_rows.generator_of(row.data)
    assert dict(record.around).keys() == {"platform", "track"}
    old = placement_rows.generator_of(row.data.replace('"around"', '"unknown"'))
    assert old.around == () and "around" not in placement_rows.generator_text(old)
