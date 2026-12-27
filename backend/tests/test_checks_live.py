"""T-189: the checks in the server. Live span-local checks in every design command's reply, the full run as a
job with its cache and staleness, notes that survive a re-run, the rule-pack commands and their undo, and the
budgets of contract item 6.

The in-process tests drive the dispatcher (`test_document_edits.Wire`); the job tests use a real server, so
`job.progress` and `job.cancel` travel as a client sees them.
"""

from __future__ import annotations

import asyncio
import statistics
import time
from importlib import resources
from typing import Any

import pytest
from websockets.asyncio.client import connect

from coypu_design.checks import restrict
from coypu_design.checks import run as run_checks
from coypu_design.rules import pack_hash
from coypu_document import coypub
from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import decode_frame, encode_frame
from coypu_protocol.messages import Envelope, ErrorCode
from coypu_server import check_view, handlers, rule_checks
from coypu_server.app import serve
from coypu_server.commands import SpanChange
from fixtures.synthetic.project_wire import KRALUPY_COYPU
from test_document_edits import Wire
from timing_budget import assert_within_budget, measuring

HELLO = {"client": "pytest", "client_version": "0"}
EXAMPLE = "example_heavy_rail.yaml"
CANCEL_WITHIN_MS = 500.0
LIVE_BUDGET_MS = 30.0
FULL_BUDGET_MS = 2000.0
SAMPLES = 10
SPAN_M = 2000.0
SHARP_RADIUS_M = 200.0
SHARP_PI = 4  # Kralupy's PI 4: R 363.5 m, an arc from about 3530 m to 3740 m


def _example_text() -> str:
    return (resources.files("coypu_design.rules") / "catalogue" / EXAMPLE).read_bytes().decode("utf-8")


def _spacing_pack(minimum: str = "4.2 m") -> str:
    """The example pack under another name, with `track_spacing.min` raised: a 4 m derived track breaks it."""
    text = _example_text().replace("name: example heavy rail", "name: spacing test")
    changed = text.replace("track_spacing.min: 4 m", f"track_spacing.min: {minimum}")
    assert changed != text
    return changed


async def _kralupy(wire: Wire) -> str:
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    await wire.ok("import.coypu", {"path": str(KRALUPY_COYPU)})
    alignment_id = (await wire.ok("project.get"))["alignments"][0]["alignment_id"]
    derived = await wire.ok("design.derive", {"alignment_id": alignment_id})
    assert derived["stored"] is True
    return derived["design_id"]


async def _activate(wire: Wire, text: str) -> str:
    imported = await wire.ok("rules.import", {"text": text})
    await wire.ok("rules.set_active", {"mode": "heavy_rail", "hash": imported["hash"]})
    return imported["hash"]


@pytest.fixture
async def kralupy_wire():
    wire = Wire()
    design_id = await _kralupy(wire)
    await _activate(wire, _example_text())
    return wire, design_id


def _set_radius(design_id: str, index: int, radius: float | None) -> dict[str, Any]:
    return {"design_id": design_id, "edit": {"kind": "set_radius", "index": index, "radius": radius}}


def _of(reply: dict[str, Any], check: str) -> list[dict[str, Any]]:
    return [issue for issue in reply["checks"]["issues_in_span"] if issue["check"] == check]


# --- criterion 5: live checks -----------------------------------------------------------------------------


async def test_a_radius_edit_returns_its_issue_live_and_undo_removes_it(kralupy_wire):
    wire, design_id = kralupy_wire
    before = await wire.ok("checks.run")
    assert before["revision"] == wire.project.revision
    edited = await wire.ok("design.edit", _set_radius(design_id, SHARP_PI, SHARP_RADIUS_M))
    (issue,) = [item for item in _of(edited, "radius.min") if item["args"]["pi"] == SHARP_PI]
    # the speed that picks the band: sqrt(R·(D + I)/C) with I = the 80 km/h band's 130 mm, C = 11.8
    speed = (SHARP_RADIUS_M * 130.0 / 11.8) ** 0.5
    assert speed <= 80.0
    assert (issue["value"], issue["limit"], issue["unit"]) == (SHARP_RADIUS_M, 250.0, "m")
    assert issue["args"]["speed_kmh"] == pytest.approx(speed, rel=1e-12)
    assert issue["s_from"] < issue["s_to"]
    assert issue["message"].startswith(f"the radius at PI {SHARP_PI} is 200.0 m")
    full = await wire.ok("checks.issues", {"family": "alignment"})
    assert full["stale"] is True
    await wire.ok("checks.run")
    found = await wire.ok("checks.issues", {"object": design_id})
    assert issue["id"] in {item["id"] for item in found["issues"]}
    await wire.ok("history.undo")
    await wire.ok("checks.run")
    after = await wire.ok("checks.issues")
    assert after["stale"] is False
    assert issue["id"] not in {item["id"] for item in after["issues"]}
    assert not [item for item in after["issues"] if item["check"] == "radius.min"]


async def test_a_pi_drag_returns_the_issues_of_its_span(kralupy_wire):
    """A move_pi keeps the radius, so the drag is read as one that shortens an arc: PI 5's short arc."""
    wire, design_id = kralupy_wire
    design = await wire.ok("design.get", {"design_id": design_id})
    pi = design["pis"][5]
    edited = await wire.ok(
        "design.edit",
        {"design_id": design_id, "edit": {"kind": "move_pi", "index": 5, "e": pi["e"] + 0.5, "n": pi["n"]}},
    )
    assert [item["args"]["pi"] for item in _of(edited, "element_length.min_curve")] == [5]
    span = edited["span"]
    for issue in edited["checks"]["issues_in_span"]:
        assert issue["s_from"] <= span["after_end"] + 1e-6 and issue["s_to"] >= span["after_start"] - 1e-6


async def test_the_live_checks_stay_on_the_span(kralupy_wire):
    """Mutant: live checks run on the whole document. Kralupy's profile breaks the example limits near its end
    (16.4 km onwards); an edit at its start does not report them."""
    wire, design_id = kralupy_wire
    await wire.ok("checks.run")
    whole = await wire.ok("checks.issues")
    far = [issue for issue in whole["issues"] if issue["s_from"] > 16000.0]
    assert far, "the fixture must have issues far from the edit"
    edited = await wire.ok("design.edit", _set_radius(design_id, SHARP_PI, SHARP_RADIUS_M))
    live = edited["checks"]["issues_in_span"]
    assert "radius.min" in {issue["check"] for issue in live}
    assert all(issue["s_to"] < 8000.0 for issue in live)


async def test_the_span_local_result_equals_the_full_run_restricted_to_the_span():
    """Over a reference with a derived track and a spacing limit it breaks everywhere, so the spacing issue
    runs past every span: the live run on each edit's span gives exactly the full run's issues on that
    span."""
    wire = Wire()
    design_id = await _kralupy(wire)
    await _activate(wire, _spacing_pack())
    parallel = await wire.ok(
        "design.add_parallel", {"reference_id": design_id, "side": 1, "rule": {"d": 4.0}}
    )
    edits = [
        _set_radius(design_id, SHARP_PI, SHARP_RADIUS_M),
        _set_radius(design_id, 2, 450.0),
        {"design_id": design_id, "edit": {"kind": "set_cant", "pi_index": 6, "cant_mm": 160.0}},
    ]
    seen_spacing = False
    for edit in edits:
        reply = await wire.ok("design.edit", edit)
        project = wire.project
        spans = tuple(
            SpanChange(
                span["alignment_id"],
                (span["before_start"], span["before_end"]),
                (span["after_start"], span["after_end"]),
                span["delta"],
            )
            for span in reply["spans"]
        )
        view = check_view.session_view(project)
        packs = check_view.active_packs(project)
        full = run_checks(view, packs)
        ranges = check_view.live_span(project, spans, ())
        expected = restrict(full, view, ranges)
        assert [issue["id"] for issue in reply["checks"]["issues_in_span"]] == [
            issue.id for issue in expected
        ]
        # T-196: the live run reuses the samples an edit did not move, measured on the geometry before it, so
        # a value agrees with the full run's to rounding
        assert [issue["value"] for issue in reply["checks"]["issues_in_span"]] == pytest.approx(
            [issue.value for issue in expected], abs=1e-9
        )
        seen_spacing |= any(issue.check == "track_spacing.min" for issue in expected)
        assert {item["alignment_id"] for item in reply["spans"]} == {design_id, parallel["design_id"]}
    assert seen_spacing


async def test_every_design_command_reply_carries_its_checks(kralupy_wire):
    wire, design_id = kralupy_wire
    parallel = await wire.ok(
        "design.add_parallel", {"reference_id": design_id, "side": 1, "rule": {"d": 4.0}}
    )
    assert set(parallel["checks"]) == {"issues_in_span", "not_checked", "ranges"}  # the span (T-203)
    assert {item["design_id"] for item in parallel["checks"]["ranges"]} == {parallel["design_id"]}
    spacing = await wire.ok(
        "design.set_spacing_rule", {"design_id": parallel["design_id"], "rule": {"d": 4.5}}
    )
    assert spacing["checks"] is not None
    detached = await wire.ok("design.detach", {"design_id": parallel["design_id"]})
    assert detached["checks"] is not None
    deleted = await wire.ok("design.delete", {"design_id": parallel["design_id"]})
    assert deleted["checks"] == {"issues_in_span": [], "not_checked": [], "ranges": []}


async def test_without_an_active_pack_every_check_is_not_checked_never_passed():
    wire = Wire()
    design_id = await _kralupy(wire)
    edited = await wire.ok("design.edit", _set_radius(design_id, SHARP_PI, SHARP_RADIUS_M))
    assert edited["checks"]["issues_in_span"] == []
    names = {(item["check"], item["limit"]) for item in edited["checks"]["not_checked"]}
    assert ("radius.min", "radius.min") in names
    assert ("track_spacing.min", "track_spacing.min") in names


# --- the rule-pack commands ---------------------------------------------------------------------------------


async def test_rules_import_and_set_active_are_undoable_commands_and_list_the_packs():
    wire = Wire()
    await _kralupy(wire)
    listed = await wire.ok("rules.list")
    builtin = {pack["name"]: pack for pack in listed["packs"] if pack["source"] == "builtin"}
    assert set(builtin) == {
        "example heavy rail",
        "example tram",
        "example trolleybus",
        "example service road",
    }
    assert builtin["example heavy rail"]["hash"] == pack_hash(_example_text())
    assert listed["active"] == []
    revision = wire.project.revision
    imported = await wire.ok("rules.import", {"text": _spacing_pack()})
    assert imported["added"] is True and imported["revision"] == revision + 1
    again = await wire.ok("rules.import", {"text": _spacing_pack()})
    assert again["added"] is False and wire.project.revision == revision + 1
    await wire.ok("rules.set_active", {"mode": "heavy_rail", "hash": builtin["example heavy rail"]["hash"]})
    listed = await wire.ok("rules.list")
    assert listed["active"] == [
        {"mode": "heavy_rail", "hash": builtin["example heavy rail"]["hash"], "name": "example heavy rail"}
    ]
    project_packs = [pack for pack in listed["packs"] if pack["source"] == "project"]
    assert [pack["name"] for pack in project_packs] == ["spacing test"]
    assert wire.project.rules.packs == (imported["hash"], builtin["example heavy rail"]["hash"])
    await wire.ok("history.undo")
    assert wire.project.rules.active == () and wire.project.rules.packs == (imported["hash"],)
    await wire.ok("history.undo")
    assert wire.project.rules.packs == ()
    await wire.ok("history.redo")
    await wire.ok("history.redo")
    assert dict(wire.project.rules.active) == {"heavy_rail": builtin["example heavy rail"]["hash"]}


async def test_a_refused_pack_carries_its_key_line_and_column():
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    text = _example_text().replace("  radius.min: 250 m", "  radius.min: 250 km/h")
    reply, _blobs, _events = await wire.call("rules.import", {"text": text})
    assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
    assert reply.error.key == rule_checks.REFUSED_KEY
    line = text.splitlines().index("      radius.min: 250 km/h") + 1
    assert reply.error.args["line"] == line
    assert "radius.min must be a length" in reply.error.message
    assert wire.project.rules.packs == ()


async def test_set_active_refuses_a_pack_for_another_mode_and_an_unknown_hash(kralupy_wire):
    wire, _design_id = kralupy_wire
    listed = await wire.ok("rules.list")
    tram = next(pack for pack in listed["packs"] if pack["name"] == "example tram")
    message = await wire.refused("rules.set_active", {"mode": "heavy_rail", "hash": tram["hash"]})
    assert "not 'heavy_rail'" in message
    await wire.refused("rules.set_active", {"mode": "heavy_rail", "hash": "0" * 64}, "E_NOT_FOUND")
    await wire.refused("rules.set_active", {"mode": "monorail", "hash": None})


# --- criterion 4: notes survive a re-run; criterion 6: staleness --------------------------------------------


async def test_a_note_on_an_issue_survives_a_rerun_and_is_undoable(kralupy_wire):
    wire, design_id = kralupy_wire
    await wire.ok("checks.run")
    issue = (await wire.ok("checks.issues", {"family": "alignment"}))["issues"][-1]
    assert issue["s_from"] > 16000.0
    revision = wire.project.revision
    noted = await wire.ok(
        "checks.note", {"issue_id": issue["id"], "text": "accepted by review", "accepted": True}
    )
    assert noted["revision"] == revision + 1
    # a cant edit near the start: no length changes, so the far issue keeps its stations and its id
    cant = {"kind": "set_cant", "pi_index": 2, "cant_mm": 60.0}
    far_edit = await wire.ok("design.edit", {"design_id": design_id, "edit": cant})
    assert far_edit["revision"] == revision + 2
    stale = await wire.ok("checks.issues")
    assert stale["stale"] is True and stale["revision"] == revision
    await wire.ok("checks.run")
    again = {item["id"]: item for item in (await wire.ok("checks.issues"))["issues"]}
    assert (again[issue["id"]]["note"], again[issue["id"]]["accepted"]) == ("accepted by review", True)
    await wire.ok("history.undo")
    await wire.ok("history.undo")
    assert wire.project.issue_notes == {}
    await wire.refused("checks.note", {"issue_id": "not-hex", "text": "x"})


async def test_a_failed_method_that_changed_an_issue_note_counts_as_a_change():
    """T-200 item 2: an issue note is document content that `checks.note` changes in place, so the content
    snapshot holds a copy of the notes, and a mutating method that is not a command and fails after changing
    one is recorded as an untracked change. The same failure with nothing changed records nothing."""
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    unchanged = handlers.content_snapshot(wire.session)
    assert not await handlers.mark_dirty_after_failure(wire.session, "plugin.edit", unchanged, False)
    assert wire.project.history_cursor == 0
    before = handlers.content_snapshot(wire.session)
    issue_id = "0123456789abcdef"
    wire.project.issue_notes[coypub.issue_note_row_id(issue_id)] = coypub.IssueNote(issue_id, "noted", True)
    assert await handlers.mark_dirty_after_failure(wire.session, "plugin.edit", before, False)
    assert wire.project.history_cursor == 1 and wire.project.dirty


async def test_notes_and_the_rule_setting_survive_save_and_open(kralupy_wire, tmp_path):
    wire, _design_id = kralupy_wire
    await wire.ok("checks.note", {"issue_id": "0123456789abcdef", "text": "noted", "accepted": False})
    path = tmp_path / "checks.coypub"
    await wire.ok("project.save", {"path": str(path)})
    rules, notes = wire.project.rules, dict(wire.project.issue_notes)
    reopened = Wire()
    await reopened.ok("project.open", {"path": str(path)})
    assert reopened.project.rules == rules
    assert reopened.project.issue_notes == notes
    assert check_view.active_packs(reopened.project)["heavy_rail"].name == "example heavy rail"


async def test_a_full_run_is_cached_by_revision_and_announced(kralupy_wire):
    wire, _design_id = kralupy_wire
    reply, _blobs, events = await wire.call("checks.run")
    assert reply.result["cached"] is False
    (event,) = [item for item in events if item.method == "checks.updated"]
    assert event.result == {
        "revision": wire.project.revision,
        "counts_by_severity": reply.result["counts_by_severity"],
    }
    assert reply.result["started_revision"] == wire.project.revision
    cached, _blobs, events = await wire.call("checks.run")
    assert cached.result["cached"] is True
    assert not [item for item in events if item.method == "checks.updated"]


# --- criterion 6: the job, its progress and its cancel ------------------------------------------------------


async def _send(ws, request_id: str, method: str, params: dict[str, Any] | None = None) -> None:
    await ws.send(
        encode_frame(Envelope(v=PROTOCOL_VERSION, id=request_id, type="req", method=method, params=params))
    )


async def _frame(ws, timeout: float = 60.0) -> Envelope:
    """The next frame, events included: the suite's `recv` skips them (`skip_project_state_events`)."""
    async with asyncio.timeout(timeout):
        envelope, _tail = decode_frame(await ws.recv_unfiltered())
    return envelope


async def _ok(ws, request_id: str, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    await _send(ws, request_id, method, params)
    while True:
        envelope = await _frame(ws)
        if envelope.id == request_id:
            assert envelope.type == "res", envelope.error
            return envelope.result


@pytest.fixture
async def server_url():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


async def _kralupy_with_parallel(ws) -> None:
    await _ok(ws, "hello", "session.hello", HELLO)
    await _ok(ws, "new", "project.new", {"crs": "EPSG:5514"})
    await _ok(ws, "import", "import.coypu", {"path": str(KRALUPY_COYPU)})
    alignment_id = (await _ok(ws, "get", "project.get"))["alignments"][0]["alignment_id"]
    design_id = (await _ok(ws, "derive", "design.derive", {"alignment_id": alignment_id}))["design_id"]
    await _ok(
        ws, "parallel", "design.add_parallel", {"reference_id": design_id, "side": 1, "rule": {"d": 4.0}}
    )
    imported = await _ok(ws, "pack", "rules.import", {"text": _spacing_pack()})
    await _ok(ws, "active", "rules.set_active", {"mode": "heavy_rail", "hash": imported["hash"]})


async def test_the_full_run_is_a_job_with_progress_and_finishes_within_its_budget(server_url):
    """Ten runs, each in a new project: a second run in one project finds the designs already evaluated."""
    times_ms: list[float] = []
    async with connect(server_url) as ws:
        for number in range(SAMPLES):
            await _kralupy_with_parallel(ws)
            assert (await _ok(ws, f"stale-{number}", "checks.issues"))["stale"] is True
            job = f"full-{number}"
            progress: list[dict[str, Any]] = []
            updated: list[dict[str, Any]] = []
            with measuring():
                start = time.perf_counter()
                await _send(ws, job, "checks.run", {"job_id": job})
                while True:
                    envelope = await _frame(ws)
                    if envelope.method == "job.progress":
                        progress.append(envelope.result)
                    elif envelope.method == "checks.updated":
                        updated.append(envelope.result)
                    elif envelope.id == job:
                        break
                times_ms.append((time.perf_counter() - start) * 1000.0)
            assert envelope.type == "res", envelope.error
            result = envelope.result
            assert result["cached"] is False
            issues = await _ok(ws, f"issues-{number}", "checks.issues", {"family": "clearance"})
            assert progress and progress[0] == {"job_id": job, "phase": "designs", "done": 0, "total": 2}
            assert issues["stale"] is False and issues["revision"] == result["revision"]
            (spacing,) = issues["issues"]
            assert spacing["check"] == "track_spacing.min" and spacing["limit"] == 4.2
            if updated:  # the event follows the reply
                assert updated[0]["revision"] == result["revision"]
    assert_within_budget(times_ms, FULL_BUDGET_MS, "a full check run over the wire")


async def test_a_cancelled_run_ends_within_half_a_second_and_records_nothing(server_url):
    waits_ms: list[float] = []
    async with connect(server_url) as ws:
        await _kralupy_with_parallel(ws)
        before = await _ok(ws, "get", "project.get")
        for number in range(SAMPLES):
            job, cancel = f"full-{number}", f"cancel-{number}"
            await _send(ws, job, "checks.run", {"job_id": job})
            while True:
                envelope = await _frame(ws)
                if envelope.method == "job.progress" and envelope.result["job_id"] == job:
                    break
            await asyncio.sleep(0.05)
            start = time.perf_counter()
            await _send(ws, cancel, "job.cancel", {"job_id": job})
            replies: dict[str, Envelope] = {}
            while len(replies) < 2:
                envelope = await _frame(ws)
                if envelope.id in (cancel, job):
                    replies[envelope.id] = envelope
            waits_ms.append((time.perf_counter() - start) * 1000.0)
            assert replies[cancel].result == {"cancelled": True}
            assert (replies[job].type, replies[job].error.code) == ("err", ErrorCode.CANCELLED)
        after = await _ok(ws, "get2", "project.get")
        issues = await _ok(ws, "issues", "checks.issues")
    assert_within_budget(waits_ms, CANCEL_WITHIN_MS, "a cancelled check run's reply")
    assert after["revision"] == before["revision"]
    assert issues["stale"] is True and issues["revision"] is None and issues["issues"] == []


# --- criterion 7: the live budget ---------------------------------------------------------------------------


def _live_ms(project, design_id: str, start: float, repeats: int = 25) -> list[float]:
    span = SpanChange(design_id, (start, start + SPAN_M), (start, start + SPAN_M), 0.0)
    check_view.live(project, (span,), ())  # the evaluations and the pack are cached after a commit too
    times = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        check_view.live(project, (span,), ())
        times.append((time.perf_counter() - t0) * 1000.0)
    return times


async def test_the_live_checks_on_a_2_km_span_of_kralupy_add_at_most_30_ms(kralupy_wire):
    wire, design_id = kralupy_wire
    for start in (0.0, 3000.0, 15000.0):
        with measuring():
            times_ms = _live_ms(wire.project, design_id, start)
        assert_within_budget(times_ms, LIVE_BUDGET_MS, f"live checks from {start:.0f} m", inclusive=True)


async def test_the_live_spacing_check_beside_a_derived_track_is_measured(kralupy_wire):
    """Not a budget of the contract (it names Kralupy alone): the cost of the spacing check on a 2 km span
    beside a 4 m derived track, reported, with a limit the track meets and one it breaks everywhere."""
    wire, design_id = kralupy_wire
    await wire.ok("design.add_parallel", {"reference_id": design_id, "side": 1, "rule": {"d": 4.0}})
    met = statistics.median(_live_ms(wire.project, design_id, 3000.0, repeats=5))
    await _activate(wire, _spacing_pack())
    broken = statistics.median(_live_ms(wire.project, design_id, 3000.0, repeats=3))
    print(f"\nlive checks beside a derived track: {met:.1f} ms (met), {broken:.1f} ms (whole-track run)")
    assert met < broken


async def test_live_checks_of_a_command_that_names_no_design_are_empty():
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    assert check_view.live(wire.project, (), ()) == {"issues_in_span": (), "not_checked": (), "ranges": ()}
