"""T-215 B (contract 14, criterion 13): a variant copy copies its sheet sets and sheets. The copied sheets
target the copied alignment, and an edit of the copy's design leaves the original sheets' compositions
unchanged."""

from __future__ import annotations

from coypu_document.design_tables import copy_id
from fixtures.synthetic.placement import bend_session
from test_document_edits import Wire


async def _three_sheets(wire: Wire, design_id: str) -> list[str]:
    set_id = (await wire.ok("sheet_set.create", {"name": "Set A"}))["sheet_set_id"]
    targets = {
        "plan": {"kind": "alignment_range", "alignment_id": design_id, "s_from": 0.0, "s_to": 3000.0},
        "profile": {"kind": "stations", "alignment_id": design_id, "stations": [100.0, 200.0]},
        "legend": {"kind": "none"},
    }
    sheets = []
    for title, kind in (("Plan", "plan"), ("Profile", "profile"), ("Legend", "legend")):
        sheet = (
            await wire.ok(
                "sheet.create",
                {
                    "sheet_set_id": set_id,
                    "title": title,
                    "template": "a1_landscape",
                    "style": "neutral",
                },
            )
        )["sheet_id"]
        rect, scale = ([20, 20, 380, 240], 500) if kind != "legend" else ([20, 20, 120, 60], 1)
        await wire.ok(
            "viewport.add",
            {
                "sheet_id": sheet,
                "viewport": {
                    "kind": kind,
                    "rect": rect,
                    "scale_n": scale,
                    "target": targets[kind],
                },
            },
        )
        sheets.append(sheet)
    return sheets


async def _viewport_alignments(wire: Wire, sheet_id: str) -> list[str | None]:
    sheet = await wire.ok("sheet.get", {"sheet_id": sheet_id})
    return [viewport["target"].get("alignment_id") for viewport in sheet["viewports"]]


async def test_a_variant_copy_copies_the_sheets_and_they_target_the_copied_alignment():
    session, design_id = await bend_session()
    wire = Wire(session.project)
    originals = await _three_sheets(wire, design_id)
    created = await wire.ok("variant.create", {"name": "Copy"})
    copy_variant = created["id"]
    copied_alignment = copy_id(copy_variant, design_id)

    listing = await wire.ok("sheet_set.list", {"variant": copy_variant})
    (copied_set,) = listing["sets"]
    assert [sheet["title"] for sheet in copied_set["sheets"]] == ["Plan", "Profile", "Legend"]
    copies = [sheet["id"] for sheet in copied_set["sheets"]]
    assert all(copy_id != original for copy, original in zip(copies, originals, strict=True))

    plan_alignments = await _viewport_alignments(wire, copies[0])
    profile_alignments = await _viewport_alignments(wire, copies[1])
    assert plan_alignments == [copied_alignment]
    assert profile_alignments == [copied_alignment]
    assert await _viewport_alignments(wire, originals[0]) == [design_id]


async def test_an_edit_of_the_copys_alignment_leaves_the_original_sheets_compositions_unchanged():
    session, design_id = await bend_session()
    wire = Wire(session.project)
    originals = await _three_sheets(wire, design_id)
    copy_variant = (await wire.ok("variant.create", {"name": "Copy"}))["id"]
    copied_design = copy_id(copy_variant, design_id)

    before = [(await wire.ok("drawing.compose", {"sheet_id": sheet}))["digest"] for sheet in originals]
    await wire.ok("variant.activate", {"id": copy_variant})
    await wire.ok(
        "design.edit",
        {
            "design_id": copied_design,
            "edit": {"kind": "set_radius", "index": 1, "radius": 1800.0},
        },
    )
    after = [(await wire.ok("drawing.compose", {"sheet_id": sheet}))["digest"] for sheet in originals]
    assert after == before
