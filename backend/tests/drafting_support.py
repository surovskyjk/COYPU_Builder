"""Shared helpers of the drafting tests (T-215 A): the built-in definitions, the font metrics, a stub document
view and small sheet records. Not a test module: the tests import it as `drafting_support`."""

from __future__ import annotations

import functools
from collections.abc import Mapping, Sequence
from dataclasses import replace

from coypu_design.alignment.alignment_design import ChainageBreak
from coypu_drafting.definitions import DrawingDefinitions
from coypu_drafting.model import (
    AlignmentRange,
    Angle,
    NoTarget,
    RevisionRow,
    Sheet,
    Viewport,
    WorldBox,
)
from coypu_drafting.text import FontMetrics
from coypu_drafting.view import SetLayout, SheetInfo, ViewportInfo
from coypu_io_drawings.catalogue import builtin_definitions
from coypu_io_drawings.fonts import load_font_metrics

PROJECT = "Synthetic project"
SET_ID = "set1"
VARIANT_ID = "var1"
# The title-block fields the built-in templates require (ISO 7200, T-258) that a sheet record holds, and a
# revision row for the date of issue: synthetic values, for a test that expects a sheet without issues.
TITLE_FIELDS = {
    "legal_owner": "Example owner",
    "sheet.code": "EX-001",
    "approved_by": "A. Approver",
    "drawn_by": "D. Drafter",
    "document_type": "Plan",
}
TITLE_REVISIONS = (RevisionRow(rev="1", date="2026-01-01", description="First issue", by="D. Drafter"),)


@functools.lru_cache(maxsize=1)
def definitions() -> DrawingDefinitions:
    return builtin_definitions()


@functools.lru_cache(maxsize=1)
def metrics() -> FontMetrics:
    return load_font_metrics()


class StubView:
    """A document view with fixed fields and a fixed set layout."""

    def __init__(self, sheets: Sequence[Sheet] = (), set_fields: Mapping[str, str] | None = None) -> None:
        infos = []
        for index, sheet in enumerate(sheets, start=1):
            viewports = tuple(
                ViewportInfo(id=v.id, kind=v.kind, alignment_id=None, range=None) for v in sheet.viewports
            )
            infos.append(
                SheetInfo(
                    id=sheet.id, number=sheet.number, title=sheet.title, index=index, viewports=viewports
                )
            )
        self._layout = SetLayout(
            sheet_set_id=SET_ID,
            name="Set one",
            fields=dict(set_fields or {}),
            sheets=tuple(infos),
        )

    def project_fields(self) -> Mapping[str, str]:
        return {"project.name": PROJECT}

    def variant_fields(self, variant_id: str) -> Mapping[str, str]:
        return {"variant.name": "Base"}

    def set_layout(self, sheet_set_id: str) -> SetLayout:
        return self._layout

    def chainage_breaks(self, alignment_id: str) -> tuple[ChainageBreak, ...]:
        return ()

    def plan_tracks(self) -> tuple:
        return ()

    def plan_cables(self) -> tuple:
        return ()

    def wiring(self) -> None:
        return None


def revisions(count: int) -> tuple[RevisionRow, ...]:
    return tuple(
        RevisionRow(rev=str(index), date=f"2026-01-{index:02d}", description=f"Change {index}", by="Author")
        for index in range(1, count + 1)
    )


def titled(record: Sheet) -> Sheet:
    """`record` with every required title-block field filled (its own values kept) and a revision row."""
    return replace(
        record, fields={**TITLE_FIELDS, **record.fields}, revisions=record.revisions or TITLE_REVISIONS
    )


def sheet(
    *,
    template: str = "a1_landscape",
    style: str = "neutral",
    viewports: tuple[Viewport, ...] = (),
    fields: Mapping[str, str] | None = None,
    revision_rows: tuple[RevisionRow, ...] = (),
    number: int = 1,
    sheet_id: str = "sheet1",
    title: str = "Synthetic plan",
) -> Sheet:
    defs = definitions()
    return Sheet(
        id=sheet_id,
        sheet_set_id=SET_ID,
        variant_id=VARIANT_ID,
        number=number,
        title=title,
        template=defs.builtin[template],
        style=defs.builtin[style],
        fields=dict(fields or {}),
        revisions=revision_rows,
        viewports=viewports,
    )


def legend_viewport(
    identifier: str = "v1", rect: tuple[float, float, float, float] = (600.0, 200.0, 200.0, 100.0)
) -> Viewport:
    return Viewport(
        id=identifier,
        kind="legend",
        rect=rect,
        scale_n=1,
        vertical_n=None,
        target=NoTarget(),
        orientation=Angle(0.0),
    )


def plan_viewport(
    identifier: str = "v2",
    rect: tuple[float, float, float, float] = (40.0, 160.0, 400.0, 200.0),
    scale_n: int = 1000,
) -> Viewport:
    return Viewport(
        id=identifier,
        kind="plan",
        rect=rect,
        scale_n=scale_n,
        vertical_n=None,
        target=WorldBox(e0=0.0, n0=0.0, e1=100.0, n1=50.0),
        orientation=Angle(0.0),
    )


def profile_viewport(identifier: str = "v3") -> Viewport:
    return Viewport(
        id=identifier,
        kind="profile",
        rect=(40.0, 40.0, 300.0, 100.0),
        scale_n=1000,
        vertical_n=100,
        target=AlignmentRange(alignment_id="al1", s_from=0.0, s_to=300.0),
        orientation=Angle(0.0),
    )
