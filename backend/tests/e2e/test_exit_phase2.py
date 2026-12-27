"""T-204, the Phase 2 exit rehearsal: the design core, end to end, over the wire (P2-1 to P2-7).

The steps share one Kralupy project per module, driven through `steps.py`. A step that saves and reopens runs
its assertions in a new backend process. Default selection: P2-1, P2-2, P2-4. The rest is `slow`.
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import pytest_asyncio

from coypu_design.alignment.alignment_design import AlignmentDesign, evaluate
from coypu_document.design_codec import design_from_builtin
from coypu_io_coypu.engine_inputs import ENGINE_INPUT_KEYS
from coypu_io_coypu.engine_inputs import parse as engine_parse
from coypu_io_landxml.reader import read_landxml, to_alignment
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_mcp.link import BackendError
from e2e import steps
from e2e.steps import (
    Backend,
    Wire,
    add_parallel,
    alignment_hashes,
    alignment_span,
    assign_double_then_single,
    build_corridor,
    commit_edit,
    derive_design,
    design_snapshot,
    dump_tables,
    get_design,
    history_cursor,
    import_synthetic_ground,
    move_pi_edit,
    move_vpi_edit,
    preview_edit,
    project_state,
    redo,
    reopen,
    save_to,
    section_ref,
    start_backend,
    start_blank,
    start_from_coypu,
    start_from_landxml,
    start_template,
    undo,
    write_synthetic_ground,
)

pytestmark = pytest.mark.asyncio(loop_scope="module")

STARTS = ("blank", "heavy_rail_double", "heavy_rail_single", "tram", "trolleybus", "coypu", "landxml")
CORRIDOR_SPACING_M = (
    100.0  # the section spacing of the restore checks: a coarser build, the same at every step
)
CORRIDOR_LABELS = ("import ground", "set cant", "assign sections")  # the checkpoints a corridor is checked at
CANT_MM = 90.0  # the cant on the curve PI_INDEX, shown in the section at the arc (P2-3)
PI_INDEX = 4  # a curve with straights on both sides, 3.6 km along the Kralupy alignment
VPI_INDEX = 1


def _cant_edit(pi_index: int, cant_mm: float) -> dict[str, Any]:
    return {"kind": "set_cant", "pi_index": pi_index, "cant_mm": cant_mm}


@dataclass
class Checkpoint:
    """The state after one history entry: its cursor, and what an undo to it must restore."""

    label: str
    cursor: int
    snapshot: dict[str, Any]


@dataclass
class Phase2:
    workdir: Path
    backend: Backend | None = None
    wire: Wire | None = None
    alignment_id: str = ""
    design_id: str = ""
    parallel_id: str = ""
    change_m: float = 0.0
    sections_done: bool = False
    checkpoints: list[Checkpoint] = field(default_factory=list)


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def phase2(tmp_path_factory) -> AsyncIterator[Phase2]:
    state = Phase2(workdir=tmp_path_factory.mktemp("phase2"))
    yield state
    if state.wire is not None:
        await state.wire.close()
    if state.backend is not None:
        await state.backend.stop()


async def _checkpoint(state: Phase2, label: str) -> None:
    """Record the state after a command: the history cursor and the design snapshot (P2-4 undoes to these)."""
    assert state.wire is not None
    snapshot: dict[str, Any] = {"alignments": await _alignment_spans(state.wire)}
    for design_id in (state.design_id, state.parallel_id):
        if design_id:
            snapshot[design_id] = await design_snapshot(state.wire, design_id)
    state.checkpoints.append(Checkpoint(label, await history_cursor(state.wire), snapshot))


async def _alignment_spans(wire: Wire) -> list[tuple[str, float, float]]:
    project = await wire.ok("project.get")
    return sorted((a["alignment_id"], a["station_start"], a["station_end"]) for a in project["alignments"])


async def _kralupy(state: Phase2) -> None:
    """The Kralupy project from its `.coypu` file, once per module."""
    if state.wire is not None:
        return
    state.backend = await start_backend("P2-2 start")
    state.wire = await state.backend.connect()
    imported = await start_from_coypu(state.wire)
    state.alignment_id = imported["alignments"][0]["alignment_id"]
    await _checkpoint(state, "import")


async def _double_track(state: Phase2) -> None:
    """P2-2: derive, preview, commit a PI and a VPI, add the derived track, move the PI again."""
    if state.parallel_id:
        return
    await _kralupy(state)
    wire = state.wire
    assert wire is not None
    state.design_id = await derive_design(wire, state.alignment_id)
    await _checkpoint(state, "derive")
    design = await get_design(wire, state.design_id)
    assert len(design["pis"]) >= 2 and len(design["vpis"]) >= 2, "the Kralupy design needs a PI and a VPI"

    for seq in (1, 2, 3):
        reply = await preview_edit(
            wire, "P2-2 preview", state.design_id, move_pi_edit(design, PI_INDEX, east_m=0.5 * seq), seq
        )
        assert reply.result["seq"] == seq and reply.result["superseded"] is False
        assert reply.result["feasible"] is True, reply.result["issues"]
        assert len(reply.blob("station")) > 0 and len(reply.blob("position")) > 0

    before = design["revision"]
    edit = await commit_edit(
        wire, "P2-2 commit PI", state.design_id, move_pi_edit(design, PI_INDEX, east_m=5.0)
    )
    assert edit["revision"] == before + 1
    assert edit["spans"] and edit["spans"][0]["alignment_id"] == state.design_id
    assert edit["checks"] is not None
    await _checkpoint(state, "move PI")

    design = await get_design(wire, state.design_id)
    edit = await commit_edit(
        wire, "P2-2 commit VPI", state.design_id, move_vpi_edit(design, VPI_INDEX, height_m=0.5)
    )
    assert edit["revision"] == before + 2
    await _checkpoint(state, "move VPI")

    added = await add_parallel(wire, state.design_id, side=1, spacing_m=4.0)
    state.parallel_id = added["design_id"]
    assert state.parallel_id, added
    await _checkpoint(state, "add parallel")

    design = await get_design(wire, state.design_id)
    parallel_before = await get_design(wire, state.parallel_id)
    edit = await commit_edit(
        wire, "P2-2 commit PI again", state.design_id, move_pi_edit(design, PI_INDEX, east_m=5.0)
    )
    moved = {span["alignment_id"] for span in edit["spans"]}
    assert {state.design_id, state.parallel_id} <= moved, "the derived track follows in the same revision"
    parallel_after = await get_design(wire, state.parallel_id)
    assert parallel_after["revision"] == edit["revision"]
    assert parallel_after["pis"] != parallel_before["pis"]
    await _checkpoint(state, "move PI again")


async def _sections(state: Phase2) -> None:
    """P2-3 (the assignment and the corridor): the double section, one change of section, the corridor."""
    if state.sections_done:
        return
    await _double_track(state)
    wire = state.wire
    assert wire is not None
    start, end = await alignment_span(wire, state.design_id)
    state.change_m = (start + end) / 2.0
    await assign_double_then_single(wire, state.design_id, state.parallel_id, start, state.change_m, end)
    await _checkpoint(state, "assign sections")
    design = await get_design(wire, state.design_id)
    await commit_edit(wire, "P2-3 cant", state.design_id, _cant_edit(PI_INDEX, CANT_MM))
    await _checkpoint(state, "set cant")
    design = await get_design(wire, state.design_id)
    eastings = [pi["e"] for pi in design["pis"]]
    northings = [pi["n"] for pi in design["pis"]]
    ground = state.workdir / "synthetic_ground.xml"
    write_synthetic_ground(ground, (min(eastings), min(northings), max(eastings), max(northings)))
    await import_synthetic_ground(wire, ground)
    await _checkpoint(state, "import ground")
    state.sections_done = True


@dataclass
class StartRun:
    """One start of P2-1: the summary and the alignment hashes before the save and after the reopen."""

    before: dict[str, Any]
    after: dict[str, Any]
    hashes_before: dict[str, str]
    hashes_after: dict[str, str]


async def _start_project(wire: Wire, start: str) -> None:
    if start == "blank":
        await start_blank(wire)
    elif start == "coypu":
        await start_from_coypu(wire)
    elif start == "landxml":
        await start_from_landxml(wire)
    else:
        await start_template(wire, start)


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def p2_1_runs(tmp_path_factory) -> AsyncIterator[dict[str, StartRun]]:
    """P2-1 in two backend processes: every start evaluates and saves in the first, and every saved file is
    opened in a second, new process. Each start's test then compares what it reads back."""
    folder = tmp_path_factory.mktemp("p2_1")
    runs: dict[str, StartRun] = {}
    saved: dict[str, tuple[Path, dict[str, Any], dict[str, str]]] = {}
    writer = await start_backend("P2-1 starts")
    try:
        for start in STARTS:
            wire = await writer.connect()
            try:
                await _start_project(wire, start)
                before = await project_state(wire)
                ids = [a["alignment_id"] for a in before["alignments"]]
                hashes = await alignment_hashes(wire, ids)
                path = folder / f"{start}.coypub"
                await save_to(wire, path)
                saved[start] = (path, before, hashes)
            finally:
                await wire.close()
    finally:
        await writer.stop()
    reader = await start_backend("P2-1 reopens")
    try:
        assert reader.pid != writer.pid, "the reopen must run in a new backend process"
        for start, (path, before, hashes) in saved.items():
            wire = await reader.connect()
            try:
                await wire.ok("project.open", {"path": str(path)})
                after = await project_state(wire)
                reopened = await alignment_hashes(wire, [a["alignment_id"] for a in before["alignments"]])
                runs[start] = StartRun(before, after, hashes, reopened)
            finally:
                await wire.close()
    finally:
        await reader.stop()
    yield runs


@pytest.mark.parametrize("start", STARTS)
async def test_p2_1_start_evaluates_saves_and_reopens_to_the_same_state(start: str, p2_1_runs):
    """P2-1: a blank project, each built-in template, the Kralupy `.coypu` and the Kralupy LandXML. Each
    evaluates and saves; each file reopens in a new backend process with the same project summary and the same
    alignment hashes."""
    run = p2_1_runs[start]
    assert run.after == run.before
    assert run.hashes_after == run.hashes_before


async def test_p2_2_design_a_double_track_by_pi_and_vpi_with_a_derived_track(phase2: Phase2):
    """P2-2: previews with rising sequence numbers, then the commits; the commit replies carry the spans and
    the checks; the derived track follows the PI move in the same revision."""
    await _double_track(phase2)


@pytest.mark.slow
async def test_p2_3_sections_and_earthworks_on_the_design(phase2: Phase2):
    """P2-3: sections (double, then one change), the corridor, cross-sections on a straight, in a transition
    and in the arc, cut and fill, and a byte-exact section text edit read back through `section.get_text`."""
    await _sections(phase2)
    wire = phase2.wire
    assert wire is not None
    corridor = await build_corridor(wire, "P2-3 corridor", phase2.design_id)
    assert corridor["section_count"] > 0

    volumes = await wire.ok("corridor.volumes", {"design_id": phase2.design_id, "bin_m": 100.0})
    assert volumes["stale"] is False
    totals = volumes["volumes"]
    assert totals["cut_m3"] > 0.0 and totals["fill_m3"] > 0.0
    bins = volumes["bins"]
    assert sum(b["cut_m3"] for b in bins) == pytest.approx(totals["cut_m3"], rel=1e-9)
    assert sum(b["fill_m3"] for b in bins) == pytest.approx(totals["fill_m3"], rel=1e-9)

    design = await get_design(wire, phase2.design_id)
    straight, transition, arc = _three_stations(design, phase2.change_m)
    sections = {}
    for name, station in (("straight", straight), ("transition", transition), ("arc", arc)):
        sections[name] = await wire.ok(
            "corridor.section", {"design_id": phase2.design_id, "station": station}
        )
    assert sections["straight"]["roll"] == pytest.approx(0.0, abs=1e-12)
    assert sections["arc"]["roll"] != pytest.approx(0.0, abs=1e-6), "cant must show in the arc's section"
    assert 0.0 < abs(sections["transition"]["roll"]) < abs(sections["arc"]["roll"]), (
        "the cant ramps in the transition, between none on the straight and the full cant in the arc"
    )

    await _section_text_round_trip(wire, phase2.design_id)


def _three_stations(design: dict[str, Any], change_m: float) -> tuple[float, float, float]:
    """A station on a straight, one in a transition and one in the circular arc of the first curve, read from
    the design's PI values (`pi_info`). Absolute stations, as the sections take them."""
    pi = design["pi_info"][PI_INDEX]
    arc = (pi["sc_m"] + pi["cs_m"]) / 2.0
    transition = (pi["ts_m"] + pi["sc_m"]) / 2.0
    straight = (design["pi_info"][PI_INDEX - 1]["st_m"] + pi["ts_m"]) / 2.0
    assert change_m > straight, "the straight must lie before the change"
    return straight, transition, arc


async def _section_text_round_trip(wire: Wire, design_id: str) -> None:
    """A project-held copy of the double section, edited through `section.replace_text`: the text reads back
    the same, byte for byte, apart from the one edit."""
    original_ref = await section_ref(wire, steps.SECTION_DOUBLE)
    copied = await wire.ok("section.duplicate", {"section_ref": original_ref, "design_id": design_id})
    copy_ref = copied["section_ref"]
    text = (await wire.ok("section.get_text", {"section_ref": copy_ref}))["text"]
    old, new = "ballast_top_depth: 0.2 m", "ballast_top_depth: 0.25 m"
    assert old in text, "the double section must carry a ballast_top_depth line"
    edited = text.replace(old, new, 1)
    replaced = await wire.ok("section.replace_text", {"section_ref": copy_ref, "text": edited})
    read_back = (await wire.ok("section.get_text", {"section_ref": replaced["section_ref"]}))["text"]
    assert read_back == edited
    assert read_back.replace(new, old, 1) == text


async def test_p2_4_undo_across_save_and_reopen_to_the_saved_state(phase2: Phase2):
    """P2-4: save after P2-2 and P2-3, reopen in a new backend, undo back to before P2-2 one step at a
    time, then redo to the end. Each step restores the recorded design, sections, alignments and corridor (its
    volumes); the end state equals the saved one, table by table."""
    await _sections(phase2)
    wire = phase2.wire
    assert wire is not None
    corridors = await _corridor_volumes_at_each_checkpoint(phase2)
    saved_path = phase2.workdir / "p2_4_saved.coypub"
    await save_to(wire, saved_path)
    saved_state = await project_state(wire)
    backend, wire = await reopen(wire, phase2.backend, saved_path)
    phase2.backend, phase2.wire = backend, wire
    assert await project_state(wire) == saved_state

    for checkpoint in reversed(phase2.checkpoints[:-1]):
        await undo(wire)
        assert await history_cursor(wire) == checkpoint.cursor, checkpoint.label
        assert await _checkpoint_snapshot(wire, phase2) == checkpoint.snapshot, checkpoint.label
        if checkpoint.label in corridors:
            assert await _volumes(wire, phase2.design_id) == corridors[checkpoint.label], checkpoint.label
    for checkpoint in phase2.checkpoints[1:]:
        await redo(wire)
        assert await history_cursor(wire) == checkpoint.cursor, checkpoint.label
        assert await _checkpoint_snapshot(wire, phase2) == checkpoint.snapshot, checkpoint.label
        if checkpoint.label in corridors:
            assert await _volumes(wire, phase2.design_id) == corridors[checkpoint.label], checkpoint.label

    end_path = phase2.workdir / "end" / "p2_4_saved.coypub"  # the same name: the project row holds it
    end_path.parent.mkdir()
    await save_to(wire, end_path)
    assert dump_tables(end_path) == dump_tables(saved_path)


async def _volumes(wire: Wire, design_id: str) -> dict[str, Any]:
    """The corridor's volumes at the current position of the history: a build, which changes no document
    state. A design that does not exist at this position has no corridor: its refusal's code stands for it."""
    try:
        built = await wire.ok("corridor.build", {"design_id": design_id, "spacing_m": CORRIDOR_SPACING_M})
    except BackendError as exc:
        return {"refused": exc.code}
    return built["volumes"]


async def _corridor_volumes_at_each_checkpoint(state: Phase2) -> dict[str, dict[str, Any]]:
    """The corridor's volumes at the checkpoints where the corridor has something to restore
    (`CORRIDOR_LABELS`): the
    history goes to each, the corridor is built, and the history comes back to the end."""
    wire = state.wire
    assert wire is not None
    end = await history_cursor(wire)
    volumes: dict[str, dict[str, Any]] = {}
    for checkpoint in state.checkpoints:
        if checkpoint.label not in CORRIDOR_LABELS:
            continue
        await wire.ok("history.goto", {"seq": checkpoint.cursor})
        volumes[checkpoint.label] = await _volumes(wire, state.design_id)
    await wire.ok("history.goto", {"seq": end})
    assert await _volumes(wire, state.design_id) == volumes[state.checkpoints[-1].label]
    return volumes


async def _checkpoint_snapshot(wire: Wire, state: Phase2) -> dict[str, Any]:
    """The same keys as `_checkpoint` records. A design that does not exist yet has no snapshot."""
    snapshot: dict[str, Any] = {"alignments": await _alignment_spans(wire)}
    for design_id in (state.design_id, state.parallel_id):
        if design_id and any(entry[0] == design_id for entry in snapshot["alignments"]):
            snapshot[design_id] = await design_snapshot(wire, design_id)
    return snapshot


@pytest.mark.slow
async def test_p2_5_two_variants_compare_and_switch_back(phase2: Phase2):
    """P2-5: a variant of the design, a PI moved in it, the comparison names the changed design, and switching
    back leaves the first variant unchanged."""
    await _double_track(phase2)
    wire = phase2.wire
    assert wire is not None
    first = (await wire.ok("variant.list"))["active"]
    before = await get_design(wire, phase2.design_id)
    second = (await wire.ok("variant.create", {"name": "Variant B"}))["id"]
    await wire.ok("variant.activate", {"id": second})
    design_b = await _design_of_import(wire, phase2.alignment_id)
    pre_edit = await get_design(wire, design_b)
    await commit_edit(
        wire, "P2-5 move PI in variant B", design_b, move_pi_edit(pre_edit, PI_INDEX, east_m=5.0)
    )

    compared = await wire.ok("variant.compare", {"a": first, "b": second})
    changed = [row for row in compared["rows"] if row["state"] == "changed"]
    assert changed, "the moved design must show as changed"
    named = {obj["name"] for obj in compared["objects"] if obj["b_id"] == design_b}
    assert pre_edit["name"] in named, "the comparison names the changed design"
    assert compared["changed"] == len(changed)

    await wire.ok("variant.activate", {"id": first})
    assert (await get_design(wire, phase2.design_id))["pis"] == before["pis"]


async def _design_of_import(wire: Wire, alignment_id: str) -> str:
    """The design of the active variant that was derived from the imported alignment."""
    project = await wire.ok("project.get")
    return next(a["alignment_id"] for a in project["alignments"] if a["source_alignment_id"] == alignment_id)


@pytest.mark.slow
async def test_p2_5_the_comparison_gives_the_span_of_the_change(phase2: Phase2):
    """P2-5, the span: the comparison names the span that changed, not only the design. The span is the moved
    PI's stretch in each variant, and it is the span the edit itself reported."""
    await _double_track(phase2)
    wire = phase2.wire
    assert wire is not None
    first = (await wire.ok("variant.list"))["active"]
    second = (await wire.ok("variant.create", {"name": "Variant span"}))["id"]
    await wire.ok("variant.activate", {"id": second})
    try:
        design_b = await _design_of_import(wire, phase2.alignment_id)
        pre_edit = await get_design(wire, design_b)
        edited = await commit_edit(wire, "P2-5 span", design_b, move_pi_edit(pre_edit, PI_INDEX, east_m=5.0))
        compared = await wire.ok("variant.compare", {"a": first, "b": second})
        changed = next(obj for obj in compared["objects"] if obj["b_id"] == design_b)
        span = changed["span"]
        assert span is not None and span["alignment_id"] == design_b
        assert span["before_start"] < span["before_end"]
        edit_span = edited["spans"][0]
        for key in ("before_start", "before_end", "after_start", "after_end", "delta"):
            assert span[key] == pytest.approx(edit_span[key], abs=1e-6), key
        assert span["after_end"] - span["after_start"] == pytest.approx(
            span["before_end"] - span["before_start"] + span["delta"], abs=1e-6
        )
    finally:
        await wire.ok("variant.activate", {"id": first})


COYPU_SOURCE = os.environ.get("COYPU_SOURCE", "")
COYPU_PYTHON = os.environ.get("COYPU_PYTHON", "")
COYPU_READ_DRIVER = """
import json, sys
import numpy as np
sys.path.insert(0, sys.argv[1])
import readfile
text = readfile.ReadFile().Read(sys.argv[2])
parsed = readfile.ReadFile().ParseLandXML(text, "EPSG:5514", 0)
if "error" in parsed:
    raise SystemExit("COYPU refused the file: " + str(parsed["error"]))
keys = json.loads(sys.argv[3])
np.savez(sys.argv[4], **{key: np.asarray(parsed[key]) for key in keys})
"""


async def _export_design(state: Phase2, name: str) -> Path:
    """P2-6: the design exported to LandXML 1.2 (the file is the export's own, in the test's folder)."""
    await _double_track(state)
    wire = state.wire
    assert wire is not None
    folder = state.workdir / name
    folder.mkdir()
    path = folder / "design.xml"
    exported = await wire.ok("design.export_landxml", {"design_ids": [state.design_id], "path": str(path)})
    assert exported["design_count"] == 1
    assert exported["warnings"] == [], exported["warnings"]
    return path


@pytest.mark.slow
async def test_p2_6_builder_reads_the_export_to_the_design(phase2: Phase2):
    """P2-6: Builder's reader reads the export without a warning. Its alignment's stations and length match
    the design's, and its elements match the design's element by element to 1e-9 (types, stations, start
    points, headings, lengths and curvatures). The design side is the saved file decoded in-process, so both
    sides are float64; the wire's frame table is float32 by design (CLAUDE.md). The engines' input port parses
    the same text."""
    path = await _export_design(phase2, "p2_6_builder")
    wire = phase2.wire
    assert wire is not None
    read = read_landxml(path)
    assert len(read) == 1
    conversion = to_alignment(read[0], ProjectCRS(steps.CRS))
    # The line's own overlapping vertical curves are named (T-309), and nothing else.
    assert all("vertical curves shortened" in line for line in conversion.report.warnings)
    summary = next(
        a for a in (await wire.ok("project.get"))["alignments"] if a["alignment_id"] == phase2.design_id
    )
    assert conversion.alignment.station_start == pytest.approx(summary["station_start"], abs=1e-9)
    assert conversion.alignment.station_end == pytest.approx(summary["station_end"], abs=1e-9)
    assert conversion.alignment.length == pytest.approx(summary["length"], abs=1e-9)
    saved = phase2.workdir / "p2_6_design.coypub"
    await save_to(wire, saved)
    design = _saved_design(saved, phase2.design_id)
    _assert_same_elements(conversion.alignment.horizontal, evaluate(design).horizontal)
    arrays = engine_parse(path.read_bytes())
    assert set(arrays) >= set(ENGINE_INPUT_KEYS)


def _saved_design(path: Path, design_id: str) -> AlignmentDesign:
    """The design as the saved file holds it, decoded with the domain's own codec (float64 throughout)."""
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        (data,) = conn.execute("SELECT data FROM entity WHERE id = ?", (design_id,)).fetchone()
    finally:
        conn.close()
    return design_from_builtin(json.loads(data)["design"], design_id)


ELEMENT_TOL_M = 1e-9


def _angle_gap(a: float, b: float) -> float:
    """The angle between two headings in radians, modulo a full turn (the readers wrap them differently)."""
    return abs((a - b + np.pi) % (2.0 * np.pi) - np.pi)


def _assert_same_elements(raw: HorizontalAlignment, domain: HorizontalAlignment) -> None:
    """Element by element: the same kinds in the same order, and each element's stations, start point (E, N),
    heading (modulo a full turn), length, start and end curvature agree to `ELEMENT_TOL_M`; a clothoid's
    parameter and an arc's radius agree too."""
    assert [type(seg).__name__ for seg in raw.segments] == [type(seg).__name__ for seg in domain.segments]
    assert len(raw.segments) > 2
    np.testing.assert_allclose(raw.stations, domain.stations, rtol=0.0, atol=ELEMENT_TOL_M)
    for got, want in zip(raw.segments, domain.segments, strict=True):
        assert got.start_x == pytest.approx(want.start_x, abs=ELEMENT_TOL_M)
        assert got.start_y == pytest.approx(want.start_y, abs=ELEMENT_TOL_M)
        assert _angle_gap(got.heading_start, want.heading_start) <= ELEMENT_TOL_M
        assert got.length == pytest.approx(want.length, abs=ELEMENT_TOL_M)
        assert got.curvature_start == pytest.approx(want.curvature_start, abs=ELEMENT_TOL_M)
        assert got.curvature_end == pytest.approx(want.curvature_end, abs=ELEMENT_TOL_M)
        if hasattr(want, "clothoid_parameter"):
            assert got.clothoid_parameter == pytest.approx(want.clothoid_parameter, abs=ELEMENT_TOL_M)
        if hasattr(want, "radius"):
            assert got.radius == pytest.approx(want.radius, abs=ELEMENT_TOL_M)


@pytest.mark.slow
@pytest.mark.skipif(
    not (COYPU_SOURCE and COYPU_PYTHON),
    reason="COYPU_SOURCE and COYPU_PYTHON must both be set to run COYPU's reader on the export",
)
async def test_p2_6_coypu_reads_the_export_to_the_same_engine_inputs(phase2: Phase2):
    """P2-6, COYPU: COYPU's own reader (`readfile.ParseLandXML`, run in the configured COYPU interpreter)
    gives the engine inputs of the export; Builder's port gives the same arrays, to 1e-9."""
    path = await _export_design(phase2, "p2_6_coypu")
    driver = path.parent / "coypu_read.py"
    driver.write_text(COYPU_READ_DRIVER, encoding="utf-8", newline="\n")
    out = path.parent / "coypu_inputs.npz"
    result = subprocess.run(
        [
            COYPU_PYTHON,
            "-B",
            "-X",
            "utf8",
            str(driver),
            COYPU_SOURCE,
            str(path),
            json.dumps(list(ENGINE_INPUT_KEYS)),
            str(out),
        ],
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    coypu = np.load(out, allow_pickle=False)
    builder = engine_parse(path.read_bytes())
    for key in ENGINE_INPUT_KEYS:
        if np.asarray(builder[key]).dtype.kind in "fiu":
            np.testing.assert_allclose(builder[key], coypu[key], rtol=0.0, atol=1e-9, err_msg=key)
        else:
            assert list(builder[key]) == list(coypu[key]), key


async def _computed_runs(wire: Wire, alignment_id: str) -> list[dict[str, Any]]:
    """The computed runs of the alignment, with their stale flag, from `run.list`."""
    runs = (await wire.ok("run.list"))["runs"]
    return [run for run in runs if run["origin"] == "computed" and run["alignment_id"] == alignment_id]


async def _run_bytes(wire: Wire, run_id: str) -> tuple[dict[str, Any], dict[str, bytes]]:
    """A run as `run.get` gives it, its result and every blob's bytes (its table, bit for bit). The run's id
    and the document revision it was computed at are left out: the revision is a counter that a reopen
    restarts."""
    reply = await wire.call("run.get", {"run_id": run_id, "dt": 0.05})
    blobs = {ref.name: reply.blob(ref.name) for ref in reply.blobs}
    result = {key: value for key, value in reply.result.items() if key not in ("run_id", "revision")}
    return result, blobs


async def _compute(wire: Wire, alignment_id: str) -> list[str]:
    """`kinematics.compute` of the design: the ids of its computed runs, which are current."""
    reply = await wire.ok("kinematics.compute", {"alignment_id": alignment_id})
    assert reply["runs"], "the design needs a vehicle run: the Kralupy trainsets must give one"
    return [run["run_id"] for run in reply["runs"]]


@pytest.mark.slow
async def test_p2_7_kinematics_recomputes_after_edits_undo_and_reopen(phase2: Phase2):
    """P2-7: a compute, a PI edit that makes its runs stale, a compute that makes them current again, an undo
    that brings the first runs back as current, and after a save and a reopen a compute bit-identical to the
    first."""
    await _double_track(phase2)
    wire = phase2.wire
    assert wire is not None
    first_ids = await _compute(wire, phase2.design_id)
    first = {run_id: await _run_bytes(wire, run_id) for run_id in first_ids}
    assert all(run["stale"] is False for run in await _computed_runs(wire, phase2.design_id))

    design = await get_design(wire, phase2.design_id)
    await commit_edit(wire, "P2-7 edit", phase2.design_id, move_pi_edit(design, PI_INDEX, east_m=3.0))
    assert all(run["stale"] for run in await _computed_runs(wire, phase2.design_id)), "the runs are stale"

    second_ids = await _compute(wire, phase2.design_id)
    assert all(run["stale"] is False for run in await _computed_runs(wire, phase2.design_id))
    assert set(second_ids).isdisjoint(first_ids) or second_ids != first_ids

    await undo(wire)
    came_back = await _computed_runs(wire, phase2.design_id)
    assert came_back and all(run["stale"] is False for run in came_back), "the first runs come back, current"
    for run_id, (result, blobs) in first.items():
        assert await _run_bytes(wire, run_id) == (result, blobs), run_id

    saved_path = phase2.workdir / "p2_7_saved.coypub"
    await save_to(wire, saved_path)
    backend, wire = await reopen(wire, phase2.backend, saved_path)
    phase2.backend, phase2.wire = backend, wire
    reopened_ids = await _compute(wire, phase2.design_id)
    for run_id in reopened_ids:
        result, blobs = await _run_bytes(wire, run_id)
        matches = [
            first_result == result and first_blobs == blobs for first_result, first_blobs in first.values()
        ]
        assert any(matches), "a compute after the reopen is bit-identical to the one before the save"
