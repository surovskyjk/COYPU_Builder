"""The scenario-1-sized set (T-220, acceptance 5, 7 and 8): Kralupy's design over 3 km with a parallel second
track and its corridor on synthetic terrain, two turnouts, a bridge, two platforms and one construction
stage, with the example set generated over it and written as PDF, DXF and SVG in three exports. The DXF is at
true scale, the exports keep ADR 0023's budget, and the share of labels left unplaced is reported."""

from __future__ import annotations

import math
import re
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import ezdxf
import numpy as np
import pytest

from coypu_drafting.model import ComposedSheet
from coypu_drafting.model import Image as Image_
from coypu_drafting.model import Path as Path_
from coypu_drafting.model import Symbol as Symbol_
from coypu_drafting.model import Text as Text_
from coypu_drafting.views.cross_section import sections_at
from coypu_io_drawings.catalogue import builtin_definitions
from coypu_io_drawings.dxf import VIEWPORT_LAYER
from coypu_server.drawing_context import sheet_of_row
from coypu_server.drawing_export import TABLE_PREFIX, export_state, label_counts
from drawing_set_support import S_FROM, S_TO, TIME, Scenario, build, view_of
from timing_budget import assert_median_within_budget, measuring

EXPORTS_BUDGET_MS = 60_000.0  # ADR 0023 §11: the scenario-1 set composed and written as PDF, DXF and SVG
UNPLACED_BAR = 0.05  # T-241's bar
KEY_POINT_M = 1e-6
PAPER_MM = 0.01
COINCIDENT_M = 1e-9
PT_PER_MM = 72.0 / 25.4
PAGE = re.compile(rb"/Type\s*/Page(?![A-Za-z])")
MEDIA_BOX = re.compile(rb"/MediaBox\s*\[\s*([-0-9.\s]+?)\s*\]")


FIRST_ISSUE = {"rev": "1", "date": "2026-01-01", "description": "First issue", "by": "D. Drafter"}


def title_fields(number: int) -> dict[str, str]:
    """The title-block fields the built-in templates require (ISO 7200, T-258) that the set leaves to the
    user, with synthetic values (the date of issue is the revision row's): a sheet with none of them reports
    each as missing."""
    return {
        "legal_owner": "Example owner",
        "sheet.code": f"EX-{number:03d}",
        "approved_by": "A. Approver",
        "drawn_by": "D. Drafter",
        "document_type": "Plan",
    }


@dataclass
class Exported:
    scenario: Scenario
    sheet_set_id: str
    sheet_ids: list[str]
    folder: Path
    replies: dict[str, dict[str, Any]]
    elapsed_ms: float
    composed: dict[str, ComposedSheet]


@pytest.fixture(scope="module")
def exported(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Exported]:
    """The scenario with its set generated and written in three exports, PDF first (it composes every sheet),
    then DXF and SVG from the cache; the three timed together."""
    pytest.importorskip("reportlab")
    scenario = build(tmp_path_factory.mktemp("set_scenario"), stages=1)
    try:
        generated = scenario.call(
            "drawing.generate_set",
            {"drawing_set": "default", "alignment": scenario.design_id, "s_from": S_FROM, "s_to": S_TO},
        )
        for number, sheet_id in enumerate(generated["sheet_ids"], start=1):
            fields = scenario.call("sheet.get", {"sheet_id": sheet_id})["fields"]
            scenario.call(
                "sheet.set",
                {
                    "sheet_id": sheet_id,
                    "fields": {**fields, **title_fields(number)},
                    "revisions": [FIRST_ISSUE],
                },
            )
        folder = tmp_path_factory.mktemp("set_files")
        replies: dict[str, dict[str, Any]] = {}
        with measuring():
            start = time.perf_counter()
            for export_format in ("pdf", "dxf", "svg"):
                replies[export_format] = scenario.call(
                    "drawing.export",
                    {
                        "sheet_set_id": generated["sheet_set_id"],
                        "format": export_format,
                        "path": str(folder / f"set.{export_format}"),
                        "time": TIME,
                    },
                )
            elapsed_ms = (time.perf_counter() - start) * 1000.0
        state = export_state(scenario.project, generated["sheet_ids"])
        composed = {sheet_id: state.sheets[sheet_id].cached for sheet_id in generated["sheet_ids"]}
        yield Exported(
            scenario,
            generated["sheet_set_id"],
            generated["sheet_ids"],
            folder,
            replies,
            elapsed_ms,
            composed,
        )
    finally:
        scenario.close()


def _records(exported: Exported) -> list[Any]:
    return [sheet_of_row(exported.scenario.project, sheet_id)[1] for sheet_id in exported.sheet_ids]


def test_the_set_is_about_twenty_sheets_with_no_issue(exported: Exported) -> None:
    assert 18 <= len(exported.sheet_ids) <= 25
    for reply in exported.replies.values():
        assert reply["sheets"] == len(exported.sheet_ids)
        assert reply["issues"] == []
    assert all(sheet is not None for sheet in exported.composed.values())  # every sheet served by the cache


# --- acceptance 5: true scale -------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def dxf(exported: Exported) -> Any:
    return ezdxf.readfile(exported.folder / "set.dxf")


def test_the_dxf_passes_ezdxfs_audit_in_metres(dxf: Any) -> None:
    auditor = dxf.audit()
    assert not auditor.has_errors, [str(error) for error in auditor.errors]
    assert dxf.header["$INSUNITS"] == 6


def test_every_layout_is_its_sheets_a_size(exported: Exported, dxf: Any) -> None:
    definitions = builtin_definitions()
    records = _records(exported)
    assert [name for name in dxf.layout_names_in_taborder() if name != "Model"] == [
        record.fields["sheet.code"] for record in records
    ]
    for record in records:
        paper = definitions.template(record.template).paper
        layout = dxf.layouts.get(record.fields["sheet.code"])
        assert abs(layout.dxf.paper_width - paper.width_mm) <= PAPER_MM
        assert abs(layout.dxf.paper_height - paper.height_mm) <= PAPER_MM
        assert paper.size in {"A1", "A3"}


def test_every_viewport_is_at_its_scale(exported: Exported, dxf: Any) -> None:
    checked = 0
    for record, sheet_id in zip(_records(exported), exported.sheet_ids, strict=True):
        layout = dxf.layouts.get(record.fields["sheet.code"])
        scales = {viewport.scale_n for viewport in record.viewports}
        found = [entity for entity in layout.query("VIEWPORT") if entity.dxf.layer == VIEWPORT_LAYER]
        drawn = [viewport for viewport in exported.composed[sheet_id].viewports if viewport.model_items]
        assert len(found) == len(drawn)
        for entity in found:
            ratio = entity.dxf.height / entity.dxf.view_height
            assert any(abs(ratio * n / 1000.0 - 1.0) <= 1e-12 for n in scales), (record.title, ratio, scales)
            assert entity.dxf.flags & 16384  # locked
            checked += 1
    assert checked >= len(exported.sheet_ids) - 2  # the cover and the schematic draw on the paper only


def _model_vertices(dxf: Any) -> np.ndarray:
    points = []
    for entity in dxf.modelspace().query("LWPOLYLINE"):
        points.extend((x, y) for x, y, *_rest in entity.get_points())
    return np.asarray(points, dtype=np.float64)


def test_a_key_point_distance_in_model_space_is_the_domains(exported: Exported, dxf: Any) -> None:
    """The alignment's key points (its element boundaries) on the plans are found among the model space's
    vertices at the domain's coordinates, so the distance between any two of them is the domain's."""
    alignment = next(
        track.alignment
        for track in view_of(exported.scenario).plan_tracks()
        if track.id == exported.scenario.design_id
    )
    strips = [
        record.viewports[0].target
        for record in _records(exported)
        if record.viewports[0].kind == "plan" and record.viewports[0].stage is None
    ]
    assert len(strips) >= 3
    stations = np.asarray(alignment.horizontal.stations, dtype=np.float64)
    inside = stations[(stations > strips[0].s_from) & (stations < strips[-1].s_to)]
    assert len(inside) >= 4
    keys = np.asarray(alignment.horizontal.point(inside))
    vertices = _model_vertices(dxf)
    found = []
    for key in keys:
        distances = np.hypot(*(vertices - key).T)
        nearest = int(np.argmin(distances))
        assert distances[nearest] <= KEY_POINT_M, key
        found.append(vertices[nearest])
    found_points = np.asarray(found)
    for a, b in ((0, len(keys) - 1), *((i, i + 1) for i in range(len(keys) - 1))):
        domain = float(np.hypot(*(keys[b] - keys[a])))
        measured = float(np.hypot(*(found_points[b] - found_points[a])))
        assert abs(measured - domain) <= KEY_POINT_M


def test_the_pdf_has_a_page_per_sheet_and_each_svg_parses(exported: Exported) -> None:
    count = len(exported.sheet_ids)
    data = (exported.folder / "set.pdf").read_bytes()
    boxes = [tuple(float(value) for value in box.split()) for box in MEDIA_BOX.findall(data)]
    assert len(PAGE.findall(data)) == len(boxes) == count  # the page objects are not compressed
    definitions = builtin_definitions()
    for (x0, y0, x1, y1), record in zip(boxes, _records(exported), strict=True):
        paper = definitions.template(record.template).paper
        width, height = (x1 - x0) / PT_PER_MM, (y1 - y0) / PT_PER_MM
        assert abs(width - paper.width_mm) <= PAPER_MM and abs(height - paper.height_mm) <= PAPER_MM
    svgs = sorted(exported.folder.glob("set-*.svg"), key=lambda path: int(path.stem.split("-")[1]))
    assert [path.name for path in svgs] == [f"set-{n}.svg" for n in range(1, count + 1)]
    assert exported.replies["svg"]["files"] == [str(path) for path in svgs]
    for path in svgs:
        assert ET.fromstring(path.read_bytes()).tag.endswith("svg")


# --- acceptance 7: the budget -------------------------------------------------------------------------------


def test_the_three_exports_keep_the_budget(exported: Exported) -> None:
    seconds = exported.elapsed_ms / 1000.0
    print(f"{len(exported.sheet_ids)} sheets written as PDF, DXF and SVG in {seconds:.2f} s")
    assert_median_within_budget([exported.elapsed_ms], EXPORTS_BUDGET_MS, "the set's three exports")


# --- acceptance 8: the labels -------------------------------------------------------------------------------


def _coincident(exported: Exported) -> int:
    """The unplaced section-table points that coincide with a point whose texts were placed at the same
    station: a cess edge under its formation edge (T-218 A, contract A5), which repeats the same two
    values."""
    track = view_of(exported.scenario).section_track(exported.scenario.design_id)
    found = 0
    for sheet in exported.composed.values():
        placed: set[tuple[int, int]] = set()
        for item in sheet.paper_items:
            key = getattr(item, "key", None) or ""
            if key.startswith(TABLE_PREFIX) and key.endswith(":offset"):
                _prefix, mm, index, _row = key.split(":")
                placed.add((int(mm), int(index)))
        groups: dict[tuple[int, str], int] = defaultdict(int)
        for label in sheet.unplaced:
            if label.key and label.key.startswith(TABLE_PREFIX):
                _prefix, mm, code = label.key.split(":")
                groups[(int(mm), code)] += 1
        for (mm, code), count in groups.items():
            (section,) = sections_at(track, np.array([mm / 1000.0]))
            drawn = [index for (at, index) in placed if at == mm and index < len(section.code)]
            left_out = [
                index
                for index, name in enumerate(section.code)
                if name == code and index not in drawn and math.isfinite(float(section.offset[index]))
            ]
            same = sum(
                1
                for index in left_out
                if any(
                    abs(float(section.offset[index]) - float(section.offset[other])) <= COINCIDENT_M
                    and abs(float(section.height[index]) - float(section.height[other])) <= COINCIDENT_M
                    for other in drawn
                )
            )
            found += min(same, count)
    return found


def test_the_share_of_unplaced_labels_is_reported_and_under_five_percent(exported: Exported) -> None:
    placed = unplaced = 0
    for sheet in exported.composed.values():
        on_sheet = label_counts(sheet)
        placed += on_sheet[0]
        unplaced += on_sheet[1]
    assert exported.replies["pdf"]["unplaced"] == unplaced
    coincident = _coincident(exported)
    share = unplaced / (placed + unplaced)
    distinct = (unplaced - coincident) / (placed + unplaced - coincident)
    print(
        f"labels: {placed} placed, {unplaced} unplaced ({share:.1%}); {coincident} of them coincide with a "
        f"placed point, so {unplaced - coincident} distinct labels unplaced ({distinct:.1%})"
    )
    assert distinct < UNPLACED_BAR


# --- T-258: the legend of what is shown, hatches by content and notes ---------------------------------------


def _neutral() -> Any:
    catalogue = builtin_definitions()
    return catalogue.style(catalogue.builtin["neutral"])


def _drawn(sheet: ComposedSheet) -> tuple[set[str], set[str], set[str]]:
    """The layers, the hatches and the symbols the sheet draws outside its legend, by its items alone."""
    style = _neutral()
    markers = {convention.marker for convention in style.statuses.values() if convention.marker}
    items = [*sheet.paper_items, *(item for viewport in sheet.viewports for item in viewport.model_items)]
    items = [item for item in items if item.layer != "legend"]
    listed = {layer.name for layer in style.layers if layer.legend}
    layers = {item.layer for item in items if isinstance(item, (Path_, Image_)) and item.layer in listed}
    hatches = {
        item.fill.hatch.name
        for item in items
        if isinstance(item, Path_) and item.fill is not None and item.fill.hatch is not None
    }
    # The north arrow is the sheet's own (a slot of its template), not a viewport's content.
    symbols = {
        item.name
        for item in items
        if isinstance(item, Symbol_)
        and item.name not in markers
        and item.name in style.symbols
        and item.name != "north_arrow"
    }
    return layers, hatches, symbols


def _rows(sheet: ComposedSheet) -> dict[str, set[str]]:
    found: dict[str, set[str]] = defaultdict(set)
    for item in sheet.paper_items:
        key = getattr(item, "key", None) or ""
        if item.layer == "legend" and key.startswith("legend:"):
            _legend, kind, name = key.split(":", 2)
            found[kind].add(name)
    return found


def _kinds(exported: Exported) -> dict[str, list[str]]:
    by_kind: dict[str, list[str]] = defaultdict(list)
    for sheet_id, record in zip(exported.sheet_ids, _records(exported), strict=True):
        kinds = {viewport.kind for viewport in record.viewports} - {"notes"}
        by_kind["cover" if kinds == {"legend"} else "+".join(sorted(kinds))].append(sheet_id)
    return by_kind


def test_a_plan_sheets_legend_lists_exactly_the_layers_hatches_and_symbols_drawn_on_it(
    exported: Exported,
) -> None:
    by_kind = _kinds(exported)
    checked = 0
    for kind in ("plan", "profile", "cross_section"):
        for sheet_id in by_kind[kind]:
            sheet = exported.composed[sheet_id]
            layers, hatches, symbols = _drawn(sheet)
            rows = _rows(sheet)
            assert rows["layer"] == layers, sheet.title
            assert rows["hatch"] == hatches, sheet.title
            assert rows["symbol"] == symbols, sheet.title
            assert set(sheet.legend.layers) == layers
            assert layers, sheet.title
            checked += 1
    assert by_kind["plan"] and by_kind["profile"] and by_kind["cross_section"]
    assert checked >= 3


def test_the_cover_sheets_legend_lists_the_entries_of_the_whole_set(exported: Exported) -> None:
    from coypu_drafting.legend import merged

    (cover_id,) = _kinds(exported)["cover"]
    cover = exported.composed[cover_id]
    others = [exported.composed[sheet_id].legend for sheet_id in exported.sheet_ids if sheet_id != cover_id]
    assert cover.legend == merged(_neutral(), *others)
    assert cover.legend.layers and cover.legend.hatches
    rows = _rows(cover)
    assert rows["layer"] == set(cover.legend.layers)
    assert rows["hatch"] == set(cover.legend.hatches)


def test_the_bridge_and_the_sections_are_hatched_by_their_content(exported: Exported) -> None:
    by_kind = _kinds(exported)
    plan_hatches: dict[str, set[str]] = defaultdict(set)
    for sheet_id in by_kind["plan"]:
        for viewport in exported.composed[sheet_id].viewports:
            for item in viewport.model_items:
                if isinstance(item, Path_) and item.fill is not None and item.fill.hatch is not None:
                    plan_hatches[item.layer].add(item.fill.hatch.name)
    # The deck's outline, the piers and the abutments.
    assert plan_hatches["structure.deck"] == {"reinforced_concrete"}
    assert plan_hatches["structure.pier"] == {"reinforced_concrete"}
    section_hatches: set[str] = set()
    for sheet_id in by_kind["cross_section"]:
        for viewport in exported.composed[sheet_id].viewports:
            for item in viewport.model_items:
                if isinstance(item, Path_) and item.fill is not None and item.fill.hatch is not None:
                    section_hatches.add(item.fill.hatch.name)
    assert "ballast" in section_hatches  # it lies on the formation, with no layer between (T-303)
    assert section_hatches & {"cut", "fill"}


def test_the_first_plan_series_holds_its_notes_in_the_templates_notes_slot(exported: Exported) -> None:
    records = dict(zip(exported.sheet_ids, _records(exported), strict=True))
    with_notes = [
        (sheet_id, viewport)
        for sheet_id, record in records.items()
        for viewport in record.viewports
        if viewport.kind == "notes"
    ]
    assert with_notes
    template = builtin_definitions().template(builtin_definitions().builtin["a1_landscape"])
    slot = template.notes_slot
    for sheet_id, viewport in with_notes:
        assert tuple(viewport.rect) == pytest.approx((slot.x_mm, slot.y_mm, slot.w_mm, slot.h_mm))
        text = str(viewport.options["text"])
        assert text.startswith("Plan from ") and "{" not in text
        lines = [
            item.text
            for item in exported.composed[sheet_id].paper_items
            if isinstance(item, Text_) and item.layer == "notes"
        ]
        assert lines and lines[0].startswith("Plan from ")
