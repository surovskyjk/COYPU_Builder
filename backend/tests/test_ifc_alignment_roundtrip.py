"""The IFC 4.3 alignment round trip and re-import (ADR 0024 §11, T-223 Part B, contract 6, acceptance 5 to 7).

The Kralupy fixture is derived to a design, whose alignment is exported by the io-ifc writer with no element
geometry (the export of the alignments alone), then imported with `import.ifc_alignments` into a new project
and derived again. Re-importing a file with one arc radius changed replaces the alignment in one undoable
command and leaves its design as it was.
"""

from __future__ import annotations

import math
import time
import uuid
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest

pytest.importorskip("ifcopenshell")

import ifcopenshell  # noqa: E402

from coypu_io_ifc import alignment_import  # noqa: E402
from coypu_io_ifc.export import ExportOptions, export  # noqa: E402
from coypu_io_ifc.guid import entity_id_of, global_id  # noqa: E402
from coypu_io_ifc.validate import ALIGNMENT_LAYER, validate  # noqa: E402
from coypu_kernel.cancel import CancelToken  # noqa: E402
from coypu_server.ifc_view import entity_of, snapshot_of  # noqa: E402
from test_corridor_sweep import KRALUPY_XML  # noqa: E402
from test_document_edits import Wire  # noqa: E402
from timing_budget import LONG_REPEATS, assert_median_within_budget, measuring  # noqa: E402

TIME = "2026-12-16T10:00:00"
STATION_TOLERANCE_M = 1e-6
POSITION_TOLERANCE_M = 1e-6
CANT_TOLERANCE_MM = 1e-9
STEP_M = 1.0
# The derivation's documented tolerances (`coypu_design.alignment.derive.derive`): position and station
# 1e-3 m, height 1e-4 m, and cant 1e-4 m scaled to 0.1 mm.
DERIVE_POSITION_M = 1e-3
DERIVE_STATION_M = 1e-3
DERIVE_HEIGHT_M = 1e-4
DERIVE_CANT_MM = 0.1
CHANGED_RADIUS_M = 1234.0
EXPORT_BUDGET_MS = 2000.0
READ_BUDGET_MS = 2000.0


async def _kralupy(wire: Wire) -> tuple[str, str, dict[str, Any]]:
    """A project with the Kralupy fixture derived to a design: the alignment's id, the design's id and the
    derivation's report."""
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    imported = await wire.ok("import.landxml", {"path": str(KRALUPY_XML)})
    alignment_id = imported["alignments"][0]["alignment_id"]
    derived = await wire.ok("design.derive", {"alignment_id": alignment_id})
    assert derived["stored"]
    return alignment_id, derived["design_id"], derived["report"]


def _alignments_only(project, design_id: str):
    """The export's view of the design alone, with no element geometry: the export of its alignment."""
    entity = entity_of(project, design_id)
    assert entity is not None and entity.alignment is not None
    entity = replace(entity, track_pieces=None, corridor_pieces=None, junction_part=None)
    return replace(snapshot_of(project, None), items=(entity,)), entity


def _export(project, design_id: str, path: Path):
    view, entity = _alignments_only(project, design_id)
    export(view, path, ExportOptions(time=TIME), CancelToken())
    return entity


def _stations(alignment) -> np.ndarray:
    count = int(math.floor(alignment.length / STEP_M)) + 1
    return np.append(alignment.station_start + STEP_M * np.arange(count), alignment.station_end)


def _positions(alignment, stations: np.ndarray) -> np.ndarray:
    return np.column_stack([alignment.horizontal.point(stations), alignment.vertical.elevation(stations)])


@pytest.fixture
async def exported(tmp_path) -> dict[str, Any]:
    """The Kralupy design exported: the source project, the file, the design's alignment and breaks."""
    wire = Wire()
    alignment_id, design_id, report = await _kralupy(wire)
    path = tmp_path / "kralupy_alignment.ifc"
    entity = _export(wire.project, design_id, path)
    return {
        "wire": wire,
        "alignment_id": alignment_id,
        "design_id": design_id,
        "report": report,
        "path": path,
        "alignment": entity.alignment,
        "breaks": entity.breaks,
    }


async def _imported(path: Path, **params: Any) -> tuple[Wire, dict[str, Any]]:
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    return wire, await wire.ok("import.ifc_alignments", {"path": str(path), **params})


# --- acceptance 5: the round trip --------------------------------------------------------------------------


async def test_the_exported_design_imports_with_its_stations_positions_and_cant(exported):
    wire, result = await _imported(exported["path"])
    (summary,) = result["alignments"]
    design_id = exported["design_id"]
    assert summary["alignment_id"] == design_id  # the id its GlobalId expands to
    assert summary["global_id"] == global_id(design_id)
    assert summary["warning_refs"] == []
    entry = wire.project.alignments[design_id]
    assert entry.ifc_global_id == global_id(design_id)
    read, source = entry.alignment, exported["alignment"]
    assert abs(read.station_start - source.station_start) <= STATION_TOLERANCE_M
    assert abs(read.station_end - source.station_end) <= STATION_TOLERANCE_M
    assert np.max(np.abs(read.horizontal.stations - source.horizontal.stations)) <= STATION_TOLERANCE_M
    stations = _stations(source)
    gaps = np.linalg.norm(_positions(read, stations) - _positions(source, stations), axis=1)
    assert np.max(gaps) <= POSITION_TOLERANCE_M
    assert np.max(np.abs(read.cant.cant(stations) - source.cant.cant(stations))) <= CANT_TOLERANCE_MM
    assert read.cant.pivot is source.cant.pivot
    breaks = [(item["station"], item["back"], item["ahead"]) for item in summary["breaks"]]
    assert breaks == [(item.station, item.back, item.ahead) for item in exported["breaks"]]


async def test_the_imported_alignment_derives_to_the_landxml_fixtures_report(exported):
    wire, result = await _imported(exported["path"])
    alignment_id = result["alignments"][0]["alignment_id"]
    derived = await wire.ok("design.derive", {"alignment_id": alignment_id})
    assert derived["stored"]
    report, landxml = derived["report"], exported["report"]
    assert abs(report["max_position_m"] - landxml["max_position_m"]) <= DERIVE_POSITION_M
    assert abs(report["max_station_m"] - landxml["max_station_m"]) <= DERIVE_STATION_M
    assert abs(report["max_height_m"] - landxml["max_height_m"]) <= DERIVE_HEIGHT_M
    assert abs(report["max_cant_mm"] - landxml["max_cant_mm"]) <= DERIVE_CANT_MM
    assert abs(report["station_drift_m"] - landxml["station_drift_m"]) <= DERIVE_STATION_M
    assert (report["unrepresented"], report["element_report"]) == (
        landxml["unrepresented"],
        landxml["element_report"],
    )
    first = exported["wire"].project.design_entry(exported["design_id"]).design
    second = wire.project.design_entry(derived["design_id"]).design
    assert len(second.pis) == len(first.pis)
    for a, b in zip(first.pis, second.pis, strict=True):
        assert math.hypot(a.e - b.e, a.n - b.n) <= DERIVE_POSITION_M
        assert (a.radius is None) == (b.radius is None)
    # The vertical layout runs to the horizontal end, so a profile whose last VPI stops short of it reads
    # back with one more VPI there, on its last grade; every VPI of the first design is kept.
    assert len(second.vpis) in (len(first.vpis), len(first.vpis) + 1)
    for a, b in zip(first.vpis, second.vpis, strict=False):
        assert abs(a.station - b.station) <= DERIVE_STATION_M
        assert abs(a.height - b.height) <= DERIVE_HEIGHT_M


def test_layer_3_with_the_designs_alignment_finds_nothing(exported):
    expected = {global_id(exported["design_id"]): exported["alignment"]}
    report = validate(exported["path"], expected=expected)
    assert [f for f in report.findings if f.layer == ALIGNMENT_LAYER] == []
    assert report.findings == ()


# --- acceptance 6: the re-import ---------------------------------------------------------------------------


def _with_one_arc_changed(source: Path, target: Path) -> int:
    """Writes `source` with the radius of its first circular arc changed; returns the arc's index in the
    horizontal layout."""
    model = ifcopenshell.open(str(source))
    (alignment,) = model.by_type("IfcAlignment")
    layout = next(
        child
        for relation in alignment.IsNestedBy
        for child in relation.RelatedObjects
        if child.is_a("IfcAlignmentHorizontal")
    )
    segments = [child for relation in layout.IsNestedBy for child in relation.RelatedObjects]
    for index, segment in enumerate(segments):
        parameters = segment.DesignParameters
        if parameters.PredefinedType == "CIRCULARARC":
            sign = math.copysign(1.0, parameters.StartRadiusOfCurvature)
            parameters.StartRadiusOfCurvature = parameters.EndRadiusOfCurvature = sign * CHANGED_RADIUS_M
            model.write(str(target))
            return index
    raise AssertionError("no circular arc")


async def test_a_reimport_replaces_the_alignment_in_one_undoable_command_and_keeps_its_design(
    exported, tmp_path
):
    wire, _first = await _imported(exported["path"])
    alignment_id = exported["design_id"]
    derived = (await wire.ok("design.derive", {"alignment_id": alignment_id}))["design_id"]
    before = wire.project.alignments[alignment_id].alignment
    design_row = wire.project.design[derived]
    design = wire.project.design_entry(derived).design
    edited = tmp_path / "edited.ifc"
    index = _with_one_arc_changed(exported["path"], edited)

    result = await wire.ok("import.ifc_alignments", {"path": str(edited), "reimport": True})
    (summary,) = result["alignments"]
    assert (summary["alignment_id"], summary["replaced"]) == (alignment_id, True)
    assert list(wire.project.alignments) == [alignment_id]
    after = wire.project.alignments[alignment_id].alignment

    (changes,) = result["changes"]
    assert (changes["alignment_id"], changes["designs"]) == (alignment_id, [derived])
    (segment,) = changes["segments"]
    assert (segment["layout"], segment["index"], segment["change"]) == ("horizontal", index, "changed")
    assert segment["before"]["type"] == segment["after"]["type"] == "CIRCULARARC"
    assert abs(segment["after"]["parameters"]["start_radius"]) == pytest.approx(CHANGED_RADIUS_M)
    assert abs(segment["before"]["parameters"]["start_radius"]) != pytest.approx(CHANGED_RADIUS_M)
    start = max(before.station_start, after.station_start)
    end = min(before.station_end, after.station_end)
    stations = np.append(start + STEP_M * np.arange(int(math.floor(end - start)) + 1), end)
    largest = float(
        np.max(np.linalg.norm(_positions(after, stations) - _positions(before, stations), axis=1))
    )
    assert largest > 1.0
    assert changes["max_position_m"] == pytest.approx(largest, abs=1e-9)

    assert wire.project.design[derived] is design_row
    assert wire.project.design_entry(derived).design == design

    await wire.ok("history.undo")
    restored = wire.project.alignments[alignment_id].alignment
    assert restored.horizontal.segments == before.horizontal.segments
    assert wire.project.design_entry(derived).design == design
    await wire.ok("history.redo")
    assert wire.project.alignments[alignment_id].alignment.horizontal.segments == after.horizontal.segments

    reply, _blobs, _events = await wire.call("import.ifc_alignments", {"path": str(edited)})
    assert (reply.type, reply.error.key) == ("err", "ifc.already_imported")


async def test_an_id_held_by_a_design_takes_the_derived_id_and_no_design_is_touched(exported):
    wire = exported["wire"]
    design_id = exported["design_id"]
    designs = dict(wire.project.design)
    entries = {key: wire.project.design_entry(key).design for key in designs}
    result = await wire.ok("import.ifc_alignments", {"path": str(exported["path"])})
    (summary,) = result["alignments"]
    gid = global_id(design_id)
    assert entity_id_of(gid) == uuid.UUID(design_id)
    expected = uuid.uuid5(uuid.UUID(wire.project.project_id), f"ifc-alignment/{gid}")
    assert summary["alignment_id"] == str(expected)
    assert [ref["key"] for ref in summary["warning_refs"]] == ["ifc.id_in_use"]
    assert summary["warning_refs"][0]["args"]["id"] == str(expected)
    assert wire.project.alignments[str(expected)].ifc_global_id == gid
    assert dict(wire.project.design) == designs
    assert {key: wire.project.design_entry(key).design for key in designs} == entries


async def test_a_file_in_another_crs_is_refused_and_changes_nothing(exported):
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:32633"})
    reply, _blobs, _events = await wire.call("import.ifc_alignments", {"path": str(exported["path"])})
    assert (reply.type, reply.error.key) == ("err", "ifc.crs_mismatch")
    assert reply.error.args == {"file": "EPSG:5514", "project": "EPSG:32633"}
    assert wire.project.alignments == {}


async def test_a_project_without_a_crs_takes_the_files_and_its_base_point(exported):
    wire = Wire()
    await wire.ok("project.new", {})
    await wire.ok("import.ifc_alignments", {"path": str(exported["path"])})
    assert wire.project.crs is not None and wire.project.crs.epsg == 5514
    assert wire.project.base_point is not None


async def test_the_ifc_origin_of_an_alignment_survives_save_and_open(exported, tmp_path):
    wire, _result = await _imported(exported["path"])
    path = tmp_path / "plan.coypub"
    await wire.ok("project.save", {"path": str(path)})
    reopened = Wire()
    await reopened.ok("project.open", {"path": str(path)})
    entry = reopened.project.alignments[exported["design_id"]]
    assert entry.ifc_global_id == global_id(exported["design_id"])


# --- acceptance 7: the budgets -----------------------------------------------------------------------------


async def test_the_kralupy_alignments_export_and_read_within_2_s_each(exported, tmp_path):
    project, design_id = exported["wire"].project, exported["design_id"]
    view, _entity = _alignments_only(project, design_id)
    writes: list[float] = []
    reads: list[float] = []
    with measuring():
        for repeat in range(LONG_REPEATS):
            path = tmp_path / f"budget_{repeat}.ifc"
            started = time.perf_counter()
            export(view, path, ExportOptions(time=TIME), CancelToken())
            writes.append((time.perf_counter() - started) * 1000.0)
            started = time.perf_counter()
            alignment_import.read_alignments(path)
            reads.append((time.perf_counter() - started) * 1000.0)
    assert_median_within_budget(writes, EXPORT_BUDGET_MS, "export of the Kralupy alignments")
    assert_median_within_budget(reads, READ_BUDGET_MS, "read of the Kralupy alignments")
