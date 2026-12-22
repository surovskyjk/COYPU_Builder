"""T-265 contracts 4 and 5: no layout segment under 1 mm in an IFC export, and drawings left out with a note.

- A design whose last VPI lies 0.5 µm before its end exports with no vertical segment under 1 mm (the tiny
  grade is merged into the segment before it), and `ifc.alignment_roundtrip` finds nothing; an info note in
  the export's report says so.
- The specs merge a tiny horizontal or vertical segment into its neighbour and keep the zero-length end
  segment.
- Sheets and sheet sets are not counted as unmapped: the report lists them once, as an info note.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from coypu_io_ifc import alignment_export
from coypu_io_ifc.alignment_export import MIN_SEGMENT_M, HorizontalSpec, VerticalSpec
from test_design_variants import SIMPLE
from test_document_edits import Wire

ifcopenshell = pytest.importorskip("ifcopenshell")

TIME = "2026-12-22T10:00:00"
TINY_M = 0.5e-6


async def _design_ending_in_a_tiny_grade(wire: Wire) -> tuple[str, float]:
    """A design whose last VPI stands `TINY_M` before its end, and that end."""
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    probe = await wire.ok("design.create", {**SIMPLE, "name": "Probe"})
    end = (await wire.ok("alignment.get", {"alignment_id": probe["design_id"]}))["station_end"]
    vpis = [
        {"station": 0.0, "height": 200.0},
        {"station": 700.0, "height": 204.0, "radius": 10000.0},
        {"station": end - TINY_M, "height": 201.0},
    ]
    design = await wire.ok("design.create", {**SIMPLE, "name": "Tiny end", "vpis": vpis})
    await wire.ok("design.delete", {"design_id": probe["design_id"]})
    return design["design_id"], end


def _segment_lengths(path: Path, entity: str) -> list[float]:
    model = ifcopenshell.open(str(path))
    lengths = []
    for segment in model.by_type(entity):
        lengths.append(float(segment.HorizontalLength if "Vertical" in entity else segment.SegmentLength))
    return lengths


async def test_a_last_vpi_half_a_micrometre_before_the_end_exports_with_no_tiny_segment(tmp_path):
    wire = Wire()
    _design_id, _end = await _design_ending_in_a_tiny_grade(wire)
    out = tmp_path / "tiny.ifc"
    report = await wire.ok("ifc.export", {"path": str(out), "options": {"time": TIME}})
    vertical = _segment_lengths(out, "IfcAlignmentVerticalSegment")
    assert vertical[-1] == 0.0  # the end segment, which IFC asks for
    assert all(length >= MIN_SEGMENT_M for length in vertical[:-1]), vertical
    horizontal = _segment_lengths(out, "IfcAlignmentHorizontalSegment")
    assert all(length >= MIN_SEGMENT_M for length in horizontal[:-1]), horizontal
    validated = await wire.ok("ifc.validate", {"path": str(out)})
    assert validated["findings"] == []
    notes = [ref for ref in report["note_refs"] if ref["key"] == "ifc.merged_segments"]
    assert len(notes) == 1
    assert notes[0]["args"]["count"] == 1
    assert report["notes"] == [ref["message"] for ref in report["note_refs"]]


def _vertical(dist: float, length: float, grade: float = 0.01) -> VerticalSpec:
    return VerticalSpec(alignment_export.VERTICAL_CONSTANT, dist, length, grade * dist, grade, grade)


def test_a_tiny_vertical_segment_is_merged_into_the_one_before_it():
    specs = (_vertical(0.0, 100.0), _vertical(100.0, TINY_M), _vertical(100.0 + TINY_M, 0.0))
    merged, count = alignment_export.merge_tiny_vertical(specs)
    assert count == 1
    assert [spec.length for spec in merged] == [pytest.approx(100.0 + TINY_M, abs=1e-12), 0.0]
    assert merged[0].dist_along == 0.0


def test_a_tiny_first_vertical_segment_is_merged_into_the_one_after_it():
    specs = (_vertical(0.0, TINY_M), _vertical(TINY_M, 100.0), _vertical(100.0 + TINY_M, 0.0))
    merged, count = alignment_export.merge_tiny_vertical(specs)
    assert count == 1
    assert merged[0].dist_along == 0.0
    assert merged[0].length == pytest.approx(100.0 + TINY_M, abs=1e-12)


def test_segments_of_a_millimetre_or_more_are_kept():
    specs = (_vertical(0.0, 100.0), _vertical(100.0, MIN_SEGMENT_M), _vertical(100.0 + MIN_SEGMENT_M, 0.0))
    merged, count = alignment_export.merge_tiny_vertical(specs)
    assert count == 0 and merged == specs


def test_a_tiny_horizontal_line_is_merged_into_the_line_before_it():
    line = alignment_export.HORIZONTAL_LINE
    specs = (
        HorizontalSpec(line, 0.0, 0.0, 0.0, 0.0, 0.0, 100.0),
        HorizontalSpec(line, 100.0, 0.0, 0.0, 0.0, 0.0, TINY_M),
        HorizontalSpec(line, 100.0 + TINY_M, 0.0, 0.0, 0.0, 0.0, 0.0),
    )
    merged, count = alignment_export.merge_tiny_horizontal(specs)
    assert count == 1
    assert [spec.length for spec in merged] == [pytest.approx(100.0 + TINY_M, abs=1e-12), 0.0]


async def test_sheets_are_not_unmapped_and_the_report_notes_them_once(tmp_path):
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    await wire.ok("design.create", {**SIMPLE, "name": "Line"})
    set_id = (await wire.ok("sheet_set.create", {"name": "Drawings"}))["sheet_set_id"]
    sheet = {"sheet_set_id": set_id, "title": "Plan", "template": "a3_landscape", "style": "neutral"}
    await wire.ok("sheet.create", sheet)
    out = tmp_path / "drawings.ifc"
    report = await wire.ok("ifc.export", {"path": str(out), "options": {"time": TIME}})
    assert [item["kind"] for item in report["unmapped"]] == []
    assert not [ref for ref in report["warning_refs"] if ref["key"] == "ifc.unmapped"]
    notes = [ref for ref in report["note_refs"] if ref["key"] == "ifc.drawings_skipped"]
    assert len(notes) == 1
    assert notes[0]["args"]["count"] == 2
