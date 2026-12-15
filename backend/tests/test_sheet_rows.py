"""T-215 B (contract 14, criterion 13): the sheet rows as canonical JSON. A record is read back to itself, the
same record gives the same bytes, a malformed row is refused with its key, and a copy of a sheet targets the
copied alignment and track (the variant-copy mutant keeps the original)."""

from __future__ import annotations

import json

import pytest

from coypu_document import sheet_rows
from coypu_document.design_tables import DesignRow, copy_id
from coypu_document.sheet_rows import (
    BoxTarget,
    DimensionRecord,
    LabelOverrideRecord,
    NoTarget,
    RangeTarget,
    RevisionRecord,
    SheetRecord,
    SheetRowError,
    SheetSetRecord,
    StageRecord,
    StationsTarget,
    TrackAnchor,
    ViewportRecord,
    WorldAnchor,
)

TEMPLATE = "a" * 64
STYLE = "b" * 64
ALIGNMENT = "alignment-1"
TRACK = "track-1"


def _viewports() -> tuple[ViewportRecord, ...]:
    plan = ViewportRecord(
        id="v1",
        kind="plan",
        rect=(20.0, 20.0, 380.0, 240.0),
        scale_n=500,
        vertical_n=None,
        target=RangeTarget(ALIGNMENT, 0.0, 3000.0),
        orientation="along_alignment",
        layers=("track", "structures"),
        statuses=("new", "modified"),
        stage=StageRecord("stage-1", "up_to"),
        dimensions=(
            DimensionRecord(
                id="d1",
                kind="linear_aligned",
                points=(TrackAnchor(TRACK, 10.0, 1.5), WorldAnchor(-700000.0, -1000000.0, None)),
                offset_mm=12.0,
                text=None,
            ),
        ),
        label_overrides=(("label-1", LabelOverrideRecord((1.0, 2.0), None, False)),),
        options={"grid": True},
    )
    profile = ViewportRecord(
        id="v2",
        kind="profile",
        rect=(20.0, 150.0, 380.0, 90.0),
        scale_n=1000,
        vertical_n=200,
        target=StationsTarget(ALIGNMENT, (100.0, 200.0)),
        orientation=45.0,
    )
    legend = ViewportRecord(
        id="v3",
        kind="legend",
        rect=(20.0, 20.0, 120.0, 60.0),
        scale_n=1,
        vertical_n=None,
        target=NoTarget(),
        orientation="north_up",
    )
    box = ViewportRecord(
        id="v4",
        kind="detail",
        rect=(5.0, 5.0, 50.0, 50.0),
        scale_n=100,
        vertical_n=None,
        target=BoxTarget(-700000.0, -1000000.0, -699000.0, -999000.0),
        orientation="along_alignment",
    )
    return plan, profile, legend, box


def _sheet(viewports: tuple[ViewportRecord, ...]) -> SheetRecord:
    return SheetRecord(
        sheet_set="set-1",
        position=0,
        number=1,
        title="Plan of the bend",
        template=TEMPLATE,
        style=STYLE,
        fields={"sheet.drawn_by": "A. Tester"},
        revisions=(RevisionRecord("A", "2026-12-15", "First issue", "A. Tester"),),
        viewports=viewports,
        next_viewport=5,
    )


def _row(record: SheetRecord, row_id: str = "sheet-1", variant: str = "var-a") -> DesignRow:
    return DesignRow(
        id=row_id,
        kind=sheet_rows.SHEET_KIND,
        parent=None,
        data=sheet_rows.sheet_text(record),
        variant_id=variant,
        lineage=row_id,
        status="new",
    )


def test_a_sheet_reads_back_to_the_record_it_was_written_from():
    record = _sheet(_viewports())
    assert sheet_rows.sheet_of(sheet_rows.sheet_text(record)) == record


@pytest.mark.parametrize("viewport", _viewports(), ids=lambda viewport: viewport.kind)
def test_each_kind_of_target_and_orientation_round_trips(viewport):
    assert sheet_rows.viewport_of(sheet_rows.viewport_json(viewport)) == viewport


def test_the_same_record_gives_the_same_bytes_and_the_keys_are_sorted():
    record = _sheet(_viewports())
    text = sheet_rows.sheet_text(record)
    assert sheet_rows.sheet_text(sheet_rows.sheet_of(text)) == text
    assert list(json.loads(text)) == sorted(json.loads(text))


def test_a_sheet_set_round_trips_with_its_fields():
    record = SheetSetRecord(name="Set A", fields={"project.number": "P-17"})
    assert sheet_rows.sheet_set_of(sheet_rows.sheet_set_text(record)) == record


def test_a_copy_targets_the_copied_alignment_and_track():
    original = _row(_sheet(_viewports()))
    copy = sheet_rows.copy_sheet_row(original, "sheet-copy", "var-b")
    copied = sheet_rows.sheet_of(copy.data)
    copied_alignment = copy_id("var-b", ALIGNMENT)
    copied_track = copy_id("var-b", TRACK)
    assert copy.variant_id == "var-b" and copy.id == "sheet-copy"
    assert copied_alignment != ALIGNMENT
    assert sheet_rows.alignment_ids(copied) == {copied_alignment, copied_track}
    assert ALIGNMENT not in sheet_rows.alignment_ids(copied)


def test_a_copy_keeps_the_original_row_untouched():
    original = _row(_sheet(_viewports()))
    sheet_rows.copy_sheet_row(original, "sheet-copy", "var-b")
    assert sheet_rows.sheet_of(original.data) == _sheet(_viewports())


def test_a_malformed_sheet_row_is_refused_with_its_key():
    with pytest.raises(SheetRowError) as refused:
        sheet_rows.sheet_of("{}")
    assert refused.value.key == "sheet.row_shape"
    assert "the sheet row is not valid" in str(refused.value)


def test_a_viewport_with_an_unknown_kind_is_refused():
    raw = sheet_rows.viewport_json(_viewports()[0])
    raw["kind"] = "isometric"
    with pytest.raises(SheetRowError):
        sheet_rows.viewport_of(raw)
